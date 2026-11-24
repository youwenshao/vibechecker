import json
from hashlib import sha256 as hash_bytes
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from vibechecker_eval import asr, asr_sherpa
from vibechecker_eval.asr import main
from vibechecker_eval.asr_consent import LectureGrant
from vibechecker_eval.asr_data import (
    ACCENTS,
    Candidate,
    Prediction,
    Recording,
    assign_splits,
    validate_splits,
)
from vibechecker_eval.asr_metrics import long_form, reference_coverage, score, wer
from vibechecker_eval.asr_operations import Operations
from vibechecker_eval.registry import sha256
from vibechecker_media import asr as media_asr
from vibechecker_media import asr_runtime as media_runtime
from vibechecker_media.asr import AsrError, Recognition
from vibechecker_media.asr_runtime import Settings, capture
from vibechecker_media.audio import AudioChunk
from vibechecker_media.azure_speech import AZURE_CANDIDATE
from vibechecker_media.deepgram import NOVA_3_REVISION
from vibechecker_media.gemini_transcribe import GEMINI_CANDIDATE
from vibechecker_media.release import read_release

from ops.media import asr_whisper_parity as parity
from ops.media.qwen_alignment_dev import checked_timings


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


def lecture_grants(rows):
    return {
        row.id: {
            "evidence_sha256": "1" * 64,
            "audio_sha256": row.audio_sha256,
            "reference_sha256": hash_bytes(row.reference.encode("utf8")).hexdigest(),
            "acquired_on": "2026-01-02",
            "valid_through": None,
            "processors": ["local", *sorted(row.allowed_hosted)],
        }
        for row in rows
        if row.source == "prospective"
    }


def test_qwen_system_context_is_restricted_to_development(capsys):
    with pytest.raises(SystemExit) as denied:
        main(
            [
                "infer",
                "--inventory",
                "unused.json",
                "--audio-root",
                ".",
                "--output",
                "unused",
                "--candidate",
                "qwen3-asr-1.7b",
                "--artifact",
                "0" * 64,
                "--domain",
                "fixture",
                "--split",
                "test",
                "--qwen-system-context",
            ]
        )
    assert denied.value.code == 2
    assert "qwen_system_context_development_only" in capsys.readouterr().err


def test_qwen_estimated_coverage_excludes_zero_width_and_overlapping_intervals():
    observed = [
        SimpleNamespace(text="Block diagonal", start_time=0.01, end_time=0.12),
        SimpleNamespace(text="matrix", start_time=0.12, end_time=0.12),
    ]
    result = checked_timings("Block diagonal matrix.", observed, 1)
    assert result["exact_text_outputs"] and result["normalized_words"] == 3
    assert result["normalized_words_with_positive_intervals"] == 2
    assert result["zero_width_intervals"] == 1

    observed[1].start_time = 0.1
    result = checked_timings("Block diagonal matrix.", observed, 1)
    assert result["invalid_timeline_outputs"]
    assert result["normalized_words_with_positive_intervals"] == 0


