import base64
import json
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from vibechecker_media.asr import (
    AsrError,
    DeepSeekAsr,
    LlamaCppSpeech,
    ParakeetTdtV2,
    Recognition,
    Scribe,
    Word,
    recognize_recording,
)
from vibechecker_media.audio import AudioChunk, audio_chunks
from vibechecker_media.deepgram import NOVA_3_REVISION, Nova3
from vibechecker_media.text import guarded_cleanup


def test_cleanup_preserves_technical_text():
    assert (
        guarded_cleanup("We, um, used 3.14 volts", "We used 3.14 volts.") == "We used 3.14 volts."
    )
    for rewrite in ("We used 314 volts.", "We used 3.15 volts.", "We used 3.14 amps."):
        assert guarded_cleanup("We used 3.14 volts", rewrite) == "We used 3.14 volts"
    assert guarded_cleanup("The value is -3.", "The value is 3.") == "The value is -3."
    assert guarded_cleanup("It was 1 mA.", "It was 1 MA.") == "It was 1 mA."
    assert (
        guarded_cleanup("A vector is non-zero.", "A vector is non zero.") == "A vector is non-zero."
    )


def test_chunk_timestamps_remain_on_original_timeline(monkeypatch):
    from vibechecker_media import asr

    class Fake:
        supports_glossary = True

        def recognize(self, chunk, terms):
            assert terms == ("tensor",)
            return Recognition("tensor", (Word("tensor", 0, 50),))

    monkeypatch.setattr(
        asr,
        "audio_chunks",
        lambda _path, **_: iter([AudioChunk(1000, b"\0" * 3200), AudioChunk(42_000, b"\0" * 3200)]),
    )
    result = recognize_recording(Fake(), Path("unused"), ("tensor",))
    assert result.text == "tensor tensor"
    assert [(word.start_ms, word.end_ms) for word in result.words] == [
        (1000, 1050),
        (42_000, 42_050),
    ]


def test_ffmpeg_normalization_and_silence_control(tmp_path):
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
    except FileNotFoundError:
        pytest.skip("ffmpeg is required for decoding")
    source = tmp_path / "quiet.wav"
    with wave.open(str(source), "wb") as stream:
        stream.setparams((2, 2, 48_000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\0" * 48_000 * 2 * 2)
    assert list(audio_chunks(source)) == []
    chunks = list(audio_chunks(source, vad=False))
    assert [(chunk.start_ms, chunk.duration_ms) for chunk in chunks] == [(0, 1000)]
    assert len(chunks[0].pcm) == 32_000


def test_longer_trailing_silence_joins_speech_without_changing_pre_roll(monkeypatch):
    from vibechecker_media import audio

    silence = bytes(audio.FRAME_BYTES)
    speech = b"\1\0" * (audio.FRAME_BYTES // 2)
    frames = [silence] * 40 + [speech] + [silence] * 20 + [speech] + [silence] * 50
    monkeypatch.setattr(audio, "_frames", lambda _source: (frame for frame in frames))
    monkeypatch.setattr(
        audio.webrtcvad,
        "Vad",
        lambda _mode: SimpleNamespace(is_speech=lambda pcm, _: pcm == speech),
    )

    default = list(audio_chunks(Path("unused")))
    extended = list(audio_chunks(Path("unused"), trailing_silence_ms=600))

    assert [(chunk.start_ms, chunk.duration_ms) for chunk in default] == [(520, 600), (1120, 420)]
    assert extended == [AudioChunk(520, b"".join(frames[26:92]))]


def test_parakeet_converts_subword_starts_to_bounded_word_intervals():
    provider = object.__new__(ParakeetTdtV2)
    result = SimpleNamespace(
        text="Linear algebra.",
        tokens=[" Lin", "ear", " al", "ge", "bra", "."],
        timestamps=[0.08, 0.16, 0.32, 0.40, 0.56, 0.56],
    )
    provider.model = SimpleNamespace(recognize=lambda *_args, **_kwargs: result)
    chunk = AudioChunk(0, b"\0" * 19_200)

    assert provider.recognize(chunk, ()) == Recognition(
        "Linear algebra.", (Word("Linear", 80, 240), Word("algebra.", 320, 600))
    )
    result.tokens = ["different"] * len(result.timestamps)
    assert provider.recognize(chunk, ()) == Recognition("Linear algebra.")


def test_scribe_requests_native_timing_and_glossary():
    def request(req):
        assert req.url.path == "/v1/speech-to-text"
        assert req.url.params["enable_logging"] == "false"
        assert req.headers["xi-api-key"] == "fixture"
        assert b"scribe_v3" in req.content
        assert b"linear algebra" in req.content
        return httpx.Response(
            200,
            json={
                "text": "Linear algebra",
                "words": [
                    {"text": "Linear", "type": "word", "start": 0, "end": 0.25},
                    {"text": " ", "type": "spacing", "start": 0.25, "end": 0.25},
                    {"text": "algebra", "type": "word", "start": 0.25, "end": 0.79},
                ],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(request)) as client:
        result = Scribe(client, "fixture", zero_retention=True).recognize(
            AudioChunk(0, b"\0" * 32_000), ("linear algebra",)
        )
    assert len(result.words) == 2
    assert result.words[1].end_ms == 790


def test_nova3_requests_frozen_revision_and_keeps_glossary_out_of_logs(caplog):
    caplog.set_level("INFO", logger="httpx")
    revision = NOVA_3_REVISION
    chunk = AudioChunk(0, b"\0" * 32_000)

    def request(req):
        assert req.method == "POST"
        assert req.url.host == "api.deepgram.com" and req.url.path == "/v1/listen"
        assert req.headers["Authorization"] == "Token test-key"
        assert req.headers["Content-Type"] == "audio/wav" and req.content == chunk.wav()
        assert req.url.params["model"] == revision["model"]
        assert req.url.params["version"] == revision["version"]
        assert req.url.params["language"] == "en"
        assert req.url.params["mip_opt_out"] == req.url.params["redact_usage"] == "true"
        assert (
            req.url.params["filler_words"] == "true" and req.url.params["smart_format"] == "false"
        )
        assert req.url.params.get_list("keyterm") == ["private term", "a + b"]
        return httpx.Response(
            200,
            json={
                "metadata": {
                    "models": [revision["uuid"]],
                    "model_info": {
                        revision["uuid"]: {"version": revision["version"]},
                    },
                },
                "results": {
                    "channels": [
                        {
                            "alternatives": [
                                {
                                    "transcript": "Um, basis.",
                                    "words": [
                                        {"word": "um", "start": 0.05, "end": 0.15},
                                        {"word": "basis", "start": 0.25, "end": 0.61},
                                        {"word": "invalid", "start": -1, "end": 0},
                                    ],
                                }
                            ]
                        }
                    ]
                },
            },
        )

    with httpx.Client(transport=httpx.MockTransport(request)) as client:
        assert Nova3(client, "test-key").recognize(chunk, ("private term", "a + b")) == Recognition(
            "Um, basis.", (Word("um", 50, 150), Word("basis", 250, 610))
        )
    assert "https://api.deepgram.com/v1/listen" in caplog.text
    assert "keyterm" not in caplog.text and "private" not in caplog.text
    assert "test-key" not in caplog.text and "basis" not in caplog.text


def test_nova3_refuses_a_different_model_revision():
    model_id = NOVA_3_REVISION["uuid"]
    response = {
        "metadata": {"models": [model_id], "model_info": {model_id: {"version": "wrong"}}},
        "results": {
            "channels": [{"alternatives": [{"transcript": "private contents", "words": []}]}]
        },
    }
    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))
        ) as client,
        pytest.raises(AsrError, match="^provider_model_changed$"),
    ):
        Nova3(client, "test-key").recognize(AudioChunk(0, b"\0" * 640), ())


