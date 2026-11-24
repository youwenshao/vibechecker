"""TTS adapters with native character timing and approved stock voices."""

from __future__ import annotations

import base64
import binascii
import json
import logging
import unicodedata
from dataclasses import dataclass
from time import perf_counter
from typing import Literal

import httpx

from .study_video import Caption

ELEVENLABS_GEORGE = "JBFqnCBsd6RMkjVDRZzb"
ELEVEN_V4_TURBO = "eleven_v4_turbo"
ElevenModel = Literal["eleven_v4", "eleven_v4_turbo", "eleven_flash_v2_5"]
_TURBO_URL = (
    "wss://api.elevenlabs.io/v1/text-to-dialogue/stream-input"
    "?model_id=eleven_v4_turbo&output_format=mp3_44100_128&sync_alignment=true"
)
# Keep transport logging outside application log configuration so it cannot expose frames.
_TURBO_LOGGER = logging.Logger("vibechecker.narration.websocket", logging.CRITICAL + 1)  # noqa: LOG001


class NarrationError(Exception):
    """Fixed provider or alignment failure without audio, text or URLs."""

    def __init__(self, code: str, character_credits: int | None = None):
        super().__init__(code)
        self.character_credits = character_credits


@dataclass(frozen=True, repr=False)
class TimedSpeech:
    audio: bytes
    captions: tuple[Caption, ...]
    character_credits: int | None
    format: Literal["mp3", "wav"] = "mp3"
    span_timings: tuple[tuple[int, int] | None, ...] = ()

    @property
    def mp3(self) -> bytes:
        if self.format != "mp3":
            raise AttributeError("the narration is not MP3 audio")
        return self.audio


@dataclass(frozen=True, repr=False)
class NativeSpeech:
    mp3: bytes
    alignment: dict | None
    character_credits: int | None
    revision: str | None
    first_audio_seconds: float | None = None


def turbo_alignment(frames: list) -> dict:
    """Translate chunk-relative millisecond timing into one character timeline."""
    characters, begins, ends = [], [], []
    offset = 0
    for frame in frames:
        chars = frame["chars"]
        if not isinstance(chars, list):
            raise TypeError
        frame_length = 0
        for char, start, duration in zip(
            chars, frame["char_start_times_ms"], frame["char_durations_ms"], strict=True
        ):
            if type(start) is not int or type(duration) is not int or min(start, duration) < 0:
                raise ValueError
            characters.append(char)
            begins.append((offset + start) / 1000)
            ends.append((offset + start + duration) / 1000)
            frame_length = max(frame_length, start + duration)
        offset += frame_length
    return {
        "characters": characters,
        "character_start_times_seconds": begins,
        "character_end_times_seconds": ends,
    }


def _display_columns(character: str) -> int:
    return 2 if unicodedata.east_asian_width(character) in {"F", "W"} else 1


def _caption_break(text: str, start: int, wide: bool = False) -> int:
    # Fullwidth characters make a space-free cue harder for the ASS renderer to wrap.
    limit = 40 if wide else 54
    last_break, last_clause, columns = start, start, 0
    for index in range(start, len(text)):
        char = text[index]
        width = _display_columns(char)
        columns += width
        if columns > limit:
            if last_clause > start:
                return last_clause
            return last_break if last_break > start else index
        if char.isspace() or width > 1:
            last_break = index + 1
        if wide and columns >= 14 and char in "，、；：":
            last_clause = index + 1
        sentence_end = char in "。！？" or (
            char in ".!?" and (index + 1 == len(text) or text[index + 1].isspace())
        )
        if columns >= 22 and sentence_end:
            return index + 1
    return len(text)


def character_timeline(text: str, alignment: dict | None) -> tuple[list[float], list[float]]:
    try:
        if alignment is None:
            raise ValueError
        characters = alignment["characters"]
        starts = alignment["character_start_times_seconds"]
        ends = alignment["character_end_times_seconds"]
        if (
            not isinstance(characters, list)
            or len(characters) != len(text)
            or "".join(characters) != text
            or len(characters) != len(starts)
            or len(characters) != len(ends)
        ):
            raise ValueError
        previous_start = previous_end = 0.0
        for start, end in zip(starts, ends, strict=True):
            if (
                type(start) not in (float, int)
                or type(end) not in (float, int)
                or not previous_start <= start <= end <= 90.1
                or end < previous_end
            ):
                raise ValueError
            previous_start, previous_end = start, end
    except (KeyError, TypeError, ValueError):
        raise NarrationError("caption_timing_unavailable") from None
    return starts, ends


def character_captions(text: str, alignment: dict | None) -> tuple[Caption, ...]:
    starts, ends = character_timeline(text, alignment)
    captions: list[Caption] = []
    wide = any(_display_columns(character) > 1 for character in text)
    first = 0
    while first < len(text):
        stop = _caption_break(text, first, wide)
        content = text[first:stop]
        body = content.strip()
        if body:
            head = first + len(content) - len(content.lstrip())
            tail = first + len(content.rstrip()) - 1
            start_ms = max(round(starts[head] * 1000), captions[-1].end_ms if captions else 0)
            end_ms = round(ends[tail] * 1000)
            trailing_punctuation = (
                wide
                and bool(captions)
                and all(
                    character.isspace() or unicodedata.category(character).startswith("P")
                    for character in body
                )
            )
            if end_ms - start_ms >= 20 and not trailing_punctuation:
                captions.append(Caption(start_ms, end_ms, body))
            elif captions:
                previous = captions[-1]
                separator = "" if trailing_punctuation else " "
                captions[-1] = Caption(
                    previous.start_ms,
                    max(previous.end_ms, end_ms),
                    previous.text + separator + body,
                )
            else:
                raise NarrationError("caption_timing_unavailable")
        first = stop
    if not captions:
        raise NarrationError("caption_timing_unavailable")
    return tuple(captions)


