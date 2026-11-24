"""Score held-out caption timings against independently labeled anchors."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from .tts_dev import BANK_HASH, EvaluationError, read_bank, write_json

ANCHOR_HASH = "1b5ff8ef5dcdca5645f1123f333e51d140eacfb5124caf244d6d5a03858e6569"
COLUMNS = ["clip", "anchor", "start_ms", "end_ms"]


def anchor_spans(text: str, phrases: list[str]) -> tuple[tuple[int, int], ...]:
    spans = []
    for phrase in phrases:
        matches = list(re.finditer(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text, re.IGNORECASE))
        if len(matches) != 1 or (spans and matches[0].start() < spans[-1][1]):
            raise EvaluationError("anchors must be unique and in script order")
        spans.append(matches[0].span())
    return tuple(spans)


def read_anchors(bank: Path, anchor_file: Path) -> dict[str, list[str]]:
    source = anchor_file.read_text(encoding="utf-8")
    if hashlib.sha256(source.encode()).hexdigest() != ANCHOR_HASH:
        raise EvaluationError("anchor inventory checksum mismatch")
    data = json.loads(source)
    scripts = {row["id"]: row["text"] for row in read_bank(bank, "held_out")}
    anchors = data["anchors"]
    if (
        data["script_bank"] != BANK_HASH
        or data["split"] != "held_out"
        or anchors.keys() != scripts.keys()
    ):
        raise EvaluationError("anchor inventory does not match the held-out bank")
    for script, phrases in anchors.items():
        anchor_spans(scripts[script], phrases)
    return anchors


def _read_times(payload: bytes, allowed: set[tuple[str, str]]) -> dict:
    times = {}
    with io.StringIO(payload.decode("utf-8-sig"), newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != COLUMNS:
            raise EvaluationError("unexpected anchor timing columns")
        for row in reader:
            key = row["clip"], row["anchor"]
            if None in row or key not in allowed or key in times:
                raise EvaluationError("unknown or duplicate anchor")
            start, end = row["start_ms"], row["end_ms"]
            times[key] = None if start == end == "" else (int(start), int(end))
    return times


def _status(interval, last_end, duration_ms):
    if interval is None:
        return "missing"
    start, end = interval
    if not 0 <= start < end <= duration_ms:
        return "invalid"
    return "nonmonotonic" if start < last_end else "valid"


def _errors(values: list[int]) -> dict | None:
    if not values:
        return None
    p95 = sorted(values)[math.ceil(0.95 * len(values)) - 1]
    return {"median_absolute_ms": median(values), "p95_absolute_ms": p95}


def score_anchors(
    bank: Path, anchor_file: Path, manifest: Path, human: Path, estimates: Path
) -> dict:
    anchors = read_anchors(bank, anchor_file)
    map_payload = manifest.read_bytes()
    data = json.loads(map_payload)
    if data["anchors_sha256"] != ANCHOR_HASH or data["split"] != "held_out":
        raise EvaluationError("clip map does not match the frozen held-out anchors")
    binding = {key: data[key] for key in ("shortlist_sha256", "comparison_sha256") if key in data}
    if binding and (
        len(binding) != 2
        or any(
            not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value)
            for value in binding.values()
        )
    ):
        raise EvaluationError("clip map has an invalid comparison identity")
    clips = data["clips"]
    if not clips:
        raise EvaluationError("clip map is empty")
    identified = {(clip["candidate"], clip["script"]) for clip in clips.values()}
    if len(identified) != len(clips):
        raise EvaluationError("multiple clips for one candidate and script")
    allowed = {(clip, phrase) for clip, row in clips.items() for phrase in anchors[row["script"]]}
    estimates_payload = estimates.read_bytes()
    reference = _read_times(human.read_bytes(), allowed)
    instrument = _read_times(estimates_payload, allowed)
    if binding:
        binding.update(
            caption_map_sha256=hashlib.sha256(map_payload).hexdigest(),
            caption_estimates_sha256=hashlib.sha256(estimates_payload).hexdigest(),
        )
    counts = defaultdict(Counter)
    starts, ends = defaultdict(list), defaultdict(list)
    for clip, row in clips.items():
        model, duration = row["candidate"], row["duration_ms"]
        if (
            not re.fullmatch(r"[a-f0-9]{24}", clip)
            or type(duration) is not int
            or not 0 < duration <= 90_000
        ):
            raise EvaluationError("invalid clip identity or duration")
        counts[model]["clips"] += 1
        last_human = last_estimate = 0
        for phrase in anchors[row["script"]]:
            key = clip, phrase
            expected, predicted = reference.get(key), instrument.get(key)
            human_status = _status(expected, last_human, duration)
            if human_status == "valid":
                last_human = expected[1]
                counts[model]["labeled"] += 1
            elif human_status == "missing":
                counts[model]["absent" if key in reference else "unlabeled"] += 1
            else:
                raise EvaluationError("human timing is out of bounds or out of order")
            predicted_status = _status(predicted, last_estimate, duration)
            counts[model][predicted_status] += 1
            if predicted_status == "valid":
                last_estimate = predicted[1]
                if human_status == "valid":
                    starts[model].append(abs(predicted[0] - expected[0]))
                    ends[model].append(abs(predicted[1] - expected[1]))

    return {
        "split": "held_out",
        "script_bank": BANK_HASH,
        "anchors_sha256": ANCHOR_HASH,
        **binding,
        "expected_clips_per_candidate": len(anchors),
        "expected_anchors_per_candidate": sum(map(len, anchors.values())),
        "candidates": {
            model: {
                "clips": values["clips"],
                "human_labeled": values["labeled"],
                "human_marked_absent": values["absent"],
                "human_unlabeled": values["unlabeled"],
                "estimated_valid": values["valid"],
                "estimated_missing": values["missing"],
                "estimated_invalid": values["invalid"],
                "estimated_nonmonotonic": values["nonmonotonic"],
                "paired": len(starts[model]),
                "paired_fraction_of_human_labeled": len(starts[model]) / values["labeled"]
                if values["labeled"]
                else None,
                "start_error": _errors(starts[model]),
                "end_error": _errors(ends[model]),
            }
            for model, values in sorted(counts.items())
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", type=Path, default=Path("eval/tts/scripts.json"))
    parser.add_argument("--anchors", type=Path, default=Path("eval/tts/held-out-anchors.json"))
    for arg in ("manifest", "human", "estimates", "output"):
        parser.add_argument(f"--{arg}", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        write_json(
            args.output,
            score_anchors(args.bank, args.anchors, args.manifest, args.human, args.estimates),
        )
    except (EvaluationError, OSError, ValueError, KeyError, TypeError):
        parser.exit(1, "Could not score held-out anchor timings.\n")


if __name__ == "__main__":
    main()