def test_prospective_consent_binds_freeze_and_stops_withdrawn_processing(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(asr, "PRIVATE", tmp_path)
    rows = []
    for index in range(20):
        path = tmp_path / f"{index}.wav"
        path.write_bytes(f"synthetic audio fixture {index}".encode())
        rows.append(
            recording(index, kind="lecture", source="prospective", audio_sha256=sha256(path))
        )
    grants = lecture_grants(rows)
    intake, frozen, register = (tmp_path / x for x in ("intake.json", "frozen.json", "grants.json"))
    intake.write_text(json.dumps([row.model_dump(mode="json") for row in rows]))
    freeze = ["freeze", str(intake), str(frozen)]
    consent = ["--lecture-consent", str(register)]

    def refused(args, message):
        with pytest.raises(SystemExit) as error:
            main(args)
        assert error.value.code == 2
        assert message in capsys.readouterr().err

    refused(freeze, "current private consent register")
    grant = grants[rows[0].id]
    for patch, message in [
        ({"valid_through": "2000-01-01"}, "outside its approved dates"),
        ({"reference_sha256": "2" * 64}, "recording, reference or processors"),
        ({"processors": ["local", "scribe-v3"]}, "recording, reference or processors"),
    ]:
        register.write_text(json.dumps({**grants, rows[0].id: {**grant, **patch}}))
        refused(freeze + consent, message)
        assert not frozen.exists()

    register.write_text(json.dumps(grants))
    assert main(freeze + consent) == 0
    items = json.loads(frozen.read_bytes())
    assert all(len(item["consent_sha256"]) == 64 for item in items)
    artifact = "a" * 64
    shortlist = tmp_path / "shortlist.json"
    shortlist.write_text(
        json.dumps(
            {"inventory_sha256": sha256(frozen), "artifacts": {"parakeet-tdt-0.6b-v2": artifact}}
        )
    )
    infer = [
        "infer",
        "--inventory",
        str(frozen),
        "--audio-root",
        str(tmp_path),
        "--split",
        "prospective",
        "--shortlist",
        str(shortlist),
        "--candidate",
        "parakeet-tdt-0.6b-v2",
        "--artifact",
        artifact,
        "--domain",
        "local",
    ]
    output = tmp_path / "attempt"
    report = ["report", "--inventory", str(frozen), "--reports", str(tmp_path / "report")]
    calls = []

    def recognize(chunk, terms):
        calls.append(chunk)
        register.write_text(
            json.dumps({key: value for key, value in grants.items() if key != rows[0].id})
        )
        return Recognition("fixture text", ())

    def recognizer(*args):
        return SimpleNamespace(supports_glossary=False, recognize=recognize)

    def audio_chunks(*args, **kwargs):
        yield AudioChunk(0, bytes(6400))
        yield AudioChunk(200, bytes(6400))

    monkeypatch.setattr(asr, "_recognizer", recognizer)
    monkeypatch.setattr(media_asr, "audio_chunks", audio_chunks)
    assert main(report + consent) == 0
    published = tmp_path / "report" / "report.json"
    aggregate = published.read_bytes()
    assert json.loads(aggregate)["prospective_acquired_on"] == "2026-01-02"
    assert all(field not in aggregate for field in (b"evidence_sha256", b"consent_sha256"))
    refused(infer + consent + ["--output", str(output)], "missing from the current register")
    assert len(calls) == 1 and not (output / "candidate.json").exists()
    refused(
        infer + consent + ["--output", str(tmp_path / "retry"), "--retry-from", str(output)],
        "missing from the current register",
    )
    refused(report + consent, "missing from the current register")
    register.write_text(
        json.dumps({**grants, rows[0].id: {**grant, "valid_through": "2099-01-01"}})
    )
    refused(report + consent, "differs from the frozen grant")
    assert published.read_bytes() == aggregate


def parity_capture(backend, rows):
    revision, weights, runtime = parity.pinned(backend)
    return parity.Capture(
        inventory_sha256="1" * 64,
        code_sha256=parity.code_digest(),
        split=rows[0].split,
        backend=backend,
        device="Apple M6" if backend == "metal" else backend,
        precision=parity.PRECISION[backend],
        model_revision=revision,
        weights_sha256=weights,
        runtime=runtime,
        decoder="fixture decoder",
        chunk_sha256={row.id: row.audio_sha256 for row in rows},
        predictions=[
            Prediction(id=row.id, seconds=1, text=row.reference, words=row.anchors) for row in rows
        ],
    )


def test_whisper_parity_checks_pooled_gap_slices_and_timestamps():
    assert parity.pinned("metal") == parity.pinned("cuda")
    assert parity.PRECISION["metal"] == parity.PRECISION["cuda"] == "float16"
    rows = [
        recording(index * 8 + speaker + 1, accent=accent, reference="word " * 250, split="test")
        for index, accent in enumerate(ACCENTS)
        for speaker in range(8)
    ]
    rows.extend(
        recording(
            index + 101,
            accent=None,
            source=source,
            kind="long",
            seconds=7200,
            reference="first last",
            first_reference="first",
            last_reference="last",
            anchors=[
                {"text": "first", "start_ms": 1000, "end_ms": 1500},
                {"text": "last", "start_ms": 7000000, "end_ms": 7000500},
            ],
            split="test",
        )
        for index, source in enumerate(("nptel", "earnings21"))
    )
    metal, cuda = [parity_capture(backend, rows) for backend in ("metal", "cuda")]
    groups = validate_splits(rows)

    def compare():
        return parity.compare(metal, cuda, rows, groups, "test", "1" * 64)

    assert compare()["passed"]
    cuda.predictions[0].text = "word " * 210
    assert compare()["passed"]
    cuda.predictions[0].text = "word " * 209
    report = compare()
    assert report["gates"]["micro_gap"]
    assert not report["gates"]["slice_gaps"]
    assert not report["passed"]
    cuda.predictions[0].text = rows[0].reference
    cuda.predictions[-1].words = ()
    assert not compare()["gates"]["timestamp_gates"]


def test_whisper_parity_needs_identical_pcm_and_cuda_test_capture():
    rows = [recording(1, split="dev")]
    metal, cpu = [parity_capture(backend, rows) for backend in ("metal", "cpu")]
    groups = validate_splits(rows)
    report = parity.compare(metal, cpu, rows, groups, "dev", "1" * 64)
    assert not report["passed"]
    assert {"cuda_capture", "held_out_split"} <= set(report["missing_evidence"])
    cpu.chunk_sha256[rows[0].id] = "2" * 64
    with pytest.raises(ValueError, match="identical PCM"):
        parity.compare(metal, cpu, rows, groups, "dev", "1" * 64)


def test_whisper_parity_fingerprints_pcm_and_chunk_offsets():
    recognizer = SimpleNamespace(recognize=lambda _chunk, _terms: media_asr.Recognition("", ()))
    chunks = [AudioChunk(120, b"\x01\x00"), AudioChunk(1010, b"\x02\x00")]

    def digest(items):
        run = parity.HashedRecognizer(recognizer)
        for chunk in items:
            run.recognize(chunk, ())
        return run.digest.hexdigest()

    expected = digest(chunks)
    assert expected == digest(chunks.copy())
    assert expected != digest([AudioChunk(121, chunks[0].pcm), chunks[1]])
    assert expected != digest([AudioChunk(120, chunks[0].pcm + chunks[1].pcm)])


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


def test_azure_cli_requires_processor_permission_matching_region_and_development_split(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(asr, "PRIVATE", tmp_path)
    monkeypatch.setenv("AZURE_SPEECH_KEY", "fixture")
    monkeypatch.setattr(
        media_runtime.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout="ffmpeg test\n")
    )
    audio = tmp_path / "1.wav"
    audio.write_bytes(b"fixture")
    row = recording(1, split="dev", audio_sha256=sha256(audio))
    manifest = tmp_path / "inventory.json"
    manifest.write_text(json.dumps([row.model_dump(mode="json")]), encoding="utf8")
    config = tmp_path / "azure.json"
    config.write_text(
        json.dumps(capture(Settings(candidate=AZURE_CANDIDATE, azure_region="eastus"), None)),
        encoding="utf8",
    )

    def offline_client(**_kwargs):
        pytest.fail("create an HTTP client only after the evaluation conditions pass")

    monkeypatch.setattr(asr.httpx, "Client", offline_client)
    args = [
        "infer",
        "--candidate",
        AZURE_CANDIDATE,
        "--domain",
        "azure",
        "--artifact",
        sha256(config),
        "--runtime-config",
        str(config),
        "--inventory",
        str(manifest),
        "--audio-root",
        str(tmp_path),
        "--output",
        str(tmp_path / "run"),
    ]
    with pytest.raises(SystemExit) as denied:
        main([*args, "--azure-region", "eastus"])
    assert denied.value.code == 2

    row = row.model_copy(update={"allowed_hosted": frozenset({AZURE_CANDIDATE})})
    manifest.write_text(json.dumps([row.model_dump(mode="json")]), encoding="utf8")
    with pytest.raises(SystemExit) as wrong_region:
        main([*args, "--azure-region", "westeurope"])
    assert wrong_region.value.code == 2

    row = row.model_copy(update={"split": "test"})
    manifest.write_text(json.dumps([row.model_dump(mode="json")]), encoding="utf8")
    with pytest.raises(SystemExit) as unverified_release:
        main([*args, "--azure-region", "eastus", "--split", "test"])
    assert unverified_release.value.code == 2
    assert not (tmp_path / "run").exists()


def test_gemini_cli_requires_processor_permission_and_development_split(tmp_path, monkeypatch):
    monkeypatch.setattr(asr, "PRIVATE", tmp_path)
    monkeypatch.setattr(
        media_runtime.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout="ffmpeg test\n")
    )
    monkeypatch.setattr(asr.httpx, "Client", lambda **_: pytest.fail("unexpected HTTP client"))
    row = recording(1, split="dev")
    manifest = tmp_path / "inventory.json"
    manifest.write_text(json.dumps([row.model_dump(mode="json")]), encoding="utf8")
    config = tmp_path / "gemini.json"
    config.write_text(
        json.dumps(capture(Settings(candidate=GEMINI_CANDIDATE), None)), encoding="utf8"
    )
    output = tmp_path / "run"
    arguments = [
        "infer",
        "--candidate",
        GEMINI_CANDIDATE,
        "--domain",
        "google",
        "--artifact",
        sha256(config),
        "--runtime-config",
        str(config),
        "--inventory",
        str(manifest),
        "--audio-root",
        str(tmp_path),
        "--output",
        str(output),
    ]
    with pytest.raises(SystemExit, match="2"):
        main(arguments)

    row = row.model_copy(update={"split": "test", "allowed_hosted": frozenset({GEMINI_CANDIDATE})})
    manifest.write_text(json.dumps([row.model_dump(mode="json")]), encoding="utf8")
    with pytest.raises(SystemExit, match="2"):
        main([*arguments, "--split", "test"])
    assert not output.exists()


