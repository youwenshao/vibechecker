"""Assemble RFC-008 evidence, rank eligible voices and derive monthly allowances."""

from __future__ import annotations

import argparse
import json
import math
import re
import wave
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from statistics import mean
from typing import Annotated

from pydantic import Field, StrictBool
from vibechecker_media.study_release import STUDY_STOCK_VOICES
from vibechecker_media.study_video import Caption, StudyVideoError, checked_caption_text

from .asr_data import Digest, Record
from .tts_anchors import read_anchors
from .tts_dev import EvaluationError, read_bank, write_json
from .tts_holdout import PRIVATE, _candidate_configuration, _read_shortlist
from .tts_listening import score_ratings
from .tts_metrics import term_counts
from .tts_roundtrip import ROUND_TRIP_METRIC, Clip, phase3_binding, read_comparison

Count = Annotated[int, Field(strict=True, ge=0)]
Positive = Annotated[int, Field(strict=True, gt=0)]
Rate = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
Duration = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
Clarity = Annotated[float, Field(strict=True, ge=1, le=5, allow_inf_nan=False)]
_BINDINGS = ("split", "script_bank", "shortlist_sha256", "comparison_sha256")
_DRAFT_COSTS = {"storyboard", "fixed_share"}
_RENDER_COSTS = {"narration", "alignment", "worker", "signing", "storage", "egress", "fixed_share"}


class MeasuredCosts(Record):
    successful_jobs: Positive
    failed_jobs: Count
    monthly_attempt_capacity: Positive
    costs_usd_micros: dict[str, Count]

    def cost_per_success(self) -> int:
        return math.ceil(Fraction(sum(self.costs_usd_micros.values()), self.successful_jobs))


class RenderCosts(MeasuredCosts):
    configuration_sha256: Digest
    concurrency: Positive
    rendered_ms: Positive
    attempt_wall_ms: Positive


class VoiceRights(Record):
    provider: str
    voice_id: str
    provenance: str
    approved: StrictBool
    source: Annotated[str, Field(pattern=r"^https://[^\s]+$", max_length=512)]


class OperationalEvidence(Record):
    split: str
    script_bank: Digest
    shortlist_sha256: Digest
    comparison_sha256: Digest
    consented_student_study: StrictBool
    pricing_as_of: date
    members_covered: Positive
    draft_budget_usd_micros: Count
    render_budget_usd_micros: Count
    draft: MeasuredCosts | None = None
    renders: dict[str, RenderCosts] = Field(default_factory=dict)
    rights: dict[str, VoiceRights] = Field(default_factory=dict)


class ListeningPair(Record):
    first: str
    second: str
    ratings: Count
    listeners: Count
    scripts: Count
    wins: Count
    ties: Count
    losses: Count
    tie_weighted_preference: Rate | None
    interval95_listener_script: tuple[Rate, Rate] | None
    mean_clarity_first: Clarity | None
    mean_clarity_second: Clarity | None
    planned_tasks: Count
    rated_tasks: Count


class RoundTripStats(Record):
    scripts: Count
    asr_scored: Count
    failed: Count
    audio_seconds: Duration
    recognition_wall_seconds: Duration
    terms_recovered: Count
    reference_terms: Count
    terms_recall: Rate | None
    numbers_recovered: Count
    reference_numbers: Count
    numbers_recall: Rate | None


class TimingError(Record):
    median_absolute_ms: Duration
    p95_absolute_ms: Count


class CaptionStats(Record):
    clips: Count
    human_labeled: Count
    human_marked_absent: Count
    human_unlabeled: Count
    estimated_valid: Count
    estimated_missing: Count
    estimated_invalid: Count
    estimated_nonmonotonic: Count
    paired: Count
    paired_fraction_of_human_labeled: Rate | None
    start_error: TimingError | None
    end_error: TimingError | None