class ElevenLabsNarration:
    def __init__(self, client: httpx.Client, key: str, model: ElevenModel):
        if model not in {"eleven_v4", ELEVEN_V4_TURBO, "eleven_flash_v2_5"}:
            raise NarrationError("model_unavailable")
        self.client, self.key, self.model = client, key, model

    def synthesize(self, text: str, *, locale: Literal["en", "zh-HK"]) -> TimedSpeech:
        text = text.strip()
        speech = self.request_speech(text, locale=locale)
        try:
            captions = character_captions(text, speech.alignment)
        except NarrationError:
            raise NarrationError("caption_timing_unavailable", speech.character_credits) from None
        return TimedSpeech(speech.mp3, captions, speech.character_credits)

    def request_speech(self, text: str, *, locale: Literal["en", "zh-HK"]) -> NativeSpeech:
        """Return decoded audio and provider timings for measurement and caption parsing."""
        text = text.strip()
        if not text or len(text) > 280:
            raise NarrationError("invalid_narration")
        if locale != "en" and (locale != "zh-HK" or self.model != "eleven_v4"):
            raise NarrationError("language_unavailable")
        if self.model == ELEVEN_V4_TURBO:
            return self._request_turbo(text)
        language = "en" if locale == "en" else "yue"
        if self.model == "eleven_v4":
            url = "https://api.elevenlabs.io/v1/text-to-dialogue/with-timestamps"
            request = {"inputs": [{"text": text, "voice_id": ELEVENLABS_GEORGE}]}
        else:
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_GEORGE}/with-timestamps"
            request = {"text": text}
        try:
            response = self.client.post(
                url,
                params={"output_format": "mp3_44100_128"},
                follow_redirects=False,
                headers={"xi-api-key": self.key},
                json={"model_id": self.model, "language_code": language, **request},
            )
            response.raise_for_status()
        except httpx.HTTPError:
            raise NarrationError("narration_provider_unavailable") from None
        cost = response.headers.get("character-cost", "")
        credits = int(cost) if cost.isascii() and cost.isdigit() and len(cost) <= 6 else None
        try:
            data = response.json()
            encoded = data["audio_base64"]
            if not isinstance(encoded, str) or len(encoded) > 2_000_000:
                raise ValueError
            mp3 = base64.b64decode(encoded, validate=True)
            if not mp3:
                raise ValueError
        except (binascii.Error, KeyError, TypeError, ValueError):
            raise NarrationError("narration_provider_response", credits) from None
        alignment = data.get("alignment")
        return NativeSpeech(
            mp3,
            alignment if isinstance(alignment, dict) else None,
            credits,
            response.headers.get("x-model-version"),
        )

    def _request_turbo(self, text: str) -> NativeSpeech:
        from websockets.exceptions import WebSocketException
        from websockets.sync.client import connect

        started = perf_counter()
        first_audio = None
        mp3 = bytearray()
        frames = []
        response_size = 0
        try:
            with connect(
                _TURBO_URL,
                additional_headers={"xi-api-key": self.key},
                open_timeout=8,
                close_timeout=2,
                max_size=4_000_000,
                proxy=None,
                logger=_TURBO_LOGGER,
            ) as socket:
                socket.send(json.dumps({"voices": [ELEVENLABS_GEORGE]}))
                socket.send(json.dumps({"inputs": [{"text": text, "voice_id": ELEVENLABS_GEORGE}]}))
                socket.send('{"close_socket":true}')
                revision = socket.response.headers.get("x-model-version")
                for _ in range(256):
                    remaining = 40 - (perf_counter() - started)
                    if remaining <= 0:
                        break
                    payload = socket.recv(timeout=remaining)
                    response_size += len(payload)
                    if response_size > 4_000_000:
                        break
                    message = json.loads(payload)
                    if not isinstance(message, dict) or message.get("error"):
                        break
                    if encoded := message.get("audio"):
                        if first_audio is None:
                            first_audio = perf_counter() - started
                        mp3.extend(base64.b64decode(encoded, validate=True))
                        if len(mp3) > 2_000_000:
                            break
                    if frame := message.get("alignment"):
                        frames.append(frame)
                    if message.get("is_final") is not True:
                        continue
                    if not mp3:
                        break
                    try:
                        alignment = turbo_alignment(frames) if frames else None
                    except (KeyError, TypeError, ValueError, OverflowError):
                        alignment = None
                    return NativeSpeech(bytes(mp3), alignment, None, revision, first_audio)
        except (WebSocketException, OSError, TypeError, ValueError):
            pass
        raise NarrationError("narration_provider_unavailable") from None
