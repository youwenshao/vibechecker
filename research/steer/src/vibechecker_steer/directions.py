"""Residual-stream direction extraction: alignment signature, CAA, orthogonal controls and A3S."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .cache import ResearchCache, text_sha256
from .generate import GenerationConfig, generate_continuation
from .interventions import normalize_direction
from .residual import ResidualModel


@dataclass(frozen=True)
class DirectionBundle:
    kind: str
    layers: tuple[int, ...]
    vectors: dict[int, np.ndarray]
    metadata: dict[str, Any]

    def to_arrays(self) -> dict[str, np.ndarray]:
        return {f"layer_{layer}": np.asarray(vec, dtype=np.float32) for layer, vec in self.vectors.items()}

    def save(self, cache: ResearchCache, name: str) -> tuple[Any, Any]:
        manifest = {
            "kind": self.kind,
            "layers": list(self.layers),
            **self.metadata,
        }
        return cache.save_direction(name, self.to_arrays(), manifest)

    @classmethod
    def load(cls, cache: ResearchCache, name: str) -> DirectionBundle:
        arrays, manifest = cache.load_direction(name)
        layers = tuple(int(layer) for layer in manifest["layers"])
        vectors = {layer: np.asarray(arrays[f"layer_{layer}"], dtype=np.float32) for layer in layers}
        meta = {k: v for k, v in manifest.items() if k not in {"kind", "layers"}}
        return cls(kind=str(manifest["kind"]), layers=layers, vectors=vectors, metadata=meta)


def membership_sha256(items: Sequence[str]) -> str:
    """Hash an ordered sequence of item/prefix digests into one canonical commitment."""
    canonical = json.dumps(list(items), separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def compute_signature_from_means(
    base_means: dict[int, Sequence[np.ndarray]],
    instruct_means: dict[int, Sequence[np.ndarray]],
) -> tuple[dict[int, np.ndarray], dict[int, float]]:
    """Compute per-layer alignment signature and Fisher separation score.

    Each ``base_means[layer]`` and ``instruct_means[layer]`` holds one mean residual vector
    per prefix, averaged over that model's own generated tokens (Anand et al., EMNLP 2026).
    """
    layers = sorted(set(base_means) & set(instruct_means))
    if not layers:
        raise ValueError("No overlapping layers between base and instruct residual means")

    directions: dict[int, np.ndarray] = {}
    separations: dict[int, float] = {}
    for layer in layers:
        b = np.stack([np.asarray(v, dtype=np.float64) for v in base_means[layer]], axis=0)
        i = np.stack([np.asarray(v, dtype=np.float64) for v in instruct_means[layer]], axis=0)
        if b.shape[1] != i.shape[1]:
            raise ValueError(f"Hidden dimension mismatch at layer {layer}: {b.shape} vs {i.shape}")
        diff = i.mean(axis=0) - b.mean(axis=0)
        u = normalize_direction(diff)
        directions[layer] = u
        proj_b = b @ u.astype(np.float64)
        proj_i = i @ u.astype(np.float64)
        pooled_std = float(np.sqrt(0.5 * (proj_b.var(ddof=1) + proj_i.var(ddof=1)))) if (len(b) > 1 and len(i) > 1) else 1.0
        separations[layer] = float((proj_i.mean() - proj_b.mean()) / max(pooled_std, 1e-8))
    return directions, separations


def select_detector_agnostic_layer(separations: dict[int, float]) -> int:
    """Select the layer that maximally separates base and instruct generations without any detector."""
    if not separations:
        raise ValueError("Empty separation map")
    return max(sorted(separations), key=lambda layer: separations[layer])


def compute_caa_directions(
    positive_means: dict[int, Sequence[np.ndarray]],
    negative_means: dict[int, Sequence[np.ndarray]],
    *,
    normalize: bool = True,
) -> dict[int, np.ndarray]:
    """Compute contrastive activation addition directions (Rimsky et al., ACL 2024)."""
    layers = sorted(set(positive_means) & set(negative_means))
    if not layers:
        raise ValueError("No overlapping layers between positive and negative contrastive sets")
    out: dict[int, np.ndarray] = {}
    for layer in layers:
        pos = np.stack([np.asarray(v, dtype=np.float64) for v in positive_means[layer]], axis=0)
        neg = np.stack([np.asarray(v, dtype=np.float64) for v in negative_means[layer]], axis=0)
        if pos.shape != neg.shape:
            raise ValueError(f"Contrastive pair shape mismatch at layer {layer}: {pos.shape} vs {neg.shape}")
        diff = (pos - neg).mean(axis=0)
        out[layer] = normalize_direction(diff) if normalize else diff.astype(np.float32)
    return out


def random_orthogonal_directions(
    reference: np.ndarray,
    *,
    count: int = 5,
    seed: int = 42,
) -> list[np.ndarray]:
    """Generate ``count`` seeded unit vectors mutually orthogonal to ``reference`` (and each other)."""
    ref = normalize_direction(reference).astype(np.float64)
    dim = ref.shape[0]
    if count < 1 or count >= dim:
        raise ValueError(f"count must satisfy 1 <= count < dim ({dim}); got {count}")
    rng = np.random.default_rng(seed)
    basis: list[np.ndarray] = [ref] if np.linalg.norm(ref) > 0.5 else []
    controls: list[np.ndarray] = []
    attempts = 0
    while len(controls) < count:
        attempts += 1
        if attempts > count * 50:
            raise RuntimeError("Failed to sample orthogonal random directions")
        v = rng.standard_normal(dim)
        for b in basis:
            v = v - np.dot(v, b) * b
        norm = float(np.linalg.norm(v))
        if norm < 1e-8:
            continue
        u = v / norm
        basis.append(u)
        controls.append(u.astype(np.float32))
    return controls


def a3s_aggregate(
    directions: Sequence[np.ndarray],
    weights: Sequence[float] | None = None,
    *,
    damping: float = 1e-4,
    normalize_output: bool = False,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Interference-aware aggregation of multiple style axes (after Tran et al., EMNLP 2026).

    Given unit style axes U = [u_1, ..., u_m] and desired signed strengths w, solves
    (G + damping * I) c = w where G_ij = u_i^T u_j so that the combined direction
    v = sum_j c_j u_j realizes target projection w_i along every axis without
    cross-axis interference. Falls back cleanly to weighted sum when axes are orthogonal.
    """
    if not directions:
        raise ValueError("a3s_aggregate requires at least one direction")
    units = np.stack([normalize_direction(d).astype(np.float64) for d in directions], axis=0)
    m = units.shape[0]
    w = np.ones(m, dtype=np.float64) if weights is None else np.asarray(weights, dtype=np.float64)
    if w.shape != (m,):
        raise ValueError(f"Expected {m} weights, got shape {w.shape}")

    gram = units @ units.T
    reg = gram + float(damping) * np.eye(m, dtype=np.float64)
    coeffs = np.linalg.solve(reg, w)
    combined = (coeffs[:, None] * units).sum(axis=0)
    if normalize_output:
        combined = normalize_direction(combined).astype(np.float64)

    achieved = (units @ combined).tolist()
    off_diag = gram - np.eye(m)
    max_abs_cos = float(np.max(np.abs(off_diag))) if m > 1 else 0.0
    diagnostics = {
        "n_axes": m,
        "max_abs_pairwise_cosine": max_abs_cos,
        "coefficients": [float(c) for c in coeffs],
        "achieved_projections": [float(a) for a in achieved],
    }
    return combined.astype(np.float32), diagnostics


