import json
from pathlib import Path

import pytest
from vibechecker_eval import asr, asr_sherpa
from vibechecker_eval.asr import main
from vibechecker_eval.asr_data import (
    Candidate,
    Prediction,
    Recording,
    assign_splits,
    validate_splits,
)
from vibechecker_eval.asr_metrics import score, wer
from vibechecker_eval.registry import sha256
from vibechecker_media.asr import AsrError


def recording(index, *, session=None, speaker=None, **options):
    return Recording.model_validate(
        {
            "id": f"record-{index}",
            "source": "apptek",
            "audio": f"{index}.wav",
            "audio_sha256": f"{index:064x}",
            "session": session or f"session-{index}",
            "speakers": [speaker or f"speaker-{index}"],
            "accent": "scottish",
            "reference": "private synthetic reference",
            "seconds": 2,
            **options,
        }
    )


def test_partition_verifies_linked_speakers_and_sessions():
    rows = [
        recording(1, session="linked"),
        recording(2, session="linked", speaker="recurring"),
        recording(3, speaker="recurring"),
        recording(4),
    ]
    frozen = assign_splits(rows)
    groups = validate_splits(frozen)
    assert len({groups[row.id] for row in frozen[:3]}) == 1
    assert {row.split for row in frozen} == {"dev", "test"}
    moved = frozen[0].model_copy(update={"split": "test" if frozen[0].split == "dev" else "dev"})
    with pytest.raises(ValueError, match="overlap"):
        validate_splits([moved, *frozen[1:]])


def test_freeze_excludes_transitive_development_exposures(tmp_path, monkeypatch):
    monkeypatch.setattr(asr, "PRIVATE", tmp_path)
    rows = [
        recording(1),
        recording(2, session="historical", speaker="reused"),
        recording(3, speaker="reused"),
        recording(4),
        recording(5),
        recording(6, development_only=True),
    ]
    earlier = [
        recording(9, audio_sha256=rows[0].audio_sha256, session="bridge", split="dev"),
        recording(2, audio_sha256="a" * 64, session="bridge", speaker="historical", split="dev"),
        recording(10, session="historical", speaker="historical", split="dev"),
    ]
    input_path, earlier_path, output = (
        tmp_path / name for name in ("intake.json", "earlier.json", "frozen.json")
    )
    input_path.write_text(json.dumps([row.model_dump(mode="json") for row in rows]))
    earlier_path.write_text(json.dumps([row.model_dump(mode="json") for row in earlier]))
    args = ["freeze", str(input_path), str(output), "--dev-exposure", str(earlier_path)]
    assert main(args) == 0
    frozen = [Recording.model_validate(row) for row in json.loads(output.read_text())]
    validate_splits(frozen)
    assert {row.id for row in frozen if row.development_only} == {
        "record-1",
        "record-2",
        "record-3",
        "record-6",
    }
    assert sum(row.split == "test" for row in frozen) == 1
    with pytest.raises(ValueError, match="development-only"):
        validate_splits([frozen[0].model_copy(update={"split": "test"}), *frozen[1:]])
    with pytest.raises(ValueError, match="only development"):
        assign_splits(rows, development_exposures=(recording(4, split="test"),))
    with pytest.raises(ValueError, match="prospective groups overlap"):
        assign_splits(
            [recording(9, kind="lecture", source="prospective", speaker="speaker-9")],
            development_exposures=(earlier[0],),
        )


def test_micro_wer_and_clustered_interval():
    rows = [recording(1), recording(2)]
    predictions = {
        (rows[0].id, "plain"): Prediction(
            id=rows[0].id, text="Private synthetic reference.", seconds=1
        ),
        (rows[1].id, "plain"): Prediction(id=rows[1].id, text="wrong", seconds=1),
    }
    stats = wer(rows, predictions, {row.id: row.id for row in rows})
    assert stats["rate"] == 0.5
    assert stats["interval95"] == [0, 1]
    single_cluster = wer(rows, predictions, {row.id: "same-speaker" for row in rows})
    assert single_cluster["interval95"] is None


def test_read_prompt_source_can_only_be_used_for_local_development():
    with pytest.raises(ValueError, match="local development"):
        recording(1, source="speechocean762")
    with pytest.raises(ValueError, match="local development"):
        recording(1, source="speechocean762", development_only=True, allowed_hosted=["scribe-v3"])
    with pytest.raises(ValueError, match="cannot be held out"):
        recording(1, source="speechocean762", development_only=True, split="test")


def test_cohere_refuses_unpinned_configuration_and_weights(tmp_path, monkeypatch):
    model_file = tmp_path / "encoder.int8.onnx"
    model_file.write_bytes(b"pinned checkpoint")
    configuration = tmp_path / "cohere.json"
    configuration.write_text(json.dumps({"files": {model_file.name: sha256(model_file)}}))
    monkeypatch.setattr(asr_sherpa, "CONFIGURATION", configuration)
    with pytest.raises(AsrError, match="unsupported_model_configuration"):
        asr_sherpa.CohereTranscribe(tmp_path, "c" * 64)
    model_file.write_bytes(b"modified checkpoint")
    with pytest.raises(AsrError, match="invalid_model_checkpoint"):
        asr_sherpa.CohereTranscribe(tmp_path, sha256(configuration))


def test_missing_held_out_data_cannot_pass_and_report_does_not_contain_text():
    rows = [recording(1, split="test", terms=["reference"])]
    candidate = Candidate(
        id="scribe-v3",
        artifact="a" * 64,
        domain="elevenlabs",
        glossary=True,
        predictions_file="b" * 64,
    )
    result = score(candidate, rows, {}, {rows[0].id: rows[0].id})
    assert result["passed"] is False
    assert result["missing_predictions"] == {"plain": 1, "glossary": 1}
    assert "private synthetic reference" not in json.dumps(result)


def test_development_glossary_reports_recall_and_foil_insertions():
    rows = [
        recording(
            1,
            source="synthetic-glossary",
            accent=None,
            split="dev",
            development_only=True,
            reference="use a Schur complement",
            terms=["Schur complement"],
        ),
        recording(
            2,
            source="synthetic-glossary",
            accent=None,
            split="dev",
            development_only=True,
            reference="use a matrix",
            terms=["Schur complement"],
        ),
    ]
    predictions = {}
    for row, plain, biased in zip(
        rows,
        ("use a shore complement", "use a matrix"),
        ("use a Schur complement", "use a Schur complement"),
        strict=True,
    ):
        for arm, transcript in (("plain", plain), ("glossary", biased)):
            predictions[(row.id, arm)] = Prediction(id=row.id, arm=arm, text=transcript, seconds=1)
    candidate = Candidate(
        id="granite-speech-5.0-2b",
        artifact="a" * 64,
        domain="local",
        glossary=True,
        predictions_file="b" * 64,
    )
    result = score(candidate, rows, predictions, validate_splits(rows))
    assert result["dev_glossary"]["plain"]["recall"] == 0
    assert result["dev_glossary"]["glossary"]["recall"] == 1
    assert result["dev_glossary"]["glossary"]["extra_matches"] == 1
    assert result["glossary"]["glossary"]["reference_terms"] == 0
    assert result["gates"]["glossary"] is False


def test_empty_enforced_report_fails(tmp_path: Path):
    assert main(["report", "--reports", str(tmp_path), "--enforce"]) == 1
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf8"))
    assert payload["release_ready"] is False
    assert payload["primary"] is None
