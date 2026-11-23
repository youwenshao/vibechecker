import json
from pathlib import Path

import pytest
from vibechecker_eval.asr import main
from vibechecker_eval.asr_data import (
    Candidate,
    Prediction,
    Recording,
    assign_splits,
    validate_splits,
)
from vibechecker_eval.asr_metrics import score, wer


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


def test_empty_enforced_report_fails(tmp_path: Path):
    assert main(["report", "--reports", str(tmp_path), "--enforce"]) == 1
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf8"))
    assert payload["release_ready"] is False
    assert payload["primary"] is None
