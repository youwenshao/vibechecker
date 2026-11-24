"""Compare stock and fixed-point Opus preprocessing with a local recognizer."""

import argparse
import json
import os
import subprocess
from collections import Counter
from itertools import pairwise
from math import ceil
from pathlib import Path
from time import perf_counter

from rapidfuzz.distance import Levenshtein
from vibechecker_eval.asr_data import ACCENTS, Prediction, Recording, inventory, validate_splits
from vibechecker_eval.asr_metrics import wer
from vibechecker_eval.registry import sha256
from vibechecker_eval.tts_dev import write_json
from vibechecker_media.asr import AsrError, ParakeetTdtV2, recognize_recording
from vibechecker_media.asr_runtime import Settings, capture
from vibechecker_media.audio import AudioError, verify_lecture
from vibechecker_media.text import normalized_words

PRIVATE = Path("eval/data")
SETTINGS = Settings(candidate="parakeet-tdt-0.6b-v2", parakeet_threads=2)
APPTEK_INVENTORY_SHA256 = "a957f8087c4170ca6a2859e7c5068be690a3025b2f4c0f282ef2e89ddffa6ad3"
COURT_OPUS_SHA256 = "88b199d0c902362498f9ec614ed9b530dbd186130b1552085e1eaa2a41146c10"
COURT_DURATION_MS = 7_200_000
FIXED_DECODER = "ffmpeg version 9.0.2-vibechecker-opus1.6.1-fixed "


def private(path: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(PRIVATE.resolve()):
        raise ValueError("decoder experiments belong under ignored eval/data")
    return resolved


def make_uploads(rows: list[Recording], audio_root: Path, directory: Path):
    directory.mkdir()
    uploads = {}
    for row in rows:
        source = row.checked_audio(audio_root)
        target = directory / f"{row.id}.ogg"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-f",
                "wav",
                "-i",
                str(source),
                "-map",
                "0:a:0",
                "-map_metadata",
                "-1",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "libopus",
                "-b:a",
                "24000",
                "-fflags",
                "+bitexact",
                "-flags:a",
                "+bitexact",
                "-f",
                "ogg",
                str(target),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=60,
        )
        uploads[row.id] = {
            "audio": target.name,
            "source_sha256": row.audio_sha256,
            "opus_sha256": sha256(target),
            "reserved_seconds": ceil(row.seconds),
        }
    return uploads


def recognize_uploads(provider: ParakeetTdtV2, rows: list[Recording], uploads, directory: Path):
    predictions, observations = {}, {}
    for row in rows:
        fixture = uploads[row.id]
        path = directory / fixture["audio"]
        if sha256(path) != fixture["opus_sha256"]:
            raise ValueError("paired lecture upload checksum differs")
        chunks = []
        started = perf_counter()
        with path.open("rb") as source:
            duration_ms = verify_lecture(source, fixture["reserved_seconds"], lambda: None)
            result = recognize_recording(provider, source, on_chunk=chunks.append)
        elapsed = perf_counter() - started
        predictions[row.id, "plain"] = Prediction(id=row.id, text=result.text, seconds=elapsed)
        observations[row.id] = {
            "duration_ms": duration_ms,
            "chunks": len(chunks),
            "seconds": elapsed,
            "hypothesis_words": len(normalized_words(result.text)),
            "timed_words": sum(len(normalized_words(word.text)) for word in result.words),
        }
    return predictions, observations


def apptek(manifest: Path, models: Path, decoder: Path, output: Path):
    if sha256(manifest) != APPTEK_INVENTORY_SHA256:
        raise ValueError("AppTek development inventory checksum differs")
    rows = inventory(manifest)
    groups = validate_splits(rows)
    if (
        len(rows) != len(ACCENTS)
        or {r.accent for r in rows} != set(ACCENTS)
        or any(r.source != "apptek" or r.split != "dev" or r.kind != "speech" for r in rows)
    ):
        raise ValueError("expected the original five AppTek development clips")
    output.mkdir(parents=True, exist_ok=False)
    directory = output / "uploads"
    uploads = make_uploads(rows, manifest.parent, directory)
    write_json(directory / "manifest.json", uploads)
    original_path = os.environ["PATH"]
    outcomes, metrics = {}, {}
    provider = ParakeetTdtV2(models, intra_threads=SETTINGS.parakeet_threads)
    try:
        for name, search_path in (
            ("stock", original_path),
            ("fixed_point", str(decoder.resolve()) + os.pathsep + original_path),
        ):
            os.environ["PATH"] = search_path
            runtime = capture(SETTINGS, models)
            predictions, drawn = recognize_uploads(provider, rows, uploads, directory)
            outcomes[name] = predictions
            metrics[name] = {
                "runtime": runtime,
                "wer": wer(rows, predictions, groups),
                "accents": {
                    row.accent: {
                        **drawn[row.id],
                        "wer": wer([row], predictions, groups),
                    }
                    for row in rows
                },
            }
            write_json(
                output / f"{name}-predictions.json",
                [prediction.model_dump(mode="json") for prediction in predictions.values()],
            )
    finally:
        os.environ["PATH"] = original_path
    deltas = {
        row.accent: Levenshtein.distance(
            normalized_words(outcomes["stock"][row.id, "plain"].text),
            normalized_words(outcomes["fixed_point"][row.id, "plain"].text),
        )
        for row in rows
    }
    check_decoders(
        metrics["stock"]["runtime"]["decoder"], metrics["fixed_point"]["runtime"]["decoder"]
    )
    return {
        "split": "development",
        "inventory_sha256": sha256(manifest),
        "uploads_manifest_sha256": sha256(directory / "manifest.json"),
        "configurations": metrics,
        "paired_prediction_edits": deltas,
        "hosted_provider_requests": 0,
    }


