from __future__ import annotations

import random
from collections import Counter, defaultdict, deque

import numpy as np
from rapidfuzz.distance import Levenshtein
from vibechecker_media.text import normalized_words

from .asr_data import ACCENTS, SEED, Candidate, Prediction, Recording


def wer(rows, predictions, groups, arm="plain"):
    totals = defaultdict(lambda: [0, 0])
    matched = 0
    for row in rows:
        result = predictions.get((row.id, arm))
        reference = normalized_words(row.reference)
        if result is None or not reference:
            continue
        errors, words = totals[groups[row.id]]
        totals[groups[row.id]] = [
            errors + Levenshtein.distance(reference, normalized_words(result.text)),
            words + len(reference),
        ]
        matched += 1

    counts = list(totals.values())
    errors = sum(pair[0] for pair in counts)
    words = sum(pair[1] for pair in counts)
    ci = None
    if len(counts) >= 2:
        rng = random.Random(SEED)
        draws = []
        for _ in range(2000):
            draw = rng.choices(counts, k=len(counts))
            draws.append(sum(pair[0] for pair in draw) / sum(pair[1] for pair in draw))
        ci = np.percentile(draws, [2.5, 97.5]).tolist()
    return {
        "recordings": matched,
        "groups": len(counts),
        "words": words,
        "errors": errors,
        "rate": errors / words if words else None,
        "interval95": ci,
    }


def occurrences(tokens, term):
    return sum(tokens[i : i + len(term)] == term for i in range(len(tokens) - len(term) + 1))


def glossary(rows, predictions, groups):
    eligible = [row for row in rows if row.terms]
    metrics = {}
    for arm in ("plain", "glossary"):
        counts = Counter()
        for row in eligible:
            result = predictions.get((row.id, arm))
            if result is None:
                continue
            reference = normalized_words(row.reference)
            hypothesis = normalized_words(result.text)
            terms = {tuple(normalized_words(term)) for term in row.terms} - {()}
            for term in sorted(terms):
                expected = occurrences(reference, list(term))
                actual = occurrences(hypothesis, list(term))
                counts["reference_terms"] += expected
                counts["recalled_terms"] += min(expected, actual)
                counts["extra_matches"] += max(0, actual - expected)
        stats = wer(eligible, predictions, groups, arm)
        metrics[arm] = {
            "wer": stats,
            "reference_terms": counts["reference_terms"],
            "recall": (
                counts["recalled_terms"] / counts["reference_terms"]
                if counts["reference_terms"]
                else None
            ),
            "extra_matches": counts["extra_matches"],
        }
    return metrics


def silence(rows, predictions):
    seconds = words = 0
    for row in rows:
        result = predictions.get((row.id, "plain"))
        if row.kind == "silence" and result is not None:
            seconds += row.seconds
            words += len(normalized_words(result.text))
    return {
        "seconds": seconds,
        "words": words,
        "words_per_minute": 60 * words / seconds if seconds else None,
    }


def _matched_anchors(anchors, words):
    starts = defaultdict(deque)
    for word in words:
        tokens = tuple(normalized_words(word.text))
        if tokens:
            starts[tokens].append(word.start_ms)
    matched = 0
    for anchor in sorted(anchors, key=lambda word: word.start_ms):
        candidates = starts[tuple(normalized_words(anchor.text))]
        while candidates and candidates[0] < anchor.start_ms - 2000:
            candidates.popleft()
        if candidates and candidates[0] <= anchor.start_ms + 2000:
            candidates.popleft()
            matched += 1
    return matched


def long_form(rows, predictions):
    results = {}
    for row in rows:
        result = predictions.get((row.id, "plain"))
        if row.kind != "long" or result is None:
            continue
        counts = results.setdefault(row.source, Counter())
        counts["recordings"] += 1
        counts["two_hour_recordings"] += row.seconds >= 7200
        counts["runtime_seconds"] += result.seconds
        hypothesis = normalized_words(result.text)
        words = sorted(
            (word for word in result.words if word.end_ms <= row.seconds * 1000),
            key=lambda word: word.start_ms,
        )
        tokens = normalized_words(" ".join(word.text for word in words))
        counts["predicted_words"] += len(hypothesis)
        counts["timed_words"] += sum(
            op.src_end - op.src_start
            for op in Levenshtein.opcodes(hypothesis, tokens)
            if op.tag == "equal"
        )
        counts["anchors"] += len(row.anchors)
        counts["accurate_anchors"] += _matched_anchors(row.anchors, words)
        for window, reference, start, end in (
            ("first", row.first_reference, 0, 900_000),
            ("last", row.last_reference, row.seconds * 1000 - 900_000, row.seconds * 1000),
        ):
            expected = normalized_words(reference)
            observed = normalized_words(
                " ".join(word.text for word in words if start <= word.start_ms < end)
            )
            counts[f"{window}_words"] += len(expected)
            counts[f"{window}_errors"] += Levenshtein.distance(expected, observed)

    metrics = {}
    for source, counts in sorted(results.items()):
        first = counts["first_errors"] / counts["first_words"] if counts["first_words"] else None
        last = counts["last_errors"] / counts["last_words"] if counts["last_words"] else None
        metrics[source] = {
            "recordings": counts["recordings"],
            "two_hour_recordings": counts["two_hour_recordings"],
            "runtime_seconds": counts["runtime_seconds"],
            "first_wer": first,
            "last_wer": last,
            "drift": last - first if first is not None and last is not None else None,
            "timed_fraction": (
                counts["timed_words"] / counts["predicted_words"]
                if counts["predicted_words"]
                else 0
            ),
            "anchors": counts["anchors"],
            "accurate_anchors": counts["accurate_anchors"],
            "anchor_accuracy": counts["accurate_anchors"] / counts["anchors"],
        }
    return metrics


