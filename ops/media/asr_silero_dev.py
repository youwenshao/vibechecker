"""Replay the local lecture path with the pinned Silero VAD for development only."""

import argparse
import json
from functools import partial
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

import numpy as np
import onnxruntime as ort
from vibechecker_eval.registry import sha256
from vibechecker_media import asr, audio
from vibechecker_media.asr import AsrError

from ops.media.asr_long_dev import run

REVISION = "60b7ffa243625ebdc1070275a29f18c87843786a"
MODEL_SHA256 = "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3"
WINDOW_SAMPLES = 512
CONTEXT_SAMPLES = 64
SPEECH_THRESHOLD = 0.5
NON_SPEECH_THRESHOLD = 0.35


class SileroDetector:
    """Adapt the model's 32 ms windows to the worker's 20 ms PCM frames."""

    def __init__(self, session: ort.InferenceSession):
        self.session = session
        self.state = np.zeros((2, 1, 128), dtype=np.float32)
        self.context = np.zeros(CONTEXT_SAMPLES, dtype=np.float32)
        self.pending = np.empty(0, dtype=np.float32)
        self.sample_rate = np.array(audio.SAMPLE_RATE, dtype=np.int64)
        self.active = False

    def is_speech(self, frame: bytes, sample_rate: int) -> bool:
        if sample_rate != audio.SAMPLE_RATE or len(frame) != audio.FRAME_BYTES:
            raise ValueError("expected a 20 ms frame of mono 16 kHz PCM")
        samples = np.frombuffer(frame, dtype="<i2").astype(np.float32) / 32768
        self.pending = np.concatenate((self.pending, samples))
        if len(self.pending) >= WINDOW_SAMPLES:
            window = np.concatenate((self.context, self.pending[:WINDOW_SAMPLES]))
            self.pending = self.pending[WINDOW_SAMPLES:]
            self.context = window[-CONTEXT_SAMPLES:]
            probability, self.state = self.session.run(
                None, {"input": window[None, :], "state": self.state, "sr": self.sample_rate}
            )
            threshold = NON_SPEECH_THRESHOLD if self.active else SPEECH_THRESHOLD
            self.active = float(probability[0, 0]) >= threshold
        return self.active


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("parakeet", type=Path)
    parser.add_argument("silero", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reserved-seconds", required=True, type=int)
    parser.add_argument("--trailing-silence-ms", type=int, choices=(300, 600), default=300)
    args = parser.parse_args()
    private_root = Path("eval/data").resolve()
    if not args.audio.resolve().is_relative_to(private_root):
        parser.error("lecture fixtures belong under ignored eval/data")
    try:
        if sha256(args.silero) != MODEL_SHA256:
            raise ValueError("unexpected Silero model digest")

        def detector(_mode: int) -> SileroDetector:
            options = ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            session = ort.InferenceSession(
                str(args.silero), sess_options=options, providers=["CPUExecutionProvider"]
            )
            return SileroDetector(session)

        chunker = partial(audio.audio_chunks, trailing_silence_ms=args.trailing_silence_ms)
        with (
            patch.object(audio.webrtcvad, "Vad", side_effect=detector),
            patch.object(asr, "audio_chunks", chunker),
        ):
            run(
                args.audio,
                args.parakeet,
                args.output,
                reserved_seconds=args.reserved_seconds,
                threads=2,
                vad=True,
            )
        profile = {
            "model_revision": REVISION,
            "model_sha256": MODEL_SHA256,
            "onnxruntime": version("onnxruntime"),
            "detector_threads": 1,
            "window_samples": WINDOW_SAMPLES,
            "context_samples": CONTEXT_SAMPLES,
            "speech_threshold": SPEECH_THRESHOLD,
            "non_speech_threshold": NON_SPEECH_THRESHOLD,
            "pre_roll_ms": audio.PADDING_FRAMES * audio.FRAME_MS,
            "trailing_silence_ms": args.trailing_silence_ms,
            "audio_module_sha256": sha256(Path(audio.__file__)),
        }
        (args.output / "vad-profile.json").write_text(
            json.dumps(profile, indent=2) + "\n", encoding="utf-8"
        )
    except (AsrError, audio.AudioError, OSError, RuntimeError, ValueError):
        parser.exit(1, "The local Silero development replay failed.\n")


if __name__ == "__main__":
    main()