def test_nova3_cli_checks_consent_and_stops_a_drifted_run(tmp_path, monkeypatch):
    monkeypatch.setattr(asr, "PRIVATE", tmp_path)
    monkeypatch.setenv("DEEPGRAM_API_KEY", "fake")
    monkeypatch.setattr(
        media_runtime.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout="ffmpeg test\n")
    )
    audio = tmp_path / "1.wav"
    audio.write_bytes(b"fixture")
    row = recording(1, split="dev", audio_sha256=sha256(audio), reference="basis", terms=["basis"])
    manifest = tmp_path / "inventory.json"
    manifest.write_text(json.dumps([row.model_dump(mode="json")]), encoding="utf8")
    config = tmp_path / "nova.json"
    config.write_text(
        json.dumps(capture(Settings(candidate="nova-3", zero_retention=True), None)),
        encoding="utf8",
    )
    monkeypatch.setattr(
        media_asr, "audio_chunks", lambda *_, **__: iter([AudioChunk(0, b"\0" * 32_000)])
    )

    arms = []
    model_id = NOVA_3_REVISION["uuid"]
    response = {
        "metadata": {
            "models": [model_id],
            "model_info": {model_id: {"version": NOVA_3_REVISION["version"]}},
        },
        "results": {
            "channels": [
                {
                    "alternatives": [
                        {
                            "transcript": "basis",
                            "words": [{"word": "basis", "start": 0, "end": 0.5}],
                        }
                    ]
                }
            ]
        },
    }

    def request(req):
        arms.append(req.url.params.get_list("keyterm"))
        return httpx.Response(200, json=response)

    client = httpx.Client
    monkeypatch.setattr(
        asr.httpx,
        "Client",
        lambda **kwargs: client(transport=httpx.MockTransport(request), **kwargs),
    )
    args = [
        "infer",
        "--candidate",
        "nova-3",
        "--zero-retention",
        "--artifact",
        sha256(config),
        "--runtime-config",
        str(config),
        "--domain",
        "deepgram",
        "--inventory",
        str(manifest),
        "--audio-root",
        str(tmp_path),
    ]
    with pytest.raises(SystemExit) as denied:
        main([*args, "--output", str(tmp_path / "denied")])
    assert denied.value.code == 2 and arms == []

    row = row.model_copy(update={"allowed_hosted": frozenset({"nova-3"})})
    manifest.write_text(json.dumps([row.model_dump(mode="json")]), encoding="utf8")
    accepted = tmp_path / "accepted"
    assert main([*args, "--output", str(accepted)]) == 0
    assert arms == [[], ["basis"]]
    metadata, recorded = asr._inputs(accepted)
    assert metadata.runtime_verified and metadata.inventory_sha256 == sha256(manifest)
    assert recorded[row.id, "glossary"].words[0].end_ms == 500

    arms.clear()
    response["metadata"]["models"] = ["different"]
    drifted = tmp_path / "drifted"
    assert main([*args, "--output", str(drifted)]) == 1
    assert arms == [[]] and asr._inputs(drifted)[1] == {}


