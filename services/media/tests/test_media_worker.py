import base64
import json
import shutil
import subprocess
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace

import httpx
import pytest
from vibechecker_media import asr, asr_runtime
from vibechecker_media import worker as media_worker
from vibechecker_media.deepseek import Usage
from vibechecker_media.envelope import open_media, seal_media
from vibechecker_media.queue import Queue
from vibechecker_media.release import Release, read_release
from vibechecker_media.worker import Worker

JOB = "31000000-0000-4000-8000-000000000001"
OWNER = "30000000-0000-4000-8000-000000000001"
KEY = bytes(range(32))
PAIR = Release("asr-v0", "scribe-v3", "assemblyai-stt-3.7", 1800)


@pytest.fixture
def ogg():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg and FFprobe are required for the worker lifecycle")
    return subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=500:duration=1.25",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "libopus",
            "-f",
            "ogg",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    ).stdout


def test_leased_worker_lifecycle(ogg, monkeypatch):
    audio_chunks = asr.audio_chunks
    monkeypatch.setattr(
        asr,
        "audio_chunks",
        lambda source, vad, checkpoint: audio_chunks(source, vad=False, checkpoint=checkpoint),
    )
    committed, deleted, stages = [], [], []

    class Primary:
        supports_glossary = True

        def recognize(self, _chunk, _terms):
            raise asr.AsrError("provider_timeout")

    class Fallback:
        supports_glossary = True

        def recognize(self, chunk, terms):
            assert chunk.duration_ms == 1250
            assert terms == ("basis",)
            return asr.Recognition("Basis", (asr.Word("Basis", 200, 850),))

    class LocalLlm:
        def cleanup(self, paragraphs):
            assert paragraphs == ["Basis"]
            return ["Basis."], Usage()

    def request(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path.endswith("/claim_transcription"):
            return httpx.Response(200, json=claim())
        if path.startswith("/storage/v1/object/authenticated/lecture-audio/"):
            assert path.endswith(f"{OWNER}/{JOB}.opus")
            return httpx.Response(200, content=ogg)
        payload = json.loads(req.content)
        if path.endswith("/checkpoint_transcription"):
            stages.append((payload["p_stage"], payload["p_progress"]))
            assert payload["p_attempt"] == 7
            return httpx.Response(200, json=True)
        if path.endswith("/finish_transcription"):
            assert payload["p_error"] is None
            assert payload["p_provider"] == PAIR.fallback
            assert "Basis" not in req.content.decode()
            committed.append(payload["p_envelope"])
            return httpx.Response(200, json=True)
        assert req.method == "DELETE" and payload["prefixes"] == [f"{OWNER}/{JOB}.opus"]
        assert committed
        deleted.append(True)
        return httpx.Response(200, json=[])

    with httpx.Client(
        transport=httpx.MockTransport(request), base_url="https://fixture.test"
    ) as client:
        status = Worker(
            Queue(client), PAIR, KEY, Primary(), Fallback(), LocalLlm(), lambda: True
        ).run_one()
    assert status == "finished" and deleted == [True]
    saved = json.loads(open_media(committed[0], KEY, OWNER, JOB, "transcript"))
    assert saved["paragraphs"][0]["text"] == "Basis."
    assert stages == [
        ("transcribing", None),
        ("transcribing", 95),
        ("cleaning", None),
        ("saving", None),
    ]


def claim(seconds=2):
    payload = json.dumps(
        {
            "jobId": JOB,
            "ownerId": OWNER,
            "objectKey": f"{OWNER}/{JOB}.opus",
            "durationMs": seconds * 1000,
            "glossary": ["basis"],
            "options": {"summaryAndNotes": False, "translateZhHK": False},
        }
    ).encode()
    return {
        "message_id": 43,
        "attempt": 7,
        "job_id": JOB,
        "owner_id": OWNER,
        "audio_seconds": seconds,
        "audio_deadline": (datetime.now(UTC) + timedelta(minutes=10)).isoformat(),
        "envelope": seal_media(payload, KEY, OWNER, JOB, "transcription-request"),
    }


@pytest.mark.parametrize(
    ("condition", "outcome", "error"),
    [
        ("underquoted", "finished", "audio_invalid"),
        ("deep", "deferred", None),
        ("lease", "lease_lost", None),
        ("storage_failure", "retry", None),
    ],
)
def test_worker_fences_non_success_paths(ogg, condition, outcome, error):
    permitted = True
    calls = []

    def request(req):
        nonlocal permitted
        path = req.url.path.rsplit("/", 1)[1]
        calls.append(path)
        if path == "claim_transcription":
            return httpx.Response(200, json=claim(1 if error else 2))
        if path.endswith(".opus"):
            if condition == "deep":
                permitted = False
            status = 502 if condition == "storage_failure" else 200
            return httpx.Response(status, content=ogg)
        payload = json.loads(req.content)
        if path == "checkpoint_transcription":
            if condition == "deep":
                assert payload["p_defer"] is True
            return httpx.Response(200, json=condition != "lease")
        if path == "finish_transcription":
            assert error is not None
            assert payload["p_error"] == error and payload["p_envelope"] is None
        return httpx.Response(200, json=True)

    with httpx.Client(
        transport=httpx.MockTransport(request), base_url="https://fixture.test"
    ) as client:
        worker = Worker(Queue(client), PAIR, KEY, None, None, None, lambda: permitted)
        assert worker.run_one() == outcome
    assert ("finish_transcription" in calls) == (error is not None)
    assert ("lecture-audio" in calls) == (error is not None)


@pytest.mark.parametrize("deep_starts", ["after_upload", "after_submit"])
def test_configured_worker_yields_between_assembly_submissions(
    ogg, tmp_path, monkeypatch, asr_release_report, deep_starts
):
    report_path = tmp_path / "release.json"
    report_path.write_text(
        json.dumps(
            asr_release_report(version="fixture", primary=PAIR.fallback, fallback=PAIR.primary)
        ),
        encoding="utf8",
    )
    for name, value in {
        "MEDIA_RELEASE_REPORT": str(report_path),
        "MEDIA_KEK": base64.b64encode(KEY).decode(),
        "DEEPSEEK_API_KEY": "fixture",
        "ELEVENLABS_API_KEY": "fixture",
        "ASSEMBLYAI_API_KEY": "fixture",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("MEDIA_SCRIBE_ZERO_RETENTION", raising=False)
    monkeypatch.setattr(media_worker, "check_installed", lambda *_: None)
    monkeypatch.setattr(asr, "sleep", lambda _: None)
    audio_chunks = asr.audio_chunks
    monkeypatch.setattr(
        asr,
        "audio_chunks",
        lambda source, vad, checkpoint: audio_chunks(source, vad=False, checkpoint=checkpoint),
    )

    paused = False
    provider_calls, deferred = [], []

    def storage(request):
        path = request.url.path
        if path.endswith("/claim_transcription"):
            return httpx.Response(200, json=claim())
        if path.endswith(f"/{OWNER}/{JOB}.opus") and request.method == "GET":
            return httpx.Response(200, content=ogg)
        assert path.endswith("/checkpoint_transcription")
        payload = json.loads(request.content)
        if payload["p_defer"]:
            deferred.append(payload)
        return httpx.Response(200, json=True)

    def provider(request):
        nonlocal paused
        call = (request.method, request.url.path)
        provider_calls.append(call)
        if call == ("POST", "/v2/upload"):
            paused = deep_starts == "after_upload"
            return httpx.Response(200, json={"upload_url": "https://fixture.test/uploaded"})
        if call == ("POST", "/v2/transcript"):
            paused = True
            return httpx.Response(200, json={"id": "fixture", "status": "queued"})
        if call == ("GET", "/v2/transcript/fixture"):
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "text": "Basis",
                    "words": [{"text": "Basis", "start": 200, "end": 850}],
                },
            )
        assert call == ("DELETE", "/v2/transcript/fixture")
        return httpx.Response(200, json={})

    client = httpx.Client

    @contextmanager
    def configured_queue():
        with client(
            base_url="https://fixture.test", transport=httpx.MockTransport(storage)
        ) as remote:
            yield Queue(remote)

    monkeypatch.setattr(media_worker, "configured_queue", configured_queue)
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(provider), **kwargs)
    )

    # The cached permission is still true when Deep starts during the upload.
    with media_worker.configured_worker(
        "hosted",
        lambda: deep_starts == "after_upload" or not paused,
        submit_permitted=lambda: not paused,
    ) as worker:
        assert worker.run_one() == "deferred"

    expected = [("POST", "/v2/upload")]
    if deep_starts == "after_submit":
        expected.extend(
            [
                ("POST", "/v2/transcript"),
                ("GET", "/v2/transcript/fixture"),
                ("DELETE", "/v2/transcript/fixture"),
            ]
        )
    assert provider_calls == expected
    assert deferred == [
        {
            "p_message": 43,
            "p_attempt": 7,
            "p_job": JOB,
            "p_stage": None,
            "p_defer": True,
            "p_progress": None,
        }
    ]


