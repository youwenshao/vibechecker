import asyncio
import base64
import json
import time
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from vibechecker_engine import Refusal
from vibechecker_engine.text import validate
from vibechecker_inference.app import create_app
from vibechecker_inference.auth import MEDIA_HEADROOM_PATH, Authenticator, signature, signed_headers
from vibechecker_inference.media import CAPABILITIES, SupabaseMediaStore
from vibechecker_inference.scheduler import Busy, Scheduler
from vibechecker_media.generated_transcription_request import TranscriptionJobRequest
from vibechecker_media.release import Release

KEY = b"a" * 32
PATH = "/v1/analyze"


class Engine:
    backend = "mlx-cpu"

    def analyze(self, text):
        if text == "short":
            raise Refusal("too_short")
        return {
            "index": 25,
            "interval": {"low": 12, "high": 42},
            "band": "low",
            "wordCount": 200,
            "signals": [
                {"id": id_, "value": 0.4, "humanReference": 0.2}
                for id_ in ("e1", "e2", "e6", "stylometry")
            ],
            "flags": [],
        }


def client(memory_ok=lambda: True, deep_factory=lambda _: None, *, media_store=None):
    return TestClient(
        create_app(
            engine_factory=Engine,
            deep_factory=deep_factory,
            secret=KEY,
            version="v0",
            scheduler=Scheduler(memory_ok),
            heartbeat_url="",
            media_store=media_store,
        )
    )


def test_signed_transcription_accepts_only_own_upload_and_binds_stream_owner():
    job = "31000000-0000-4000-8000-000000000001"
    owner = "30000000-0000-4000-8000-000000000001"
    other = "30000000-0000-4000-8000-000000000002"
    collection = "/v1/transcriptions"
    events = f"{collection}/{job}/events"
    payload = {
        "jobId": job,
        "ownerId": owner,
        "objectKey": f"{owner}/{job}.opus",
        "durationMs": 1000,
        "glossary": ["private glossary fixture"],
        "options": {"summaryAndNotes": True, "translateZhHK": True},
    }

    class Store:
        async def enqueue(self, request):
            assert request.jobId == job and request.ownerId == owner
            return "queued"

        async def status(self, job_id, owner_id):
            if (job_id, owner_id) == (job, owner):
                return {"status": "complete", "unrelated": "private glossary fixture"}
            return None

    path = f"{events}?owner={owner}"
    other_path = f"{events}?owner={other}"
    with client(media_store=Store()) as c:
        body = json.dumps(payload).encode()
        assert c.post(collection, content=body).status_code == 403
        response = c.post(
            collection, content=body, headers=signed_headers(KEY, "POST", collection, body)
        )
        assert response.status_code == 202
        assert response.json() == {"jobId": job}

        bad_body = json.dumps({**payload, "objectKey": f"{other}/{job}.opus"}).encode()
        response = c.post(
            collection, content=bad_body, headers=signed_headers(KEY, "POST", collection, bad_body)
        )
        assert response.status_code == 400
        assert response.json() == {"code": "invalid_request"}

        headers = signed_headers(KEY, "GET", path, b"")
        assert c.get(other_path, headers=headers).status_code == 403
        assert (
            c.get(other_path, headers=signed_headers(KEY, "GET", other_path, b"")).status_code
            == 404
        )
        stream = c.get(path, headers=headers)
        assert stream.headers["cache-control"] == "no-store"
        assert stream.json() == {"type": "done", "jobId": job}


def test_transcription_capabilities_require_a_signed_configured_endpoint():
    with client() as c:
        assert c.get(CAPABILITIES).status_code == 403
        assert (
            c.get(CAPABILITIES, headers=signed_headers(KEY, "GET", CAPABILITIES, b"")).status_code
            == 503
        )
    store = SupabaseMediaStore(
        "http://test",
        "local-test",
        KEY,
        1500,
        Release("fixture", "scribe-v3", "whisper-large-v3", 1500),
    )
    with client(media_store=store) as c:
        result = c.get(CAPABILITIES, headers=signed_headers(KEY, "GET", CAPABILITIES, b""))
    assert result.json() == {
        "primary": "scribe-v3",
        "fallback": "whisper-large-v3",
        "monthlyAudioSeconds": 1500,
    }