@pytest.mark.parametrize("code", ["provider_cleanup_pending", "provider_creation_uncertain"])
def test_evaluator_stops_creating_resources_when_provider_state_is_uncertain(
    tmp_path, monkeypatch, code
):
    requests = []

    def recognition(_provider, path, _terms, **_options):
        requests.append(path)
        raise AsrError(code)

    monkeypatch.setattr(asr, "recognize_recording", recognition)
    selected = [(recording(i, terms=["basis"]), tmp_path / f"{i}.wav") for i in (1, 2)]
    provider = SimpleNamespace(supports_glossary=True)
    assert asr._run_predictions(provider, selected, set(), tmp_path / "predictions.jsonl") == 1
    assert requests == [selected[0][1]]


def test_long_recording_cannot_match_two_anchors_with_one_word():
    row = recording(
        1,
        source="nptel",
        kind="long",
        split="test",
        seconds=7200,
        reference="coil coil stable",
        first_reference="coil coil",
        last_reference="stable",
        anchors=[
            {"text": "coil", "start_ms": 100, "end_ms": 200},
            {"text": "coil", "start_ms": 500, "end_ms": 650},
            {"text": "stable", "start_ms": 7_195_000, "end_ms": 7_196_000},
        ],
    )
    words = [
        {"text": "Coil.", "start_ms": 300, "end_ms": 400},
        {"text": "stable", "start_ms": 7_197_000, "end_ms": 7_198_000},
    ]
    prediction = Prediction(id=row.id, seconds=100, text="coil stable", words=words)
    result = long_form([row], {(row.id, "plain"): prediction})["nptel"]
    assert result["anchors"] == 3
    assert result["accurate_anchors"] == 2
    assert result["anchor_accuracy"] == 2 / 3