def timed_tokens(observation):
    return [
        (token, word["start_ms"], word["end_ms"])
        for word in observation["words"]
        for token in normalized_words(word["text"])
    ]


def changes(first, second):
    edits = Counter(edit.tag for edit in Levenshtein.editops(first, second))
    return {key: edits[key] for key in ("replace", "delete", "insert")}


def check_decoders(stock: str | None, fixed: str | None):
    if (stock or "").startswith(FIXED_DECODER) or not (fixed or "").startswith(FIXED_DECODER):
        raise ValueError("expected stock and pinned fixed-point decoders")


def long_comparison(stock: Path, fixed: Path):
    runs = []
    for folder in (stock, fixed):
        configuration = folder / "configuration.json"
        observation = folder / "observation.json"
        config = json.loads(configuration.read_bytes())
        report = json.loads(observation.read_bytes())
        if (
            config["audio_sha256"] != COURT_OPUS_SHA256
            or report["decoded_duration_ms"] != COURT_DURATION_MS
            or report["development_only"] is not True
            or not config.get("vad", True)
        ):
            raise ValueError("expected a complete two-hour development run with VAD")
        timed = timed_tokens(report)
        if any(not 0 <= start < end <= COURT_DURATION_MS for _, start, end in timed):
            raise ValueError("development prediction timing is outside the fixture")
        if any(left[1] > right[1] for left, right in pairwise(timed)):
            raise ValueError("development prediction timestamps are out of order")
        tokens = normalized_words(report["text"])
        summary = {
            key: report[key]
            for key in (
                "chunks",
                "initialization_seconds",
                "verification_seconds",
                "decode_and_recognition_seconds",
                "local_total_seconds",
            )
        }
        runs.append(
            (
                config,
                tokens,
                timed,
                {
                    **summary,
                    "configuration_sha256": sha256(configuration),
                    "observation_sha256": sha256(observation),
                    "hypothesis_words": len(tokens),
                    "timed_words": len(timed),
                    "decoder": config.get("decoder"),
                },
            )
        )
    (original, before, before_timed, before_stats), (changed, after, after_timed, after_stats) = (
        runs
    )
    settings = (
        "candidate",
        "precision",
        "provider",
        "threads",
        "runtime",
        "artifact_sha256",
        "word_ends",
    )
    if any(original[key] != changed[key] for key in settings):
        raise ValueError("long comparison changed its audio, model or runtime")
    check_decoders(before_stats["decoder"], after_stats["decoder"])
    starts, ends = [], []
    for run in Levenshtein.opcodes([w for w, _, _ in before_timed], [w for w, _, _ in after_timed]):
        if run.tag == "equal":
            for left, right in zip(
                before_timed[run.src_start : run.src_end],
                after_timed[run.dest_start : run.dest_end],
                strict=True,
            ):
                starts.append(abs(left[1] - right[1]))
                ends.append(abs(left[2] - right[2]))
    if not starts:
        raise ValueError("no timed tokens aligned between development runs")
    return {
        "split": "development",
        "audio_sha256": original["audio_sha256"],
        "audio_seconds": COURT_DURATION_MS // 1000,
        "model": {key: original[key] for key in settings},
        "stock": before_stats,
        "fixed_point": after_stats,
        "disagreement_edits": changes(before, after),
        "aligned_timed_tokens": len(starts),
        "start_shift_nearest_rank_p95_ms": sorted(starts)[ceil(0.95 * len(starts)) - 1],
        "end_shift_nearest_rank_p95_ms": sorted(ends)[ceil(0.95 * len(ends)) - 1],
        "maximum_start_shift_ms": max(starts),
        "maximum_end_shift_ms": max(ends),
        "start_shifts_above_two_seconds": sum(start > 2000 for start in starts),
        "hosted_provider_requests": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    short = commands.add_parser("apptek")
    for argument in ("inventory", "models", "decoder", "output"):
        short.add_argument(argument, type=Path)
    long = commands.add_parser("long")
    long.add_argument("stock", type=Path)
    long.add_argument("fixed", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "apptek":
            output = private(args.output)
            result = apptek(private(args.inventory), args.models, args.decoder, output)
            write_json(output / "comparison.json", result)
        else:
            result = long_comparison(private(args.stock), private(args.fixed))
        print(json.dumps(result, indent=2))
    except (AsrError, AudioError, KeyError, OSError, ValueError, subprocess.SubprocessError):
        parser.exit(2, "Could not run or compare the local decoder trials.\n")


if __name__ == "__main__":
    main()
