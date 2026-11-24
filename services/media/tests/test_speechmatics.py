import json
from email.parser import BytesParser
from email.policy import default

import httpx
import pytest
from vibechecker_media import speechmatics
from vibechecker_media.asr import AsrError, Recognition, Word
from vibechecker_media.audio import AudioChunk

JOB_ID = "fixture-job1"
JOBS = "/v2/jobs"
JOB = f"{JOBS}/{JOB_ID}"
CHUNK = AudioChunk(0, b"\0" * 32_000)


def _status(status):
    return {"job": {"id": JOB_ID, "status": status}}


def _multipart(request):
    header = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    message = BytesParser(policy=default).parsebytes(header + request.content)
    return {
        part.get_param("name", header="content-disposition"): part for part in message.iter_parts()
    }


def _entry(text, kind="word", **fields):
    return {"type": kind, "alternatives": [{"content": text}], **fields}


def _transcript(model="enhanced"):
    return {
        "format": "2.7",
        "job": {"id": JOB_ID},
        "metadata": {"transcription_config": {"language": "en", "operating_point": model}},
        "results": [
            _entry("‘", "punctuation", attaches_to="next"),
            _entry("Um", start_time=0.05, end_time=0.2),
            _entry("basis", start_time=0.21, end_time=0.45),
            _entry("’", "punctuation", attaches_to="previous"),
            _entry("vector"),
            _entry(".", "punctuation"),
        ],
    }


def _recognize(steps, terms=()):
    expected = iter(steps)
    requests = []

    def respond(request):
        method, path, status, body = next(expected)
        assert (request.method, request.url.path) == (method, path)
        assert request.url.host == "eu1.asr.api.speechmatics.com"
        assert request.headers["Authorization"] == "Bearer fixture"
        requests.append(request)
        return httpx.Response(status, json=body)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        try:
            return speechmatics.SpeechmaticsEnhanced(client, "fixture").recognize(
                CHUNK, terms
            ), requests
        finally:
            assert next(expected, None) is None


@pytest.mark.parametrize("terms", [(), ("basis vector", "eigenvalue")])
def test_speechmatics_batch_transcription_keeps_fillers_and_native_times(monkeypatch, terms):
    monkeypatch.setattr(speechmatics, "sleep", lambda _seconds: None)
    result, requests = _recognize(
        [
            ("POST", JOBS, 201, {"id": JOB_ID}),
            ("GET", JOB, 200, _status("running")),
            ("GET", JOB, 200, _status("done")),
            ("GET", JOB + "/transcript", 200, _transcript()),
            ("DELETE", JOB, 429, {}),
            ("DELETE", JOB, 200, _status("deleted")),
        ],
        terms,
    )
    assert result == Recognition(
        "‘Um basis’ vector.", (Word("Um", 50, 200), Word("basis", 210, 450))
    )
    parts = _multipart(requests[0])
    config = json.loads(parts["config"].get_payload(decode=True))
    assert config["type"] == "transcription"
    assert parts["data_file"].get_filename() == f"chunk-{config['tracking']['reference']}.wav"
    assert parts["data_file"].get_payload(decode=True) == CHUNK.wav()
    assert config["transcription_config"] == {
        "language": "en",
        "operating_point": "enhanced",
        "enable_entities": False,
        "transcript_filtering_config": {"remove_disfluencies": False},
        **({"additional_vocab": [{"content": term} for term in terms]} if terms else {}),
    }
    assert not requests[0].url.query
    assert dict(requests[3].url.params) == {"format": "json-v2"}
    assert dict(requests[-1].url.params) == {"force": "true"}


def test_speechmatics_deletes_job_on_unexpected_model():
    with pytest.raises(AsrError, match="^provider_model_changed$"):
        _recognize(
            [
                ("POST", JOBS, 201, {"id": JOB_ID}),
                ("GET", JOB, 200, _status("done")),
                ("GET", JOB + "/transcript", 200, _transcript("standard")),
                ("DELETE", JOB, 410, {}),
            ]
        )


def test_speechmatics_withholds_success_without_confirmed_cleanup(monkeypatch):
    monkeypatch.setattr(speechmatics, "sleep", lambda _seconds: None)
    with pytest.raises(AsrError, match="^provider_cleanup_pending$"):
        _recognize(
            [
                ("POST", JOBS, 201, {"id": JOB_ID}),
                ("GET", JOB, 200, _status("done")),
                ("GET", JOB + "/transcript", 200, _transcript()),
                *([("DELETE", JOB, 200, _status("done"))] * 3),
            ]
        )


def test_speechmatics_force_deletes_running_job_on_poll_deadline(monkeypatch):
    ticks = iter((0, 0, 5, 121))
    monkeypatch.setattr(speechmatics, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(speechmatics, "sleep", lambda _seconds: None)
    with pytest.raises(AsrError, match="^provider_timeout$"):
        _recognize(
            [
                ("POST", JOBS, 201, {"id": JOB_ID}),
                ("GET", JOB, 200, _status("running")),
                ("DELETE", JOB, 200, _status("deleted")),
            ]
        )


@pytest.mark.parametrize("matched", [True, False])
def test_speechmatics_lost_create_response_recovers_only_matching_job(matched):
    calls = []
    filename = ""
    reference = ""

    def respond(request):
        nonlocal filename, reference
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            parts = _multipart(request)
            filename = parts["data_file"].get_filename()
            reference = json.loads(parts["config"].get_payload(decode=True))["tracking"][
                "reference"
            ]
            raise httpx.ReadTimeout("private HTTP details", request=request)
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "id": "unrelated-job",
                            "data_name": "another.wav",
                            "config": {"tracking": {"reference": reference}},
                        },
                        {
                            "id": JOB_ID,
                            "data_name": filename,
                            "config": {
                                "tracking": {"reference": reference if matched else "other"}
                            },
                        },
                    ]
                },
            )
        return httpx.Response(200, json=_status("deleted"))

    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
        pytest.raises(AsrError, match="^provider_creation_uncertain$"),
    ):
        speechmatics.SpeechmaticsEnhanced(client, "fixture").recognize(CHUNK, ())
    assert calls == [("POST", JOBS), ("GET", JOBS)] + ([("DELETE", JOB)] if matched else [])
