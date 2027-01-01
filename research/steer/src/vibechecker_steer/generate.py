"""Seeded generation over ResidualModel with content-addressed caching."""

from __future__ import annotations

import time
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from .cache import ResearchCache
from .interventions import InterventionPlan
from .residual import ResidualModel


@dataclass(frozen=True)
class GenerationConfig:
    seed: int = 42
    max_new_tokens: int = 512
    min_tokens: int = 1
    min_words: int = 0
    temperature: float = 0.8
    top_p: float = 0.95
    template: Literal["raw", "chat"] = "raw"
    system_prompt: str | None = None
    user_instruction: str | None = None
    hook_prefill: bool = False
    stop_on_eos: bool = True


@dataclass(frozen=True)
class GenerationResult:
    prefix_sha256: str
    continuation_sha256: str
    token_ids: tuple[int, ...]
    word_count: int
    elapsed_seconds: float
    mean_residuals: dict[int, np.ndarray]


def count_words(text: str) -> int:
    return len(text.split())


def sample_next_token(
    logits_1d: np.ndarray,
    rng: np.random.Generator,
    *,
    temperature: float = 0.8,
    top_p: float = 0.95,
    banned_ids: Collection[int] = (),
) -> int:
    """Deterministic fp32 nucleus / greedy sampler driven by a NumPy RNG."""
    scores = np.asarray(logits_1d, dtype=np.float64).copy()
    for token_id in banned_ids:
        if 0 <= token_id < scores.shape[0]:
            scores[token_id] = -np.inf
    if temperature <= 0.0:
        return int(np.argmax(scores))
    scaled = scores / float(temperature)
    scaled -= np.max(scaled)
    probs = np.exp(scaled)
    total = float(probs.sum())
    if not np.isfinite(total) or total <= 0.0:
        return int(np.argmax(scores))
    probs /= total

    if 0.0 < top_p < 1.0:
        order = np.argsort(-probs)
        sorted_probs = probs[order]
        cum = np.cumsum(sorted_probs)
        cutoff = int(np.searchsorted(cum, top_p, side="left")) + 1
        keep = order[: max(1, cutoff)]
        sub = probs[keep]
        sub /= sub.sum()
        return int(rng.choice(keep, p=sub))

    return int(rng.choice(scores.shape[0], p=probs))


def format_prompt(tokenizer: Any, prefix: str, config: GenerationConfig) -> list[int]:
    if config.template == "raw":
        return list(tokenizer.encode(prefix, add_special_tokens=False))
    if config.template == "chat":
        messages = []
        if config.system_prompt:
            messages.append({"role": "system", "content": config.system_prompt})
        content = f"{config.user_instruction}\n\n{prefix}" if config.user_instruction else prefix
        messages.append({"role": "user", "content": content})
        if hasattr(tokenizer, "apply_chat_template"):
            rendered = tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            return list(tokenizer.encode(rendered, add_special_tokens=False))
        return list(tokenizer.encode(content, add_special_tokens=False))
    raise ValueError(f"Unsupported template: {config.template!r}")


def generate_continuation(
    model: ResidualModel,
    tokenizer: Any,
    prefix: str,
    config: GenerationConfig,
    *,
    plan: InterventionPlan | None = None,
    capture_layers: Collection[int] = (),
    cache: ResearchCache | None = None,
    record_namespace: str | None = None,
    record_name: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> tuple[str, GenerationResult]:
    """Generate a seeded continuation with optional residual hooks and layer capture.

    If ``cache`` is supplied, raw prefix and continuation are stored as content-addressed
    blobs and only digest/numeric metadata are appended when ``record_namespace`` and
    ``record_name`` are set.
    """
    import mlx.core as mx

    prompt_ids = format_prompt(tokenizer, prefix, config)
    if not prompt_ids:
        raise ValueError("Prompt tokenized to zero tokens")

    rng = np.random.default_rng(config.seed)
    eos_ids: set[int] = set()
    eos = getattr(tokenizer, "eos_token_id", None)
    if isinstance(eos, int):
        eos_ids.add(eos)
    elif isinstance(eos, (list, tuple, set)):
        eos_ids.update(int(x) for x in eos)

    t0 = time.perf_counter()
    kv_cache = model.make_cache()
    capture_set = sorted(set(capture_layers))
    residual_sums: dict[int, np.ndarray] = {}
    captured_steps = 0

    with mx.stream(model.device):
        out = model.forward(
            mx.array([prompt_ids], dtype=mx.int32),
            cache=kv_cache,
            plan=plan if config.hook_prefill else None,
        )
        next_logits = out.logits[0, -1, :].astype(mx.float32)
        mx.eval(next_logits)
        logits_np = np.array(next_logits)

        generated_ids: list[int] = []
        continuation_text = ""

        for _ in range(config.max_new_tokens):
            words_now = count_words(continuation_text)
            need_more = (len(generated_ids) < config.min_tokens) or (
                config.min_words > 0 and words_now < config.min_words
            )
            banned = eos_ids if need_more else ()
            token_id = sample_next_token(
                logits_np,
                rng,
                temperature=config.temperature,
                top_p=config.top_p,
                banned_ids=banned,
            )
            if config.stop_on_eos and token_id in eos_ids and not need_more:
                break
            generated_ids.append(token_id)

            step_out = model.forward(
                mx.array([[token_id]], dtype=mx.int32),
                cache=kv_cache,
                plan=plan,
                capture_layers=capture_set,
            )
            next_logits = step_out.logits[0, -1, :].astype(mx.float32)
            to_eval = [next_logits] + [step_out.residuals[idx] for idx in capture_set]
            mx.eval(*to_eval)
            logits_np = np.array(next_logits)

            if capture_set:
                captured_steps += 1
                for idx in capture_set:
                    vec = np.array(step_out.residuals[idx][0, -1, :].astype(mx.float32), dtype=np.float64)
                    if idx not in residual_sums:
                        residual_sums[idx] = vec
                    else:
                        residual_sums[idx] += vec

            if config.min_words > 0 and len(generated_ids) % 8 == 0:
                continuation_text = tokenizer.decode(generated_ids, skip_special_tokens=True)

        continuation_text = tokenizer.decode(generated_ids, skip_special_tokens=True)

    elapsed = time.perf_counter() - t0
    mean_residuals = {
        idx: (vec / max(captured_steps, 1)).astype(np.float32)
        for idx, vec in residual_sums.items()
    }
    words = count_words(continuation_text)

    if cache is not None:
        prefix_hash = cache.put_text(prefix)
        cont_hash = cache.put_text(continuation_text)
        if record_namespace and record_name:
            rec = {
                "prefix_sha256": prefix_hash,
                "continuation_sha256": cont_hash,
                "seed": config.seed,
                "token_count": len(generated_ids),
                "word_count": words,
                "elapsed_seconds": round(elapsed, 4),
                **(extra_metadata or {}),
            }
            cache.append_record(record_namespace, record_name, rec)
    else:
        from .cache import text_sha256

        prefix_hash = text_sha256(prefix)
        cont_hash = text_sha256(continuation_text)

    return continuation_text, GenerationResult(
        prefix_sha256=prefix_hash,
        continuation_sha256=cont_hash,
        token_ids=tuple(generated_ids),
        word_count=words,
        elapsed_seconds=elapsed,
        mean_residuals=mean_residuals,
    )
