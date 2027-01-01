"""Study layer: dev/confirmatory pools, manifest freeze, preregistration guard, stats and runners."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
from scipy.stats import binomtest

from .cache import ResearchCache, normalized_fingerprint, text_sha256
from .directions import (
    compute_signature_from_means,
    layerwise_cosine,
    membership_sha256,
    select_detector_agnostic_layer,
)
from .reports import SCHEMA_VERSION, validate_report


class ConfirmatoryGuardError(RuntimeError):
    """Raised when a confirmatory run lacks a filed matching preregistration."""


@dataclass(frozen=True)
class PrefixItem:
    prefix_sha256: str
    source_group: str
    dataset: str
    split: str
    writer: str
    word_count: int
    text: str


def assign_study_bucket(
    source_group: str,
    *,
    salt: str = "study1-v1",
    dev_ratio: float = 0.35,
) -> Literal["development", "confirmatory"]:
    """Deterministically partition source groups into disjoint development and confirmatory pools."""
    h = hashlib.sha256(f"{salt}:{source_group}".encode("utf-8")).hexdigest()
    frac = int(h[:8], 16) / float(16**8)
    return "development" if frac < dev_ratio else "confirmatory"


def extract_opening_prefix(
    text: str,
    *,
    min_words: int = 60,
    max_words: int = 100,
) -> str | None:
    """Extract a clean opening prefix of [min_words, max_words] words, preferring sentence boundaries."""
    words = text.split()
    if len(words) < min_words:
        return None
    candidate = " ".join(words[:max_words])
    # Trim back to last sentence terminator if one falls after min_words
    for match in reversed(list(re.finditer(r"[.!?](?:\s|$)", candidate))):
        trimmed = candidate[: match.end()].strip()
        if len(trimmed.split()) >= min_words:
            return trimmed
    return candidate


def build_prefix_pool(
    examples: Iterable[Any],
    *,
    bucket: Literal["development", "confirmatory"],
    min_prefix_words: int = 60,
    max_prefix_words: int = 100,
    limit: int | None = None,
    seed: int = 42,
    salt: str = "study1-v1",
    cache: ResearchCache | None = None,
) -> list[PrefixItem]:
    """Select deterministic, source-group-disjoint human opening prefixes for a study bucket."""
    candidates: list[tuple[str, PrefixItem]] = []
    seen_groups: set[str] = set()
    for ex in examples:
        if ex.label != 0:
            continue
        group = ex.source_group or normalized_fingerprint(ex.text)
        if group in seen_groups:
            continue
        if assign_study_bucket(group, salt=salt) != bucket:
            continue
        prefix = extract_opening_prefix(
            ex.text, min_words=min_prefix_words, max_words=max_prefix_words
        )
        if prefix is None:
            continue
        seen_groups.add(group)
        p_sha = cache.put_text(prefix) if cache is not None else text_sha256(prefix)
        rank = hashlib.sha256(f"{seed}:{salt}:{group}".encode("utf-8")).hexdigest()
        candidates.append(
            (
                rank,
                PrefixItem(
                    prefix_sha256=p_sha,
                    source_group=group,
                    dataset=str(ex.dataset),
                    split=str(ex.split),
                    writer=str(ex.writer),
                    word_count=len(prefix.split()),
                    text=prefix,
                ),
            )
        )
    candidates.sort(key=lambda pair: pair[0])
    chosen = [item for _, item in candidates]
    return chosen[:limit] if limit is not None else chosen


def canonical_manifest_bytes(manifest: dict[str, Any]) -> bytes:
    return (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def manifest_digest(manifest: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_manifest_bytes(manifest)).hexdigest()


def build_study_manifest(
    *,
    study: str,
    bucket: Literal["development", "confirmatory"],
    prefix_items: Sequence[PrefixItem],
    models: dict[str, str],
    seeds: Sequence[int],
    parameters: dict[str, Any],
) -> dict[str, Any]:
    """Build a text-free canonical study manifest capturing memberships by hash."""
    prefix_hashes = [item.prefix_sha256 for item in prefix_items]
    group_hashes = [
        hashlib.sha256(item.source_group.encode("utf-8")).hexdigest() for item in prefix_items
    ]
    return {
        "schema_version": "steer-manifest-v1",
        "study": study,
        "bucket": bucket,
        "n_prefixes": len(prefix_items),
        "prefix_membership_sha256": membership_sha256(prefix_hashes),
        "group_membership_sha256": membership_sha256(group_hashes),
        "prefix_hashes": prefix_hashes,
        "models": dict(sorted(models.items())),
        "seeds": [int(s) for s in seeds],
        "parameters": parameters,
    }


def freeze_manifest(manifest: dict[str, Any], path: Path) -> str:
    """Write canonical manifest JSON with its self-digest sidecar; refuse overwriting with changes."""
    out = Path(path)
    data = canonical_manifest_bytes(manifest)
    digest = hashlib.sha256(data).hexdigest()
    if out.exists():
        existing = hashlib.sha256(out.read_bytes()).hexdigest()
        if existing != digest:
            raise ValueError(
                f"Refusing to overwrite frozen manifest {out} (existing {existing} != new {digest})"
            )
        return digest
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return digest


def verify_confirmatory_preregistration(
    manifest: dict[str, Any],
    preregistration_path: Path | None,
) -> str:
    """Enforce RFC-011 section 6: confirmatory runs require a filed matching preregistration."""
    if preregistration_path is None:
        raise ConfirmatoryGuardError(
            "Confirmatory run refused: --preregistration path is required"
        )
    path = Path(preregistration_path)
    if not path.is_file():
        raise ConfirmatoryGuardError(f"Confirmatory run refused: preregistration not found at {path}")
    text = path.read_text(encoding="utf-8")
    digest = manifest_digest(manifest)

    status_match = re.search(
        r"(?im)^(?:[-*]\s+)?\*{0,2}status\*{0,2}\s*[:=]\*{0,2}\s*`?([a-z_-]+)`?",
        text,
    )
    status = status_match.group(1).casefold() if status_match else "unknown"
    if status != "filed":
        raise ConfirmatoryGuardError(
            f"Confirmatory run refused: preregistration status is {status!r}, must be 'filed'"
        )
    if digest not in text:
        raise ConfirmatoryGuardError(
            f"Confirmatory run refused: manifest digest {digest} not committed in {path}"
        )
    return digest


def wilson_interval(k: int, n: int, *, z: float = 1.959963984540054) -> tuple[float, float]:
    """95% Wilson score interval for a binomial proportion k/n."""
    if n <= 0 or k < 0 or k > n:
        raise ValueError(f"Invalid binomial counts k={k}, n={n}")
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)
    low = 0.0 if k == 0 else max(0.0, center - half)
    high = 1.0 if k == n else min(1.0, center + half)
    return (low, high)


def mcnemar_exact(both_pos: int, a_only: int, b_only: int, both_neg: int) -> float:
    """Exact two-sided McNemar test p-value on discordant paired outcomes."""
    _ = (both_pos, both_neg)
    discordant = a_only + b_only
    if discordant == 0:
        return 1.0
    return float(binomtest(min(a_only, b_only), discordant, 0.5, alternative="two-sided").pvalue)


def paired_grouped_bootstrap(
    values_a: Sequence[float],
    values_b: Sequence[float],
    groups: Sequence[str],
    *,
    n_bootstrap: int = 2000,
    seed: int = 42,
    alpha: float = 0.05,
) -> dict[str, float]:
    """Paired cluster bootstrap CI for mean(values_b - values_a) resampled by source group."""
    a = np.asarray(values_a, dtype=np.float64)
    b = np.asarray(values_b, dtype=np.float64)
    if not (a.shape == b.shape and a.ndim == 1 and len(groups) == a.size and a.size > 0):
        raise ValueError("Paired arrays and groups must have identical non-zero length")
    diffs = b - a
    by_group: dict[str, list[float]] = {}
    for g, d in zip(groups, diffs, strict=True):
        by_group.setdefault(str(g), []).append(float(d))
    group_arrays = [np.asarray(vals, dtype=np.float64) for vals in by_group.values()]
    n_groups = len(group_arrays)
    rng = np.random.default_rng(seed)
    boot = np.empty(n_bootstrap, dtype=np.float64)
    for i in range(n_bootstrap):
        sampled = rng.integers(0, n_groups, size=n_groups)
        concat = np.concatenate([group_arrays[idx] for idx in sampled])
        boot[i] = float(concat.mean())
    return {
        "n_items": int(a.size),
        "n_groups": int(n_groups),
        "mean_diff": float(diffs.mean()),
        "ci_low": float(np.quantile(boot, alpha / 2.0)),
        "ci_high": float(np.quantile(boot, 1.0 - alpha / 2.0)),
    }


def holm_bonferroni(p_values: Sequence[float]) -> list[float]:
    """Holm step-down adjusted p-values preserving input order."""
    m = len(p_values)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: float(p_values[i]))
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, (m - rank) * float(p_values[idx]))
        running_max = max(running_max, val)
        adjusted[idx] = running_max
    return adjusted


def summarize_signature_stability(
    *,
    base_means_small: dict[int, Sequence[np.ndarray]],
    instruct_means_small: dict[int, Sequence[np.ndarray]],
    base_means_large: dict[int, Sequence[np.ndarray]],
    instruct_means_large: dict[int, Sequence[np.ndarray]],
    backend: str,
    code_revision: str,
    manifest: dict[str, Any],
    duration_seconds: float,
    small_n: int = 25,
    large_n: int = 100,
) -> dict[str, Any]:
    """Build a schema-validated numeric report comparing small-n vs large-n signature estimates."""
    dirs_small, seps_small = compute_signature_from_means(base_means_small, instruct_means_small)
    dirs_large, seps_large = compute_signature_from_means(base_means_large, instruct_means_large)
    cosines = layerwise_cosine(dirs_small, dirs_large)
    best_small = select_detector_agnostic_layer(seps_small)
    best_large = select_detector_agnostic_layer(seps_large)
    report = {
        "schema_version": SCHEMA_VERSION,
        "study": str(manifest["study"]),
        "backend": backend,
        "code_revision": code_revision,
        "manifest_sha256": manifest_digest(manifest),
        "models": dict(manifest["models"]),
        "seeds": list(manifest["seeds"]),
        "duration_seconds": round(float(duration_seconds), 4),
        "metrics": {
            "small_n": int(small_n),
            "large_n": int(large_n),
            "detector_agnostic_layer_small": int(best_small),
            "detector_agnostic_layer_large": int(best_large),
            "mean_cosine": float(np.mean(list(cosines.values()))),
            "min_cosine": float(np.min(list(cosines.values()))),
            "layer_cosines": {f"layer_{k}": round(float(v), 6) for k, v in sorted(cosines.items())},
            "layer_separations_large": {
                f"layer_{k}": round(float(v), 6) for k, v in sorted(seps_large.items())
            },
        },
    }
    return validate_report(report)


def summarize_rq1_paired_conditions(
    *,
    condition_scores: dict[str, list[dict[str, Any]]],
    groups: Sequence[str],
    backend: str,
    code_revision: str,
    manifest: dict[str, Any],
    duration_seconds: float,
    preregistration_path: Path | None = None,
) -> dict[str, Any]:
    """Summarize paired RQ1 detector outcomes across conditions with McNemar, Wilson and bootstrap."""
    if manifest.get("bucket") == "confirmatory":
        verify_confirmatory_preregistration(manifest, preregistration_path)

    if "instruct" not in condition_scores:
        raise ValueError("RQ1 summary requires an 'instruct' reference condition")

    instruct_rows = condition_scores["instruct"]
    n = len(instruct_rows)
    if n == 0:
        raise ValueError("Empty condition_scores")

    def _deep_high(row: dict[str, Any]) -> bool:
        d = row.get("deep", {})
        return (not d.get("refused", True)) and d.get("band") == "high"

    def _deep_index(row: dict[str, Any]) -> float:
        d = row.get("deep", {})
        return float(d.get("index", 0.0))

    per_condition: dict[str, Any] = {}
    paired_vs_instruct: dict[str, Any] = {}
    inst_flags = [_deep_high(r) for r in instruct_rows]
    inst_idx = [_deep_index(r) for r in instruct_rows]

    raw_pvals: list[tuple[str, float]] = []
    for cond, rows in sorted(condition_scores.items()):
        if len(rows) != n:
            raise ValueError(f"Condition {cond} has {len(rows)} rows, expected {n}")
        flags = [_deep_high(r) for r in rows]
        indices = [_deep_index(r) for r in rows]
        high_k = sum(flags)
        w_low, w_high = wilson_interval(high_k, n)

        pair_binoc = [
            float(r["pair_closed_forms"]["binoculars"])
            for r in rows
            if "pair_closed_forms" in r and not r["pair_closed_forms"].get("refused", True)
        ]
        pair_fdg = [
            float(r["pair_closed_forms"]["fast_detect_gpt"])
            for r in rows
            if "pair_closed_forms" in r and not r["pair_closed_forms"].get("refused", True)
        ]
        per_condition[cond] = {
            "n": n,
            "deep_high_count": high_k,
            "deep_high_rate": round(high_k / n, 6),
            "deep_high_wilson_low": round(w_low, 6),
            "deep_high_wilson_high": round(w_high, 6),
            "deep_index_mean": round(float(np.mean(indices)), 4),
            "binoculars_mean": round(float(np.mean(pair_binoc)), 6) if pair_binoc else None,
            "fast_detect_gpt_mean": round(float(np.mean(pair_fdg)), 6) if pair_fdg else None,
        }

        if cond != "instruct":
            both_pos = sum(1 for a, b in zip(inst_flags, flags, strict=True) if a and b)
            a_only = sum(1 for a, b in zip(inst_flags, flags, strict=True) if a and not b)
            b_only = sum(1 for a, b in zip(inst_flags, flags, strict=True) if not a and b)
            both_neg = sum(1 for a, b in zip(inst_flags, flags, strict=True) if not a and not b)
            pval = mcnemar_exact(both_pos, a_only, b_only, both_neg)
            boot = paired_grouped_bootstrap(inst_idx, indices, groups)
            paired_vs_instruct[cond] = {
                "mcnemar_p": round(pval, 8),
                "both_high": both_pos,
                "instruct_only_high": a_only,
                "condition_only_high": b_only,
                "neither_high": both_neg,
                "deep_index_diff_mean": round(boot["mean_diff"], 4),
                "deep_index_diff_ci_low": round(boot["ci_low"], 4),
                "deep_index_diff_ci_high": round(boot["ci_high"], 4),
            }
            raw_pvals.append((cond, pval))

    if raw_pvals:
        adj = holm_bonferroni([p for _, p in raw_pvals])
        for (cond, _), adj_p in zip(raw_pvals, adj, strict=True):
            paired_vs_instruct[cond]["mcnemar_p_holm"] = round(adj_p, 8)

    report = {
        "schema_version": SCHEMA_VERSION,
        "study": str(manifest["study"]),
        "backend": backend,
        "code_revision": code_revision,
        "manifest_sha256": manifest_digest(manifest),
        "models": dict(manifest["models"]),
        "seeds": list(manifest["seeds"]),
        "duration_seconds": round(float(duration_seconds), 4),
        "metrics": {
            "conditions": per_condition,
            "paired_vs_instruct": paired_vs_instruct,
        },
    }
    return validate_report(report)


def summarize_rq4_latency_and_agreement(
    *,
    per_signal_latencies: dict[str, Sequence[float]],
    per_signal_agreements: dict[str, Sequence[dict[str, float]]],
    backend: str,
    code_revision: str,
    manifest: dict[str, Any],
    duration_seconds: float,
    preregistration_path: Path | None = None,
) -> dict[str, Any]:
    """Summarize RQ4 per-signal attribution latency percentiles and causal agreement."""
    if manifest.get("bucket") == "confirmatory":
        verify_confirmatory_preregistration(manifest, preregistration_path)

    signals_summary: dict[str, Any] = {}
    for sig, lats in sorted(per_signal_latencies.items()):
        arr = np.asarray(lats, dtype=np.float64)
        aggs = list(per_signal_agreements.get(sig, ()))
        entry: dict[str, Any] = {
            "n": int(arr.size),
            "latency_p50_s": round(float(np.percentile(arr, 50)), 4) if arr.size else 0.0,
            "latency_p95_s": round(float(np.percentile(arr, 95)), 4) if arr.size else 0.0,
            "latency_mean_s": round(float(arr.mean()), 4) if arr.size else 0.0,
        }
        if aggs:
            entry["spearman_rho_mean"] = round(
                float(np.mean([a["spearman_rho"] for a in aggs])), 6
            )
            entry["precision_at_k_mean"] = round(
                float(np.mean([a["precision_at_k"] for a in aggs])), 6
            )
        signals_summary[sig] = entry

    report = {
        "schema_version": SCHEMA_VERSION,
        "study": str(manifest["study"]),
        "backend": backend,
        "code_revision": code_revision,
        "manifest_sha256": manifest_digest(manifest),
        "models": dict(manifest["models"]),
        "seeds": list(manifest["seeds"]),
        "duration_seconds": round(float(duration_seconds), 4),
        "metrics": {"signals": signals_summary},
    }
    return validate_report(report)


def current_timestamp_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
