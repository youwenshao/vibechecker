import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from vibechecker_media import asr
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


def test_requires_eligible_release(tmp_path):
    path = tmp_path / "report.json"
    report = {
        "protocol": "RFC-007",
        "release_ready": True,
        "version": PAIR.version,
        "primary": PAIR.primary,
        "fallback": PAIR.fallback,
        "monthly_audio_seconds": PAIR.monthly_audio_seconds,
        "candidates": {
            PAIR.primary: {"passed": True, "domain": "elevenlabs"},
            PAIR.fallback: {"passed": True, "domain": "assemblyai"},
        },
    }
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
