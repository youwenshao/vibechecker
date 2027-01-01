"""Unit, property and MLX equivalence tests for residual seam, interventions and generation."""

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vibechecker_steer.generate import GenerationConfig, generate_continuation, sample_next_token
from vibechecker_steer.interventions import (
    InterventionPlan,
    add_direction_numpy,
    normalize_direction,
    project_out_numpy,
)


@given(
    x=st.lists(
        st.lists(st.floats(-50.0, 50.0, allow_nan=False, allow_infinity=False), min_size=4, max_size=4),
        min_size=1,
        max_size=6,
    ),
    d=st.lists(st.floats(-10.0, 10.0, allow_nan=False, allow_infinity=False), min_size=4, max_size=4),
)
@settings(max_examples=80)
def test_projection_ablation_removes_component_and_zero_is_noop(x, d):
    arr = np.asarray(x, dtype=np.float32)
    vec = np.asarray(d, dtype=np.float32)

    # Zero direction leaves activations untouched
    zero = np.zeros_like(vec)
    np.testing.assert_array_equal(project_out_numpy(arr, zero), arr)
    np.testing.assert_array_equal(add_direction_numpy(arr, zero, scale=3.5), arr)

    # Projection removes the component along unit(d) and is idempotent
    u = normalize_direction(vec)
    if np.linalg.norm(u) > 0.5:
        ablated = project_out_numpy(arr, vec)
        proj = ablated @ u
        np.testing.assert_allclose(proj, 0.0, atol=1e-4)
        np.testing.assert_allclose(project_out_numpy(ablated, vec), ablated, atol=1e-4)


def test_position_scoped_interventions_only_modify_selected_positions():
    x = np.ones((2, 4, 3), dtype=np.float32)
    d = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    out_abl = project_out_numpy(x, d, positions=(1, 3))
    np.testing.assert_allclose(out_abl[:, 0, :], x[:, 0, :])
    np.testing.assert_allclose(out_abl[:, 2, :], x[:, 2, :])
    np.testing.assert_allclose(out_abl[:, 1, 0], 0.0, atol=1e-6)
    np.testing.assert_allclose(out_abl[:, 3, 0], 0.0, atol=1e-6)

    out_add = add_direction_numpy(x, d, scale=2.5, positions=slice(2, 4))
    np.testing.assert_allclose(out_add[:, :2, :], x[:, :2, :])
    np.testing.assert_allclose(out_add[:, 2:, 0], 3.5, atol=1e-6)


def test_sample_next_token_reproducibility_and_ban():
    logits = np.array([0.1, 2.5, 1.8, -0.5, 2.4], dtype=np.float32)
    t1 = sample_next_token(logits, np.random.default_rng(123), temperature=0.8, top_p=0.9)
    t2 = sample_next_token(logits, np.random.default_rng(123), temperature=0.8, top_p=0.9)
    assert t1 == t2
    assert sample_next_token(logits, np.random.default_rng(0), temperature=0.0) == 1
    assert sample_next_token(logits, np.random.default_rng(0), temperature=0.0, banned_ids={1}) == 4


class _TinyTokenizer:
    eos_token_id = 2

    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        return [3 + (ord(ch) % 50) for ch in text]

    def decode(self, ids, skip_special_tokens: bool = True) -> str:
        return " ".join(f"w{i}" for i in ids)


@pytest.fixture(scope="module")
def tiny_qwen_and_llama(tmp_path_factory):
    mx = pytest.importorskip("mlx.core")
    torch = pytest.importorskip("torch")
    from transformers import LlamaConfig, LlamaForCausalLM, Qwen2Config, Qwen2ForCausalLM

    _ = mx
    out = {}
    torch.manual_seed(42)
    llama_dir = tmp_path_factory.mktemp("tiny-llama")
    LlamaForCausalLM(
        LlamaConfig(
            vocab_size=64,
            hidden_size=16,
            intermediate_size=32,
            num_hidden_layers=2,
            num_attention_heads=4,
            num_key_value_heads=2,
            max_position_embeddings=128,
            tie_word_embeddings=False,
        )
    ).float().eval().save_pretrained(llama_dir)
    out["llama"] = llama_dir

    torch.manual_seed(43)
    qwen_dir = tmp_path_factory.mktemp("tiny-qwen2")
    Qwen2ForCausalLM(
        Qwen2Config(
            vocab_size=64,
            hidden_size=16,
            intermediate_size=32,
            num_hidden_layers=2,
            num_attention_heads=4,
            num_key_value_heads=2,
            max_position_embeddings=128,
            tie_word_embeddings=False,
        )
    ).float().eval().save_pretrained(qwen_dir)
    out["qwen2"] = qwen_dir
    return out


