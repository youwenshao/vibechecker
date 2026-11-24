from __future__ import annotations

import io
import json
import subprocess
import wave
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import webrtcvad

SAMPLE_RATE = 16_000
FRAME_MS = 20
FRAME_BYTES = SAMPLE_RATE * FRAME_MS // 1000 * 2
PADDING_FRAMES = 15
MAX_FRAMES = 30_000 // FRAME_MS
AudioSource = Path | BinaryIO


class AudioError(Exception):
    """An audio failure that is safe to surface without decoder diagnostics."""


@dataclass(frozen=True, repr=False)
class AudioChunk:
    start_ms: int
    pcm: bytes

    @property
    def duration_ms(self) -> int:
        return len(self.pcm) * 1000 // (SAMPLE_RATE * 2)

    def wav(self) -> bytes:
        output = io.BytesIO()
        with wave.open(output, "wb") as stream:
            stream.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            stream.writeframes(self.pcm)
        return output.getvalue()


def _frames(source: AudioSource) -> Iterator[bytes]:
    if isinstance(source, Path):
        inputs = [
            "-protocol_whitelist",
            "file,pipe",
            "-format_whitelist",
            "wav,ogg,matroska,webm,mov,mp3,flac,aac",
            "-i",
            str(source.resolve()),
        ]
        stdin = subprocess.DEVNULL
    else:
        source.seek(0)
        inputs = ["-xerror", "-protocol_whitelist", "pipe", "-f", "ogg", "-i", "pipe:0"]
        stdin = source
    try:
        process = subprocess.Popen(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                *inputs,
                "-map",
                "0:a:0",
                "-ac",
                "1",
                "-ar",
                str(SAMPLE_RATE),
                "-f",
                "s16le",
                "pipe:1",
            ],
            stdin=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        raise AudioError("decoder_unavailable") from None
    try:
        assert process.stdout is not None
        found_audio = False
        while frame := process.stdout.read(FRAME_BYTES):
            found_audio = True
            yield frame
        if process.wait() or not found_audio:
            raise AudioError("invalid_audio")
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        if process.stdout is not None:
            process.stdout.close()


def verify_lecture(source: BinaryIO, reserved_seconds: int, checkpoint: Callable[[], None]) -> int:
    """Decode before contacting providers so quota covers the actual upload."""
    source.seek(0)
    try:
        metadata = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "pipe",
                "-f",
                "ogg",
                "-show_entries",
                "stream=codec_name,codec_type,channels",
                "-of",
                "json",
                "pipe:0",
            ],
            stdin=source,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=15,
        )
        streams = json.loads(metadata.stdout).get("streams")
    except OSError:
        raise AudioError("decoder_unavailable") from None
    except (subprocess.SubprocessError, ValueError, AttributeError):
        raise AudioError("invalid_audio") from None
    if streams != [{"codec_name": "opus", "codec_type": "audio", "channels": 1}]:
        raise AudioError("invalid_audio")
    limit = min(reserved_seconds, 10_800) * SAMPLE_RATE * 2
    pcm_bytes = 0
    frames = _frames(source)
    try:
        for index, frame in enumerate(frames):
            if index % 250 == 0:
                checkpoint()
            pcm_bytes += len(frame)
            if pcm_bytes > limit:
                raise AudioError("invalid_duration")
    finally:
        frames.close()
    return (pcm_bytes * 1000 + SAMPLE_RATE * 2 - 1) // (SAMPLE_RATE * 2)


def audio_chunks(
    source: AudioSource,
    *,
    vad: bool = True,
    checkpoint: Callable[[], None] | None = None,
    trailing_silence_ms: int = PADDING_FRAMES * FRAME_MS,
) -> Iterator[AudioChunk]:
    """Yield bounded chunks with offsets in the original decoded timeline."""
    if (
        not FRAME_MS <= trailing_silence_ms <= MAX_FRAMES * FRAME_MS
        or trailing_silence_ms % FRAME_MS
    ):
        raise ValueError("trailing silence must be a whole number of audio frames within a chunk")
    trailing_frames = trailing_silence_ms // FRAME_MS
    detector = webrtcvad.Vad(2)
    pending: deque[bytes] = deque(maxlen=PADDING_FRAMES)
    active: list[bytes] = []
    start = silent = 0
    frames = _frames(source)
    try:
        for index, frame in enumerate(frames):
            if checkpoint is not None and index % 250 == 0:
                checkpoint()
            voice = not vad or detector.is_speech(frame.ljust(FRAME_BYTES, b"\0"), SAMPLE_RATE)
            if not active:
                pending.append(frame)
                if not voice:
                    continue
                start = (index + 1 - len(pending)) * FRAME_MS
                active.extend(pending)
                pending.clear()
                silent = 0
            else:
                active.append(frame)
                silent = 0 if voice else silent + 1
            if len(active) == MAX_FRAMES or silent == trailing_frames:
                yield AudioChunk(start, b"".join(active))
                active.clear()
        if active:
            yield AudioChunk(start, b"".join(active))
    finally:
        frames.close()
