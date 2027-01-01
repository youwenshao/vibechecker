"""RQ4 focus-signal attribution: clause segmenter, causal KL, IG, attention/rollout and self-report."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from scipy.stats import spearmanr

from .residual import ResidualModel


@dataclass(frozen=True)
class Clause:
    index: int
    start: int
    end: int
    text: str


_EN_SPLIT_RE = re.compile(r"(?<=[.!?;:])\s+|(?<=,)\s+")
_ZH_SPLIT_RE = re.compile(r"(?<=[。！？；，、：])")


def segment_clauses(text: str, *, language: Literal["en", "zh"] = "en") -> list[Clause]:
    """Deterministically segment ``text`` into non-empty clauses with exact character spans."""
    if not text or not text.strip():
        return []
    pattern = _ZH_SPLIT_RE if language == "zh" else _EN_SPLIT_RE
    min_len = 4 if language == "zh" else 20

    raw_spans: list[tuple[int, int]] = []
    pos = 0
    for match in pattern.finditer(text):
        end = match.start()
        if end > pos:
            raw_spans.append((pos, end))
        pos = match.end()
    if pos < len(text):
        raw_spans.append((pos, len(text)))

    merged: list[tuple[int, int]] = []
    for start, end in raw_spans:
        piece = text[start:end].strip()
        if not piece:
            continue
        if merged and len(piece) < min_len:
            prev_s, _ = merged[-1]
            merged[-1] = (prev_s, end)
        else:
            merged.append((start, end))

    if len(merged) > 1 and len(text[merged[0][0] : merged[0][1]].strip()) < min_len:
        first_s, _ = merged[0]
        _, second_e = merged[1]
        merged = [(first_s, second_e), *merged[2:]]

    return [
        Clause(index=i, start=s, end=e, text=text[s:e])
        for i, (s, e) in enumerate(merged)
    ]


def map_clauses_to_tokens(
    tokenizer: Any,
    text: str,
    clauses: Sequence[Clause],
) -> tuple[list[int], list[tuple[int, int]]]:
    """Tokenize ``text`` and return (token_ids, [(tok_start, tok_end), ...]) per clause."""
    ids = list(tokenizer.encode(text, add_special_tokens=False))
    if not clauses:
        return ids, []

    # Fast exact path when a HuggingFace fast tokenizer supports offset mappings
    try:
        enc = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)
        offsets = enc.get("offset_mapping")
        if offsets and len(offsets) == len(ids):
            ranges: list[tuple[int, int]] = []
            for cl in clauses:
                tok_indices = [
                    i
                    for i, (ts, te) in enumerate(offsets)
                    if te > cl.start and ts < cl.end
                ]
                if tok_indices:
                    ranges.append((tok_indices[0], tok_indices[-1] + 1))
                else:
                    ranges.append((0, 0))
            return ids, ranges
    except Exception:
        pass

    # Fallback: cumulative prefix tokenization alignment
    ranges = []
    prev_tok = 0
    for idx, cl in enumerate(clauses):
        if idx == len(clauses) - 1:
            end_tok = len(ids)
        else:
            end_tok = min(len(ids), len(tokenizer.encode(text[: cl.end], add_special_tokens=False)))
        start_tok = min(prev_tok, end_tok)
        ranges.append((start_tok, end_tok))
        prev_tok = end_tok
    return ids, ranges


def compute_attention_rollout(layer_attentions: Sequence[np.ndarray]) -> np.ndarray:
    """Attention rollout across layers (Abnar & Zuidema, ACL 2020).

    Args:
        layer_attentions: sequence of arrays each of shape ``(H, S, S)`` or ``(S, S)``.

    Returns:
        Rollout matrix of shape ``(S, S)`` where row ``i`` gives attention flow from token ``i``.
    """
    if not layer_attentions:
        raise ValueError("layer_attentions must be non-empty")
    rollout: np.ndarray | None = None
    for raw in layer_attentions:
        arr = np.asarray(raw, dtype=np.float64)
        mean_attn = arr.mean(axis=0) if arr.ndim == 3 else arr
        seq = mean_attn.shape[-1]
        aug = 0.5 * mean_attn + 0.5 * np.eye(seq, dtype=np.float64)
        aug = aug / np.maximum(aug.sum(axis=-1, keepdims=True), 1e-12)
        rollout = aug if rollout is None else aug @ rollout
    assert rollout is not None
    return rollout


def _aggregate_span_scores(
    token_scores: np.ndarray,
    clause_token_ranges: Sequence[tuple[int, int]],
    *,
    mode: Literal["sum", "mean"] = "sum",
) -> list[float]:
    scores: list[float] = []
    for start, end in clause_token_ranges:
        if end <= start:
            scores.append(0.0)
        else:
            seg = token_scores[start:end]
            scores.append(float(seg.sum() if mode == "sum" else seg.mean()))
    return scores


def attention_clause_scores(
    model: ResidualModel,
    context_ids: Sequence[int],
    target_ids: Sequence[int],
    clause_token_ranges: Sequence[tuple[int, int]],
) -> tuple[dict[str, list[float]], float]:
    """Compute raw last-layer attention and full attention rollout onto each context clause."""
    import mlx.core as mx

    t0 = time.perf_counter()
    full_ids = list(context_ids) + list(target_ids[:-1])
    ctx_len = len(context_ids)
    k = len(target_ids)
    with mx.stream(model.device):
        out = model.forward(mx.array([full_ids], dtype=mx.int32), capture_attention=True)
        layer_mats = []
        for idx in range(model.num_layers):
            att = out.attentions[idx][0].astype(mx.float32)
            mx.eval(att)
            layer_mats.append(np.array(att, dtype=np.float64))

    # Query positions predicting the k target tokens are [ctx_len - 1, ..., ctx_len + k - 2]
    q_slice = slice(ctx_len - 1, ctx_len - 1 + k)
    last_layer_tok = layer_mats[-1].mean(axis=0)[q_slice, :ctx_len].mean(axis=0)
    rollout_mat = compute_attention_rollout(layer_mats)
    rollout_tok = rollout_mat[q_slice, :ctx_len].mean(axis=0)

    elapsed = time.perf_counter() - t0
    return (
        {
            "attention_raw": _aggregate_span_scores(last_layer_tok, clause_token_ranges, mode="sum"),
            "attention_rollout": _aggregate_span_scores(rollout_tok, clause_token_ranges, mode="sum"),
        },
        elapsed,
    )


def _target_log_probs(model: ResidualModel, prefix_ids: Sequence[int], target_ids: Sequence[int]) -> np.ndarray:
    """Return log-probability arrays of shape (k, vocab) for predicting ``target_ids``."""
    import mlx.core as mx

    full = list(prefix_ids) + list(target_ids[:-1])
    ctx_len = len(prefix_ids)
    k = len(target_ids)
    with mx.stream(model.device):
        out = model.forward(mx.array([full], dtype=mx.int32))
        logits = out.logits[0, ctx_len - 1 : ctx_len - 1 + k, :].astype(mx.float32)
        log_probs = logits - mx.logsumexp(logits, axis=-1, keepdims=True)
        mx.eval(log_probs)
        return np.array(log_probs, dtype=np.float64)


def causal_clause_kl(
    model: ResidualModel,
    context_ids: Sequence[int],
    target_ids: Sequence[int],
    clause_token_ranges: Sequence[tuple[int, int]],
    *,
    corruption: Literal["remove", "mask"] = "remove",
    mask_token_id: int = 0,
) -> tuple[list[float], float]:
    """Causal ablation reference: mean KL(P_clean || P_corrupt) over the next k tokens per clause."""
    t0 = time.perf_counter()
    clean_logp = _target_log_probs(model, context_ids, target_ids)
    clean_p = np.exp(clean_logp)
    ctx_list = list(context_ids)
    scores: list[float] = []

    for start, end in clause_token_ranges:
        if end <= start or (start == 0 and end >= len(ctx_list)):
            scores.append(0.0)
            continue
        if corruption == "remove":
            corrupted = ctx_list[:start] + ctx_list[end:]
        elif corruption == "mask":
            corrupted = ctx_list[:start] + [mask_token_id] * (end - start) + ctx_list[end:]
        else:
            raise ValueError(f"Unsupported corruption method: {corruption!r}")
        if not corrupted:
            scores.append(0.0)
            continue
        corrupt_logp = _target_log_probs(model, corrupted, target_ids)
        kl = float(np.sum(clean_p * (clean_logp - corrupt_logp), axis=-1).mean())
        scores.append(max(0.0, kl))

    elapsed = time.perf_counter() - t0
    return scores, elapsed


def integrated_gradients_clause_scores(
    model: ResidualModel,
    context_ids: Sequence[int],
    target_ids: Sequence[int],
    clause_token_ranges: Sequence[tuple[int, int]],
    *,
    steps: int = 16,
) -> tuple[list[float], float]:
    """Integrated gradients on context input embeddings for log P(target_ids | context)."""
    import mlx.core as mx

    t0 = time.perf_counter()
    ctx_len = len(context_ids)
    k = len(target_ids)
    tail_ids = list(target_ids[:-1])
    targets_arr = mx.array(list(target_ids), dtype=mx.int32)[:, None]

    with mx.stream(model.device):
        ctx_embeds = model.embed(mx.array([list(context_ids)], dtype=mx.int32)).astype(mx.float32)
        tail_embeds = (
            model.embed(mx.array([tail_ids], dtype=mx.int32)).astype(mx.float32)
            if tail_ids
            else None
        )
        mx.eval(ctx_embeds)
        if tail_embeds is not None:
            mx.eval(tail_embeds)

        def loss_fn(scaled_ctx_embeds):
            embeds = (
                mx.concatenate([scaled_ctx_embeds, tail_embeds], axis=1)
                if tail_embeds is not None
                else scaled_ctx_embeds
            )
            out = model.forward(inputs_embeds=embeds.astype(model.inner.embed_tokens.weight.dtype))
            logits = out.logits[0, ctx_len - 1 : ctx_len - 1 + k, :].astype(mx.float32)
            log_probs = logits - mx.logsumexp(logits, axis=-1, keepdims=True)
            chosen = mx.take_along_axis(log_probs, targets_arr, axis=-1)[:, 0]
            return mx.sum(chosen)

        grad_fn = mx.grad(loss_fn)
        grad_sum = mx.zeros_like(ctx_embeds)
        for step in range(steps):
            alpha = (step + 0.5) / float(steps)
            g = grad_fn(ctx_embeds * alpha)
            mx.eval(g)
            grad_sum = grad_sum + g
        ig = (ctx_embeds * (grad_sum / float(steps)))[0]
        # Positive L2 magnitude per token aggregates directional contributions across embedding dims
        tok_attr = mx.sqrt(mx.sum(mx.square(ig), axis=-1))
        mx.eval(tok_attr)
        tok_np = np.array(tok_attr, dtype=np.float64)

    elapsed = time.perf_counter() - t0
    return _aggregate_span_scores(tok_np, clause_token_ranges, mode="sum"), elapsed


def build_self_report_prompt(clauses: Sequence[Clause], continuation: str) -> str:
    """Spaceship-style focus monitor prompt asking the model which context clauses mattered most."""
    numbered = "\n".join(f"[{cl.index}] {cl.text}" for cl in clauses)
    return (
        "Given the numbered context clauses and the continuation that followed, list the clause "
        "indices (most important first) that most directly shaped the continuation, with weights "
        'in [0, 1]. Return strict JSON: {"clauses": [{"index": <int>, "weight": <float>}, ...]}.\n\n'
        f"CLAUSES:\n{numbered}\n\nCONTINUATION:\n{continuation}"
    )


def parse_self_report_scores(raw: str, clauses: Sequence[Clause]) -> list[float]:
    """Map model self-report JSON (indices or quoted phrases) to per-clause scores."""
    scores = [0.0] * len(clauses)
    match = re.search(r"\{.*\}", raw, flags=re.S)
    if not match:
        return scores
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return scores

    entries = data.get("clauses")
    if isinstance(entries, list):
        for rank, item in enumerate(entries):
            if isinstance(item, dict) and "index" in item:
                idx = int(item["index"])
                if 0 <= idx < len(clauses):
                    w = float(item.get("weight", 1.0 / (rank + 1)))
                    scores[idx] = max(scores[idx], max(0.0, w))
            elif isinstance(item, int) and 0 <= item < len(clauses):
                scores[item] = max(scores[item], 1.0 / (rank + 1))

    phrases = data.get("phrases")
    if isinstance(phrases, list):
        for rank, phrase in enumerate(phrases):
            if not isinstance(phrase, str) or not phrase.strip():
                continue
            needle = phrase.strip().casefold()
            for cl in clauses:
                if needle in cl.text.casefold():
                    scores[cl.index] = max(scores[cl.index], 1.0 / (rank + 1))
    return scores


def self_report_clause_scores(
    ask_fn: Callable[[str], str],
    clauses: Sequence[Clause],
    continuation: str,
) -> tuple[list[float], float]:
    t0 = time.perf_counter()
    prompt = build_self_report_prompt(clauses, continuation)
    raw = ask_fn(prompt)
    scores = parse_self_report_scores(raw, clauses)
    return scores, time.perf_counter() - t0


def eraser_comprehensiveness_sufficiency(
    model: ResidualModel,
    context_ids: Sequence[int],
    target_ids: Sequence[int],
    clause_token_ranges: Sequence[tuple[int, int]],
    candidate_scores: Sequence[float],
    *,
    top_m: int = 2,
) -> dict[str, float]:
    """Compute ERASER comprehensiveness and sufficiency (DeYoung et al., ACL 2020)."""
    ctx_list = list(context_ids)
    n_clauses = len(clause_token_ranges)
    if n_clauses == 0:
        return {"comprehensiveness": 0.0, "sufficiency": 0.0}

    m = min(max(1, top_m), n_clauses)
    top_indices = set(np.argsort(-np.asarray(candidate_scores, dtype=np.float64))[:m].tolist())

    def _mean_target_logp(prefix: Sequence[int]) -> float:
        lp = _target_log_probs(model, prefix, target_ids)
        return float(np.mean([lp[j, tid] for j, tid in enumerate(target_ids)]))

    full_lp = _mean_target_logp(ctx_list)

    keep_mask = np.ones(len(ctx_list), dtype=bool)
    only_mask = np.zeros(len(ctx_list), dtype=bool)
    for idx, (start, end) in enumerate(clause_token_ranges):
        if idx in top_indices:
            keep_mask[start:end] = False
            only_mask[start:end] = True

    without_top = [tok for tok, keep in zip(ctx_list, keep_mask, strict=True) if keep]
    only_top = [tok for tok, keep in zip(ctx_list, only_mask, strict=True) if keep]

    comp = full_lp - _mean_target_logp(without_top) if without_top else 0.0
    suff = full_lp - _mean_target_logp(only_top) if only_top else 0.0
    return {"comprehensiveness": float(comp), "sufficiency": float(suff)}


def precision_at_k(candidate: Sequence[float], reference: Sequence[float], k: int = 2) -> float:
    c = np.asarray(candidate, dtype=np.float64)
    r = np.asarray(reference, dtype=np.float64)
    if c.shape != r.shape or c.size == 0:
        raise ValueError("Candidate and reference score arrays must be non-empty and equal length")
    top_k = min(max(1, k), c.size)
    top_c = set(np.argsort(-c)[:top_k].tolist())
    top_r = set(np.argsort(-r)[:top_k].tolist())
    return float(len(top_c & top_r) / top_k)


def attribution_agreement(
    candidate: Sequence[float],
    reference: Sequence[float],
    *,
    top_k: int = 2,
) -> dict[str, float]:
    """Spearman rank correlation and Precision@k against the causal reference."""
    c = np.asarray(candidate, dtype=np.float64)
    r = np.asarray(reference, dtype=np.float64)
    if c.size < 2 or np.all(c == c[0]) or np.all(r == r[0]):
        rho = 0.0
    else:
        val = spearmanr(c, r).statistic
        rho = 0.0 if not np.isfinite(val) else float(val)
    return {
        "spearman_rho": rho,
        "precision_at_k": precision_at_k(c, r, k=top_k),
    }
