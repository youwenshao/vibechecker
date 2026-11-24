"""Validate blind pairwise ratings and report aggregates with crossed resampling."""

from __future__ import annotations

import csv
import json
import random
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from statistics import fmean

from .tts_dev import BANK_HASH, EvaluationError

_COLUMNS = ["listener", "task", "preference", "clarity_a", "clarity_b"]
_SEED = 20261124
_LISTENER_CODE = re.compile(r"[A-Za-z0-9_-]{3,40}")


@dataclass(frozen=True, repr=False)
class Rating:
    listener: str
    script: str
    first_score: float
    first_clarity: int
    second_clarity: int
    task: str


def _read_ratings(tasks: dict, files: list[Path], assignments: dict[Path, tuple[str, int]]):
    result = defaultdict(list)
    seen = set()
    for path in files:
        assignment = assignments.get(path)
        with path.open(encoding="utf-8-sig", newline="") as source:
            rows = csv.DictReader(source)
            if rows.fieldnames != _COLUMNS:
                raise EvaluationError("unexpected rating columns")
            for row in rows:
                try:
                    listener, task, preference = row["listener"], row["task"], row["preference"]
                    first, second = int(row["clarity_a"]), int(row["clarity_b"])
                    mapping = tasks[task]
                    if (
                        not isinstance(listener, str)
                        or not _LISTENER_CODE.fullmatch(listener)
                        or (assignment is not None and (listener, mapping["form"]) != assignment)
                        or (listener, task) in seen
                        or preference not in {"A", "B", "tie"}
                        or not 1 <= first <= 5
                        or not 1 <= second <= 5
                    ):
                        raise ValueError
                except (TypeError, KeyError, ValueError):
                    raise EvaluationError("invalid or duplicate rating") from None
                seen.add((listener, task))
                left, right = mapping["a"], mapping["b"]
                score = {"A": 1.0, "B": 0.0, "tie": 0.5}[preference]
                if right < left:
                    left, right, first, second = right, left, second, first
                    score = 1 - score
                result[left, right].append(
                    Rating(listener, mapping["script"], score, first, second, task)
                )
    return result


def _interval(ratings: list[Rating]) -> list[float] | None:
    listeners = sorted({row.listener for row in ratings})
    scripts = sorted({row.script for row in ratings})
    if min(len(listeners), len(scripts)) < 2:
        return None
    rng = random.Random(_SEED)
    draws = []
    for _ in range(2000):
        listener_weight = Counter(rng.choices(listeners, k=len(listeners)))
        script_weight = Counter(rng.choices(scripts, k=len(scripts)))
        scored = total = 0.0
        for row in ratings:
            weight = listener_weight[row.listener] * script_weight[row.script]
            scored += weight * row.first_score
            total += weight
        if total:
            draws.append(scored / total)
    draws.sort()
    return [draws[round((len(draws) - 1) * q)] for q in (0.025, 0.975)] if draws else None


def _cohort_files(document: dict, map_digest: str, roster: Path) -> dict[Path, tuple[str, int]]:
    study = json.loads(roster.read_bytes())
    if not isinstance(study, dict) or study.get("listening_map_sha256") != map_digest:
        raise EvaluationError("student roster is from another listening study")
    participants = study.get("participants")
    if not isinstance(participants, dict):
        raise EvaluationError("invalid listening study roster")
    forms = {task["form"] for task in document["tasks"].values()}
    assignments = {}
    for listener, entry in sorted(participants.items()):
        if (
            not _LISTENER_CODE.fullmatch(listener)
            or not isinstance(entry, dict)
            or entry.keys() != {"form", "ratings"}
            or type(entry["form"]) is not int
            or entry["form"] not in forms
        ):
            raise EvaluationError("invalid listening study enrollment")
        if entry["ratings"] is None:
            continue
        filename = Path(entry["ratings"])
        if filename.anchor:
            raise EvaluationError("ratings paths must be relative to the study roster")
        path = (roster.parent / filename).resolve()
        if (
            not path.is_relative_to(roster.parent)
            or path.suffix.lower() != ".csv"
            or path in assignments
        ):
            raise EvaluationError("each listener requires a separate CSV in the study workspace")
        assignments[path] = listener, entry["form"]
    return assignments


def score_ratings(mapping: Path, files: list[Path], *, roster: Path | None = None) -> dict:
    payload = mapping.read_bytes()
    data = json.loads(payload)
    map_digest = sha256(payload).hexdigest()
    split = data.get("split")
    shortlist = data.get("shortlist_sha256")
    comparison = data.get("comparison_sha256")
    if (
        data.get("script_bank") != BANK_HASH
        or split not in {"development", "held_out"}
        or (
            split == "held_out"
            and any(
                not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value)
                for value in (shortlist, comparison)
            )
        )
    ):
        raise EvaluationError("rating map is outside the frozen comparison")
    tasks = data["tasks"]
    assignments = {}
    if roster is not None:
        if split != "held_out" or files:
            raise EvaluationError("use the study roster alone with held-out playback")
        assignments = _cohort_files(data, map_digest, roster.resolve(strict=True))
        files = list(assignments)
    grouped = _read_ratings(tasks, files, assignments)
    comparisons = []
    planned = Counter(tuple(sorted((row["a"], row["b"]))) for row in tasks.values())
    for first, second in sorted(planned):
        rows = grouped[first, second]
        result = {
            "first": first,
            "second": second,
            "ratings": len(rows),
            "listeners": len({row.listener for row in rows}),
            "scripts": len({row.script for row in rows}),
            "wins": sum(row.first_score == 1 for row in rows),
            "ties": sum(row.first_score == 0.5 for row in rows),
            "losses": sum(row.first_score == 0 for row in rows),
            "tie_weighted_preference": fmean(row.first_score for row in rows) if rows else None,
            "interval95_listener_script": _interval(rows),
            "mean_clarity_first": fmean(row.first_clarity for row in rows) if rows else None,
            "mean_clarity_second": fmean(row.second_clarity for row in rows) if rows else None,
        }
        if split == "held_out":
            result.update(
                planned_tasks=planned[first, second], rated_tasks=len({row.task for row in rows})
            )
        comparisons.append(result)
    report = {"split": split, "script_bank": BANK_HASH, "comparisons": comparisons}
    if split == "held_out":
        report.update(
            shortlist_sha256=shortlist,
            comparison_sha256=comparison,
            listening_map_sha256=map_digest,
        )
    return report
