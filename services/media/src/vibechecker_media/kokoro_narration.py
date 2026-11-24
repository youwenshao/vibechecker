"""Offline Kokoro narration with caption edges verified against native phonemes."""

from __future__ import annotations

import io
import unicodedata
import wave
from collections.abc import Callable, Iterable
from hashlib import file_digest
from importlib.metadata import version
from pathlib import Path
from typing import Literal, Protocol

from .narration import NarrationError, TimedSpeech, _caption_break
from .study_video import Caption

KOKORO_MODEL = "kokoro-onnx-int8"
KOKORO_VOICE = "af_heart"
KOKORO_FILES = {
    "kokoro-v1.0.int8.onnx": "ae315a79b623f244700e4afb9246c46a26066782e049ba174bf3ba433970ee9c",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
KOKORO_RUNTIME = {
    "kokoro-onnx": "0.6.1",
    "onnxruntime": "1.32.0",
    "phonemizer": "3.6.0",
    "espeakng-loader": "0.2.4",
    "numpy": "2.5.5",
}


class PhonemeTiming(Protocol):
    phoneme: str
    start: float
    end: float


def verify_kokoro_assets(directory: Path) -> None:
    for name, expected in KOKORO_FILES.items():
        with (directory / name).open("rb") as source:
            if file_digest(source, "sha256").hexdigest() != expected:
                raise NarrationError("model_unavailable")


def _speech_units(phonemes: str) -> str:
    # Stress and silent separators are not reliable across eSpeak clause edges.
    return "".join(
        char for char in phonemes if char not in "ˈˌ" and unicodedata.category(char)[0] in "LM"
    )


def _edge(text: str, cut: int, spoken: str, phonemize: Callable[[str], str]) -> int:
    left = _speech_units(phonemize(text[:cut]))
    right = _speech_units(phonemize(text[cut:]))
    matches = set()
    if left and spoken.startswith(left):
        matches.add(len(left))
    if right and spoken.endswith(right):
        matches.add(len(spoken) - len(right))
    if len(matches) != 1:
        raise NarrationError("caption_timing_unavailable")
    return matches.pop()


def _phoneme_timeline(
    text: str,
    phonemize: Callable[[str], str],
    timings: Iterable[PhonemeTiming],
    duration_seconds: float,
) -> tuple[str, list[tuple[int, int]]]:
    units = []
    intervals = []
    previous_end = 0.0
    for frame in timings:
        if (
            len(frame.phoneme) != 1
            or not previous_end <= frame.start <= frame.end <= duration_seconds + 0.001
        ):
            raise NarrationError("caption_timing_unavailable")
        previous_end = frame.end
        if _speech_units(frame.phoneme):
            units.append(frame.phoneme)
            intervals.append((round(frame.start * 1000), round(frame.end * 1000)))
    spoken = "".join(units)
    if not spoken or spoken != _speech_units(phonemize(text)):
        raise NarrationError("caption_timing_unavailable")
    return spoken, intervals


def _captions_from_timeline(
    text: str,
    phonemize: Callable[[str], str],
    spoken: str,
    intervals: list[tuple[int, int]],
) -> tuple[Caption, ...]:
    captions = []
    first = first_unit = 0
    while first < len(text):
        stop = _caption_break(text, first)
        stop_unit = len(spoken) if stop == len(text) else _edge(text, stop, spoken, phonemize)
        if not first_unit < stop_unit <= len(spoken):
            raise NarrationError("caption_timing_unavailable")
        start, end = intervals[first_unit][0], intervals[stop_unit - 1][1]
        if end - start < 20:
            raise NarrationError("caption_timing_unavailable")
        captions.append(Caption(start, end, text[first:stop].strip()))
        first, first_unit = stop, stop_unit
    return tuple(captions)


def phoneme_captions(
    text: str,
    phonemize: Callable[[str], str],
    timings: Iterable[PhonemeTiming],
    duration_seconds: float,
) -> tuple[Caption, ...]:
    timeline = _phoneme_timeline(text, phonemize, timings, duration_seconds)
    return _captions_from_timeline(text, phonemize, *timeline)


def _span_timings(
    text: str,
    phonemize: Callable[[str], str],
    spoken: str,
    intervals: list[tuple[int, int]],
    spans: tuple[tuple[int, int], ...],
) -> tuple[tuple[int, int] | None, ...]:
    estimates = []
    for first, stop in spans:
        if not 0 <= first < stop <= len(text):
            raise NarrationError("invalid_narration")
        try:
            start_unit = _edge(text, first, spoken, phonemize) if first else 0
            end_unit = _edge(text, stop, spoken, phonemize) if stop < len(text) else len(spoken)
        except NarrationError:
            estimates.append(None)
            continue
        if 0 <= start_unit < end_unit <= len(intervals):
            start, end = intervals[start_unit][0], intervals[end_unit - 1][1]
            estimates.append((start, end) if start < end else None)
        else:
            estimates.append(None)
    return tuple(estimates)


class KokoroNarration:
    def __init__(self, directory: Path):
        try:
            verify_kokoro_assets(directory)
            if any(version(package) != required for package, required in KOKORO_RUNTIME.items()):
                raise NarrationError("model_unavailable")
            from kokoro_onnx import Kokoro
            from onnxruntime import InferenceSession, SessionOptions

            options = SessionOptions()
            options.intra_op_num_threads = 2
            session = InferenceSession(
                str(directory / "kokoro-v1.0.int8.onnx"),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
            self.model = Kokoro.from_session(session, str(directory / "voices-v1.0.bin"))
        except NarrationError:
            raise
        except Exception:  # noqa: BLE001 - never surface model or environment diagnostics.
            raise NarrationError("model_unavailable") from None

    def synthesize(
        self,
        text: str,
        *,
        locale: Literal["en", "zh-HK"],
        spans: tuple[tuple[int, int], ...] = (),
    ) -> TimedSpeech:
        text = text.strip()
        if not text or len(text) > 280:
            raise NarrationError("invalid_narration")
        if locale != "en":
            raise NarrationError("language_unavailable")
        try:
            import numpy as np

            samples, rate, timings = self.model.create_timed(
                text, voice=KOKORO_VOICE, speed=1.0, lang="en-us"
            )
            if (
                rate != 24_000
                or samples.ndim != 1
                or not len(samples)
                or not np.isfinite(samples).all()
            ):
                raise NarrationError("narration_provider_response")
            phonemize = self.model.tokenizer.phonemize
            timeline = _phoneme_timeline(text, phonemize, timings, len(samples) / rate)
            captions = _captions_from_timeline(text, phonemize, *timeline)
            estimates = _span_timings(text, phonemize, *timeline, spans)
            output = io.BytesIO()
            with wave.open(output, "wb") as wav:
                wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                wav.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
            return TimedSpeech(output.getvalue(), captions, None, "wav", estimates)
        except NarrationError:
            raise
        except Exception:  # noqa: BLE001 - native error messages can contain narration.
            raise NarrationError("narration_provider_unavailable") from None