def configuration_digest(settings: dict) -> str:
    canonical = json.dumps(settings, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(canonical.encode()).hexdigest()


def _allowance(sample: MeasuredCosts, budget: int, members: int) -> int:
    cost = sample.cost_per_success()
    capacity = sample.monthly_attempt_capacity
    if cost:
        capacity = min(capacity, budget // cost)
    return capacity // members


def _check_identity(document: dict, identity: dict) -> None:
    if any(document.get(key) != identity[key] for key in _BINDINGS):
        raise EvaluationError("release evidence is from another narration comparison")


def _document(path: Path | None, identity: dict, evidence: dict, name: str) -> dict:
    if path is None or not path.exists():
        return {}
    payload = path.read_bytes()
    document = json.loads(payload)
    if not isinstance(document, dict):
        raise EvaluationError("release evidence is malformed")
    _check_identity(document, identity)
    evidence[name] = sha256(payload).hexdigest()
    return document


def _preference(pairs: list[dict], candidates: set[str], scripts: int) -> dict[str, Fraction]:
    expected = set(combinations(sorted(candidates), 2))
    pair_scores = defaultdict(list)
    seen = set()
    for pair in pairs:
        first, second = pair["first"], pair["second"]
        if (first, second) not in expected or (first, second) in seen:
            raise EvaluationError("listening aggregate has an unexpected or repeated pair")
        seen.add((first, second))
        wins, ties, losses = (pair[key] for key in ("wins", "ties", "losses"))
        n = pair["ratings"]
        interval = pair["interval95_listener_script"]
        if (
            pair["planned_tasks"] != scripts
            or pair["rated_tasks"] != scripts
            or pair["scripts"] != scripts
            or pair["listeners"] < 2
            or n < scripts
            or wins + ties + losses != n
            or not isinstance(interval, list)
            or len(interval) != 2
            or not 0 <= interval[0] <= interval[1] <= 1
        ):
            continue
        score = Fraction(2 * wins + ties, 2 * n)
        pair_scores[first].append(score)
        pair_scores[second].append(1 - score)
    return {
        model: mean(scores)
        for model, scores in pair_scores.items()
        if len(scores) == len(candidates) - 1
    }


def _term_recall(row: dict, scripts: int, terms: int, numbers: int) -> Fraction | None:
    if (
        row.get("scripts") != scripts
        or row.get("asr_scored") != scripts
        or row.get("failed") != 0
        or row.get("reference_terms") != terms
        or row.get("reference_numbers") != numbers
    ):
        return None
    recovered, numeric = row["terms_recovered"], row["numbers_recovered"]
    if (
        type(recovered) is not int
        or type(numeric) is not int
        or not 0 <= recovered <= terms
        or not 0 <= numeric <= numbers
    ):
        raise EvaluationError("round-trip recall counts are invalid")
    return Fraction(recovered, terms)


def _timing_rank(row: dict, scripts: int, anchors: int) -> tuple[Fraction, float] | None:
    if not row or row.get("clips") != scripts or row.get("human_unlabeled") != 0:
        return None
    labels, absent, paired = (
        row[key] for key in ("human_labeled", "human_marked_absent", "paired")
    )
    statuses = [
        row[key]
        for key in (
            "estimated_valid",
            "estimated_missing",
            "estimated_invalid",
            "estimated_nonmonotonic",
        )
    ]
    if (
        any(type(value) is not int or value < 0 for value in (labels, absent, paired, *statuses))
        or labels + absent != anchors
        or sum(statuses) != anchors
        or not 0 < paired <= min(labels, statuses[0])
    ):
        return None
    errors = [row[key]["p95_absolute_ms"] for key in ("start_error", "end_error")]
    if not all(math.isfinite(err) and 0 <= err <= 90_000 for err in errors):
        raise EvaluationError("caption timing errors are invalid")
    return Fraction(paired, anchors), max(errors)


def _caption_usable(clip: Clip) -> bool:
    try:
        captions = tuple(Caption(**value) for value in (clip.alignment or {})["captions"])
        text = " ".join(checked_caption_text(clip.duration_ms, captions))
    except (KeyError, TypeError, StudyVideoError):
        return False
    return text == " ".join(clip.script["text"].split())


def _voice(model: str, settings: dict, rights: VoiceRights | None) -> dict | None:
    if (
        rights is None
        or not rights.approved
        or rights.voice_id != settings.get("voice")
        or (rights.provider, model, rights.voice_id, rights.provenance) not in STUDY_STOCK_VOICES
        or settings != _candidate_configuration(model, None, None)
    ):
        return None
    return {
        "provider": rights.provider,
        "model": model,
        "voice_id": rights.voice_id,
        "provenance": rights.provenance,
        "locales": ["en"],
        "rights_source": rights.source,
    }


def _measured_limits(
    operations: OperationalEvidence | None, model: str, settings_sha: str
) -> tuple[dict, Fraction, Fraction] | None:
    draft = operations.draft if operations else None
    render = operations.renders.get(model) if operations else None
    if (
        draft is None
        or render is None
        or render.configuration_sha256 != settings_sha
        or draft.costs_usd_micros.keys() != _DRAFT_COSTS
        or render.costs_usd_micros.keys() != _RENDER_COSTS
    ):
        return None
    draft_quota = _allowance(draft, operations.draft_budget_usd_micros, operations.members_covered)
    render_quota = _allowance(
        render, operations.render_budget_usd_micros, operations.members_covered
    )
    if not all(0 < quota < 2**31 for quota in (draft_quota, render_quota)):
        return None
    money = Fraction(60_000 * sum(render.costs_usd_micros.values()), render.rendered_ms)
    latency = Fraction(60 * render.attempt_wall_ms, render.rendered_ms)
    return (
        {
            "monthly_drafts": draft_quota,
            "monthly_renders": render_quota,
            "draft_usd_micros_per_success": draft.cost_per_success(),
            "render_usd_micros_per_success": render.cost_per_success(),
            "usd_micros_per_rendered_minute": float(money),
            "wall_seconds_per_rendered_minute": float(latency),
            "pricing_as_of": operations.pricing_as_of.isoformat(),
            "members_covered": operations.members_covered,
            "draft_budget_usd_micros": operations.draft_budget_usd_micros,
            "render_budget_usd_micros": operations.render_budget_usd_micros,
            "observed_drafts": draft.model_dump(mode="json"),
            "observed_renders": render.model_dump(mode="json"),
        },
        money,
        latency,
    )


def assemble(args) -> dict:
    report = {
        "protocol": "RFC-008",
        "version": args.version,
        "release_ready": False,
        "selected_voice": None,
        "candidates": {},
        "missing_evidence": [],
    }
    pending = report["missing_evidence"]
    try:
        binding = phase3_binding(args.asr_report)
    except (ValueError, EvaluationError):
        binding = {}
        pending.append("eligible_phase3_report")
    report.update(binding)
    if not (args.workspace / "review" / "observations.json").is_file():
        pending.extend(
            (
                "held_out_synthesis",
                "student_listener_preferences",
                "locked_asr_round_trip",
                "human_caption_timing",
                "licensed_serving_voice",
                "operational_budget",
            )
        )
        return report

    identity, clips = read_comparison(args.workspace, args.bank, "held_out")
    report.update(identity)
    shortlist = _read_shortlist(args.workspace)
    scripts = read_bank(args.bank, "held_out")
    n = len(scripts)
    term_total = sum(term_counts(script, "")[1] for script in scripts)
    number_total = sum(term_counts(script, "", numeric=True)[1] for script in scripts)
    anchor_count = sum(map(len, read_anchors(args.bank, args.anchors).values()))
    evidence = report["evidence_sha256"] = {}

    if args.listening_roster is not None:
        roster = args.listening_roster.resolve()
        if not roster.is_relative_to(args.workspace.resolve()):
            raise EvaluationError("the active listening roster belongs in the study workspace")
        private_map = args.workspace / "review" / "listening" / "private-map.json"
        ratings = score_ratings(private_map, [], roster=roster)
        _check_identity(ratings, identity)
        evidence["listening"] = configuration_digest(ratings)
    else:
        ratings = _document(args.listening, identity, evidence, "listening")
    timing = _document(args.timing, identity, evidence, "caption_timing")
    round_trip = _document(args.workspace / "round-trip.json", identity, evidence, "round_trip")
    reviewed = _document(args.operations, identity, evidence, "operations")
    operations = OperationalEvidence.model_validate(reviewed) if reviewed else None
    review_inputs = identity.get("review_inputs", {})
    for aggregate, keys in (
        (ratings, ("listening_map_sha256",)),
        (timing, ("caption_map_sha256", "caption_estimates_sha256")),
    ):
        if aggregate and any(
            key not in review_inputs or aggregate.get(key) != review_inputs[key] for key in keys
        ):
            raise EvaluationError("scoring inputs differ from the prepared review")
    if timing and (
        timing["anchors_sha256"] != identity["anchors_sha256"]
        or timing["expected_clips_per_candidate"] != n
        or timing["expected_anchors_per_candidate"] != anchor_count
    ):
        raise EvaluationError("caption timing uses another anchor inventory")
    if (
        round_trip
        and binding
        and any(round_trip.get(key) != value for key, value in binding.items())
    ):
        raise EvaluationError("round trip uses another Phase 3 release or runtime")
    if not binding or round_trip.get("status") not in {"complete", "incomplete"}:
        round_trip = {}
    if round_trip and (
        round_trip.get("metric") != ROUND_TRIP_METRIC
        or round_trip.get("anchors_sha256") != identity["anchors_sha256"]
    ):
        raise EvaluationError("round trip uses another metric or anchor inventory")

    names = set(shortlist.candidates)
    pairs = [
        ListeningPair.model_validate(pair).model_dump(mode="json")
        for pair in ratings.get("comparisons", [])
    ]
    report["listening_comparisons"] = pairs
    preference = _preference(pairs, names, n)
    recognition_stats = {
        model: RoundTripStats.model_validate(row).model_dump(mode="json")
        for model, row in round_trip.get("candidates", {}).items()
    }
    caption_stats = {
        model: CaptionStats.model_validate(row).model_dump(mode="json")
        for model, row in timing.get("candidates", {}).items()
    }
    if not recognition_stats.keys() <= names or not caption_stats.keys() <= names:
        raise EvaluationError("release evidence contains an unlisted candidate")
    caption_scripts = Counter(clip.candidate for clip in clips if _caption_usable(clip))
    ranks = {}
    for model, settings in sorted(shortlist.candidates.items()):
        runtime_sha = configuration_digest(settings)
        voice = _voice(model, settings, operations.rights.get(model) if operations else None)
        measured = _measured_limits(operations, model, runtime_sha)
        listen = (
            preference.get(model)
            if args.listening_roster is not None
            and operations
            and operations.consented_student_study
            else None
        )
        recognition = recognition_stats.get(model, {})
        recall = _term_recall(recognition, n, term_total, number_total)
        captions = caption_stats.get(model, {})
        accuracy = _timing_rank(captions, n, anchor_count)
        gates = {
            "licensed_serving_voice": voice is not None,
            "student_listener_preferences": listen is not None,
            "locked_asr_round_trip": recall is not None,
            "renderer_captions": caption_scripts[model] == n,
            "human_caption_timing": accuracy is not None,
            "operational_budget": measured is not None,
        }
        missing = [name for name, passed in gates.items() if not passed]
        entry = {
            "passed": not missing,
            "missing_evidence": missing,
            "voice_id": voice["voice_id"] if voice else None,
            "locales": voice["locales"] if voice else [],
            "configuration_sha256": runtime_sha,
            "listener_preference": float(listen) if listen is not None else None,
            "round_trip": recognition or None,
            "caption_timing": captions or None,
            "renderer_caption_scripts": caption_scripts[model],
            "cost": measured[0] if measured else None,
        }
        report["candidates"][model] = entry
        if not missing and binding:
            _, cost, latency = measured
            coverage, error = accuracy
            ranks[model] = (-listen, -recall, -coverage, error, cost, latency, model)
    if ranks:
        selected = min(ranks, key=ranks.get)
        entry = report["candidates"][selected]
        report.update(
            release_ready=True,
            selected_voice=_voice(
                selected, shortlist.candidates[selected], operations.rights[selected]
            ),
            monthly_drafts=entry["cost"]["monthly_drafts"],
            monthly_renders=entry["cost"]["monthly_renders"],
        )
    else:
        pending.extend(
            sorted(
                {item for row in report["candidates"].values() for item in row["missing_evidence"]}
            )
        )
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--asr-report", required=True, type=Path)
    listening = parser.add_mutually_exclusive_group()
    listening.add_argument("--listening", type=Path)
    listening.add_argument("--listening-roster", type=Path)
    parser.add_argument("--timing", type=Path)
    parser.add_argument("--operations", type=Path)
    parser.add_argument("--bank", type=Path, default=Path("eval/tts/scripts.json"))
    parser.add_argument("--anchors", type=Path, default=Path("eval/tts/held-out-anchors.json"))
    parser.add_argument("--version", default="tts-v0")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--enforce", action="store_true")
    args = parser.parse_args(argv)
    args.workspace = args.workspace.resolve()
    if not args.workspace.is_relative_to(PRIVATE.resolve()) or args.workspace == PRIVATE.resolve():
        parser.error("held-out workspaces belong under ignored eval/data")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", args.version):
        parser.error("invalid release version")
    try:
        report = assemble(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.output, report)
    except (EvaluationError, OSError, EOFError, KeyError, TypeError, ValueError, wave.Error):
        parser.exit(2, "Could not validate or assemble the narration release evidence.\n")
    return int(args.enforce and not report["release_ready"])


if __name__ == "__main__":
    raise SystemExit(main())