@pytest.mark.parametrize("arch", ["llama", "qwen2"])
def test_mlx_unhooked_loop_matches_plain_model_and_attention_adapter(tiny_qwen_and_llama, arch):
    mx = pytest.importorskip("mlx.core")
    from vibechecker_steer.residual import ResidualModel

    rm = ResidualModel.from_path(tiny_qwen_and_llama[arch], requested="mlx-cpu", enforce_memory_cap=False)
    ids = mx.array([[4, 9, 12, 7, 15, 3]], dtype=mx.int32)

    with mx.stream(rm.device):
        expected = np.array(rm.model(ids).astype(mx.float32))
        out = rm.forward(ids, capture_layers=(0, 1))
        actual = np.array(out.logits.astype(mx.float32))
        np.testing.assert_allclose(actual, expected, atol=1e-5)

        # Zero-direction ablation matches plain forward
        zero_plan = InterventionPlan.single_ablation(0, np.zeros(rm.hidden_size, dtype=np.float32))
        out_zero = rm.forward(ids, plan=zero_plan)
        np.testing.assert_allclose(np.array(out_zero.logits.astype(mx.float32)), expected, atol=1e-5)

        # Attention adapter matches plain forward and outputs causal distributions summing to 1
        out_attn = rm.forward(ids, capture_attention=True)
        np.testing.assert_allclose(np.array(out_attn.logits.astype(mx.float32)), expected, atol=2e-5)
        for layer_idx in range(rm.num_layers):
            probs = np.array(out_attn.attentions[layer_idx].astype(mx.float32))
            assert probs.shape == (1, 4, 6, 6)
            np.testing.assert_allclose(probs.sum(axis=-1), 1.0, atol=1e-5)
            # Upper triangle strictly masked to 0
            upper = np.triu(probs[0, 0], k=1)
            np.testing.assert_allclose(upper, 0.0, atol=1e-6)

        # Cached incremental decoding matches full forward
        cache = rm.make_cache()
        _ = rm.forward(ids[:, :4], cache=cache)
        step = rm.forward(ids[:, 4:], cache=cache)
        np.testing.assert_allclose(
            np.array(step.logits.astype(mx.float32)), expected[:, 4:, :], atol=2e-5
        )


def test_mlx_batched_padding_and_seeded_generation(tiny_qwen_and_llama, tmp_path):
    mx = pytest.importorskip("mlx.core")
    from vibechecker_steer.cache import ResearchCache
    from vibechecker_steer.residual import ResidualModel

    rm = ResidualModel.from_path(tiny_qwen_and_llama["qwen2"], requested="mlx-cpu", enforce_memory_cap=False)
    with mx.stream(rm.device):
        seq_a = [4, 9, 12, 7]
        seq_b = [5, 11]
        # Right-padded batch vs individual unpadded sequences
        ids = mx.array([seq_a, seq_b + [0, 0]], dtype=mx.int32)
        mask = mx.array([[1, 1, 1, 1], [1, 1, 0, 0]], dtype=mx.int32)
        batched = np.array(rm.forward(ids, attention_mask=mask).logits.astype(mx.float32))
        single_a = np.array(rm.forward(mx.array([seq_a], dtype=mx.int32)).logits.astype(mx.float32))
        single_b = np.array(rm.forward(mx.array([seq_b], dtype=mx.int32)).logits.astype(mx.float32))
        np.testing.assert_allclose(batched[0], single_a[0], atol=2e-5)
        np.testing.assert_allclose(batched[1, :2], single_b[0], atol=2e-5)

    # Seeded generation reproducibility
    tok = _TinyTokenizer()
    cache = ResearchCache(tmp_path / ".cache")
    cfg = GenerationConfig(seed=77, max_new_tokens=8, temperature=0.8, top_p=0.9)
    text1, res1 = generate_continuation(rm, tok, "hello", cfg, capture_layers=(0, 1), cache=cache)
    text2, res2 = generate_continuation(rm, tok, "hello", cfg, capture_layers=(0, 1), cache=cache)
    assert text1 == text2
    assert res1.token_ids == res2.token_ids
    assert set(res1.mean_residuals) == {0, 1}
    assert cache.get_text(res1.continuation_sha256) == text1


def test_mlx_metal_hardware_residual_parity(tiny_qwen_and_llama):
    mx = pytest.importorskip("mlx.core")
    if not mx.metal.is_available():
        pytest.skip("requires Apple Metal")
    from vibechecker_steer.residual import ResidualModel

    ids = mx.array([[4, 9, 12, 7, 15, 3]], dtype=mx.int32)
    cpu_rm = ResidualModel.from_path(tiny_qwen_and_llama["qwen2"], requested="mlx-cpu", enforce_memory_cap=False)
    metal_rm = ResidualModel.from_path(tiny_qwen_and_llama["qwen2"], requested="mlx-metal", enforce_memory_cap=False)
    cpu_logits = np.array(cpu_rm.forward(ids).logits.astype(mx.float32))
    metal_logits = np.array(metal_rm.forward(ids).logits.astype(mx.float32))
    np.testing.assert_allclose(metal_logits, cpu_logits, atol=1e-3)


def test_mlx_cuda_hardware_residual_parity(tiny_qwen_and_llama):
    import platform

    mx = pytest.importorskip("mlx.core")
    if platform.system() == "Darwin" or mx.default_device() != mx.gpu:
        pytest.skip("requires MLX CUDA GPU")
    from vibechecker_steer.residual import ResidualModel

    ids = mx.array([[4, 9, 12, 7, 15, 3]], dtype=mx.int32)
    cpu_rm = ResidualModel.from_path(tiny_qwen_and_llama["qwen2"], requested="mlx-cpu", enforce_memory_cap=False)
    cuda_rm = ResidualModel.from_path(tiny_qwen_and_llama["qwen2"], requested="mlx-cuda", enforce_memory_cap=False)
    cpu_logits = np.array(cpu_rm.forward(ids).logits.astype(mx.float32))
    cuda_logits = np.array(cuda_rm.forward(ids).logits.astype(mx.float32))
    np.testing.assert_allclose(cuda_logits, cpu_logits, atol=1e-3)
