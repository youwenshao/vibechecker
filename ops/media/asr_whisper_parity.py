"""Capture and compare RFC 007 Whisper large-v3 results on frozen audio."""

import argparse
import json
import os
import struct
import subprocess
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Literal

from vibechecker_eval.asr_data import (
    ACCENTS,
    Digest,
    OpaqueId,
    Prediction,
    Record,
    inventory,
    validate_splits,
)
from vibechecker_eval.asr_metrics import long_form, wer
from vibechecker_eval.registry import sha256 as file_digest
from vibechecker_media import asr, audio

from .asr_whisper_mlx_dev import CONFIGURATION, WhisperMlx

CT2_REVISION = "edaa852ec7e145841d8ffdb056a99866b5f0a478"
CT2_WEIGHTS = {
    "config.json": "a9306624f5ec14270a014b647e5c316b6e03a662c369758d1b90697a7b0655b9",
    "model.bin": "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1",
    "preprocessor_config.json": "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711",
    "tokenizer.json": "6d8cbd7cd0d8d5815e478dac67b85a26bbe77c1f5e0c6d76d1ce2abc0e5f21ca",
    "vocabulary.json": "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1",
}
CT2_RUNTIME = {"faster-whisper": "1.2.1", "ctranslate2": "4.9.1"}
MLX_RUNTIME = {
    "numpy": "2.5.5",
    "numba": "0.68.1",
    "scipy": "1.18.1",
    "tiktoken": "0.14.0",
    "webrtcvad-wheels": "2.0.14.post1",
}
Backend = Literal["metal", "cuda", "cpu"]
Split = Literal["dev", "test"]
BACKENDS = ("metal", "cuda", "cpu")
PRECISION = {"metal": "float16", "cuda": "float16", "cpu": "float32"}


class Unavailable(RuntimeError):
    """Environment error with a message safe for the evaluation console."""


class Capture(Record):
    protocol: Literal["RFC-007"] = "RFC-007"
    inventory_sha256: Digest
    code_sha256: Digest
    split: Split
    backend: Backend
    device: str
    precision: Literal["float16", "float32"]
    model_revision: str
    weights_sha256: dict[str, Digest]
    runtime: dict[str, str]
    decoder: str
    chunk_sha256: dict[OpaqueId, Digest]
    predictions: list[Prediction]


class WhisperCt2:
    supports_glossary = False

    def __init__(self, weights: Path):
        from faster_whisper import WhisperModel

        self.model = WhisperModel(
            str(weights.resolve()), device="cpu", compute_type="float32", local_files_only=True
        )
        if self.model.model.device != "cpu" or self.model.model.compute_type != "float32":
            raise Unavailable("CTranslate2 loaded a different device or precision.")

    def recognize(self, chunk: audio.AudioChunk, _terms: tuple[str, ...]) -> asr.Recognition:
        segments, _ = self.model.transcribe(
            asr._samples(chunk),
            language="en",
            task="transcribe",
            beam_size=1,
            temperature=[0.0],
            condition_on_previous_text=False,
            word_timestamps=True,
            vad_filter=False,
        )
        texts, words = [], []
        for segment in segments:
            texts.append(segment.text.strip())
            for entry in segment.words or ():
                word = asr._timed_word(entry.word.strip(), entry.start, entry.end)
                if word is not None:
                    words.append(word)
        return asr.Recognition(" ".join(texts), tuple(words))


class HashedRecognizer:
    supports_glossary = False

    def __init__(self, recognizer: asr.Recognizer):
        self.recognizer = recognizer
        self.digest = sha256()

    def recognize(self, chunk: audio.AudioChunk, terms: tuple[str, ...]) -> asr.Recognition:
        self.digest.update(struct.pack("!QQ", chunk.start_ms, len(chunk.pcm)))
        self.digest.update(chunk.pcm)
        return self.recognizer.recognize(chunk, terms)


def pinned(backend: Backend):
    if backend in {"metal", "cuda"}:
        spec = json.loads(CONFIGURATION.read_bytes())
        return spec["revision"], spec["weights_sha256"], {**spec["runtime"], **MLX_RUNTIME}
    return CT2_REVISION, CT2_WEIGHTS, CT2_RUNTIME


def code_digest() -> str:
    sources = (
        __file__,
        asr.__file__,
        audio.__file__,
        WhisperMlx.recognize.__code__.co_filename,
        inventory.__code__.co_filename,
        wer.__code__.co_filename,
    )
    digest = sha256()
    for source in sources:
        text = Path(source).read_text(encoding="utf8").encode("utf8")
        digest.update(sha256(text).digest())
    return digest.hexdigest()