def test_llama_cpp_sends_model_specific_requests_to_loopback():
    requests = []

    def request(req):
        assert str(req.url) == "http://127.0.0.1:9797/v1/audio/transcriptions"
        assert req.method == "POST"
        assert b'filename="chunk.wav"' in req.content and b"RIFF" in req.content
        requests.append(req.content)
        return httpx.Response(200, json={"text": "Linear algebra."})

    with httpx.Client(transport=httpx.MockTransport(request)) as client:
        provider = LlamaCppSpeech(client, "granite-speech-5.0-2b")
        chunk = AudioChunk(0, b"\0" * 640)
        assert provider.recognize(chunk, ()) == Recognition("Linear algebra.")
        assert provider.recognize(chunk, ("linear algebra", "Cartesian plane")) == Recognition(
            "Linear algebra."
        )
        qwen = LlamaCppSpeech(client, "qwen3-asr-1.7b")
        assert qwen.recognize(chunk, ()) == Recognition("Linear algebra.")
        with pytest.raises(AsrError, match="^glossary_unsupported$"):
            qwen.recognize(chunk, ("linear algebra",))
    plain, glossary, qwen_request = requests
    assert provider.instruction.encode() in plain
    assert b"Keywords:" not in plain
    assert provider.instruction.encode() + b" Keywords: linear algebra, Cartesian plane" in glossary
    assert b"qwen3-asr-1.7b-q8" in qwen_request and b'name="prompt"' not in qwen_request


def test_qwen_offline_context_uses_a_system_message_and_rejects_truncation():
    chunk = AudioChunk(0, b"\0" * 640)
    contexts = []

    def request(req):
        assert str(req.url) == "http://127.0.0.1:9797/v1/chat/completions"
        body = json.loads(req.content)
        assert body["model"] == "qwen3-asr-1.7b-q8" and body["temperature"] == 0
        system, user = body["messages"]
        assert (system["role"], user["role"]) == ("system", "user")
        [content] = user["content"]
        assert content["type"] == "input_audio" and content["input_audio"]["format"] == "wav"
        assert base64.b64decode(content["input_audio"]["data"], validate=True) == chunk.wav()
        contexts.append(system["content"])
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop" if len(contexts) <= 2 else "length",
                        "message": {"content": "Linear algebra."},
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(request)) as client:
        provider = LlamaCppSpeech(client, "qwen3-asr-1.7b", qwen_system_context=True)
        assert provider.supports_glossary
        assert provider.recognize(chunk, ()) == Recognition("Linear algebra.")
        terms = ("Cauchy’s theorem", "C major")
        assert provider.recognize(chunk, terms) == Recognition("Linear algebra.")
        with pytest.raises(AsrError, match="^provider_response$"):
            provider.recognize(chunk, terms)
    assert contexts[0] == ""
    assert json.loads(contexts[1].removeprefix(LlamaCppSpeech.QWEN_GLOSSARY_PREFIX)) == list(terms)


def test_provider_failure_hides_response_content():
    def request(_):
        return httpx.Response(429, json={"detail": "private content"})

    with (
        httpx.Client(transport=httpx.MockTransport(request)) as client,
        pytest.raises(AsrError, match="^provider_throttled$") as caught,
    ):
        DeepSeekAsr(client, "fixture").recognize(AudioChunk(0, b"\0" * 640), ())
    assert caught.value.__suppress_context__
