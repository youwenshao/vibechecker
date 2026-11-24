from __future__ import annotations

import base64
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, sleep
from typing import ClassVar, Protocol

import httpx

from .audio import AudioChunk, AudioSource, audio_chunks


class AsrError(Exception):
    """Safe error code without upstream bodies, URLs or recording data."""


@dataclass(frozen=True, repr=False)
class Word:
    text: str
    start_ms: int
    end_ms: int


@dataclass(frozen=True, repr=False)
class Segment:
    text: str
    start_ms: int
    end_ms: int
    words: tuple[Word, ...]


@dataclass(frozen=True, repr=False)
class Recognition:
    text: str
    words: tuple[Word, ...] = ()
    segments: tuple[Segment, ...] = ()


class Recognizer(Protocol):
    supports_glossary: bool

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition: ...


def recognize_recording(
    provider: Recognizer,
    source: AudioSource,
    terms: tuple[str, ...] = (),
    *,
    vad: bool = True,
    checkpoint: Callable[[], None] | None = None,
    on_chunk: Callable[[int], None] | None = None,
) -> Recognition:
    if terms and not provider.supports_glossary:
        raise AsrError("glossary_unsupported")
    texts: list[str] = []
    words: list[Word] = []
    segments: list[Segment] = []
    for chunk in audio_chunks(source, vad=vad, checkpoint=checkpoint):
        if checkpoint is not None:
            checkpoint()
        result = provider.recognize(chunk, terms)
        if on_chunk is not None:
            on_chunk(chunk.start_ms + chunk.duration_ms)
        text = result.text.strip()
        if not text:
            continue
        texts.append(text)
        timed = []
        for word in result.words:
            # Providers may round word timings past the last millisecond of a chunk.
            if (
                0 <= word.start_ms < word.end_ms <= chunk.duration_ms + 100
                and word.start_ms < chunk.duration_ms
            ):
                timed.append(
                    Word(
                        word.text,
                        chunk.start_ms + min(word.start_ms, chunk.duration_ms),
                        chunk.start_ms + min(word.end_ms, chunk.duration_ms),
                    )
                )
        timed.sort(key=lambda word: word.start_ms)
        words.extend(timed)
        segments.append(
            Segment(text, chunk.start_ms, chunk.start_ms + chunk.duration_ms, tuple(timed))
        )
    return Recognition(
        " ".join(texts),
        tuple(words),
        tuple(segments),
    )


def json_response(client: httpx.Client, method: str, url: str, **kwargs) -> dict:
    try:
        response = client.request(method, url, follow_redirects=False, **kwargs)
        response.raise_for_status()
        result = response.json()
    except httpx.TimeoutException:
        raise AsrError("provider_timeout") from None
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        code = {401: "provider_auth", 403: "provider_auth", 429: "provider_throttled"}.get(
            status, "provider_unavailable" if status >= 500 else "provider_rejected"
        )
        raise AsrError(code) from None
    except (httpx.HTTPError, ValueError):
        raise AsrError("provider_response") from None
    if not isinstance(result, dict):
        raise AsrError("provider_response")
    return result


def _timed_word(text: object, start: object, end: object, scale: int = 1000) -> Word | None:
    if not isinstance(text, str) or not text.strip():
        return None
    if any(type(value) not in (float, int) or not math.isfinite(value) for value in (start, end)):
        return None
    return Word(text, round(start * scale), round(end * scale))


def _wav(chunk: AudioChunk) -> tuple[str, bytes, str]:
    return ("chunk.wav", chunk.wav(), "audio/wav")


def _samples(chunk: AudioChunk):
    import numpy as np

    return np.frombuffer(chunk.pcm, dtype="<i2").astype(np.float32) / 32768.0


def _text(response: dict) -> str:
    if not isinstance(response.get("text"), str):
        raise AsrError("provider_response")
    return response["text"]


def _words(items, *, start="start", end="end", scale=1000) -> tuple[Word, ...]:
    if not isinstance(items, list):
        return ()
    words = []
    for item in items:
        if isinstance(item, dict) and item.get("type", "word") == "word":
            word = _timed_word(item.get("text"), item.get(start), item.get(end), scale)
            if word is not None:
                words.append(word)
    return tuple(words)