def test_requires_eligible_release(tmp_path, asr_release_report):
    path = tmp_path / "report.json"
    report = asr_release_report(version=PAIR.version)
    path.write_text(json.dumps(report), encoding="utf8")
    assert read_release(str(path)) == PAIR
    report.pop("monthly_audio_seconds")
    path.write_text(json.dumps(report), encoding="utf8")
    with pytest.raises(ValueError, match="ineligible"):
        read_release(str(path))
    report["monthly_audio_seconds"] = PAIR.monthly_audio_seconds
    report["release_ready"] = False
    path.write_text(json.dumps(report), encoding="utf8")
    with pytest.raises(ValueError, match="ineligible"):
        read_release(str(path))


def test_release_rejects_a_changed_snapshot_and_a_cpu_whisper_baseline(
    tmp_path, asr_release_report
):
    report = asr_release_report(version=PAIR.version, fallback="whisper-large-v3")
    path = tmp_path / "report.json"
    model = report["fallback"]
    document = json.loads(report["serving_configurations"][model])
    document["settings"].update(device="cpu", precision="int8")
    payload = json.dumps(document)
    report["serving_configurations"][model] = payload
    path.write_text(json.dumps(report), encoding="utf8")
    with pytest.raises(ValueError, match="ineligible"):
        read_release(str(path))
    report["candidates"][model]["artifact"] = sha256(payload.encode()).hexdigest()
    path.write_text(json.dumps(report), encoding="utf8")
    with pytest.raises(ValueError, match="ineligible"):
        read_release(str(path))