def load_inventory(manifest: Path, expected_digest: str, split: Split):
    if file_digest(manifest) != expected_digest:
        raise ValueError("inventory differs from the declared digest")
    rows = inventory(manifest)
    groups = validate_splits(rows)
    selected = [row for row in rows if row.split == split]
    if not selected:
        raise ValueError("inventory has no recordings in the chosen split")
    return selected, groups


def capture(args, rows) -> Capture:
    code = code_digest()
    revision, weights, runtime_pins = pinned(args.backend)
    runtime = {
        name: version(name) for name in sorted(runtime_pins.keys() | {"numpy", "webrtcvad-wheels"})
    }
    if any(runtime[name] != value for name, value in runtime_pins.items()):
        raise ValueError("installed Whisper runtime differs from the pinned versions")
    os.environ["HF_HUB_OFFLINE"] = "1"
    device = "cpu" if args.backend == "cpu" else mlx_device(args.backend)
    if args.backend != "cpu" and (args.model_dir / "weights.safetensors").exists():
        raise ValueError("an alternate weights file would override the verified checkpoint")
    if any(file_digest(args.model_dir / name) != digest for name, digest in weights.items()):
        raise ValueError("Whisper weights differ from the pinned checkpoint")
    decoder = subprocess.run(
        ["ffmpeg", "-version"], capture_output=True, text=True, check=True, timeout=10
    ).stdout.splitlines()[0]

    paths = [(row, row.checked_audio(args.inventory.parent)) for row in rows]
    model = WhisperCt2(args.model_dir) if args.backend == "cpu" else WhisperMlx(args.model_dir)
    predictions, chunks = [], {}
    for row, path in paths:
        recognizer = HashedRecognizer(model)
        start = perf_counter()
        result = asr.recognize_recording(recognizer, path, vad=row.kind != "silence")
        predictions.append(
            Prediction(
                id=row.id,
                text=result.text,
                words=tuple(asdict(word) for word in result.words),
                seconds=perf_counter() - start,
            )
        )
        chunks[row.id] = recognizer.digest.hexdigest()
    if code != code_digest():
        raise ValueError("the evaluation sources changed during capture")
    return Capture(
        inventory_sha256=args.inventory_sha256,
        code_sha256=code,
        split=args.split,
        backend=args.backend,
        device=device,
        precision=PRECISION[args.backend],
        model_revision=revision,
        weights_sha256=weights,
        runtime=runtime,
        decoder=decoder,
        chunk_sha256=chunks,
        predictions=predictions,
    )


def mlx_device(backend: Literal["metal", "cuda"]) -> str:
    import mlx.core as mx

    accelerator = mx.metal if backend == "metal" else mx.cuda
    if not accelerator.is_available():
        raise Unavailable(f"No {backend} device is visible to MLX.")
    mx.set_default_device(mx.gpu)
    device = mx.device_info().get("device_name", "")
    if backend == "metal" and device != "Apple M6":
        raise Unavailable("The matched Metal capture requires an Apple M6.")
    return device or "CUDA GPU"


def predictions_for(run: Capture, rows, split: Split, digest: str):
    revision, weights, runtime_pins = pinned(run.backend)
    predictions = {(item.id, item.arm): item for item in run.predictions}
    if (
        run.inventory_sha256 != digest
        or run.split != split
        or run.code_sha256 != code_digest()
        or run.model_revision != revision
        or run.weights_sha256 != weights
        or run.precision != PRECISION[run.backend]
        or not run.device.strip()
        or (run.backend == "metal" and run.device != "Apple M6")
        or (run.backend == "cpu" and run.device != "cpu")
        or any(run.runtime.get(name) != value for name, value in runtime_pins.items())
    ):
        raise ValueError("capture does not match the frozen inventory or pinned backend")
    if (
        len(predictions) != len(run.predictions)
        or predictions.keys() != {(row.id, "plain") for row in rows}
        or run.chunk_sha256.keys() != {row.id for row in rows}
    ):
        raise ValueError("capture must cover every selected recording exactly once")
    return predictions


def gap(rows, left, right, groups, maximum_percent):
    lhs, rhs = wer(rows, left, groups), wer(rows, right, groups)
    words = lhs["words"]
    errors = abs(lhs["errors"] - rhs["errors"])
    return {
        "metal": lhs,
        "comparison": rhs,
        "absolute_gap": errors / words if words else None,
        "within_limit": 100 * errors <= maximum_percent * words if words else None,
    }


