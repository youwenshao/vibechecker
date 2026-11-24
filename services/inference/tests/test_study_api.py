import json
from pathlib import Path

from fastapi.testclient import TestClient
from vibechecker_inference.auth import signed_headers
from vibechecker_inference.study import CAPABILITIES, COLLECTION, DRAFT, create_study_app
from vibechecker_media.generated_storyboard import Storyboard
from vibechecker_media.study_release import StudyRelease

SECRET = b"s" * 32
OWNER = "50000000-0000-4000-8000-000000000001"
OTHER = "50000000-0000-4000-8000-000000000002"
JOB = "51000000-0000-4000-8000-000000000001"
BOARD = {
    "version": 1,
    "aspect": "9:16",
    "locale": "en",
    "title": "Fixture",
    "scenes": [
        {"seconds": 5, "narration": "Reviewed text", "visual": {"type": "text", "text": "Example"}}
    ],
}


def test_current_reports_refuse_study_admission(monkeypatch):
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv("STUDY_RELEASE_REPORT", str(root / "eval/reports/tts-v0/report.json"))
    monkeypatch.setenv("MEDIA_RELEASE_REPORT", str(root / "eval/reports/asr-v0/report.json"))
    with TestClient(create_study_app(secret=SECRET)) as client:
        assert client.get(CAPABILITIES).status_code == 403
        response = client.get(
            CAPABILITIES, headers=signed_headers(SECRET, "GET", CAPABILITIES, b"")
        )
        assert response.status_code == 503


def test_study_service_scopes_drafts_quota_render_and_progress():
    class Store:
        release = StudyRelease("tts-test", "eleven_v4", ("en",), 2, 3)
        reservations = 0
        renders = 0

        async def reserve(self, request):
            assert request.ownerId == OWNER
            self.reservations += 1
            return "reserved" if self.reservations == 1 else "quota_exceeded"

        async def draft(self, request):
            assert request.source.text == "Protected fixture" and self.reservations == 1
            return Storyboard.model_validate_json(json.dumps(BOARD), strict=True)

        async def enqueue(self, request):
            assert request.ownerId == OWNER and request.jobId == JOB
            assert request.storyboard.scenes[0].narration == "Reviewed text"
            assert request.narrationProvider == "kokoro"
            self.renders += 1
            return "queued"

        async def status(self, job, owner):
            if (job, owner) == (JOB, OWNER):
                return {"status": "complete", "private_result": "Protected fixture"}
            return None

    store = Store()
    with TestClient(create_study_app(store=store, secret=SECRET)) as client:

        def post(path, content):
            body = json.dumps(content).encode()
            return client.post(
                path, content=body, headers=signed_headers(SECRET, "POST", path, body)
            )

        def get(path):
            return client.get(path, headers=signed_headers(SECRET, "GET", path, b""))

        assert get(CAPABILITIES).json() == {
            "locales": ["en"],
            "monthlyDrafts": 2,
            "monthlyRenders": 3,
            "provider": "elevenlabs",
        }
        inputs = {
            "ownerId": OWNER,
            "draftId": JOB,
            "source": {"kind": "text", "text": "Protected fixture"},
        }
        assert post(DRAFT, {**inputs, "locale": "zh-HK"}).status_code == 400
        assert post(DRAFT, {**inputs, "locale": "en"}).json() == {"storyboard": BOARD}
        assert post(DRAFT, {**inputs, "locale": "en"}).status_code == 429
        render = {"ownerId": OWNER, "jobId": JOB, "storyboard": BOARD}
        assert post(COLLECTION, render).status_code == 400
        store.release = StudyRelease("tts-kokoro", "kokoro-onnx-int8", ("en",), 3, 4)
        changed = post(COLLECTION, {**render, "narrationProvider": "elevenlabs"})
        assert changed.status_code == 409
        capability = {
            "locales": ["en"],
            "monthlyDrafts": 3,
            "monthlyRenders": 4,
            "provider": "kokoro",
        }
        assert changed.json() == {"code": "narration_provider_changed", "capability": capability}
        assert get(CAPABILITIES).json() == capability
        assert store.renders == 0
        assert post(COLLECTION, {**render, "narrationProvider": "kokoro"}).status_code == 202
        assert store.renders == 1
        path = f"{COLLECTION}/{JOB}/events?owner="
        assert get(path + OTHER).status_code == 404
        assert (
            client.get(
                path + OTHER, headers=signed_headers(SECRET, "GET", path + OWNER, b"")
            ).status_code
            == 403
        )
        assert get(path + OWNER).json() == {"type": "done", "jobId": JOB}