def _has_wer(stat, minimum_groups, minimum_words):
    return (
        stat["groups"] >= minimum_groups
        and stat["words"] >= minimum_words
        and stat["rate"] <= 0.20
        and stat["interval95"][1] <= 0.25
    )


def score(
    candidate: Candidate,
    rows: list[Recording],
    predictions: dict[tuple[str, str], Prediction],
    groups: dict[str, str],
) -> dict:
    dev = [row for row in rows if row.split == "dev" and row.kind != "silence"]
    test = [row for row in rows if row.split == "test"]
    prospective = [row for row in rows if row.split == "prospective"]
    accent_metrics = {
        accent: wer(
            [row for row in test if row.accent == accent and row.kind != "silence"],
            predictions,
            groups,
        )
        for accent in ACCENTS
    }
    sources = {
        source: wer(
            [row for row in test if row.source == source and row.kind != "silence"],
            predictions,
            groups,
        )
        for source in sorted({row.source for row in test if row.kind != "silence"})
    }
    rates = [metrics["rate"] for metrics in accent_metrics.values()]
    control = rates[-1]
    worst = max(rates) if all(rate is not None for rate in rates) else None
    ratio = max(rates[:-1]) / control if worst is not None and control else None
    if worst == 0:
        ratio = 1.0
    lecture_wer = wer(prospective, predictions, groups)
    terms = glossary(test, predictions, groups)
    plain, biased = terms["plain"], terms["glossary"]
    quiet = silence(test, predictions)
    long = long_form(test, predictions)
    missing_plain = sum((row.id, "plain") not in predictions for row in test + prospective)
    missing_glossary = sum(
        1 for row in test if row.terms and (row.id, "glossary") not in predictions
    )
    gates = {
        "complete_comparison": bool(test and prospective) and not missing_plain,
        "accent_wer": all(_has_wer(stat, 8, 2000) for stat in accent_metrics.values()),
        "accent_ratio": ratio is not None and ratio <= 2,
        "prospective_wer": 20 <= len(prospective) <= 30 and _has_wer(lecture_wer, 20, 1),
        "glossary": (
            candidate.glossary
            and not missing_plain
            and not missing_glossary
            and plain["reference_terms"] >= 100
            and biased["reference_terms"] >= 100
            and biased["recall"] >= max(plain["recall"], 0.85)
            and biased["wer"]["rate"] <= plain["wer"]["rate"] + 0.01
        ),
        "silence": quiet["seconds"] >= 1200 and quiet["words_per_minute"] <= 0.5,
        "long_form": {"nptel", "earnings21"} <= long.keys()
        and all(
            item["drift"] is not None
            and item["drift"] <= 0.05
            and item["timed_fraction"] >= 0.95
            and item["anchor_accuracy"] >= 0.95
            for item in long.values()
        ),
        "runtime": (
            candidate.serving_runtime_seconds is not None
            and candidate.serving_runtime_seconds <= 1800
            and any(item["two_hour_recordings"] for item in long.values())
        ),
        "cost": candidate.cost_per_hour is not None and candidate.cost_reviewed,
    }
    return {
        "artifact": candidate.artifact,
        "runtime_verified": candidate.runtime_verified,
        "prediction_digest": candidate.predictions_file,
        "domain": candidate.domain,
        "dev_wer": wer(dev, predictions, groups),
        **(
            {"dev_glossary": glossary(dev, predictions, groups)}
            if any(row.terms for row in dev)
            else {}
        ),
        "dev_accent_wer": {
            accent: wer([row for row in dev if row.accent == accent], predictions, groups)
            for accent in ACCENTS
        },
        "dev_recognition_seconds": sum(
            predictions[(row.id, "plain")].seconds
            for row in dev
            if (row.id, "plain") in predictions
        ),
        "accent_wer": accent_metrics,
        "source_wer": sources,
        "worst_slice_wer": worst,
        "worst_accent_ratio": ratio,
        "prospective_wer": lecture_wer,
        "glossary": terms,
        "silence": quiet,
        "long_form": long,
        "serving_runtime_seconds": candidate.serving_runtime_seconds,
        "cost_per_audio_hour": candidate.cost_per_hour,
        "missing_predictions": {"plain": missing_plain, "glossary": missing_glossary},
        "gates": gates,
        "passed": all(gates.values()),
    }
