import json
from base64 import b64decode

import httpx
import pytest
from vibechecker_media.asr import AsrError, Recognition, Word
from vibechecker_media.asr_runtime import Settings, serving_profile
from vibechecker_media.audio import AudioChunk
from vibechecker_media.gemini_transcribe import GEMINI_CANDIDATE, GeminiTranscribe

CHUNK = AudioChunk(0, b"\0" * 32_000)


@pytest.mark.parametrize("terms", [(), ("eigenvalue",)])
def test_gemini_uses_stateless_inline_audio_and_separate_request_modes(terms, caplog):
    def respond(request):
        assert request.method == "POST"
        assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/interactions"
        assert request.headers["x-goog-api-key"] == "fixture-secret"
        payload = json.loads(request.content)
        assert payload["store"] is False
        assert payload["model"] == GEMINI_CANDIDATE
        (audio,) = payload["input"]
        assert audio["type"] == "audio" and audio["mime_type"] == "audio/wav"
        assert b64decode(audio["data"], validate=True) == CHUNK.wav()
        config = payload["generation_config"]["transcription_config"]
        assert config["language_codes"] == ["en-US", "en-GB", "en-IN"]
        assert config["mode"] == {
            "type": "verbatim",
            **({} if terms else {"timestamp_granularities": ["word"]}),
        }
        assert config.get("custom_vocabulary", []) == list(terms)
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "steps": [
                    {"type": "input", "content": [{"type": "text", "text": "input echo"}]},
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "text",
                                "text": "Um, private fixture text.",
                                "annotations": []
                                if terms
                                else [
                                    {
                                        "type": "word_info",
                                        "text": "Um",
                                        "start_offset": "0.11s",
                                        "end_offset": "0.3s",
                                    },
                                    {
                                        "type": "word_info",
                                        "text": "private",
                                        "start_offset": "0.3s",
                                        "end_offset": "-0.5s",
                                    },
                                ],
                            }
                        ],
                    },
                ],
            },
        )

    with (
        caplog.at_level("INFO", logger="httpx"),
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
    ):
        result = GeminiTranscribe(client, "fixture-secret").recognize(CHUNK, terms)
    assert result == Recognition(
        "Um, private fixture text.", () if terms else (Word("Um", 110, 300),)
    )
    assert all(value not in caplog.text for value in ("fixture-secret", result.text, *terms))


@pytest.mark.parametrize("response", [{"status": "completed", "steps": []}, {"status": "failed"}])
def test_gemini_rejects_a_missing_transcription(response):
    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))
        ) as client,
        pytest.raises(AsrError, match="^provider_response$"),
    ):
        GeminiTranscribe(client, "fixture").recognize(CHUNK, ())


def test_gemini_has_no_serving_profile():
    assert serving_profile(Settings(candidate=GEMINI_CANDIDATE)) is None
