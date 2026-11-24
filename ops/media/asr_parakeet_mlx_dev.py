"""Measure the Parakeet v2 MLX port on the frozen speech development inputs."""

import argparse
import json
import os
import subprocess
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from vibechecker_eval.registry import sha256
from vibechecker_media.asr import Recognition, _parakeet_words, _samples, recognize_recording
from vibechecker_media.audio import AudioError, audio_chunks

from .asr_whisper_mlx_dev import apptek, court
from .asr_whisper_parity import private

REVISION = "8ae155301e23d820d82aa60d24817c900e69e487"
WEIGHTS = {
    "config.json": "9bd323e60afe2615c983a5d9fc3a2c0470df2a03edf90c0f861bd59509d07264",
    "model.safetensors": "b958c37a6baa6874a279108755c8f2818e27bf647d72d54800a234a421341dfe",
    "tokenizer.model": "5a3a82c48998709f9bc9f5db2924d99a899d20bf82550ca52272da7c7557b0a0",
}
RUNTIME = {
    "parakeet-mlx": "0.7.0",
    "mlx": "0.32.4",
    "numpy": "2.5.5",
    "webrtcvad-wheels": "2.0.14.post1",
}
FIXTURES = {
    "apptek_dev_sha256": "a957f8087c4170ca6a2859e7c5068be690a3025b2f4c0f282ef2e89ddffa6ad3",
    "court_opus_sha256": "88b199d0c902362498f9ec614ed9b530dbd186130b1552085e1eaa2a41146c10",
}


class ParakeetMlx:
    supports_glossary = False

    def __init__(self, weights: Path):
        import mlx.core as mx
        from parakeet_mlx import DecodingConfig, Greedy, from_pretrained
        from parakeet_mlx.audio import get_logmel

        self.model = from_pretrained(str(weights.resolve()), dtype=mx.float32)
        self.to_array = mx.array
        self.get_logmel = get_logmel
        self.decoding_config = DecodingConfig(decoding=Greedy())

    def recognize(self, chunk, _terms) -> Recognition:
        samples = self.to_array(_samples(chunk))
        mel = self.get_logmel(samples, self.model.preprocessor_config)
        (result,) = self.model.generate(mel, decoding_config=self.decoding_config)
        words = _parakeet_words(
            result.text,
            [token.text for token in result.tokens],
            [token.start for token in result.tokens],
            chunk.duration_ms,
        )
        return Recognition(result.text, words)


def run(model_dir: Path, fixture: Path, *, continuous: bool) -> dict:
    if any(version(name) != expected for name, expected in RUNTIME.items()):
        raise ValueError("installed Parakeet runtime differs from the pinned versions")
    if any(sha256(model_dir / name) != expected for name, expected in WEIGHTS.items()):
        raise ValueError("Parakeet weights differ from the pinned checkpoint")
    os.environ["HF_HUB_OFFLINE"] = "1"
    decoder = subprocess.run(
        ["ffmpeg", "-version"], capture_output=True, text=True, check=True, timeout=10
    ).stdout.splitlines()[0]

    import mlx.core as mx

    if not mx.metal.is_available():
        raise ValueError("Metal is unavailable")
    mx.set_default_device(mx.gpu)
    device = mx.device_info()["device_name"]
    if device != "Apple M6":
        raise ValueError("development measurement requires an Apple M6")
    start = perf_counter()
    provider = ParakeetMlx(model_dir)
    ready = perf_counter()
    measure = court if continuous else apptek
    metrics = measure(provider, fixture, FIXTURES)
    return {
        "protocol": "RFC-007",
        "split": "dev",
        "model": "mlx-community/parakeet-tdt-0.6b-v2",
        "revision": REVISION,
        "weights_sha256": WEIGHTS,
        "runtime": RUNTIME,
        "source_sha256": {
            "adapter": sha256(Path(__file__)),
            "fixtures": sha256(Path(apptek.__code__.co_filename)),
            "recognizer": sha256(Path(recognize_recording.__code__.co_filename)),
            "audio": sha256(Path(audio_chunks.__code__.co_filename)),
        },
        "decoder": decoder,
        "device": device,
        "precision": "float32",
        "decoding": "greedy",
        "runtime_setup_seconds": ready - start,
        "wall_seconds": perf_counter() - start,
        "measurements": metrics,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    fixture = parser.add_mutually_exclusive_group(required=True)
    fixture.add_argument("--apptek-inventory", type=Path)
    fixture.add_argument("--court-opus", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        output = private(args.output)
        if output.exists():
            raise ValueError("choose a fresh output")
        report = run(
            args.model_dir,
            private(args.court_opus or args.apptek_inventory),
            continuous=args.court_opus is not None,
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf8", newline="\n") as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write("\n")
    except (AudioError, ImportError, OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        parser.exit(1, "Could not validate or complete local Parakeet MLX inference.\n")


if __name__ == "__main__":
    main()