def test_report_requires_frozen_inventory_digest_for_held_out_predictions(tmp_path, monkeypatch):
    monkeypatch.setattr(asr, "PRIVATE", tmp_path)
    row = recording(1, split="test", allowed_hosted=["scribe-v3"])
    manifest = tmp_path / "frozen.json"
    manifest.write_text(json.dumps([row.model_dump(mode="json")]), encoding="utf8")
    config_path = tmp_path / "candidate.json"
    predictions = tmp_path / "predictions.jsonl"
    predictions.write_text(
        Prediction(id=row.id, text=row.reference, seconds=1).model_dump_json() + "\n",
        encoding="utf8",
    )
    config = Candidate(
        id="scribe-v3",
        artifact="a" * 64,
        domain="elevenlabs",
        glossary=True,
        predictions_file=sha256(predictions),
    )
    shortlist = tmp_path / "shortlist.json"
    shortlist.write_text(
        json.dumps(
            {"inventory_sha256": sha256(manifest), "artifacts": {config.id: config.artifact}}
        ),
        encoding="utf8",
    )
    args = [
        "report",
        "--inventory",
        str(manifest),
        "--shortlist",
        str(shortlist),
        "--predictions",
        str(tmp_path),
        "--reports",
        str(tmp_path / "reports"),
    ]
    config_path.write_text(config.model_dump_json(), encoding="utf8")
    with pytest.raises(SystemExit) as invalid:
        main(args)
    assert invalid.value.code == 2

    config.inventory_sha256 = sha256(manifest)
    config_path.write_text(config.model_dump_json(), encoding="utf8")
    assert main(args) == 0


def test_silence_split_preserves_group_count_and_uses_feasible_duration():
    def quiet(index, duration, room=None):
        return recording(
            index,
            session=room,
            speaker=room,
            source="but-reverbdb",
            accent=None,
            kind="silence",
            reference="",
            seconds=duration,
        )

    public = [quiet(i, 300) for i in range(1, 8)]
    baseline = {row.id for row in assign_splits(public) if row.split == "test"}
    assert len(baseline) == 2
    enough = [
        row.model_copy(update={"seconds": 900}) if row.id in baseline else row for row in public
    ]
    assert {row.id for row in assign_splits(enough) if row.split == "test"} == baseline
    quiet_dev = next(index for index, row in enumerate(public) if row.id not in baseline)
    top = public[quiet_dev]
    public[quiet_dev] = top.model_copy(update={"seconds": 950})
    second_take = quiet(20, 60, room=top.session).model_copy(update={"speakers": top.speakers})
    exposure = quiet(21, 1600).model_copy(update={"split": "dev"})
    result = assign_splits(public + [second_take, exposure], development_exposures=(exposure,))
    holdout = [row for row in result if row.split == "test"]
    holdout_ids = {row.id for row in holdout}
    assert sum(row.seconds for row in holdout) == 1310
    assert holdout_ids & baseline
    assert len(set(validate_splits(holdout).values())) == 2
    assert exposure.id not in holdout_ids
    assert {top.id, second_take.id} <= holdout_ids
    assert {row.id: row.split for row in result} == {
        row.id: row.split
        for row in assign_splits(
            list(reversed(public + [second_take, exposure])), development_exposures=(exposure,)
        )
    }


