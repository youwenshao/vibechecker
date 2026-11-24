"""Evaluate English CTC caption alignment with pinned wav2vec 2.0 emissions."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from importlib.metadata import version
from itertools import accumulate, chain, groupby, islice, pairwise, product
from pathlib import Path
from typing import TYPE_CHECKING

from rapidfuzz.distance import Levenshtein
from vibechecker_media.asr import Recognition
from vibechecker_media.audio import SAMPLE_RATE, AudioError, audio_chunks
from vibechecker_media.narration import NarrationError, _caption_break
from vibechecker_media.study_video import Caption
from vibechecker_media.text import normalized_words

from .tts_dev import digest

if TYPE_CHECKING:
    import numpy as np

MODEL_REVISION = "6d2b9ffaac8aabc45934584ee608c5fb5ee34a4e"
FILES = {
    "model.onnx": "b73fe60ddcd3fd07f91d65d50b4f10ba99039104c4fb5db5bdafbb27610bb6eb",
    "vocab.json": "4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5",
}
RUNTIME = {"onnxruntime": "1.32.0", "numpy": "2.5.5", "rapidfuzz": "3.14.6"}
THREADS = 2
MAX_CHARACTER_ERROR = 0.20
MIN_WORD_CONFIDENCE = 0.20
MIN_LETTER_CONFIDENCE = 0.015
_MAX_VARIANTS = 64
_STEP = 320
_RECEPTIVE_FIELD = 400
_WORDS = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
_SMALL = [
    "ZERO",
    "ONE",
    "TWO",
    "THREE",
    "FOUR",
    "FIVE",
    "SIX",
    "SEVEN",
    "EIGHT",
    "NINE",
    "TEN",
    "ELEVEN",
    "TWELVE",
    "THIRTEEN",
    "FOURTEEN",
    "FIFTEEN",
    "SIXTEEN",
    "SEVENTEEN",
    "EIGHTEEN",
    "NINETEEN",
]
_TENS = ["TWENTY", "THIRTY", "FORTY", "FIFTY", "SIXTY", "SEVENTY", "EIGHTY", "NINETY"]


def configuration(*, greedy_recovery: bool = True) -> dict:
    return {
        "model": "facebook/wav2vec2-base-960h",
        "revision": MODEL_REVISION,
        "weights": "publisher ONNX FP32",
        "files": FILES,
        "runtime": RUNTIME,
        "cpu_threads": THREADS,
        "sample_rate": SAMPLE_RATE,
        "frame_stride_ms": 20,
        "max_character_error": MAX_CHARACTER_ERROR,
        "min_word_confidence": MIN_WORD_CONFIDENCE,
        "min_letter_confidence": MIN_LETTER_CONFIDENCE,
        "weak_word_recovery": "exact greedy word matches within adjacent verified bounds"
        if greedy_recovery
        else None,
    }


@dataclass(frozen=True, repr=False)
class Word:
    start: int
    end: int
    options: tuple[str, ...]


@dataclass(frozen=True, repr=False)
class RecognizedWord:
    text: str
    start_ms: int
    end_ms: int


@dataclass(frozen=True, repr=False)
class Alignment:
    words: tuple[Word, ...]
    timings: tuple[tuple[int, int] | None, ...]

    def recover(
        self,
        recognized: list[RecognizedWord],
        duration: int,
        *,
        whole_tokens: bool = False,
        max_boundary_trim_ms: int = 0,
    ) -> Alignment:
        if not recognized or all(interval is not None for interval in self.timings):
            return self
        observed = "|".join(word.text.replace(" ", "|") for word in recognized)
        reading, _ = _best_reading(self.words, observed)
        if whole_tokens:
            matches = _whole_token_matches(reading, recognized)
            timings = _fill_timings(self.timings, matches, duration)
        else:
            timings = _recover_exact_words(
                reading,
                recognized,
                self.timings,
                duration,
                max_boundary_trim_ms=max_boundary_trim_ms,
            )
        return Alignment(self.words, timings)

    def span(self, start: int, end: int) -> tuple[int, int] | None:
        covered = [
            (word, timing)
            for word, timing in zip(self.words, self.timings, strict=True)
            if word.start < end and word.end > start
        ]
        if not covered or any(
            word.start < start or word.end > end or timing is None for word, timing in covered
        ):
            return None
        return covered[0][1][0], covered[-1][1][1]

    def captions(self, text: str) -> tuple[Caption, ...] | None:
        captions = []
        first = 0
        while first < len(text):
            stop = _caption_break(text, first)
            if (interval := self.span(first, stop)) is None:
                return None
            captions.append(Caption(*interval, text[first:stop].strip()))
            first = stop
        return tuple(captions)


def _cardinal(value: int) -> str:
    if value < 20:
        return _SMALL[value]
    if value < 100:
        tens, units = divmod(value, 10)
        return _TENS[tens - 2] + (" " + _SMALL[units] if units else "")
    hundreds, remainder = divmod(value, 100)
    return _SMALL[hundreds] + " HUNDRED" + (" " + _cardinal(remainder) if remainder else "")


def _words(text: str) -> tuple[Word, ...]:
    if not text or len(text) > 280:
        raise NarrationError("caption_alignment_text")
    words = []
    for token in _WORDS.finditer(text):
        surface = token.group()
        normalized = "".join(
            char
            for char in unicodedata.normalize("NFKD", surface.replace("’", "'"))
            if not unicodedata.combining(char)
        )
        letters = normalized.upper()
        if normalized.isdecimal():
            digits = " ".join(_SMALL[int(digit)] for digit in normalized)
            options = (_cardinal(int(normalized)), digits) if len(normalized) <= 3 else (digits,)
        elif not re.fullmatch(r"[A-Z]+(?:'[A-Z]+)*", letters):
            raise NarrationError("caption_alignment_text")
        elif surface == "pH" or surface.isupper() and 2 <= len(letters) <= 5:
            options = (letters, " ".join(letters))
            if letters == "SQL":
                options += ("SEQUEL",)
        else:
            options = (letters,)
        words.append(Word(token.start(), token.end(), tuple(dict.fromkeys(options))))
    if not words or math.prod(len(word.options) for word in words) > _MAX_VARIANTS:
        raise NarrationError("caption_alignment_text")
    return tuple(words)


def _best_reading(words: tuple[Word, ...], observed: str) -> tuple[tuple[str, ...], float]:
    # Compare without word delimiters so spelling an initialism as letters does not add errors.
    choices = product(*(word.options for word in words))
    unspaced = observed.replace("|", "")

    def error(reading: tuple[str, ...]) -> tuple[float, int]:
        spaced = "|".join(reading).replace(" ", "|")
        script = spaced.replace("|", "")
        return Levenshtein.distance(script, unspaced) / len(script), Levenshtein.distance(
            spaced, observed
        )

    selected = min(choices, key=error)
    return selected, error(selected)[0]


def _ctc_path(logp: np.ndarray, target: list[int], blank: int) -> tuple[np.ndarray, np.ndarray]:
    """Viterbi path through alternating CTC blank and target states."""
    import numpy as np

    states = np.full(2 * len(target) + 1, blank, dtype=np.int32)
    states[1::2] = target
    skip = (states[2:] != blank) & (states[2:] != states[:-2])
    scores = np.full(states.size, -np.inf, dtype=np.float32)
    scores[0] = 0
    back = np.empty((len(logp), states.size), dtype=np.int8)
    for frame, row in enumerate(logp):
        stay = scores
        advance = np.full_like(stay, -np.inf)
        advance[1:] = stay[:-1]
        bypass = np.full_like(stay, -np.inf)
        bypass[2:] = np.where(skip, stay[:-2], -np.inf)
        routes = np.stack((stay, advance, bypass))
        back[frame] = routes.argmax(axis=0)
        scores = row[states] + routes.max(axis=0)
    state = len(states) - 2 + int(scores[-1] >= scores[-2])
    if not np.isfinite(scores[state]):
        raise NarrationError("caption_alignment_unavailable")

    path = np.empty(len(logp), dtype=np.int32)
    for frame in range(len(logp) - 1, -1, -1):
        path[frame] = state
        state -= int(back[frame, state])
    return path, states


def _word_timings(
    logp: np.ndarray, path: np.ndarray, states: np.ndarray, reading: tuple[str, ...], duration: int
) -> tuple[tuple[int, int] | None, ...]:
    import numpy as np

    frames = np.flatnonzero(path % 2)
    token_states = path[frames] // 2
    peaks = np.full(len(states) // 2, -np.inf, dtype=np.float32)
    np.maximum.at(peaks, token_states, logp[frames, states[path[frames]]])
    first_frames = np.full_like(peaks, len(path), dtype=np.int32)
    last_frames = np.full_like(first_frames, -1)
    np.minimum.at(first_frames, token_states, frames)
    np.maximum.at(last_frames, token_states, frames)
    timings = []
    first_token = 0
    for word in reading:
        last_token = first_token + len(word) - 1
        letters = [first_token + index for index, char in enumerate(word) if char != " "]
        values = peaks[letters]
        begin = _frame_edge(int(first_frames[first_token]))
        end = _frame_edge(int(last_frames[last_token]) + 1)
        if (
            values.min() >= math.log(MIN_LETTER_CONFIDENCE)
            and values.mean() >= math.log(MIN_WORD_CONFIDENCE)
            and 0 <= begin < min(end, duration)
        ):
            timings.append((begin, min(end, duration)))
        else:
            timings.append(None)
        first_token = last_token + 2
    return tuple(timings)


def _frame_edge(frame: int) -> int:
    # Center frame bounds on the convolutional receptive field.
    offset = (_RECEPTIVE_FIELD - _STEP) / 2
    return round((frame * _STEP + offset) * 1000 / SAMPLE_RATE)


def _greedy_words(logp: np.ndarray, labels: dict[int, str], blank: int) -> list[RecognizedWord]:
    recognized = []
    characters, peaks = [], []
    start_frame = end_frame = 0
    runs = groupby(enumerate(logp.argmax(axis=1)), key=lambda frame: frame[1])
    # A final separator closes the last word using the same path as internal separators.
    for label, frames in chain(runs, [(None, ())]):
        if label == blank:
            continue
        character = labels[label] if label is not None else "|"
        if character == "|":
            if characters and sum(peaks) / len(peaks) >= math.log(MIN_WORD_CONFIDENCE):
                recognized.append(
                    RecognizedWord(
                        "".join(characters), _frame_edge(start_frame), _frame_edge(end_frame)
                    )
                )
            characters, peaks = [], []
        elif len(character) == 1:
            positions = [frame for frame, _ in frames]
            if not characters:
                start_frame = positions[0]
            characters.append(character)
            peaks.append(float(logp[positions, label].max()))
            end_frame = positions[-1] + 1
    return recognized


def _recover_exact_words(
    reading: tuple[str, ...],
    recognized: list[RecognizedWord],
    timings: tuple[tuple[int, int] | None, ...],
    duration: int,
    *,
    max_boundary_trim_ms: int = 0,
) -> tuple[tuple[int, int] | None, ...]:
    parts = [word.split() for word in reading]
    expected = [part for word in parts for part in word]
    matching = {}
    for op in Levenshtein.opcodes(expected, [word.text for word in recognized]):
        if op.tag == "equal":
            for offset in range(op.src_end - op.src_start):
                matching[op.src_start + offset] = op.dest_start + offset

    candidates = []
    offset = 0
    for word in parts:
        mapped = [matching.get(position) for position in range(offset, offset + len(word))]
        first = mapped[0]
        if first is not None and mapped == list(range(first, first + len(word))):
            candidates.append((recognized[first].start_ms, recognized[mapped[-1]].end_ms))
        else:
            candidates.append(None)
        offset += len(word)
    return _fill_timings(timings, candidates, duration, max_boundary_trim_ms=max_boundary_trim_ms)


def _whole_token_matches(
    reading: tuple[str, ...], recognized: list[RecognizedWord]
) -> list[tuple[int, int] | None]:
    # Compare exact characters, but require both boundaries of each match to be timed.
    expected = [word.replace(" ", "") for word in reading]
    observed = [word.text.replace(" ", "") for word in recognized]
    edges = {
        offset: index for index, offset in enumerate(accumulate(map(len, observed), initial=0))
    }
    equal = [
        op for op in Levenshtein.opcodes("".join(expected), "".join(observed)) if op.tag == "equal"
    ]
    matched = []
    for start, end in pairwise(accumulate(map(len, expected), initial=0)):
        interval = None
        for block in equal:
            if block.src_start <= start < end <= block.src_end:
                shift = block.dest_start - block.src_start
                first, stop = edges.get(start + shift), edges.get(end + shift)
                if first is not None and stop is not None:
                    interval = (recognized[first].start_ms, recognized[stop - 1].end_ms)
                break
        matched.append(interval)
    return matched


def _fill_timings(
    timings: tuple[tuple[int, int] | None, ...],
    candidates: list[tuple[int, int] | None],
    duration: int,
    *,
    max_boundary_trim_ms: int = 0,
) -> tuple[tuple[int, int] | None, ...]:
    right_bounds = [duration] * len(timings)
    next_start = duration
    for index in range(len(timings) - 1, -1, -1):
        right_bounds[index] = next_start
        if interval := timings[index]:
            next_start = interval[0]

    result = []
    previous_end = 0
    for interval, candidate, right in zip(timings, candidates, right_bounds, strict=True):
        if interval is None and candidate is not None:
            start, end = candidate
            end = min(end, duration)
            clipped_start, clipped_end = max(previous_end, start), min(right, end)
            if (
                clipped_start < clipped_end
                and clipped_start - start + end - clipped_end <= max_boundary_trim_ms
            ):
                interval = (clipped_start, clipped_end)
        if interval is not None:
            previous_end = interval[-1]
        result.append(interval)
    return tuple(result)


def timed_recognized_words(
    recognition: Recognition, *, preserve_groups: bool = False
) -> list[RecognizedWord]:
    result = []
    for word in recognition.words:
        parts = normalized_words(word.text)
        if not parts or (not preserve_groups and len(parts) != 1):
            continue
        text = " ".join(parts).upper()
        if text.isascii() and text.isdecimal() and len(text) <= 3:
            text = _cardinal(int(text))
        if preserve_groups or " " not in text:
            result.append(RecognizedWord(text, word.start_ms, word.end_ms))
    return result


class Wav2Vec2Alignment:
    def __init__(self, directory: Path):
        try:
            if any(version(package) != required for package, required in RUNTIME.items()):
                raise NarrationError("caption_aligner_unavailable")
            if any(digest(directory / name) != expected for name, expected in FILES.items()):
                raise NarrationError("caption_aligner_unavailable")
            from onnxruntime import InferenceSession, SessionOptions

            options = SessionOptions()
            options.intra_op_num_threads = THREADS
            self.vocab = json.loads((directory / "vocab.json").read_bytes())
            self.labels = {code: label for label, code in self.vocab.items()}
            self.session = InferenceSession(
                str(directory / "model.onnx"),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
        except NarrationError:
            raise
        except Exception:  # noqa: BLE001 - surface fixed failure codes from native libraries.
            raise NarrationError("caption_aligner_unavailable") from None

    def emissions(self, source: Path) -> tuple[np.ndarray, int]:
        import numpy as np

        try:
            with closing(audio_chunks(source, vad=False)) as chunks:
                pcm = b"".join(part.pcm for part in islice(chunks, 2))
            audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
            if not SAMPLE_RATE // 4 <= len(audio) <= SAMPLE_RATE * 30 or audio.std() < 0.001:
                raise NarrationError("caption_alignment_audio")
            normalized = (audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)
            logits = self.session.run(["logits"], {"input_values": normalized[None, :]})[0][0]
            expected_frames = (len(audio) - _RECEPTIVE_FIELD) // _STEP + 1
            if logits.shape != (expected_frames, len(self.vocab)) or not np.isfinite(logits).all():
                raise NarrationError("caption_alignment_unavailable")
            safe = logits - logits.max(axis=1, keepdims=True)
            logp = safe - np.log(np.exp(safe).sum(axis=1, keepdims=True))
            return logp, round(len(audio) * 1000 / SAMPLE_RATE)
        except NarrationError:
            raise
        except AudioError:
            raise NarrationError("caption_alignment_audio") from None
        except Exception:  # noqa: BLE001 - decoder or runtime details do not leave this process.
            raise NarrationError("caption_alignment_unavailable") from None

    def align(
        self, text: str, logp: np.ndarray, duration: int, *, greedy_recovery: bool = True
    ) -> Alignment:
        words = _words(text)
        blank = self.vocab["<pad>"]
        observed = "".join(
            self.labels[label]
            for label, _ in groupby(logp.argmax(axis=1))
            if label != blank and len(self.labels[label]) == 1
        )
        reading, error = _best_reading(words, observed)
        if error > MAX_CHARACTER_ERROR:
            raise NarrationError("caption_alignment_mismatch")
        target = [self.vocab[char] for char in "|".join(word.replace(" ", "|") for word in reading)]
        path, states = _ctc_path(logp, target, blank)
        timings = _word_timings(logp, path, states, reading, duration)
        if greedy_recovery and any(interval is None for interval in timings):
            timings = _recover_exact_words(
                reading, _greedy_words(logp, self.labels, blank), timings, duration
            )
        return Alignment(words, timings)
