from __future__ import annotations

import io
import subprocess
import wave
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import webrtcvad

SAMPLE_RATE = 16_000
FRAME_MS = 20
FRAME_BYTES = SAMPLE_RATE * FRAME_MS // 1000 * 2
PADDING_FRAMES = 15
MAX_FRAMES = 30_000 // FRAME_MS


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


def _frames(path: Path) -> Iterator[bytes]:
    try:
        process = subprocess.Popen(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-format_whitelist",
                "wav,ogg,matroska,webm,mov,mp3,flac,aac",
                "-i",
                str(path.resolve()),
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
            stdin=subprocess.DEVNULL,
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


def audio_chunks(path: Path, *, vad: bool = True) -> Iterator[AudioChunk]:
    """Yield bounded chunks with offsets in the original decoded timeline."""
    detector = webrtcvad.Vad(2)
    pending: deque[bytes] = deque(maxlen=PADDING_FRAMES)
    active: list[bytes] = []
    start = silent = 0
    frames = _frames(path)
    try:
        for index, frame in enumerate(frames):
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
            if len(active) == MAX_FRAMES or silent == PADDING_FRAMES:
                yield AudioChunk(start, b"".join(active))
                active.clear()
        if active:
            yield AudioChunk(start, b"".join(active))
    finally:
        frames.close()
