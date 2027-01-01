"""Explicit MLX decoder-layer residual seam with hooks, KV cache, batching and attention weights."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .interventions import InterventionPlan
from .models import apply_memory_cap


@dataclass
class ForwardOutput:
    logits: Any
    residuals: dict[int, Any] = field(default_factory=dict)
    attentions: dict[int, Any] = field(default_factory=dict)
    cache: list[Any] | None = None


def _build_additive_mask(
    seq_len: int,
    offset: int,
    dtype: Any,
    attention_mask: Any | None = None,
) -> Any:
    """Build an additive causal + optional key-padding mask of shape (B, 1, seq_len, total_len)."""
    import mlx.core as mx

    total_len = offset + seq_len
    neg_inf = mx.array(-1e9, dtype=dtype)
    zero = mx.array(0.0, dtype=dtype)

    q_pos = mx.arange(offset, total_len)[:, None]
    k_pos = mx.arange(total_len)[None, :]
    causal_blocked = k_pos > q_pos  # (seq_len, total_len)
    mask = mx.where(causal_blocked, neg_inf, zero)[None, None, :, :]

    if attention_mask is not None:
        # attention_mask has shape (B, total_len) with 1 for valid tokens, 0 for padding
        pad_blocked = attention_mask[:, None, None, :] == 0
        mask = mx.where(pad_blocked, neg_inf, mask)
    return mask


def _repeat_kv(x: Any, n_rep: int) -> Any:
    import mlx.core as mx

    if n_rep == 1:
        return x
    b, n_kv, s, d = x.shape
    return mx.repeat(x, n_rep, axis=1).reshape(b, n_kv * n_rep, s, d)


def _layer_with_attention(layer: Any, x: Any, mask: Any, cache: Any) -> tuple[Any, Any]:
    """Run a qwen2/llama TransformerBlock and also return attention probabilities (B, H, L, S)."""
    import mlx.core as mx

    attn = layer.self_attn
    x_norm = layer.input_layernorm(x)
    b, seq_len, _ = x_norm.shape

    q = attn.q_proj(x_norm)
    k = attn.k_proj(x_norm)
    v = attn.v_proj(x_norm)

    n_heads = int(attn.n_heads)
    n_kv_heads = int(attn.n_kv_heads)
    head_dim = int(q.shape[-1]) // n_heads

    queries = q.reshape(b, seq_len, n_heads, head_dim).transpose(0, 2, 1, 3)
    keys = k.reshape(b, seq_len, n_kv_heads, head_dim).transpose(0, 2, 1, 3)
    values = v.reshape(b, seq_len, n_kv_heads, head_dim).transpose(0, 2, 1, 3)

    if hasattr(attn, "q_norm") and attn.q_norm is not None:
        queries = attn.q_norm(queries)
    if hasattr(attn, "k_norm") and attn.k_norm is not None:
        keys = attn.k_norm(keys)

    offset = int(cache.offset) if cache is not None else 0
    queries = attn.rope(queries, offset=offset)
    keys = attn.rope(keys, offset=offset)

    if cache is not None:
        keys, values = cache.update_and_fetch(keys, values)

    n_rep = n_heads // n_kv_heads
    keys_rep = _repeat_kv(keys, n_rep)
    values_rep = _repeat_kv(values, n_rep)

    scores = (
        queries.astype(mx.float32) @ keys_rep.astype(mx.float32).transpose(0, 1, 3, 2)
    ) * float(attn.scale)

    if isinstance(mask, str):
        if mask == "causal":
            add_mask = _build_additive_mask(seq_len, offset, mx.float32)
            scores = scores + add_mask
        else:
            raise ValueError(f"Unsupported string mask {mask!r}")
    elif mask is not None:
        if mask.dtype == mx.bool_:
            scores = mx.where(mask, scores, mx.array(-1e9, dtype=mx.float32))
        else:
            scores = scores + mask.astype(mx.float32)

    probs = mx.softmax(scores, axis=-1)
    context = (probs.astype(values_rep.dtype) @ values_rep).transpose(0, 2, 1, 3)
    context = context.reshape(b, seq_len, n_heads * head_dim)
    attn_out = attn.o_proj(context)

    h = x + attn_out
    mlp_out = layer.mlp(layer.post_attention_layernorm(h))
    return h + mlp_out, probs


class ResidualModel:
    """Explicit MLX layer loop over an mlx_lm causal LM without altering engine Protocols."""

    def __init__(self, model: Any, name: str, device: Any, config: dict[str, Any] | None = None) -> None:
        if not hasattr(model, "model") or not hasattr(model.model, "layers"):
            raise TypeError("ResidualModel expects a causal LM with model.embed_tokens/layers/norm")
        self.model = model
        self.inner = model.model
        self.name = name
        self.device = device
        self.config = config or {}

    @property
    def num_layers(self) -> int:
        return len(self.inner.layers)

    @property
    def hidden_size(self) -> int:
        if "hidden_size" in self.config:
            return int(self.config["hidden_size"])
        return int(self.inner.embed_tokens.weight.shape[-1])

    @classmethod
    def from_path(
        cls,
        path: Path,
        *,
        requested: str | None = None,
        enforce_memory_cap: bool = True,
    ) -> ResidualModel:
        import mlx.core as mx
        from mlx_lm.utils import load_model
        from vibechecker_engine.backends.mlx import select_device

        name, device = select_device(requested)
        with mx.stream(device):
            if enforce_memory_cap:
                apply_memory_cap(name)
            model, config = load_model(Path(path))
            mx.eval(model.parameters())
        return cls(model, name, device, config=config)

    def make_cache(self) -> list[Any]:
        from mlx_lm.models.cache import make_prompt_cache

        return make_prompt_cache(self.model)

    def embed(self, ids: Any) -> Any:
        return self.inner.embed_tokens(ids)

    def project_logits(self, h: Any) -> Any:
        if hasattr(self.model, "lm_head") and self.model.lm_head is not None:
            return self.model.lm_head(h)
        return self.inner.embed_tokens.as_linear(h)

    def forward(
        self,
        ids: Any | None = None,
        *,
        inputs_embeds: Any | None = None,
        cache: list[Any] | None = None,
        attention_mask: Any | None = None,
        plan: InterventionPlan | None = None,
        pre_hooks: dict[int, Callable[[Any], Any]] | None = None,
        post_hooks: dict[int, Callable[[Any], Any]] | None = None,
        capture_layers: Collection[int] = (),
        capture_attention: bool | Collection[int] = False,
    ) -> ForwardOutput:
        """Run an explicit forward pass with optional hooks, KV cache, batching and captures."""
        import mlx.core as mx
        from mlx_lm.models.base import create_attention_mask

        if (ids is None) == (inputs_embeds is None):
            raise ValueError("Provide exactly one of ids or inputs_embeds")

        merged_pre: dict[int, Callable[[Any], Any]] = {}
        merged_post: dict[int, Callable[[Any], Any]] = {}
        if plan is not None:
            p_pre, p_post = plan.mlx_hooks()
            merged_pre.update(p_pre)
            merged_post.update(p_post)
        if pre_hooks:
            merged_pre.update(pre_hooks)
        if post_hooks:
            merged_post.update(post_hooks)

        capture_set = set(capture_layers)
        if capture_attention is True:
            attn_layers = set(range(self.num_layers))
        elif capture_attention is False:
            attn_layers = set()
        else:
            attn_layers = set(capture_attention)

        layer_caches = cache if cache is not None else [None] * self.num_layers
        if len(layer_caches) != self.num_layers:
            raise ValueError(f"Expected {self.num_layers} caches, got {len(layer_caches)}")

        residuals: dict[int, Any] = {}
        attentions: dict[int, Any] = {}

        with mx.stream(self.device):
            h = self.embed(ids) if inputs_embeds is None else inputs_embeds
            if h.ndim != 3:
                raise ValueError(f"Expected 3D hidden tensor (B, T, D), got shape {h.shape}")
            offset = int(layer_caches[0].offset) if layer_caches[0] is not None else 0
            if attention_mask is not None:
                mask = _build_additive_mask(int(h.shape[1]), offset, h.dtype, attention_mask)
            else:
                mask = create_attention_mask(h, layer_caches[0])

            for idx, (layer, state) in enumerate(zip(self.inner.layers, layer_caches, strict=True)):
                if idx in merged_pre:
                    h = merged_pre[idx](h)
                if idx in attn_layers:
                    h, probs = _layer_with_attention(layer, h, mask, state)
                    attentions[idx] = probs
                else:
                    h = layer(h, mask, state)
                if idx in merged_post:
                    h = merged_post[idx](h)
                if idx in capture_set:
                    residuals[idx] = h

            h = self.inner.norm(h)
            logits = self.project_logits(h)

        return ForwardOutput(
            logits=logits,
            residuals=residuals,
            attentions=attentions,
            cache=cache,
        )