def test_lecture_quota_uses_release_limit_in_rpc_and_signed_capabilities(tmp_path, monkeypatch):
    report_file = tmp_path / "release.json"
    report = {
        "protocol": "RFC-007",
        "release_ready": True,
        "version": "quota-fixture",
        "primary": "scribe-v3",
        "fallback": "whisper-large-v3",
        "monthly_audio_seconds": 1500,
        "candidates": {
            "scribe-v3": {"passed": True, "domain": "hosted"},
            "whisper-large-v3": {"passed": True, "domain": "local"},
        },
    }
    report_file.write_text(json.dumps(report))
    monkeypatch.setenv("MEDIA_RELEASE_REPORT", str(report_file))
    monkeypatch.setenv("MEDIA_KEK", base64.b64encode(KEY).decode("ascii"))
    monkeypatch.setenv("SUPABASE_URL", "https://fixture.test")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "local-test")
    owner, job = str(uuid4()), str(uuid4())
    request = TranscriptionJobRequest.model_validate(
        {
            "ownerId": owner,
            "jobId": job,
            "objectKey": f"{owner}/{job}.opus",
            "durationMs": 1501,
            "glossary": [],
            "options": {"summaryAndNotes": False, "translateZhHK": False},
        }
    )

    async def reserve(store, expected):
        def endpoint(req):
            payload = json.loads(req.content)
            assert req.url.path == "/rest/v1/rpc/enqueue_transcription"
            assert payload["p_allowance_seconds"] == expected
            assert payload["p_audio_seconds"] == 2
            return httpx.Response(200, json="queued")

        await store.client.aclose()
        async with httpx.AsyncClient(
            base_url="https://fixture.test/rest/v1/", transport=httpx.MockTransport(endpoint)
        ) as remote:
            store.client = remote
            assert await store.enqueue(request) == "queued"

    for cap, expected in (("", 1500), ("3600", 1500), ("1200", 1200)):
        monkeypatch.setenv("MEDIA_MONTHLY_AUDIO_SECONDS", cap)
        store = SupabaseMediaStore.from_env()
        assert store is not None
        with client(media_store=store) as c:
            result = c.get(CAPABILITIES, headers=signed_headers(KEY, "GET", CAPABILITIES, b""))
            assert result.json()["monthlyAudioSeconds"] == expected
        asyncio.run(reserve(store, expected))
    monkeypatch.setenv("MEDIA_MONTHLY_AUDIO_SECONDS", "invalid")
    assert SupabaseMediaStore.from_env() is None


def test_health_and_shared_signature():
    assert (
        signature(KEY, "POST", PATH, "1700000000", "65bcd128-7849-487d-abc1-c1bab305f6ad", b"{}")
        == "ddf672268e1ea68c561d1184fbafcc9645cc6f58373096963a52efadf40914f4"
    )
    with client() as c:
        assert c.get("/v1/health").status_code == 403
        assert (
            c.get("/v1/health", headers=signed_headers(KEY, "GET", "/v1/health", b"")).json()[
                "backend"
            ]
            == "mlx-cpu"
        )


def test_media_headroom_is_signed_and_tracks_deep():
    with client() as c:
        assert c.get(MEDIA_HEADROOM_PATH).status_code == 403
        headers = signed_headers(KEY, "GET", MEDIA_HEADROOM_PATH, b"")
        assert c.get(MEDIA_HEADROOM_PATH, headers=headers).status_code == 204
    with client(lambda: False) as c:
        headers = signed_headers(KEY, "GET", MEDIA_HEADROOM_PATH, b"")
        assert c.get(MEDIA_HEADROOM_PATH, headers=headers).status_code == 503

    async def exercise_scheduler():
        scheduler = Scheduler(memory_ok=lambda: True)
        active = await scheduler.reserve("deep")
        waiting = asyncio.create_task(scheduler.reserve("deep"))
        await asyncio.sleep(0)
        assert not scheduler.media_headroom()
        active.release()
        assert not scheduler.media_headroom()
        (await waiting).release()
        assert scheduler.media_headroom()

    asyncio.run(exercise_scheduler())


