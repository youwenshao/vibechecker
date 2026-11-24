import json
from hashlib import sha256

import httpx
import pytest
from vibechecker_media import study_worker
from vibechecker_media.envelope import seal_media
from vibechecker_media.narration import TimedSpeech
from vibechecker_media.study_release import StudyRelease, read_study_release
from vibechecker_media.study_video import Caption

OWNER = "50000000-0000-4000-8000-000000000001"
JOB = "51000000-0000-4000-8000-000000000001"
KEY = b"s" * 32
BOARD = {
    "version": 1,
    "aspect": "9:16",
    "locale": "en",
    "title": "A study clip",
    "scenes": [
        {
            "seconds": 6,
            "narration": "Motion is relative.",
            "visual": {"type": "text", "text": "Motion"},
        }
    ],
}


@pytest.mark.parametrize("payload", [1, True, -1, 3, "1"])
def test_ready_count_checks_the_rpc_result_and_requested_bound(payload):
    def request(req):
        assert req.url.path == "/rest/v1/rpc/study_video_queue_ready_count"
        assert json.loads(req.content) == {"p_limit": 2}
        return httpx.Response(200, json=payload)

    with httpx.Client(
        transport=httpx.MockTransport(request), base_url="https://fixture.test"
    ) as client:
        queue = study_worker.StudyQueue(client)
        if type(payload) is int and payload == 1:
            assert queue.ready_count(2) == 1
        else:
            with pytest.raises(study_worker.QueueUnavailable):
                queue.ready_count(2)


@pytest.mark.parametrize("accepted", [True, False])
def test_worker_encrypts_input_and_never_accepts_a_stale_upload(monkeypatch, accepted):
    source = json.dumps({"ownerId": OWNER, "jobId": JOB, "storyboard": BOARD}).encode()
    claim = study_worker.Claim(
        message_id=2,
        attempt=3,
        job_id=JOB,
        owner_id=OWNER,
        release_version="tts-test",
        envelope=seal_media(source, KEY, OWNER, JOB, "study-render"),
    )
    stages = []
    storage = []
    cleanups = []

    class Queue:
        def claim(self):
            return claim

        def checkpoint(self, _claim, stage=None, percent=None):
            stages.append(stage)
            return True

        def upload(self, row, path):
            assert row.object_key == OWNER + "/" + JOB + "/3.mp4"
            storage.append(path.read_bytes())

        def finish(self, _claim, *, duration, **_kwargs):
            assert duration == 6000 and storage
            return accepted

        def delete_attempt(self, row):
            cleanups.append(row.object_key)

    class Narration:
        def synthesize(self, text, *, locale):
            assert locale == "en" and text == "Motion is relative."
            return TimedSpeech(b"voice", (Caption(0, 999, text),), 1)

    def render(board, tracks, _backgrounds, destination, *, sign, progress):
        assert board.title == "A study clip" and tracks[0].audio.read_bytes() == b"voice"
        for stage in ("animating", "composing", "signing"):
            progress(stage, 0)
        destination.write_bytes(b"signed-mp4")
        return destination

    monkeypatch.setattr(study_worker, "render_study_video", render)
    monkeypatch.setattr(study_worker, "study_duration_ms", lambda _: 6000)
    worker = study_worker.StudyWorker(
        Queue(),
        StudyRelease("tts-test", "eleven_v4", ("en",), 1, 1),
        KEY,
        Narration(),
        (),
        None,
    )
    assert worker.run_one() == ("finished" if accepted else "lease_lost")
    assert stages == ["narrating", "animating", "composing", "signing", "saving"]
    assert storage == [b"signed-mp4"]
    assert cleanups == ([] if accepted else [claim.object_key])


def test_worker_refuses_an_envelope_bound_to_another_narrator():
    data = {"ownerId": OWNER, "jobId": JOB, "storyboard": BOARD, "narrationProvider": "kokoro"}
    claim = study_worker.Claim(
        message_id=2,
        attempt=1,
        job_id=JOB,
        owner_id=OWNER,
        release_version="tts-test",
        envelope=seal_media(json.dumps(data).encode(), KEY, OWNER, JOB, "study-render"),
    )
    attempts, outcomes = [], []

    class Queue:
        def claim(self):
            return claim

        def finish(self, _claim, *, error):
            outcomes.append(error)
            return True

    class Narration:
        def synthesize(self, text, *, locale):
            attempts.append(locale)

    worker = study_worker.StudyWorker(
        Queue(),
        StudyRelease("tts-test", "eleven_v4", ("en",), 1, 1),
        KEY,
        Narration(),
        (),
        None,
    )
    assert worker.run_one() == "failed"
    assert attempts == [] and outcomes == ["render_failed"]


@pytest.mark.parametrize(
    "provider,model,voice_id,provenance",
    [
        ("elevenlabs", "eleven_v4", "JBFqnCBsd6RMkjVDRZzb", "premade"),
        ("elevenlabs", "eleven_v4_turbo", "JBFqnCBsd6RMkjVDRZzb", "premade"),
        ("kokoro", "kokoro-onnx-int8", "af_heart", "stock"),
    ],
)
def test_study_release_binds_cost_limits_and_the_asr_round_trip(
    tmp_path, provider, model, voice_id, provenance, asr_release_report
):
    asr = tmp_path / "asr.json"
    speech = asr_release_report(version="asr-test", fallback="whisper-large-v3")
    asr.write_text(json.dumps(speech), encoding="utf-8")
    tts = tmp_path / "tts.json"
    voice = {"voice_id": voice_id, "locales": ["en"]}
    config = {
        "protocol": "RFC-008",
        "release_ready": True,
        "version": "tts-test",
        "asr_release_version": "asr-test",
        "asr_release_sha256": sha256(asr.read_bytes()).hexdigest(),
        "asr_round_trip_model": "scribe-v3",
        "asr_round_trip_artifact": speech["candidates"][speech["primary"]]["artifact"],
        "monthly_drafts": 2,
        "monthly_renders": 1,
        "selected_voice": {
            **voice,
            "provider": provider,
            "provenance": provenance,
            "model": model,
        },
        "candidates": {model: {**voice, "passed": True}},
    }
    tts.write_text(json.dumps(config), encoding="utf-8")
    release = read_study_release(str(tts), str(asr))
    assert release.monthly_renders == 1 and release.locales == ("en",)
    assert release.model == model
    exact_report = asr.read_bytes()
    asr.write_bytes(exact_report + b"\n")
    with pytest.raises(ValueError, match="unavailable or ineligible"):
        read_study_release(str(tts), str(asr))
    asr.write_bytes(exact_report)
    tts.write_text(
        json.dumps({**config, "asr_round_trip_model": "whisper-large-v3"}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="unavailable or ineligible"):
        read_study_release(str(tts), str(asr))
    if model != "eleven_v4":
        config["selected_voice"]["locales"] = ["zh-HK"]
        config["candidates"][model]["locales"] = ["zh-HK"]
        tts.write_text(json.dumps(config), encoding="utf-8")
        with pytest.raises(ValueError, match="unavailable or ineligible"):
            read_study_release(str(tts), str(asr))
