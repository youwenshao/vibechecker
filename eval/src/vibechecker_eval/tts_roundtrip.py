"""Measure narration term and number recovery with an exact ASR configuration."""

from __future__ import annotations

import argparse
import json
import re
import wave
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import httpx
from vibechecker_media.asr import AsrError, Recognizer, recognize_recording
from vibechecker_media.asr_runtime import Settings, read_verified
from vibechecker_media.audio import AudioError
from vibechecker_media.release import read_release_evidence

from .asr_data import HOSTED
from .asr_runtime import open_recognizer
from .tts_anchors import ANCHOR_HASH
from .tts_dev import BANK_HASH, CANDIDATES, EvaluationError, digest, read_bank, write_json
from .tts_holdout import PRIVATE, comparison_digest
from .tts_metrics import term_counts

ROUND_TRIP_METRIC = "technical_term_and_number_round_trip"


@dataclass(frozen=True)
class Clip:
    candidate: str
    script: dict
    audio: Path
    duration_ms: int
    alignment: dict | None = None


def _check_playback(path: Path, root: Path, sample: dict) -> None:
    expected_ms = sample["duration_ms"]
    if (
        not path.is_relative_to(root)
        or type(expected_ms) is not int
        or not 0 < expected_ms <= 90_000
        or digest(path) != sample["playback_sha256"]
    ):
        raise EvaluationError("playback differs from the locked comparison")
    with wave.open(str(path), "rb") as audio:
        shape = (audio.getnchannels(), audio.getsampwidth(), audio.getframerate())
        if shape != (1, 2, 24_000) or round(audio.getnframes() / 24) != expected_ms:
            raise EvaluationError("playback format or duration differs from the locked comparison")


def read_comparison(root: Path, bank: Path, split: str) -> tuple[dict, list[Clip]]:
    lock_path = root / "shortlist.json"
    lock = lock_path.read_bytes()
    shortlist = json.loads(lock)
    shortlist_sha = sha256(lock).hexdigest()
    review = root / "review"
    document = json.loads((review / "observations.json").read_bytes())
    if not isinstance(shortlist, dict) or not isinstance(document, dict):
        raise EvaluationError("narration comparison is malformed")
    anchors = ANCHOR_HASH if split == "held_out" else shortlist["anchors_sha256"]
    identity = {
        "protocol": "RFC-008",
        "script_bank": BANK_HASH,
        "split": split,
        "anchors_sha256": anchors,
    }
    candidates = shortlist["candidates"]
    if (
        any(
            shortlist.get(key) != value or document.get(key) != value
            for key, value in identity.items()
        )
        or not isinstance(candidates, dict)
        or len(candidates) < 2
        or not candidates.keys() <= set(CANDIDATES)
        or document["shortlist_sha256"] != shortlist_sha
    ):
        raise EvaluationError("narration shortlist and playback comparison differ")
    samples = document["samples"]
    if comparison_digest(shortlist_sha, samples) != document["comparison_sha256"]:
        raise EvaluationError("narration comparison checksum differs")

    scripts = {row["id"]: row for row in read_bank(bank, split)}
    expected = {(candidate, script) for candidate in candidates for script in scripts}
    matched = {(sample["candidate"], sample["script"]) for sample in samples}
    if len(matched) != len(samples) or matched != expected:
        raise EvaluationError(
            "narration comparison does not contain one clip per candidate and script"
        )

    clips = []
    playback = (review / "playback").resolve(strict=True)
    for sample in samples:
        candidate, script = sample["candidate"], sample["script"]
        path = (playback / candidate / (script + ".wav")).resolve(strict=True)
        _check_playback(path, playback, sample)
        clips.append(
            Clip(candidate, scripts[script], path, sample["duration_ms"], sample.get("alignment"))
        )
    if split == "development":
        # Only the held-out phrase inventory has a pre-registered content hash.
        identity.pop("anchors_sha256")
    elif "review_inputs" in document:
        keys = ("listening_map_sha256", "caption_map_sha256", "caption_estimates_sha256")
        review_inputs = {key: document["review_inputs"][key] for key in keys}
        if any(
            not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value)
            for value in review_inputs.values()
        ):
            raise EvaluationError("review input checksums are invalid")
        identity["review_inputs"] = review_inputs
    return {
        **identity,
        "shortlist_sha256": shortlist_sha,
        "comparison_sha256": document["comparison_sha256"],
    }, clips


def phase3_binding(path: Path) -> dict:
    release, report, report_sha = read_release_evidence(str(path))
    entry = report["candidates"][release.primary]
    artifact = entry.get("artifact")
    if (
        entry.get("runtime_verified") is not True
        or not isinstance(artifact, str)
        or not re.fullmatch(r"[a-f0-9]{64}", artifact)
    ):
        raise EvaluationError("the Phase 3 winner has no verified runtime artifact")
    return {
        "asr_release_version": release.version,
        "asr_release_sha256": report_sha,
        "asr_round_trip_model": release.primary,
        "asr_round_trip_artifact": artifact,
    }