def test_signed_time_window_and_endpoint_binding():
    auth = Authenticator(KEY)
    for offset in (-120, 120):
        stamp, nonce = str(int(time.time()) + offset), str(uuid4())
        headers = {
            "x-vibe-time": stamp,
            "x-vibe-id": nonce,
            "x-vibe-signature": signature(KEY, "POST", PATH, stamp, nonce, b"{}"),
        }
        assert not auth.verify(headers, "POST", PATH, b"{}")
    valid = signed_headers(KEY, "GET", "/v1/health", b"")
    assert not auth.verify(valid, "POST", PATH, b"")
    assert auth.verify(valid, "GET", "/v1/health", b"")


def test_contract_stream_replay_and_refusal():
    with client() as c:
        for text, kind in [("sample", "result"), ("short", "error")]:
            body = json.dumps({"text": text, "mode": "quick"}).encode()
            headers = signed_headers(KEY, "POST", PATH, body)
            assert c.post(PATH, content=body + b" ", headers=headers).status_code == 403
            response = c.post(PATH, content=body, headers=headers)
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("application/x-ndjson")
            assert [json.loads(line)["type"] for line in response.iter_lines()] == [
                "accepted",
                "progress",
                kind,
            ]
            assert c.post(PATH, content=body, headers=headers).status_code == 403


def test_bad_input_is_private_and_memory_pressure_refuses_before_headers():
    with client(lambda: False) as c:
        for body, status in [
            (b'{"text":"private input"}', 400),
            (b'{"text":"private input","mode":"deep"}', 503),
            (b'{"text":"private input","mode":"quick"}', 503),
        ]:
            response = c.post(PATH, content=body, headers=signed_headers(KEY, "POST", PATH, body))
            assert response.status_code == status
            assert "private input" not in response.text


def test_deep_stream_reports_real_chunks_and_preserves_source_offsets():
    class Deep:
        backend = "mlx-cpu"

        def stream(self, doc):
            validate(doc, "deep")
            rows = []
            for i, chunk in enumerate(doc.chunks, start=1):
                items = [
                    {"start": s.start_utf16, "end": s.end_utf16, "score": 0.3, "signals": ["e5"]}
                    for s in chunk
                ]
                yield {"type": "sentences", "items": items}
                yield {"type": "progress", "stage": "deep", "done": i, "total": len(doc.chunks)}
                rows.extend(items)
            result = Engine().analyze("fixture")
            result["signals"].extend(
                {"id": name, "value": 0.2, "humanReference": 0.5}
                for name in ("e3", "e4", "e5", "e7")
            )
            yield {
                "type": "result",
                "result": {**result, "wordCount": doc.word_count, "sentences": rows},
            }

    text = "We measured the temperature of the river every morning. 🌊\r\n" * 48
    with client(deep_factory=lambda _: Deep()) as c:

        def post(value):
            body = json.dumps({"mode": "deep", "text": value}).encode()
            return [
                json.loads(line)
                for line in c.post(
                    PATH, content=body, headers=signed_headers(KEY, "POST", PATH, body)
                ).iter_lines()
            ]

        stream = post(text)
        chunks = [event["items"] for event in stream if event["type"] == "sentences"]
        assert len(chunks) == stream[0]["chunks"] > 1
        assert [row for chunk in chunks for row in chunk] == stream[-1]["result"]["sentences"]
        assert "temperature" not in json.dumps(stream)
        assert post("short")[-1] == {"type": "error", "code": "too_short", "retryable": False}


def test_quick_and_deep_have_separate_capacity():
    async def run():
        scheduler = Scheduler(lambda: True, 0.02)
        quick = [await scheduler.reserve("quick") for _ in range(4)]
        deep = await scheduler.reserve("deep")
        for mode in ("quick", "deep"):
            try:
                await scheduler.reserve(mode)
            except Busy:
                pass
            else:
                raise AssertionError("Expected saturated slot")
        for slot in [*quick, deep]:
            slot.release()
        (await scheduler.reserve("quick")).release()

    asyncio.run(run())
