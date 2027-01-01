"""Tests for direction extraction, A3S aggregation, scoring adapters, baselines and judge."""

import numpy as np
import pytest

from vibechecker_steer.baselines import humanizer_generation_config
from vibechecker_steer.cache import ResearchCache
from vibechecker_steer.directions import (
    DirectionBundle,
    a3s_aggregate,
    compute_caa_directions,
    compute_signature_from_means,
    layerwise_cosine,
    random_orthogonal_directions,
    select_detector_agnostic_layer,
)
from vibechecker_steer.quality import (
    check_non_inferiority,
    evaluate_with_judge,
    parse_judge_response,
)
from vibechecker_steer.score import score_cached_generations


def test_signature_estimation_separation_and_orthogonal_controls(tmp_path):
    rng = np.random.default_rng(0)
    d = 16
    true_sig = np.zeros(d, dtype=np.float64)
    true_sig[0] = 1.0

    # Layer 1 has stronger separation than layer 0
    base_0 = [rng.normal(0, 1.0, d) for _ in range(30)]
    inst_0 = [rng.normal(0, 1.0, d) + 0.5 * true_sig for _ in range(30)]
    base_1 = [rng.normal(0, 0.5, d) for _ in range(30)]
    inst_1 = [rng.normal(0, 0.5, d) + 4.0 * true_sig for _ in range(30)]

    dirs, seps = compute_signature_from_means({0: base_0, 1: base_1}, {0: inst_0, 1: inst_1})
    assert select_detector_agnostic_layer(seps) == 1
    assert float(np.dot(dirs[1], true_sig)) > 0.95

    controls = random_orthogonal_directions(dirs[1], count=5, seed=42)
    assert len(controls) == 5
    for c in controls:
        assert abs(float(np.dot(c, dirs[1]))) < 1e-5
        assert np.isclose(np.linalg.norm(c), 1.0, atol=1e-5)
    for i in range(len(controls)):
        for j in range(i + 1, len(controls)):
            assert abs(float(np.dot(controls[i], controls[j]))) < 1e-5

    # Round-trip save/load via ResearchCache
    cache = ResearchCache(tmp_path / ".cache")
    bundle = DirectionBundle(
        kind="alignment_signature",
        layers=(0, 1),
        vectors=dirs,
        metadata={"n_examples": 30, "precision": "q4"},
    )
    bundle.save(cache, "sig-pilot")
    reloaded = DirectionBundle.load(cache, "sig-pilot")
    cos = layerwise_cosine(bundle.vectors, reloaded.vectors)
    assert all(v > 0.99999 for v in cos.values())


def test_caa_and_a3s_interference_aggregation():
    u1 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    # Correlated second axis (cosine ~ 0.707 with u1)
    u2 = np.array([1.0, 1.0, 0.0], dtype=np.float32) / np.sqrt(2.0)
    u3 = np.array([0.0, 0.0, 1.0], dtype=np.float32)

    caa = compute_caa_directions({0: [u1 * 2.0, u1 * 4.0]}, {0: [u1 * 0.0, u1 * 0.0]})
    np.testing.assert_allclose(caa[0], u1, atol=1e-6)

    weights = [1.0, 1.0, 0.5]
    combined, diag = a3s_aggregate([u1, u2, u3], weights=weights)
    assert diag["n_axes"] == 3
    assert diag["max_abs_pairwise_cosine"] > 0.7
    # Combined vector hits all three target projections without interference
    np.testing.assert_allclose(diag["achieved_projections"], weights, atol=1e-3)
    np.testing.assert_allclose([np.dot(u1, combined), np.dot(u2, combined), np.dot(u3, combined)], weights, atol=1e-3)


def test_score_cached_generations_writes_numeric_rows_without_text(tmp_path):
    cache = ResearchCache(tmp_path / ".cache")
    p_sha = cache.put_text("Prefix essay opening.")
    c_sha = cache.put_text("Generated continuation prose.")

    class FakeScorer:
        name = "fake_deep"

        def score(self, text: str):
            return {"refused": False, "index": len(text), "band": "high"}

    rows = score_cached_generations(
        cache,
        [{"prefix_sha256": p_sha, "continuation_sha256": c_sha, "condition": "instruct", "layer": None, "seed": 42}],
        [FakeScorer()],
        output_namespace="scores",
        output_name="pilot",
    )
    assert len(rows) == 1
    assert rows[0]["scores"]["fake_deep"]["index"] == len("Generated continuation prose.")
    raw_line = cache.record_path("scores", "pilot").read_text(encoding="utf-8")
    assert "Generated continuation prose." not in raw_line


def test_humanizer_config_and_judge_harness():
    cfg = humanizer_generation_config(seed=9)
    assert cfg.template == "chat"
    assert cfg.min_words == 300

    parsed = parse_judge_response('Here is the JSON:\n{"fluency": 4, "relevance": 5}')
    assert parsed.fluency == 4 and parsed.relevance == 5 and parsed.similarity is None

    calls = 0

    def flaky_judge(_prompt: str) -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            return "not json"
        return '{"fluency": 4, "relevance": 4, "similarity": 5}'

    res = evaluate_with_judge(flaky_judge, "p", "c", reference_continuation="r", retries=1)
    assert res.similarity == 5

    ni_pass = check_non_inferiority([4.0, 4.0, 4.1, 3.9, 4.0], [4.0, 4.0, 4.0, 4.0, 4.0], margin=0.25)
    assert ni_pass["non_inferior"] is True
    ni_fail = check_non_inferiority([2.5, 2.6, 2.4, 2.5, 2.5], [4.2, 4.3, 4.1, 4.2, 4.2], margin=0.25)
    assert ni_fail["non_inferior"] is False

    with pytest.raises(ValueError):
        parse_judge_response('{"fluency": 6, "relevance": 3}')
