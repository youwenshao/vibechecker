"""Measure offline Qwen3 word timing coverage on the frozen synthetic glossary comparison."""

import argparse
import json
import os
import wave
from collections import Counter
from difflib import SequenceMatcher
from hashlib import file_digest
from importlib.metadata import version
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

from vibechecker_media.text import normalized_words

PINS = Path("eval/asr/qwen3-forced-aligner.json")
PACKAGES = {
    "qwen-asr": "0.0.6",
    "torch": "2.9.1+cpu",
    "transformers": "4.57.6",
    "accelerate": "1.12.0",
}
THREADS = 2


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def frozen_inputs(workspace: Path) -> tuple[dict, list[tuple[dict, Path, float]]]:
    run = workspace / "qwen3-system-context"
    manifest = workspace / "frozen.json"
    rows = json.loads(manifest.read_bytes())
    candidate = json.loads((run / "candidate.json").read_bytes())
    settings = run / "configuration.json"
    output = run / "predictions.jsonl"
    inventory = {}
    for row in rows:
        if (
            row["source"] != "synthetic-glossary"
            or row["split"] != "dev"
            or not row["development_only"]
        ):
            raise ValueError("the alignment trial uses synthetic development speech")
        path = (workspace / row["audio"]).resolve(strict=True)
        if not path.is_relative_to(workspace) or digest(path) != row["audio_sha256"]:
            raise ValueError("the verified audio must match the frozen inventory")
        with wave.open(str(path), "rb") as audio:
            duration = audio.getnframes() / audio.getframerate()
        inventory[row["id"]] = path, duration
    predictions = [json.loads(line) for line in output.read_bytes().splitlines()]
    matches = {(row["id"], row["arm"]) for row in predictions}
    if (
        candidate["id"] != "qwen3-asr-1.7b"
        or candidate["inventory_sha256"] != digest(manifest)
        or candidate["artifact"] != digest(settings)
        or candidate["predictions_file"] != digest(output)
        or json.loads(settings.read_bytes())["request_path"] != "/v1/chat/completions"
        or len(rows) != len(inventory)
        or len(matches) != len(predictions)
        or matches != {(record, arm) for record in inventory for arm in ("plain", "glossary")}
    ):
        raise ValueError("expected the complete pinned comparison and both recognition arms")
    return candidate, [(row, *inventory[row["id"]]) for row in predictions]


def checked_timings(text: str, items, duration: float) -> dict:
    expected = normalized_words(text)
    observed, positive = [], []
    previous_end = 0.0
    valid = True
    zero = 0
    for item in items:
        words = normalized_words(item.text)
        start, end = item.start_time, item.end_time
        valid &= previous_end <= start <= end <= duration + 0.001
        previous_end = end
        observed.extend(words)
        positive.extend([start < end] * len(words))
        zero += start == end
    matched = 0
    if valid:
        for block in SequenceMatcher(
            None, expected, observed, autojunk=False
        ).get_matching_blocks():
            matched += sum(positive[block.b : block.b + block.size])
    return {
        "normalized_words": len(expected),
        "normalized_words_with_positive_intervals": matched,
        "exact_text_outputs": expected == observed,
        "invalid_timeline_outputs": not valid,
        "zero_width_intervals": zero,
    }


def load_aligner(model: Path):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    import torch
    from qwen_asr import Qwen3ForcedAligner

    if any(version(name) != expected for name, expected in PACKAGES.items()):
        raise ValueError("the alignment runtime differs from its pins")
    pins = json.loads(PINS.read_bytes())
    for name, entry in pins["files"].items():
        path = model / name
        if path.stat().st_size != entry["bytes"] or digest(path) != entry["sha256"]:
            raise ValueError("the alignment checkpoint differs from its pins")
    torch.set_num_threads(THREADS)
    started = perf_counter()
    aligner = Qwen3ForcedAligner.from_pretrained(
        str(model), dtype=torch.float32, device_map="cpu", local_files_only=True
    )
    return aligner, pins, perf_counter() - started


def run(workspace: Path, model: Path) -> dict:
    candidate, samples = frozen_inputs(workspace)
    aligner, pins, setup_seconds = load_aligner(model)
    arms = {}
    for arm in ("plain", "glossary"):
        counts = Counter()
        elapsed = []
        audio_seconds = 0.0
        for row, audio, duration in samples:
            if row["arm"] != arm:
                continue
            tick = perf_counter()
            (aligned,) = aligner.align(audio=str(audio), text=row["text"], language="English")
            elapsed.append(perf_counter() - tick)
            counts.update(checked_timings(row["text"], aligned.items, duration))
            audio_seconds += duration
        ordered = sorted(elapsed)
        arms[arm] = {
            "observations": len(elapsed),
            "audio_seconds": audio_seconds,
            **counts,
            "estimated_timing_coverage": counts["normalized_words_with_positive_intervals"]
            / counts["normalized_words"],
            "alignment_wall_seconds": sum(elapsed),
            "alignment_median_seconds": median(elapsed),
            "alignment_p95_seconds": ordered[ceil(0.95 * len(elapsed)) - 1],
        }
        print(f"Aligned {len(elapsed)} {arm} development transcripts.", flush=True)
    return {
        "scope": "synthetic development",
        "alignment_manifest_sha256": digest(PINS),
        "alignment_checkpoint": pins["repository"],
        "alignment_revision": pins["revision"],
        "inventory_sha256": candidate["inventory_sha256"],
        "recognizer_configuration_sha256": candidate["artifact"],
        "predictions_sha256": candidate["predictions_file"],
        "packages": PACKAGES,
        "device": "cpu",
        "concurrency": 1,
        "torch_threads": THREADS,
        "dtype": "float32",
        "initialization_seconds": setup_seconds,
        "arms": arms,
        "human_timing_labels": 0,
        "hosted_requests": 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("workspace", "model-dir", "output"):
        parser.add_argument(f"--{flag}", required=True, type=Path)
    args = parser.parse_args()
    private = Path("eval/data").resolve()
    workspace, output = args.workspace.resolve(), args.output.resolve()
    if (
        not workspace.is_relative_to(private)
        or not output.is_relative_to(workspace)
        or output.exists()
    ):
        parser.error("use a fresh output in a development workspace under eval/data")
    try:
        report = run(workspace, args.model_dir.resolve(strict=True))
        with output.open("x", encoding="utf-8", newline="\n") as file:
            json.dump(report, file, indent=2, allow_nan=False)
            file.write("\n")
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, wave.Error):
        parser.exit(1, "The pinned development alignment trial could not complete.\n")


if __name__ == "__main__":
    main()