def timestamps(metrics):
    return {"nptel", "earnings21"} <= metrics.keys() and all(
        item["timed_fraction"] >= 0.95
        and item["anchor_accuracy"] >= 0.95
        and item["drift"] is not None
        and item["drift"] <= 0.05
        for item in metrics.values()
    )


def compare(metal: Capture, other: Capture, rows, groups, split: Split, digest: str) -> dict:
    if metal.backend != "metal" or other.backend not in {"cuda", "cpu"}:
        raise ValueError("expected Metal followed by CUDA or a CPU diagnostic")
    left = predictions_for(metal, rows, split, digest)
    right = predictions_for(other, rows, split, digest)
    if metal.chunk_sha256 != other.chunk_sha256:
        raise ValueError("backends did not receive identical PCM chunks and offsets")

    speech = [row for row in rows if row.kind != "silence"]
    pooled = gap(speech, left, right, groups, 1)
    accents = {
        accent: gap([row for row in speech if row.accent == accent], left, right, groups, 2)
        for accent in ACCENTS
    }
    sources = {
        source: gap([row for row in speech if row.source == source], left, right, groups, 2)
        for source in sorted({row.source for row in speech})
    }
    timing = {"metal": long_form(rows, left), other.backend: long_form(rows, right)}
    bounded = all(
        word.end_ms <= round(row.seconds * 1000)
        for predictions in (left, right)
        for row in rows
        for word in predictions[row.id, "plain"].words
    )
    gates = {
        "micro_gap": pooled["within_limit"] is True,
        "slice_gaps": all(
            value["within_limit"] is True for value in (*accents.values(), *sources.values())
        ),
        "timestamp_gates": bounded and all(timestamps(metrics) for metrics in timing.values()),
    }
    missing = []
    if other.backend != "cuda":
        missing.append("cuda_capture")
    if split != "test":
        missing.append("held_out_split")
    if any(
        value["metal"]["groups"] < 8 or value["metal"]["words"] < 2000 for value in accents.values()
    ):
        missing.append("held_out_accent_coverage")
    if any(not {"nptel", "earnings21"} <= metrics.keys() for metrics in timing.values()):
        missing.append("long_form_timestamp_references")
    return {
        "protocol": "RFC-007",
        "split": split,
        "inventory_sha256": digest,
        "code_sha256": metal.code_sha256,
        "backends": {
            run.backend: run.model_dump(exclude={"predictions", "chunk_sha256"})
            for run in (metal, other)
        },
        "recordings_with_matched_pcm": len(rows),
        "gates": gates,
        "missing_evidence": missing,
        "passed": not missing and all(gates.values()),
        "pooled": pooled,
        "accents": accents,
        "sources": sources,
        "long_form": timing,
        "recognition_seconds": {
            run.backend: sum(item.seconds for item in run.predictions) for run in (metal, other)
        },
    }


def private(path: Path) -> Path:
    path = path.resolve()
    if not path.is_relative_to(Path("eval/data").resolve()):
        raise ValueError("parity inputs and captures must be under ignored eval/data")
    return path


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("capture")
    run.add_argument("--backend", choices=BACKENDS, required=True)
    run.add_argument("--model-dir", type=Path, required=True)
    comparison = commands.add_parser("compare")
    comparison.add_argument("--metal", type=Path, required=True)
    comparison.add_argument("--other", type=Path, required=True)
    for command in (run, comparison):
        command.add_argument("--inventory", type=Path, required=True)
        command.add_argument("--inventory-sha256", required=True)
        command.add_argument("--split", choices=("dev", "test"), required=True)
        command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        args.inventory = private(args.inventory)
        output = private(args.output)
        if output.exists():
            raise ValueError("choose a fresh output")
        rows, groups = load_inventory(args.inventory, args.inventory_sha256, args.split)
        if args.command == "capture":
            payload = capture(args, rows).model_dump_json(indent=2)
        else:
            metal_path, other_path = private(args.metal), private(args.other)
            metal = Capture.model_validate_json(metal_path.read_bytes())
            other = Capture.model_validate_json(other_path.read_bytes())
            report = compare(metal, other, rows, groups, args.split, args.inventory_sha256)
            report["capture_sha256"] = {
                "metal": file_digest(metal_path),
                other.backend: file_digest(other_path),
            }
            payload = json.dumps(report, indent=2, allow_nan=False)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf8", newline="\n") as stream:
            stream.write(payload + "\n")
    except Unavailable as error:
        parser.exit(2, f"Missing evidence. {error}\n")
    except (
        asr.AsrError,
        audio.AudioError,
        ImportError,
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    ):
        parser.exit(1, "Could not validate or complete the Whisper parity run.\n")


if __name__ == "__main__":
    main()