@pytest.mark.parametrize(
    "changed", ["retention", "decoder", "runtime", "weights", "provider_revision"]
)
def test_worker_matches_frozen_serving_configurations_before_opening_queue(
    tmp_path, monkeypatch, asr_release_report, changed
):
    cuda = changed == "weights"
    fallback = "whisper-large-v3" if cuda else "assemblyai-stt-3.7"
    if changed == "provider_revision":
        fallback = "nova-3"
    profile = "whisper" if cuda else "hosted"
    report_file = tmp_path / "report.json"
    report_file.write_text(json.dumps(asr_release_report(version=PAIR.version, fallback=fallback)))
    for name, value in {
        "MEDIA_RELEASE_REPORT": str(report_file),
        "MEDIA_KEK": base64.b64encode(KEY).decode(),
        "DEEPSEEK_API_KEY": "fixture",
        "ELEVENLABS_API_KEY": "fixture",
        "ASSEMBLYAI_API_KEY": "fixture",
        "DEEPGRAM_API_KEY": "fixture",
        "MEDIA_WHISPER_WEIGHTS": str(tmp_path / "weights"),
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("MEDIA_SCRIBE_ZERO_RETENTION", raising=False)
    monkeypatch.setattr(media_worker, "which", lambda program: program)
    monkeypatch.setattr(asr_runtime, "version", lambda _package: "1.0.0")
    decoder = "ffmpeg version test\n"
    monkeypatch.setattr(
        asr_runtime.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout=decoder)
    )
    opened = []

    @contextmanager
    def queue():
        opened.append(True)
        yield object()

    monkeypatch.setattr(media_worker, "configured_queue", queue)
    with media_worker.configured_worker(profile) as worker:
        assert worker.primary.zero_retention is True
        assert worker.release.fallback == fallback
    assert opened == [True]
    if changed == "retention":
        monkeypatch.setenv("MEDIA_SCRIBE_ZERO_RETENTION", "0")
    elif changed == "decoder":
        decoder = "ffmpeg version replacement\n"
    elif changed == "runtime":
        monkeypatch.setattr(asr_runtime, "version", lambda _package: "1.1.0")
    elif changed == "provider_revision":
        report = json.loads(report_file.read_text())
        document = json.loads(report["serving_configurations"][fallback])
        document["provider_revision"]["version"] = "different"
        payload = json.dumps(document)
        report["serving_configurations"][fallback] = payload
        report["candidates"][fallback]["artifact"] = sha256(payload.encode()).hexdigest()
        report_file.write_text(json.dumps(report), encoding="utf8")
    else:
        (tmp_path / "weights" / "model.bin").write_bytes(b"changed weights")
    with pytest.raises(media_worker.WorkerConfiguration), media_worker.configured_worker(profile):
        pytest.fail("drifted runtime was allowed to claim audio")
    assert opened == [True]