def _recognizer_configuration(args) -> tuple[Settings, dict]:
    if args.development:
        if args.asr_report is not None:
            raise EvaluationError("a provisional run uses only its recorded runtime")
        artifact = digest(args.runtime_config)
        binding = {
            "asr_release_version": None,
            "asr_release_sha256": None,
            "asr_round_trip_model": None,
            "asr_round_trip_artifact": artifact,
        }
    else:
        if args.asr_report is None:
            raise EvaluationError("the eligible Phase 3 release report is required")
        binding = phase3_binding(args.asr_report)
    settings = read_verified(
        args.runtime_config, binding["asr_round_trip_artifact"], args.model_dir
    )
    if binding["asr_round_trip_model"] not in (None, settings.candidate):
        raise EvaluationError("ASR runtime differs from the selected Phase 3 model")
    if settings.candidate in HOSTED and (args.development or not args.allow_hosted):
        raise EvaluationError("the round trip requires an approved hosted processor")
    return settings, {**binding, "asr_round_trip_model": settings.candidate}


def score_clips(clips: list[Clip], provider: Recognizer) -> tuple[dict, bool]:
    counts: dict[str, Counter] = {}
    seconds = Counter()
    durations = Counter()
    for clip in clips:
        result = counts.setdefault(clip.candidate, Counter())
        result["scripts"] += 1
        durations[clip.candidate] += clip.duration_ms
        for numeric, name in ((False, "terms"), (True, "numbers")):
            result[f"reference_{name}"] += term_counts(clip.script, "", numeric=numeric)[1]
        start = perf_counter()
        try:
            recognized = recognize_recording(provider, clip.audio)
        except (AsrError, AudioError):
            result["failed"] += 1
        else:
            result["scored"] += 1
            for numeric, name in ((False, "terms"), (True, "numbers")):
                result[f"{name}_recovered"] += term_counts(
                    clip.script, recognized.text, numeric=numeric
                )[0]
        seconds[clip.candidate] += perf_counter() - start
    report = {}
    for model, result in sorted(counts.items()):
        metrics = {
            "scripts": result["scripts"],
            "asr_scored": result["scored"],
            "failed": result["failed"],
            "audio_seconds": durations[model] / 1000,
            "recognition_wall_seconds": seconds[model],
        }
        for name in ("terms", "numbers"):
            recovered, total = result[f"{name}_recovered"], result[f"reference_{name}"]
            metrics.update(
                {
                    f"{name}_recovered": recovered,
                    f"reference_{name}": total,
                    f"{name}_recall": recovered / total if total else None,
                }
            )
        report[model] = metrics
    return report, all(not model["failed"] for model in report.values())


def run(args) -> dict:
    split = "development" if args.development else "held_out"
    identity, clips = read_comparison(args.workspace, args.bank, split)
    configuration, binding = _recognizer_configuration(args)
    # An interrupted or incomplete hosted run still records that an attempt was made.
    output = args.workspace / "round-trip.json"
    with output.open("x", encoding="utf8", newline="\n") as file:
        json.dump({**identity, **binding, "status": "attempt_started"}, file, indent=2)
        file.write("\n")
    with httpx.Client(timeout=120, trust_env=False) as client:
        provider = open_recognizer(configuration, args.model_dir, client)
        candidates, complete = score_clips(clips, provider)
    report = {
        **identity,
        **binding,
        "metric": ROUND_TRIP_METRIC,
        "status": "complete" if complete else "incomplete",
        "candidates": candidates,
    }
    write_json(output, report)
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--bank", type=Path, default=Path("eval/tts/scripts.json"))
    parser.add_argument("--runtime-config", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--asr-report", type=Path)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--allow-hosted", action="store_true")
    args = parser.parse_args(argv)
    args.workspace = args.workspace.resolve()
    if not args.workspace.is_relative_to(PRIVATE.resolve()) or args.workspace == PRIVATE.resolve():
        parser.error("narration evaluation workspaces belong under ignored eval/data")
    try:
        report = run(args)
    except (
        EvaluationError,
        AsrError,
        AudioError,
        OSError,
        KeyError,
        ValueError,
        TypeError,
        wave.Error,
    ):
        parser.exit(2, "Could not verify or score the narration round trip.\n")
    for candidate, result in report["candidates"].items():
        print(f"{candidate}: {result['asr_scored']}/{result['scripts']} clips scored")
    return int(report["status"] != "complete")


if __name__ == "__main__":
    raise SystemExit(main())
