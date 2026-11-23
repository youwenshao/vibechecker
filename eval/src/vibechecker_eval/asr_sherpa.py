"""Local Cohere Transcribe configuration for the ASR bake-off."""

import json
from pathlib import Path

import numpy as np
from vibechecker_media.asr import AsrError, Recognition
from vibechecker_media.audio import SAMPLE_RATE, AudioChunk

from .registry import sha256

CONFIGURATION = Path("eval/asr/cohere-sherpa.json")


class CohereTranscribe:
    supports_glossary = False

    def __init__(self, model_dir: Path, artifact: str):
        try:
            if sha256(CONFIGURATION) != artifact:
                raise AsrError("unsupported_model_configuration")
            config = json.loads(CONFIGURATION.read_bytes())
            if any(sha256(model_dir / name) != digest for name, digest in config["files"].items()):
                raise AsrError("invalid_model_checkpoint")

            import sherpa_onnx

            if sherpa_onnx.__version__ != config["sherpa_onnx_version"]:
                raise AsrError("model_unavailable")
            self.model = sherpa_onnx.OfflineRecognizer.from_cohere_transcribe(
                encoder=str(model_dir / "encoder.int8.onnx"),
                decoder=str(model_dir / "decoder.int8.onnx"),
                tokens=str(model_dir / "tokens.txt"),
                **config["settings"],
            )
        except (ImportError, KeyError, OSError, RuntimeError, TypeError, ValueError):
            raise AsrError("model_unavailable") from None

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        if terms:
            raise AsrError("glossary_unsupported")
        try:
            stream = self.model.create_stream()
            samples = np.frombuffer(chunk.pcm, dtype="<i2").astype(np.float32) / 32768.0
            stream.accept_waveform(SAMPLE_RATE, samples)
            self.model.decode_stream(stream)
            text = stream.result.text
        except (OSError, RuntimeError, TypeError, ValueError):
            raise AsrError("model_failed") from None
        if not isinstance(text, str):
            raise AsrError("provider_response")
        return Recognition(text, ())
