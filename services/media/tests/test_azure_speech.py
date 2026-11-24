import json
from email.parser import BytesParser
from email.policy import default

import httpx
import pytest
from vibechecker_media.asr import AsrError, Recognition, Word
from vibechecker_media.audio import AudioChunk
from vibechecker_media.azure_speech import AzureLlmSpeech

CHUNK = AudioChunk(0, b"\0" * 32_000)


@pytest.mark.parametrize("terms", [(), ("basis vector", "eigenvalue")])
def test_azure_enhanced_mono_request_reads_text_and_native_word_offsets(terms, caplog):
    def respond(request):
        assert request.method == "POST"
        assert request.url.host == "eastus.api.cognitive.microsoft.com"
        assert request.url.path == "/speechtotext/transcriptions:transcribe"
        assert dict(request.url.params) == {"api-version": "2025-10-15"}
        assert request.headers["Ocp-Apim-Subscription-Key"] == "fixture-secret"
        header = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
        message = BytesParser(policy=default).parsebytes(header + request.content)
        parts = {
            part.get_param("name", header="content-disposition"): part
            for part in message.iter_parts()
        }
        assert parts["audio"].get_filename() == "chunk.wav"
        assert parts["audio"].get_payload(decode=True) == CHUNK.wav()
        assert json.loads(parts["definition"].get_payload(decode=True)) == {
            "locales": ["en-US"],
            "enhancedMode": {"enabled": True, "task": "transcribe"},
            "profanityFilterMode": "None",
            **({"phraseList": {"phrases": list(terms)}} if terms else {}),
        }
        return httpx.Response(
            200,
            json={
                "combinedPhrases": [{"channel": 0, "text": "Um, private fixture text."}],
                "phrases": [
                    {
                        "channel": 0,
                        "offsetMilliseconds": 100,
                        "words": [
                            {"text": "Um", "offsetMilliseconds": 100, "durationMilliseconds": 50},
                            {
                                "text": "private",
                                "offsetMilliseconds": 175,
                                "durationMilliseconds": 75,
                            },
                            {
                                "text": "fixture",
                                "offsetMilliseconds": -12,
                                "durationMilliseconds": 60,
                            },
                            {
                                "text": "text",
                                "offsetMilliseconds": 980,
                                "durationMilliseconds": 900,
                            },
                        ],
                    }
                ],
            },
        )

    with (
        caplog.at_level("INFO", logger="httpx"),
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
    ):
        result = AzureLlmSpeech(client, "fixture-secret", "eastus").recognize(CHUNK, terms)
    assert result == Recognition(
        "Um, private fixture text.", (Word("Um", 100, 150), Word("private", 175, 250))
    )
    assert all(value not in caplog.text for value in ("fixture-secret", result.text, *terms))


def test_azure_accepts_a_valid_silence_response():
    def respond(_request):
        return httpx.Response(200, json={"combinedPhrases": [], "phrases": []})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert AzureLlmSpeech(client, "fixture", "eastus").recognize(CHUNK, ()) == Recognition(
            "", ()
        )


@pytest.mark.parametrize(
    "response",
    [
        {"phrases": []},
        {"combinedPhrases": [{"text": "wrong channel", "channel": 1}], "phrases": []},
    ],
)
def test_azure_refuses_incomplete_or_wrong_channel_output(response):
    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=response))
        ) as client,
        pytest.raises(AsrError, match="^provider_response$"),
    ):
        AzureLlmSpeech(client, "fixture", "eastus").recognize(CHUNK, ())


def test_azure_does_not_follow_an_endpoint_redirect():
    def respond(request):
        assert request.url.host == "eastus.api.cognitive.microsoft.com"
        return httpx.Response(307, headers={"Location": "https://example.invalid/redirect"})

    with (
        httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True) as client,
        pytest.raises(AsrError, match="^provider_rejected$"),
    ):
        AzureLlmSpeech(client, "fixture", "eastus").recognize(CHUNK, ())