class Scribe:
    supports_glossary = True

    def __init__(self, client: httpx.Client, key: str, *, zero_retention: bool = False):
        self.client = client
        self.key = key
        self.zero_retention = zero_retention

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        data = {
            "model_id": "scribe_v3",
            "language_code": "eng",
            "timestamps_granularity": "word",
            "tag_audio_events": "false",
        }
        if terms:
            data["keyterms"] = list(terms)
        response = json_response(
            self.client,
            "POST",
            "https://api.elevenlabs.io/v1/speech-to-text",
            headers={"xi-api-key": self.key},
            params={"enable_logging": str(not self.zero_retention).lower()},
            data=data,
            files={"file": _wav(chunk)},
        )
        return Recognition(_text(response), _words(response.get("words")))


class AssemblyAsr:
    supports_glossary = True
    base = "https://api.assemblyai.com/v2"

    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self.headers = {"Authorization": key}

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        uploaded = json_response(
            self.client,
            "POST",
            f"{self.base}/upload",
            headers={**self.headers, "Content-Type": "application/octet-stream"},
            content=chunk.wav(),
        )
        audio_url = uploaded.get("upload_url")
        if not isinstance(audio_url, str) or not audio_url.startswith("https://"):
            raise AsrError("provider_response")
        data = {
            "audio_url": audio_url,
            "speech_models": ["assemblyai-stt-3-7"],
            "language_code": "en",
            "disfluencies": True,
        }
        if terms:
            data["keyterms_prompt"] = list(terms)
        submitted = json_response(
            self.client, "POST", f"{self.base}/transcript", headers=self.headers, json=data
        )
        job_id = submitted.get("id")
        if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", job_id):
            raise AsrError("provider_response")
        url = f"{self.base}/transcript/{job_id}"
        deadline = monotonic() + 120
        try:
            while True:
                status = submitted.get("status")
                if status == "completed":
                    return Recognition(_text(submitted), _words(submitted.get("words"), scale=1))
                if status not in {"queued", "processing"}:
                    raise AsrError("provider_failed")
                if monotonic() >= deadline:
                    raise AsrError("provider_timeout")
                sleep(1)
                submitted = json_response(self.client, "GET", url, headers=self.headers)
        finally:
            json_response(self.client, "DELETE", url, headers=self.headers)


class DeepSeekAsr:
    supports_glossary = False

    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self.key = key

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        if terms:
            raise AsrError("glossary_unsupported")
        response = json_response(
            self.client,
            "POST",
            "https://api.deepseek.com/v1/tools/asr",
            headers={"Authorization": f"Bearer {self.key}"},
            files={"file": _wav(chunk)},
        )
        return Recognition(_text(response))


class LlamaCppSpeech:
    """ASR via a local llama.cpp transcription server."""

    QWEN_GLOSSARY_PREFIX = "Use these spellings only for terms that are spoken. Vocabulary: "
    models: ClassVar[dict[str, tuple[str, str | None]]] = {
        "granite-speech-5.0-2b": (
            "granite-speech-5.0-2b-q8",
            "transcribe the speech with proper punctuation and capitalization.",
        ),
        "qwen3-asr-1.7b": ("qwen3-asr-1.7b-q8", None),
    }

    def __init__(self, client: httpx.Client, model: str, *, qwen_system_context: bool = False):
        if qwen_system_context and model != "qwen3-asr-1.7b":
            raise AsrError("unsupported_model_configuration")
        self.client = client
        self.model_id, self.instruction = self.models[model]
        self.qwen_system_context = qwen_system_context
        self.supports_glossary = qwen_system_context or self.instruction is not None

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        if self.qwen_system_context:
            return self._recognize_with_system_context(chunk, terms)
        data = {"model": self.model_id, "temperature": "0"}
        if self.instruction is not None:
            data["prompt"] = self.instruction
            if terms:
                data["prompt"] += f" Keywords: {', '.join(terms)}"
        elif terms:
            raise AsrError("glossary_unsupported")
        response = json_response(
            self.client,
            "POST",
            "http://127.0.0.1:9797/v1/audio/transcriptions",
            data=data,
            files={"file": _wav(chunk)},
        )
        return Recognition(_text(response))

    def _recognize_with_system_context(
        self, chunk: AudioChunk, terms: tuple[str, ...]
    ) -> Recognition:
        context = self.QWEN_GLOSSARY_PREFIX + json.dumps(terms, ensure_ascii=False) if terms else ""
        audio = base64.b64encode(chunk.wav()).decode("ascii")
        response = json_response(
            self.client,
            "POST",
            "http://127.0.0.1:9797/v1/chat/completions",
            json={
                "model": self.model_id,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": context},
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_audio", "input_audio": {"data": audio, "format": "wav"}}
                        ],
                    },
                ],
            },
        )
        try:
            (choice,) = response["choices"]
            if choice["finish_reason"] == "stop" and isinstance(
                text := choice["message"]["content"], str
            ):
                return Recognition(text)
        except (KeyError, TypeError, ValueError):
            pass
        raise AsrError("provider_response")


