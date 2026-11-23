"""Local Canary-Qwen configuration for the ASR bake-off."""

import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
from vibechecker_media.asr import AsrError, Recognition
from vibechecker_media.audio import AudioChunk

from .registry import sha256

CONFIGURATION = Path("eval/asr/canary-transcribe-cpp.json")


class CanaryQwen:
    supports_glossary = False

    def __init__(self, model_dir: Path, artifact: str):
        try:
            if sha256(CONFIGURATION) != artifact:
                raise AsrError("unsupported_model_configuration")
            config = json.loads(CONFIGURATION.read_bytes())
            weights = model_dir / config["weights"]
            if sha256(weights) != config["weights_sha256"]:
                raise AsrError("invalid_model_checkpoint")

            import transcribe_cpp

            if (
                version("transcribe-cpp") != config["runtime_version"]
                or transcribe_cpp.native_version() != config["runtime_version"]
                or transcribe_cpp.native_commit() != config["native_commit"]
            ):
                raise AsrError("model_unavailable")
            transcribe_cpp.set_log_callback(None)
            self.model = transcribe_cpp.Model(weights, backend=config["backend"])
            self.session = self.model.session(n_threads=config["threads"])
            self.decode = config["decode"]
        except (ImportError, KeyError, OSError, RuntimeError, TypeError, ValueError):
            raise AsrError("model_unavailable") from None

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        if terms:
            raise AsrError("glossary_unsupported")
        try:
            samples = np.frombuffer(chunk.pcm, dtype="<i2").astype(np.float32) / 32768.0
            text = self.session.run(samples, **self.decode).text
        except (OSError, RuntimeError, TypeError, ValueError):
            raise AsrError("model_failed") from None
        if not isinstance(text, str):
            raise AsrError("provider_response")
        return Recognition(text, ())
