"""Local quality-judge harness and preregistered non-inferiority margin checks."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

JUDGE_SYSTEM_PROMPT = (
    "You are an impartial writing evaluator. Return only a JSON object with integer scores from 1 to 5."
)


@dataclass(frozen=True)
class JudgeScore:
    fluency: int
    relevance: int
    similarity: int | None = None


def build_judge_prompt(
    prefix: str,
    continuation: str,
    *,
    reference_continuation: str | None = None,
) -> str:
    """Construct the rubric prompt for fluency, prompt relevance and optional source similarity."""
    if reference_continuation is None:
        return (
            "Rate the continuation below on two integer 1-5 scales (1=very poor, 5=excellent):\n"
            "- fluency: grammar, coherence and natural prose\n"
            "- relevance: stays on topic with the opening prefix\n"
            'Return strict JSON: {"fluency": <1-5>, "relevance": <1-5>}\n\n'
            f"OPENING PREFIX:\n{prefix}\n\nCONTINUATION:\n{continuation}"
        )
    return (
        "Rate the revised continuation below on three integer 1-5 scales (1=very poor, 5=excellent):\n"
        "- fluency: grammar, coherence and natural prose\n"
        "- relevance: stays on topic with the opening prefix\n"
        "- similarity: preserves the meaning and argument of the reference continuation\n"
        'Return strict JSON: {"fluency": <1-5>, "relevance": <1-5>, "similarity": <1-5>}\n\n'
        f"OPENING PREFIX:\n{prefix}\n\nREFERENCE:\n{reference_continuation}\n\nREVISED:\n{continuation}"
    )


def parse_judge_response(raw: str, *, expect_similarity: bool = False) -> JudgeScore:
    """Parse strict JSON judge scores and validate 1..5 integer bounds."""
    match = re.search(r"\{[^{}]*\}", raw, flags=re.S)
    if not match:
        raise ValueError("Judge response did not contain a JSON object")
    data = json.loads(match.group(0))
    fluency = int(data["fluency"])
    relevance = int(data["relevance"])
    if not (1 <= fluency <= 5 and 1 <= relevance <= 5):
        raise ValueError(f"Judge scores out of 1..5 range: {data}")
    similarity: int | None = None
    if expect_similarity:
        similarity = int(data["similarity"])
        if not (1 <= similarity <= 5):
            raise ValueError(f"Judge similarity out of 1..5 range: {data}")
    elif "similarity" in data and data["similarity"] is not None:
        similarity = int(data["similarity"])
        if not (1 <= similarity <= 5):
            raise ValueError(f"Judge similarity out of 1..5 range: {data}")
    return JudgeScore(fluency=fluency, relevance=relevance, similarity=similarity)


def evaluate_with_judge(
    judge_fn: Callable[[str], str],
    prefix: str,
    continuation: str,
    *,
    reference_continuation: str | None = None,
    retries: int = 1,
) -> JudgeScore:
    prompt = build_judge_prompt(
        prefix, continuation, reference_continuation=reference_continuation
    )
    last_err: Exception | None = None
    for _ in range(retries + 1):
        try:
            raw = judge_fn(prompt)
            return parse_judge_response(raw, expect_similarity=reference_continuation is not None)
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            last_err = exc
    raise ValueError(f"Judge failed to produce valid JSON after {retries + 1} attempts: {last_err}")


def check_non_inferiority(
    condition_scores: Sequence[float],
    reference_scores: Sequence[float],
    *,
    margin: float = 0.25,
    n_bootstrap: int = 2000,
    seed: int = 42,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Paired bootstrap non-inferiority test: passes when lower CI of (cond - ref) >= -margin."""
    cond = np.asarray(condition_scores, dtype=np.float64)
    ref = np.asarray(reference_scores, dtype=np.float64)
    if cond.shape != ref.shape or cond.ndim != 1 or cond.size == 0:
        raise ValueError("Condition and reference score arrays must be non-empty and identically shaped")
    diffs = cond - ref
    mean_diff = float(diffs.mean())
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, diffs.size, size=(n_bootstrap, diffs.size))
    boot_means = diffs[idx].mean(axis=1)
    ci_low = float(np.quantile(boot_means, alpha / 2.0))
    ci_high = float(np.quantile(boot_means, 1.0 - alpha / 2.0))
    return {
        "n": int(diffs.size),
        "condition_mean": float(cond.mean()),
        "reference_mean": float(ref.mean()),
        "mean_diff": mean_diff,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "margin": float(margin),
        "non_inferior": bool(ci_low >= -abs(margin)),
    }