def long_recording(index, source, seconds, **options):
    return recording(
        index,
        source=source,
        kind="long",
        accent=None,
        seconds=seconds,
        first_reference="first words",
        last_reference="last words",
        anchors=[{"text": "first", "start_ms": 10, "end_ms": 60}],
        **options,
    )


def test_long_form_split_covers_both_sources_without_a_two_hour_recording():
    rows = [
        long_recording(1, "nptel", 3240.8526875),
        long_recording(2, "earnings21", 4887.001875),
        long_recording(3, "earnings21", 4709.376),
    ]
    result = assign_splits(rows)
    assert {row.id for row in result if row.split == "test"} == {"record-1", "record-2"}
    coverage = reference_coverage(result, validate_splits(result))
    assert coverage["sufficient"]["long_form"]
    assert not coverage["sufficient"]["two_hour_recording"]


def test_long_form_split_uses_the_fewest_additional_unexposed_groups():
    rows = [
        long_recording(1, "nptel", 3240),
        long_recording(2, "nptel", 3260, session="shared-technical-training"),
        long_recording(3, "earnings21", 7200, session="shared-technical-training"),
        long_recording(4, "earnings21", 4887),
        long_recording(5, "apptek", 3680),
        long_recording(6, "nptel", 7600),
        recording(7, speaker="speaker-6", session="exposed-session"),
        long_recording(8, "nptel", 7300, development_only=True),
    ]
    prior = recording(9, session="exposed-session", split="dev")
    result = assign_splits(rows, development_exposures=(prior,))
    assert {row.id for row in result if row.split == "test"} == {
        "record-2",
        "record-3",
        "record-5",
    }
    assert {row.id for row in result if row.development_only} == {
        "record-6",
        "record-7",
        "record-8",
    }
    groups = validate_splits(result)
    assert groups["record-2"] == groups["record-3"]
    coverage = reference_coverage(result, groups)
    assert coverage["sufficient"]["long_form"]
    assert coverage["long_form"]["two_hour_recordings"] == 1
    assert {row.id: row.split for row in result} == {
        row.id: row.split
        for row in assign_splits(list(reversed(rows)), development_exposures=(prior,))
    }


def test_report_shows_unscored_inventory_coverage(tmp_path, monkeypatch):
    monkeypatch.setattr(asr, "PRIVATE", tmp_path)
    rows = [
        recording(
            1,
            speaker="shared",
            split="test",
            reference="dose dose",
            terms=["dose", "Dose!"],
            allowed_hosted=["scribe-v3"],
        ),
        recording(2, speaker="shared", split="test", reference="dose"),
        recording(
            3, speaker="room", split="test", kind="silence", accent=None, reference="", seconds=600
        ),
        recording(4, split="dev", kind="silence", accent=None, reference="", seconds=1200),
    ]
    manifest = tmp_path / "frozen.json"
    manifest.write_text(json.dumps([row.model_dump(mode="json") for row in rows]))
    reports = tmp_path / "reports"
    assert (
        main(["report", "--inventory", str(manifest), "--reports", str(reports), "--enforce"]) == 1
    )
    raw = (reports / "report.json").read_text(encoding="utf8")
    report = json.loads(raw)
    coverage = report["inventory_coverage"]
    assert all(candidate is None for candidate in report["candidates"].values())
    assert coverage["accent_slices"]["scottish"] == {"groups": 1, "reference_words": 3}
    assert coverage["glossary_reference_occurrences"] == 2
    assert coverage["silence"] == {"seconds": 600, "groups": 1}
    assert not any(coverage["sufficient"].values())
    assert coverage["hosted_unapproved_recordings"]["test"]["scribe-v3"] == 2
    assert "dose" not in raw and "record-" not in raw and "shared" not in raw
    assert "10.00 minutes" in (reports / "report.md").read_text(encoding="utf8")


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