class WhisperLargeV3:
    supports_glossary = True

    def __init__(self, model_dir: Path, *, device: str = "cpu", compute_type: str = "int8"):
        if not model_dir.is_dir():
            raise AsrError("model_unavailable")
        try:
            from faster_whisper import WhisperModel

            self.model = WhisperModel(
                str(model_dir), device=device, compute_type=compute_type, local_files_only=True
            )
        except (ImportError, OSError, RuntimeError, ValueError):
            raise AsrError("model_unavailable") from None

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        try:
            segments, _ = self.model.transcribe(
                _samples(chunk),
                language="en",
                task="transcribe",
                beam_size=5,
                word_timestamps=True,
                condition_on_previous_text=False,
                vad_filter=False,
                hotwords=", ".join(terms) if terms else None,
            )
            texts, words = [], []
            for segment in segments:
                texts.append(segment.text.strip())
                for entry in segment.words or []:
                    word = _timed_word(entry.word.strip(), entry.start, entry.end)
                    if word is not None:
                        words.append(word)
            return Recognition(" ".join(texts), tuple(words))
        except (OSError, RuntimeError, TypeError, ValueError):
            raise AsrError("model_failed") from None


class ParakeetTdtV2:
    supports_glossary = False

    def __init__(self, model_dir: Path, *, intra_threads: int | None = None):
        if not model_dir.is_dir():
            raise AsrError("model_unavailable")
        try:
            import onnx_asr
            from onnxruntime import SessionOptions

            options = None
            if intra_threads is not None:
                options = SessionOptions()
                options.intra_op_num_threads = intra_threads
            self.model = onnx_asr.load_model(
                "nemo-parakeet-tdt-0.6b-v2",
                model_dir,
                quantization="int8",
                providers=["CPUExecutionProvider"],
                sess_options=options,
            ).with_timestamps()
        except Exception:  # noqa: BLE001 - onnxruntime exposes several unrelated native exception types.
            raise AsrError("model_unavailable") from None

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        if terms:
            raise AsrError("glossary_unsupported")
        try:
            result = self.model.recognize(_samples(chunk), sample_rate=16_000)
        except Exception:  # noqa: BLE001 - native inference errors can include sample diagnostics.
            raise AsrError("model_failed") from None
        if not isinstance(result.text, str):
            raise AsrError("provider_response")
        return Recognition(
            result.text,
            _parakeet_words(result.text, result.tokens, result.timestamps, chunk.duration_ms),
        )


def _parakeet_words(
    text: str, tokens: list[str] | None, timestamps: list[float] | None, duration_ms: int
) -> tuple[Word, ...]:
    if not tokens or not timestamps or len(tokens) != len(timestamps):
        return ()
    if any(not isinstance(token, str) for token in tokens):
        return ()
    if any(type(time) not in (int, float) or not math.isfinite(time) for time in timestamps):
        return ()
    decoded = "".join(tokens)
    if decoded.strip() != text.strip():
        return ()
    times = [
        round(time * 1000) for token, time in zip(tokens, timestamps, strict=True) for _ in token
    ]
    words = []
    for match in re.finditer(r"\S+", decoded):
        start = times[match.start()]
        last = times[match.end() - 1]
        # Parakeet v2 emits token starts at an 80 ms encoder stride. End at the
        # last token's frame boundary, capped by the audio supplied to the model.
        end = min(last + 80, duration_ms)
        if 0 <= start <= last < end:
            words.append(Word(match.group(), start, end))
    return tuple(words)
