import json

import httpx
import pytest
from vibechecker_media import soniox
from vibechecker_media.asr import AsrError, Recognition, Word
from vibechecker_media.audio import AudioChunk

FILE = "18000000-0000-4000-8000-000000000001"
JOB = "18000000-0000-4000-8000-000000000002"
JOB_PATH = f"/v1/transcriptions/{JOB}"
FILE_PATH = f"/v1/files/{FILE}"
CHUNK = AudioChunk(0, b"\0" * 32_000)


def _job(status):
    return {"id": JOB, "file_id": FILE, "model": "stt-async-v6", "status": status}


def _recognize(steps, terms=()):
    responses = iter(steps)
    requests = []

    def route(request):
        method, path, status, body = next(responses)
        assert (request.method, request.url.path) == (method, path)
        assert (
            request.url.host == "api.soniox.com"
            and request.headers["Authorization"] == "Bearer fixture"
        )
        assert not request.url.query
        requests.append(request)
        return httpx.Response(status, json=body) if body is not None else httpx.Response(status)

    with httpx.Client(transport=httpx.MockTransport(route)) as client:
        try:
            return soniox.SonioxAsyncV6(client, "fixture").recognize(CHUNK, terms), requests
        finally:
            assert next(responses, None) is None


@pytest.mark.parametrize("terms", [(), ("beautiful basis",)])
def test_soniox_maps_subwords_and_deletes_both_resources(monkeypatch, terms):
    monkeypatch.setattr(soniox, "sleep", lambda _seconds: None)
    result, requests = _recognize(
        [
            ("POST", "/v1/files", 201, {"id": FILE}),
            ("POST", "/v1/transcriptions", 201, _job("queued")),
            ("GET", JOB_PATH, 200, _job("processing")),
            ("GET", JOB_PATH, 200, _job("completed")),
            (
                "GET",
                JOB_PATH + "/transcript",
                200,
                {
                    "id": JOB,
                    "text": "A beautiful basis. Extra phrase.",
                    "tokens": [
                        {"text": "A", "start_ms": 10, "end_ms": 50},
                        {"text": " beau", "start_ms": 110, "end_ms": 205},
                        {"text": "tiful", "start_ms": 230, "end_ms": 317},
                        {"text": " basis", "start_ms": 400, "end_ms": 650},
                        {"text": "."},
                        {"text": " Extra phrase", "start_ms": 740, "end_ms": 920},
                        {"text": "."},
                    ],
                },
            ),
            ("DELETE", JOB_PATH, 429, {"error_type": "rate_limit"}),
            ("DELETE", JOB_PATH, 204, None),
            ("DELETE", FILE_PATH, 204, None),
        ],
        terms,
    )
    assert result == Recognition(
        "A beautiful basis. Extra phrase.",
        (Word("A", 10, 50), Word("beautiful", 110, 317), Word("basis.", 400, 650)),
    )
    assert b'filename="chunk.wav"' in requests[0].content and CHUNK.wav() in requests[0].content
    expected = {
        "model": "stt-async-v6",
        "file_id": FILE,
        "language_hints": ["en"],
        "language_hints_strict": True,
    }
    if terms:
        expected["context"] = {"terms": list(terms)}
    assert json.loads(requests[1].content) == expected


@pytest.mark.parametrize(
    ("status", "error_code"),
    [(402, "provider_batch_rejected"), (503, "provider_creation_uncertain")],
)
def test_soniox_removes_file_when_transcription_submission_fails(status, error_code):
    with pytest.raises(AsrError, match=f"^{error_code}$"):
        _recognize(
            [
                ("POST", "/v1/files", 201, {"id": FILE}),
                (
                    "POST",
                    "/v1/transcriptions",
                    status,
                    {"error_message": "private provider response"},
                ),
                ("DELETE", FILE_PATH, 204, None),
            ]
        )


def test_soniox_removes_file_even_when_transcription_cleanup_stays_pending(monkeypatch):
    monkeypatch.setattr(soniox, "sleep", lambda _seconds: None)
    with pytest.raises(AsrError, match="^provider_cleanup_pending$"):
        _recognize(
            [
                ("POST", "/v1/files", 201, {"id": FILE}),
                ("POST", "/v1/transcriptions", 201, _job("error")),
                *([("DELETE", JOB_PATH, 409, None)] * 3),
                ("DELETE", FILE_PATH, 204, None),
            ]
        )


def test_soniox_removes_resources_without_fetching_another_model():
    with pytest.raises(AsrError, match="^provider_model_changed$"):
        _recognize(
            [
                ("POST", "/v1/files", 201, {"id": FILE}),
                ("POST", "/v1/transcriptions", 201, {**_job("completed"), "model": "stt-async-v5"}),
                ("DELETE", JOB_PATH, 204, None),
                ("DELETE", FILE_PATH, 204, None),
            ]
        )


def test_soniox_poll_timeout_attempts_both_deletions(monkeypatch):
    ticks = iter((0, 121, 121))
    monkeypatch.setattr(soniox, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(soniox, "sleep", lambda _seconds: None)
    with pytest.raises(AsrError, match="^provider_timeout$"):
        _recognize(
            [
                ("POST", "/v1/files", 201, {"id": FILE}),
                ("POST", "/v1/transcriptions", 201, _job("processing")),
                ("DELETE", JOB_PATH, 204, None),
                ("DELETE", FILE_PATH, 204, None),
            ]
        )