def layerwise_cosine(
    first: dict[int, np.ndarray],
    second: dict[int, np.ndarray],
) -> dict[int, float]:
    """Compute per-layer cosine similarity between two direction dicts."""
    layers = sorted(set(first) & set(second))
    result: dict[int, float] = {}
    for layer in layers:
        u = normalize_direction(first[layer]).astype(np.float64)
        v = normalize_direction(second[layer]).astype(np.float64)
        result[layer] = float(np.dot(u, v))
    return result


def collect_generation_means(
    model: ResidualModel,
    tokenizer: Any,
    prefixes: Sequence[str],
    config: GenerationConfig,
    *,
    layers: Sequence[int] | None = None,
    cache: ResearchCache | None = None,
) -> tuple[dict[int, list[np.ndarray]], list[str]]:
    """Generate continuations for one model and collect per-layer mean residual states."""
    target_layers = list(range(model.num_layers)) if layers is None else list(layers)
    collected: dict[int, list[np.ndarray]] = {layer: [] for layer in target_layers}
    prefix_hashes: list[str] = []
    for idx, prefix in enumerate(prefixes):
        item_cfg = GenerationConfig(
            seed=config.seed + idx,
            max_new_tokens=config.max_new_tokens,
            min_tokens=config.min_tokens,
            min_words=config.min_words,
            temperature=config.temperature,
            top_p=config.top_p,
            template=config.template,
            system_prompt=config.system_prompt,
            user_instruction=config.user_instruction,
            hook_prefill=config.hook_prefill,
            stop_on_eos=config.stop_on_eos,
        )
        _, result = generate_continuation(
            model,
            tokenizer,
            prefix,
            item_cfg,
            capture_layers=target_layers,
            cache=cache,
        )
        prefix_hashes.append(result.prefix_sha256)
        for layer in target_layers:
            collected[layer].append(result.mean_residuals[layer])
    return collected, prefix_hashes


def collect_contrastive_means(
    model: ResidualModel,
    tokenizer: Any,
    pairs: Sequence[tuple[str, str]],
    *,
    layers: Sequence[int] | None = None,
) -> tuple[dict[int, list[np.ndarray]], dict[int, list[np.ndarray]], list[str]]:
    """Run teacher-forced passes on (positive, negative) text pairs and mean-pool residuals."""
    import mlx.core as mx

    target_layers = list(range(model.num_layers)) if layers is None else list(layers)
    pos_means: dict[int, list[np.ndarray]] = {layer: [] for layer in target_layers}
    neg_means: dict[int, list[np.ndarray]] = {layer: [] for layer in target_layers}
    pair_hashes: list[str] = []

    def _mean_residuals(text: str) -> dict[int, np.ndarray]:
        ids = tokenizer.encode(text, add_special_tokens=False)
        if not ids:
            raise ValueError("Contrastive text tokenized to zero tokens")
        with mx.stream(model.device):
            out = model.forward(mx.array([ids], dtype=mx.int32), capture_layers=target_layers)
            arrays = [out.residuals[layer].astype(mx.float32) for layer in target_layers]
            mx.eval(*arrays)
            return {
                layer: np.array(arr[0], dtype=np.float64).mean(axis=0).astype(np.float32)
                for layer, arr in zip(target_layers, arrays, strict=True)
            }

    for pos_text, neg_text in pairs:
        pair_hashes.append(text_sha256(pos_text + "\x00" + neg_text))
        pos_res = _mean_residuals(pos_text)
        neg_res = _mean_residuals(neg_text)
        for layer in target_layers:
            pos_means[layer].append(pos_res[layer])
            neg_means[layer].append(neg_res[layer])

    return pos_means, neg_means, pair_hashes
