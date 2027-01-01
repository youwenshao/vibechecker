"""Residual-stream projection ablation and directional addition interventions."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np


def normalize_direction(vector: np.ndarray, *, eps: float = 1e-12) -> np.ndarray:
    """Return unit-norm float32 direction, or zero vector if norm <= eps."""
    v = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(v))
    if norm <= eps:
        return np.zeros_like(v, dtype=np.float32)
    return (v / norm).astype(np.float32)


def project_out_numpy(
    x: np.ndarray,
    direction: np.ndarray,
    *,
    alpha: float = 1.0,
    positions: slice | Sequence[int] | None = None,
) -> np.ndarray:
    """Project ``direction`` out of ``x`` along the last axis. Zero direction is a no-op."""
    u = normalize_direction(direction)
    if not np.any(u) or alpha == 0.0:
        return np.array(x, copy=True)
    orig_dtype = x.dtype
    xf = np.asarray(x, dtype=np.float32)
    if positions is None:
        proj = np.tensordot(xf, u, axes=([-1], [0]))[..., None] * u
        return (xf - float(alpha) * proj).astype(orig_dtype)
    out = xf.copy()
    sub = out[..., positions, :]
    proj = np.tensordot(sub, u, axes=([-1], [0]))[..., None] * u
    out[..., positions, :] = sub - float(alpha) * proj
    return out.astype(orig_dtype)


def add_direction_numpy(
    x: np.ndarray,
    direction: np.ndarray,
    *,
    scale: float = 1.0,
    normalize: bool = False,
    positions: slice | Sequence[int] | None = None,
) -> np.ndarray:
    """Add ``scale * direction`` to ``x`` along the last axis."""
    vec = normalize_direction(direction) if normalize else np.asarray(direction, dtype=np.float32).reshape(-1)
    if not np.any(vec) or scale == 0.0:
        return np.array(x, copy=True)
    orig_dtype = x.dtype
    xf = np.asarray(x, dtype=np.float32)
    delta = float(scale) * vec
    if positions is None:
        return (xf + delta).astype(orig_dtype)
    out = xf.copy()
    out[..., positions, :] = out[..., positions, :] + delta
    return out.astype(orig_dtype)


def _position_mask_mlx(seq_len: int, positions: slice | Sequence[int]):
    import mlx.core as mx

    mask = np.zeros((seq_len,), dtype=np.float32)
    if isinstance(positions, slice):
        mask[positions] = 1.0
    else:
        for idx in positions:
            mask[idx] = 1.0
    return mx.array(mask)[:, None]


def project_out_mlx(
    x: Any,
    direction: np.ndarray,
    *,
    alpha: float = 1.0,
    positions: slice | Sequence[int] | None = None,
) -> Any:
    """Project ``direction`` out of an MLX hidden-state tensor ``(B, T, D)`` or ``(T, D)``."""
    import mlx.core as mx

    u_np = normalize_direction(direction)
    if not np.any(u_np) or alpha == 0.0:
        return x
    orig_dtype = x.dtype
    xf = x.astype(mx.float32)
    u = mx.array(u_np, dtype=mx.float32)
    coeff = mx.sum(xf * u, axis=-1, keepdims=True)
    delta = float(alpha) * coeff * u
    if positions is not None:
        pos_mask = _position_mask_mlx(int(xf.shape[-2]), positions)
        delta = delta * pos_mask
    return (xf - delta).astype(orig_dtype)


def add_direction_mlx(
    x: Any,
    direction: np.ndarray,
    *,
    scale: float = 1.0,
    normalize: bool = False,
    positions: slice | Sequence[int] | None = None,
) -> Any:
    """Add ``scale * direction`` to an MLX hidden-state tensor."""
    import mlx.core as mx

    vec_np = (
        normalize_direction(direction)
        if normalize
        else np.asarray(direction, dtype=np.float32).reshape(-1)
    )
    if not np.any(vec_np) or scale == 0.0:
        return x
    orig_dtype = x.dtype
    xf = x.astype(mx.float32)
    delta = float(scale) * mx.array(vec_np, dtype=mx.float32)
    if positions is not None:
        pos_mask = _position_mask_mlx(int(xf.shape[-2]), positions)
        delta = delta * pos_mask
    return (xf + delta).astype(orig_dtype)


@dataclass(frozen=True)
class LayerIntervention:
    layer: int
    kind: Literal["ablate", "add"]
    direction: np.ndarray
    scale: float = 1.0
    normalize: bool = False
    positions: slice | tuple[int, ...] | None = None
    point: Literal["post", "pre"] = "post"

    def apply_numpy(self, x: np.ndarray) -> np.ndarray:
        if self.kind == "ablate":
            return project_out_numpy(x, self.direction, alpha=self.scale, positions=self.positions)
        if self.kind == "add":
            return add_direction_numpy(
                x,
                self.direction,
                scale=self.scale,
                normalize=self.normalize,
                positions=self.positions,
            )
        raise ValueError(f"Unknown intervention kind: {self.kind!r}")

    def apply_mlx(self, x: Any) -> Any:
        if self.kind == "ablate":
            return project_out_mlx(x, self.direction, alpha=self.scale, positions=self.positions)
        if self.kind == "add":
            return add_direction_mlx(
                x,
                self.direction,
                scale=self.scale,
                normalize=self.normalize,
                positions=self.positions,
            )
        raise ValueError(f"Unknown intervention kind: {self.kind!r}")


class InterventionPlan:
    """Ordered collection of per-layer residual interventions."""

    def __init__(self, interventions: Sequence[LayerIntervention] = ()) -> None:
        self.interventions = tuple(interventions)

    def mlx_hooks(
        self,
    ) -> tuple[dict[int, Callable[[Any], Any]], dict[int, Callable[[Any], Any]]]:
        pre_groups: dict[int, list[LayerIntervention]] = defaultdict(list)
        post_groups: dict[int, list[LayerIntervention]] = defaultdict(list)
        for item in self.interventions:
            (pre_groups if item.point == "pre" else post_groups)[item.layer].append(item)

        def _chain(items: list[LayerIntervention]) -> Callable[[Any], Any]:
            def _hook(h: Any) -> Any:
                out = h
                for op in items:
                    out = op.apply_mlx(out)
                return out

            return _hook

        return (
            {layer: _chain(ops) for layer, ops in pre_groups.items()},
            {layer: _chain(ops) for layer, ops in post_groups.items()},
        )

    @classmethod
    def single_ablation(
        cls,
        layer: int,
        direction: np.ndarray,
        *,
        alpha: float = 1.0,
        positions: slice | tuple[int, ...] | None = None,
    ) -> InterventionPlan:
        return cls(
            [
                LayerIntervention(
                    layer=layer,
                    kind="ablate",
                    direction=np.asarray(direction, dtype=np.float32),
                    scale=alpha,
                    positions=positions,
                )
            ]
        )

    @classmethod
    def single_addition(
        cls,
        layer: int,
        direction: np.ndarray,
        *,
        scale: float = 1.0,
        normalize: bool = False,
        positions: slice | tuple[int, ...] | None = None,
    ) -> InterventionPlan:
        return cls(
            [
                LayerIntervention(
                    layer=layer,
                    kind="add",
                    direction=np.asarray(direction, dtype=np.float32),
                    scale=scale,
                    normalize=normalize,
                    positions=positions,
                )
            ]
        )
