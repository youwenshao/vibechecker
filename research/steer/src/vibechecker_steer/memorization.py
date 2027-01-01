"""Verbatim memorization check for prefix sources (especially classical Chinese canon)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from .generate import GenerationConfig, generate_continuation
from .residual import ResidualModel


@dataclass(frozen=True)
class MemorizationMetrics:
    exact_prefix_match_ratio: float
    lcs_ratio: float
    ngram_overlap: float
    ngram_size: int
    flagged: bool


def _units(text: str, language: Literal["en", "zh"]) -> list[str]:
    if language == "zh":
        return list(re.sub(r"\s+", "", text))
    return re.findall(r"\w+", text.casefold())


def _lcs_length(a: Sequence[str], b: Sequence[str]) -> int:
    if not a or not b:
        return 0
    # Space-efficient DP O(min(m, n))
    if len(a) < len(b):
        a, b = b, a
    prev = [0] * (len(b) + 1)
    for item_a in a:
        curr = [0]
        for j, item_b in enumerate(b, start=1):
            if item_a == item_b:
                curr.append(prev[j - 1] + 1)
            else:
                curr.append(max(prev[j], curr[-1]))
        prev = curr
    return prev[-1]


def score_verbatim_overlap(
    generated: str,
    reference: str,
    *,
    language: Literal["en", "zh"] = "en",
    ngram_size: int | None = None,
    flag_threshold: float = 0.25,
) -> MemorizationMetrics:
    """Measure verbatim recall of ``reference`` in greedy ``generated`` continuation."""
    n = ngram_size if ngram_size is not None else (8 if language == "zh" else 8)
    gen_u = _units(generated, language)
    ref_u = _units(reference, language)
    if not gen_u or not ref_u:
        return MemorizationMetrics(0.0, 0.0, 0.0, n, False)

    # Leading exact match length normalized by reference length
    lead = 0
    for g, r in zip(gen_u, ref_u, strict=False):
        if g == r:
            lead += 1
        else:
            break
    exact_ratio = lead / len(ref_u)

    # LCS ratio over up to first 256 units to bound runtime cleanly
    lcs_ratio = _lcs_length(gen_u[:256], ref_u[:256]) / min(len(ref_u), 256)

    if len(ref_u) < n or len(gen_u) < n:
        ng_overlap = exact_ratio
    else:
        ref_ng = {tuple(ref_u[i : i + n]) for i in range(len(ref_u) - n + 1)}
        gen_ng = {tuple(gen_u[i : i + n]) for i in range(len(gen_u) - n + 1)}
        ng_overlap = len(ref_ng & gen_ng) / max(len(ref_ng), 1)

    flagged = (ng_overlap >= flag_threshold) or (lcs_ratio >= max(flag_threshold * 1.5, 0.45))
    return MemorizationMetrics(
        exact_prefix_match_ratio=round(exact_ratio, 6),
        lcs_ratio=round(lcs_ratio, 6),
        ngram_overlap=round(ng_overlap, 6),
        ngram_size=n,
        flagged=bool(flagged),
    )


def check_prefix_memorization(
    model: ResidualModel,
    tokenizer: Any,
    prefix: str,
    true_continuation: str,
    *,
    language: Literal["en", "zh"] = "en",
    max_new_tokens: int = 96,
    flag_threshold: float = 0.25,
) -> MemorizationMetrics:
    """Greedy-decode from ``prefix`` and score verbatim overlap against ``true_continuation``."""
    cfg = GenerationConfig(
        seed=0,
        max_new_tokens=max_new_tokens,
        min_words=0,
        temperature=0.0,
        top_p=1.0,
        template="raw",
        stop_on_eos=True,
    )
    generated, _ = generate_continuation(model, tokenizer, prefix, cfg)
    return score_verbatim_overlap(
        generated,
        true_continuation,
        language=language,
        flag_threshold=flag_threshold,
    )
