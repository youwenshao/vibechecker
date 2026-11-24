"""Measure NVIDIA's Nemotron 3.5 Transcribe NVFP4 checkpoint on M6."""

from pathlib import Path

from vibechecker_media.asr import AsrError, Recognition, _samples, _timed_word
from vibechecker_media.audio import AudioChunk

from .asr_mlx_dev import Trial, main


class NemotronMlx:
    supports_glossary = True

    def __init__(self, weights: Path, decoding: dict):
        from mlx_audio.stt import load

        self.model = load(weights.resolve(), strict=True)
        self.decoding = decoding

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        result = self.model.generate(_samples(chunk), hotwords=list(terms) or None, **self.decoding)
        if result.finish_reason != "stop" or not isinstance(result.text, str):
            raise AsrError("model_incomplete_output")
        words = []
        for item in result.segments or ():
            word = _timed_word(item.get("text"), item.get("start"), item.get("end"))
            if word is not None and 0 <= word.start_ms < word.end_ms:
                words.append(word)
        return Recognition(result.text, tuple(words))


if __name__ == "__main__":
    main(
        Trial(
            candidate="nemotron-3.5-transcribe",
            configuration=Path("eval/asr/nemotron-mlx.json"),
            make_recognizer=NemotronMlx,
            adapter=Path(__file__),
            memory_limit_bytes=24 * 1024**3,
        )
    )
