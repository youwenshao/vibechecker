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


def test_provider_failure_hides_response_content():
    def request(_):
        return httpx.Response(429, json={"detail": "private content"})

    with (
        httpx.Client(transport=httpx.MockTransport(request)) as client,
        pytest.raises(AsrError, match="^provider_throttled$") as caught,
    ):
        DeepSeekAsr(client, "fixture").recognize(AudioChunk(0, b"\0" * 640), ())
    assert caught.value.__suppress_context__