def test_release_requires_bound_operating_budget_and_measured_failover(
    tmp_path, monkeypatch, asr_release_report
):
    monkeypatch.setattr(asr, "PRIVATE", tmp_path)
    primary, fallback = "scribe-v3", "assemblyai-stt-3.7"
    fixture = asr_release_report(version="test", primary=primary, fallback=fallback)
    models = {name: entry["artifact"] for name, entry in fixture["candidates"].items()}
    runtime_paths = []
    for name, snapshot in fixture["serving_configurations"].items():
        path = tmp_path / f"{name}.json"
        path.write_bytes(snapshot.encode())
        runtime_paths.append(str(path))
    shared = {"allowed_hosted": list(models)}
    rows = [
        recording(
            1 + accent_index * 8 + group,
            accent=accent,
            split="test",
            reference=" ".join(["voltage"] * 250),
            terms=["voltage"],
            **shared,
        )
        for accent_index, accent in enumerate(ACCENTS)
        for group in range(8)
    ]
    rows.extend(
        recording(100 + i, source="prospective", kind="lecture", split="prospective", **shared)
        for i in range(20)
    )
    rows.append(recording(200, kind="silence", seconds=1200, split="test", reference="", **shared))
    for index, source, seconds in ((201, "nptel", 7200), (202, "earnings21", 3600)):
        anchors = [
            {"text": "opening", "start_ms": 10, "end_ms": 20},
            {"text": "closing", "start_ms": seconds * 1000 - 20, "end_ms": seconds * 1000 - 10},
        ]
        rows.append(
            recording(
                index,
                source=source,
                kind="long",
                seconds=seconds,
                split="test",
                reference="opening closing",
                first_reference="opening",
                last_reference="closing",
                anchors=anchors,
                **shared,
            )
        )
    grants = lecture_grants(rows)
    register = tmp_path / "lecture-consent.json"
    register.write_text(json.dumps(grants))
    rows = [
        row.model_copy(
            update={
                "consent_sha256": LectureGrant.model_validate(grants[row.id]).verified_digest(row)
            }
        )
        if row.id in grants
        else row
        for row in rows
    ]
    inventory_path = tmp_path / "inventory.json"
    inventory_path.write_text(json.dumps([row.model_dump(mode="json") for row in rows]))
    freeze = sha256(inventory_path)
    shortlist = tmp_path / "shortlist.json"
    shortlist.write_text(json.dumps({"inventory_sha256": freeze, "artifacts": models}))
    predictions = [
        Prediction(id=row.id, text=row.reference, seconds=1, words=row.anchors, arm=arm)
        for row in rows
        for arm in (("plain", "glossary") if row.terms else ("plain",))
    ]
    for name, artifact in models.items():
        directory = tmp_path / name
        directory.mkdir()
        data = directory / "predictions.jsonl"
        data.write_text(
            "".join(row.model_dump_json() + "\n" for row in predictions), encoding="utf8"
        )
        config = Candidate(
            id=name,
            artifact=artifact,
            domain=name,
            glossary=True,
            predictions_file=sha256(data),
            inventory_sha256=freeze,
            serving_runtime_seconds=900,
            runtime_verified=True,
        )
        (directory / "candidate.json").write_text(config.model_dump_json())

    def workload(recognition, failures, capacity):
        return {
            "completed_audio_seconds": 3600,
            "failed_audio_seconds": 180,
            "billed_recognition_seconds": 3780,
            "llm_tokens": {"uncached_input": 200, "cached_input": 20, "output": 99},
            "concurrency": 1,
            "monthly_audio_capacity_seconds": capacity,
            "costs_usd_micros": {
                "recognition": recognition,
                "retries_and_failures": failures,
                "glossary": 0,
                "worker": 0,
                "startup": 0,
                "post_processing": 0,
                "storage": 0,
                "egress": 0,
            },
        }

    results = tmp_path / "reports"
    args = [
        "report",
        "--inventory",
        str(inventory_path),
        "--lecture-consent",
        str(register),
        "--shortlist",
        str(shortlist),
        "--reports",
        str(results),
        "--enforce",
        "--predictions",
        str(tmp_path / primary),
        str(tmp_path / fallback),
    ]
    report_path = results / "report.json"
    assert main(args) == 1
    assert "monthly_audio_seconds" not in json.loads(report_path.read_bytes())
    runtime_args = ["--runtime-config", *runtime_paths]
    operations_path = tmp_path / "operations.json"
    operations = {
        "inventory_sha256": freeze,
        "pricing_as_of": "2026-11-24",
        "budget_approved": True,
        "retention_reviewed": True,
        "members_covered": 10,
        "monthly_budget_usd_micros": 6_100_000,
        "monthly_fixed_usd_micros": 100_000,
        "candidates": {
            name: {
                "artifact": artifact,
                "two_hour_wall_seconds": 900,
                "workload": workload(cost, 0, 90_000),
            }
            for (name, artifact), cost in zip(models.items(), (180_000, 216_000), strict=True)
        },
    }
    operations_path.write_text(json.dumps(operations))
    args += ["--operations", str(operations_path)]
    assert main(args + runtime_args) == 1
    unbound = json.loads(report_path.read_bytes())
    assert "ranked_pair" not in unbound
    assert unbound["candidates"][primary]["gates"]["runtime"] is False

    trial = {
        "measurement": "serving",
        "audio_sha256": f"{201:064x}",
        "measured_on": "2026-11-24",
        "hardware": "fixture CPU",
        "concurrency": 1,
        "cold_start": True,
        "transcribing_at_seconds": 30,
        "cleaning_at_seconds": 700,
        "saving_at_seconds": 899,
        "wall_seconds": 900,
    }
    for measured in operations["candidates"].values():
        measured.pop("two_hour_wall_seconds")
        measured["two_hour_trial"] = trial

    primary_evidence = operations["candidates"][primary]
    for invalid_trial in (
        {"audio_sha256": f"{202:064x}"},  # Known recording below two hours.
        {"audio_sha256": "f" * 64},  # Recording outside the frozen inventory.
        {"saving_at_seconds": 600},  # Saving precedes post-processing.
        {"measurement": "development_worker_replay"},
    ):
        primary_evidence["two_hour_trial"] = {**trial, **invalid_trial}
        operations_path.write_text(json.dumps(operations))
        with pytest.raises(SystemExit) as invalid:
            main(args + runtime_args)
        assert invalid.value.code == 2

    primary_evidence["two_hour_trial"] = trial
    operations_path.write_text(json.dumps(operations))
    excluded = [
        row.model_copy(update={"allowed_hosted": frozenset({fallback})})
        if row.id == "record-201"
        else row
        for row in rows
    ]
    evidence = Operations.model_validate(operations)
    with pytest.raises(ValueError, match="permitted frozen test recording"):
        evidence.check_binding(freeze, models, excluded)
    developed = [
        row.model_copy(update={"split": "dev"}) if row.id == "record-201" else row for row in rows
    ]
    with pytest.raises(ValueError, match="permitted frozen test recording"):
        evidence.check_binding(freeze, models, developed)

    primary_evidence["two_hour_trial"] = {**trial, "wall_seconds": 1800.001}
    operations_path.write_text(json.dumps(operations))
    assert main(args + runtime_args) == 1
    slow = json.loads(report_path.read_bytes())
    assert slow["candidates"][primary]["gates"]["runtime"] is False

    primary_evidence["two_hour_trial"] = trial
    operations_path.write_text(json.dumps(operations))
    assert main(args + runtime_args) == 1
    assert json.loads(report_path.read_bytes())["ranked_pair"] == {
        "primary": primary,
        "fallback": fallback,
    }
    operations["failover"] = {
        "primary": primary,
        "fallback": fallback,
        "workload": workload(288_000, 72_000, 70_000),
    }
    operations_path.write_text(json.dumps(operations))
    assert main(args) == 1
    args += runtime_args
    assert main(args) == 0
    release = read_release(str(report_path))
    assert (release.primary, release.fallback, release.monthly_audio_seconds) == (
        primary,
        fallback,
        6000,
    )
    report = json.loads(report_path.read_bytes())
    assert all(report["inventory_coverage"]["sufficient"].values())
    assert report["serving_configurations"] == fixture["serving_configurations"]
    assert report["operational_evidence_sha256"] == sha256(operations_path)
    assert report["conservative_cost_usd_per_audio_hour"] == 0.36
    assert "| 2026-11-24 | fixture CPU | 1 | Cold | 900.000 s |" in (
        results / "report.md"
    ).read_text(encoding="utf8")
    operations["monthly_budget_usd_micros"] = 12_100_000
    operations_path.write_text(json.dumps(operations))
    assert main(args) == 0
    assert read_release(str(report_path)).monthly_audio_seconds == 7000
    operations["candidates"][primary]["artifact"] = "d" * 64
    operations_path.write_text(json.dumps(operations))
    with pytest.raises(SystemExit) as refusal:
        main(args)
    assert refusal.value.code == 2
