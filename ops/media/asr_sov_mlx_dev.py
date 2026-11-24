"""Measure the pinned SOV-Transcribe-1 MLX port on frozen development audio."""

import argparse
import json
import os
import subprocess
from hashlib import sha256 as hash_bytes
from importlib.metadata import distribution, version
from pathlib import Path
from time import perf_counter

from vibechecker_eval.asr_data import Candidate, Prediction
from vibechecker_eval.asr_metrics import score
from vibechecker_eval.registry import sha256
from vibechecker_media.asr import AsrError, Recognition, _samples, recognize_recording
from vibechecker_media.audio import AudioError, audio_chunks

from .asr_whisper_parity import load_inventory, private

CONFIG = Path("eval/asr/sov-mlx.json")
CANDIDATE = "sov-transcribe-1"
MEMORY_LIMIT = 18 * 1024**3
CACHE_LIMIT = 512 * 1024**2


class SovTranscribeMlx:
    supports_glossary = True

    def __init__(self, weights: Path, decoding: dict):
        from mlx_audio.stt import load

        self.model = load(weights.resolve(), strict=True)
        self.decoding = decoding

    def recognize(self, chunk, terms: tuple[str, ...]) -> Recognition:
        result = self.model.generate(_samples(chunk), hotwords=list(terms) or None, **self.decoding)
        if result.finish_reason != "stop" or not isinstance(result.text, str):
            raise AsrError("model_incomplete_output")
        return Recognition(result.text, ())


def _runtime(spec: dict) -> dict:
    installed = {name: version(name) for name in spec["runtime"]}
    if any(installed[name] != value for name, value in spec["runtime"].items()):
        raise ValueError("installed SOV runtime differs from the pinned versions")
    package = distribution("mlx-audio")
    sources = sorted(
        item
        for item in package.files or ()
        if item.parts[0] == "mlx_audio" and item.suffix == ".py"
    )
    digest = hash_bytes()
    for item in sources:
        digest.update(item.as_posix().encode("utf8") + b"\0")
        digest.update(bytes.fromhex(sha256(Path(package.locate_file(item)))))
    if digest.hexdigest() != spec["runtime_source"]["python_tree_sha256"]:
        raise ValueError("installed MLX Audio source differs from the pinned revision")
    return installed


def _verify_weights(model_dir: Path, expected: dict):
    assets = {
        item.name
        for item in model_dir.iterdir()
        if item.suffix in {".json", ".jinja", ".safetensors"}
    }
    if assets != expected.keys() or any(
        sha256(model_dir / name) != digest for name, digest in expected.items()
    ):
        raise ValueError("local SOV files differ from the pinned checkpoint")


def _predict(provider, checked, predictions_file):
    predictions = {}
    with predictions_file.open("x", encoding="utf8", newline="\n") as stream:
        for index, (row, path) in enumerate(checked, start=1):
            arms = [("plain", ())]
            if row.terms:
                arms.append(("glossary", row.terms))
            for arm, terms in arms:
                started = perf_counter()
                result = recognize_recording(provider, path, terms)
                prediction = Prediction(
                    id=row.id, arm=arm, text=result.text, seconds=perf_counter() - started
                )
                predictions[row.id, arm] = prediction
                stream.write(prediction.model_dump_json() + "\n")
                stream.flush()
            print(f"Completed {index}/{len(checked)} recordings", flush=True)
    return predictions


def run(args, output: Path) -> dict:
    import mlx.core as mx

    spec = json.loads(CONFIG.read_bytes())
    manifest = private(args.inventory)
    digest = spec["inventories"][args.suite]
    rows, groups = load_inventory(manifest, digest, "dev")
    checked = [(row, row.checked_audio(manifest.parent)) for row in rows]
    if output.exists():
        raise ValueError("choose a fresh output directory")
    _verify_weights(args.model_dir, spec["weights_sha256"])
    os.environ["HF_HUB_OFFLINE"] = "1"
    runtime = _runtime(spec)
    if not mx.metal.is_available():
        raise ValueError("Metal is unavailable")
    device = mx.device_info()
    if device["device_name"] != "Apple M6":
        raise ValueError("this development trial requires M6 Metal")
    mx.set_default_device(mx.gpu)
    mx.set_memory_limit(MEMORY_LIMIT)
    mx.set_cache_limit(CACHE_LIMIT)
    mx.reset_peak_memory()
    decoder = subprocess.run(
        ["ffmpeg", "-version"], capture_output=True, text=True, check=True, timeout=10
    ).stdout.splitlines()[0]

    output.mkdir(parents=True, exist_ok=False)
    configuration = {
        "protocol": "RFC-007",
        "candidate": CANDIDATE,
        "configuration_sha256": sha256(CONFIG),
        "source_sha256": {
            "runner": sha256(Path(__file__)),
            "recognition": sha256(Path(recognize_recording.__code__.co_filename)),
            "decoder": sha256(Path(audio_chunks.__code__.co_filename)),
        },
        "runtime": runtime,
        "decoder": decoder,
        "device": device["device_name"],
        "device_memory_bytes": device["memory_size"],
        "memory_limit_bytes": MEMORY_LIMIT,
        "cache_limit_bytes": CACHE_LIMIT,
        "native_word_timestamps": spec["word_timestamps"],
    }
    runtime_path = output / "runtime.json"
    _write_json(runtime_path, configuration)
    started = perf_counter()
    model = SovTranscribeMlx(args.model_dir, spec["decoding"])
    ready = perf_counter()
    predictions_path = output / "predictions.jsonl"
    predictions = _predict(model, checked, predictions_path)
    finished = perf_counter()
    candidate = Candidate(
        id=CANDIDATE,
        artifact=sha256(runtime_path),
        domain="local-mlx",
        glossary=True,
        inventory_sha256=digest,
        predictions_file=sha256(predictions_path),
    )
    _write_json(output / "candidate.json", candidate.model_dump(mode="json"))
    return {
        **configuration,
        "split": "dev",
        "suite": args.suite,
        "inventory_sha256": digest,
        "model_revision": spec["revision"],
        "model_init_seconds": ready - started,
        "wall_seconds": finished - started,
        "peak_mlx_bytes": mx.get_peak_memory(),
        "audio_seconds": sum(row.seconds * (1 + bool(row.terms)) for row in rows),
        "score": score(candidate, rows, predictions, groups),
    }


def _write_json(path: Path, data: dict) -> None:
    with path.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("apptek", "glossary"), required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        output = private(args.output)
        _write_json(output / "report.json", run(args, output))
    except (
        AsrError,
        AudioError,
        ImportError,
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    ):
        parser.exit(1, "Could not validate or complete local SOV-Transcribe inference.\n")


if __name__ == "__main__":
    main()
