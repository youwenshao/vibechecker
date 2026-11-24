"""Measure the pinned SOV-Transcribe-1 MLX port on frozen development audio."""

from pathlib import Path

from vibechecker_media.asr import AsrError, Recognition, _samples
from vibechecker_media.audio import AudioChunk

from .asr_mlx_dev import Trial, main


class SovTranscribeMlx:
    supports_glossary = True

    def __init__(self, weights: Path, decoding: dict):
        from mlx_audio.stt import load

        self.model = load(weights.resolve(), strict=True)
        self.decoding = decoding

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        result = self.model.generate(_samples(chunk), hotwords=list(terms) or None, **self.decoding)
        if result.finish_reason != "stop" or not isinstance(result.text, str):
            raise AsrError("model_incomplete_output")
        return Recognition(result.text, ())


if __name__ == "__main__":
    main(
        Trial(
            candidate="sov-transcribe-1",
            configuration=Path("eval/asr/sov-mlx.json"),
            make_recognizer=SovTranscribeMlx,
            adapter=Path(__file__),
            memory_limit_bytes=18 * 1024**3,
        )
    )
