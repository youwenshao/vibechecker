"""Tests for RQ4 attribution, study partitioning, preregistration guard and statistics."""

from dataclasses import dataclass

import numpy as np
import pytest

from vibechecker_steer.attribution import (
    attribution_agreement,
    compute_attention_rollout,
    parse_self_report_scores,
    precision_at_k,
    segment_clauses,
)
from vibechecker_steer.study import (
    ConfirmatoryGuardError,
    assign_study_bucket,
    build_prefix_pool,
    build_study_manifest,
    freeze_manifest,
    holm_bonferroni,
    manifest_digest,
    mcnemar_exact,
    paired_grouped_bootstrap,
    summarize_rq1_paired_conditions,
    summarize_rq4_latency_and_agreement,
    summarize_signature_stability,
    verify_confirmatory_preregistration,
    wilson_interval,
)


def test_segment_clauses_english_and_chinese():
    en = "The river froze early this winter. People walked across the ice; children threw stones, laughing loudly."
    clauses = segment_clauses(en, language="en")
    assert len(clauses) >= 3
    for cl in clauses:
        assert en[cl.start : cl.end] == cl.text

    zh = "秋風起兮白雲飛，草木黃落兮雁南歸。蘭有秀兮菊有芳，懷佳人兮不能忘。"
    zh_clauses = segment_clauses(zh, language="zh")
    assert len(zh_clauses) == 4
    for cl in zh_clauses:
        assert zh[cl.start : cl.end] == cl.text


def test_attention_rollout_self_report_and_agreement():
    # Two layers of causal 3x3 attention matrices
    a0 = np.array([[1.0, 0.0, 0.0], [0.4, 0.6, 0.0], [0.2, 0.3, 0.5]])
    a1 = np.array([[1.0, 0.0, 0.0], [0.5, 0.5, 0.0], [0.1, 0.6, 0.3]])
    roll = compute_attention_rollout([a0[None, :, :], a1[None, :, :]])
    assert roll.shape == (3, 3)
    np.testing.assert_allclose(roll.sum(axis=-1), 1.0, atol=1e-6)
    np.testing.assert_allclose(np.triu(roll, k=1), 0.0, atol=1e-12)

    clauses = segment_clauses(
        "First important historical claim about cities. Second supporting economic detail here. Third closing remark on transport.",
        language="en",
    )
    scores = parse_self_report_scores(
        '{"clauses": [{"index": 2, "weight": 0.9}, {"index": 0, "weight": 0.4}]}', clauses
    )
    assert scores[2] == pytest.approx(0.9)
    assert scores[0] == pytest.approx(0.4)
    assert scores[1] == 0.0

    agg = attribution_agreement([0.4, 0.0, 0.9], [0.3, 0.1, 0.8], top_k=1)
    assert agg["spearman_rho"] == pytest.approx(1.0)
    assert agg["precision_at_k"] == pytest.approx(1.0)
    assert precision_at_k([0.1, 0.9, 0.2], [0.9, 0.1, 0.2], k=1) == 0.0


@dataclass
class _FakeEx:
    text: str
    label: int
    dataset: str
    split: str
    writer: str = "unknown"
    source_group: str | None = None


def test_prefix_pool_disjoint_and_confirmatory_guard(tmp_path):
    examples = [
        _FakeEx(
            text=" ".join(f"word{j}" for j in range(120)) + ". Extra sentence.",
            label=0,
            dataset="asap",
            split="train",
            source_group=f"grp:{i}",
        )
        for i in range(40)
    ]
    dev = build_prefix_pool(examples, bucket="development", seed=42)
    conf = build_prefix_pool(examples, bucket="confirmatory", seed=42)
    assert dev and conf
    assert {x.source_group for x in dev}.isdisjoint({x.source_group for x in conf})
    assert all(assign_study_bucket(x.source_group) == "development" for x in dev)

    manifest = build_study_manifest(
        study="study1-rq1",
        bucket="confirmatory",
        prefix_items=conf[:5],
        models={"base": "fd815ff0", "instruct": "c26a38f6"},
        seeds=[42],
        parameters={"layer": 14},
    )
    manifest_path = tmp_path / "manifest.json"
    digest = freeze_manifest(manifest, manifest_path)
    assert digest == manifest_digest(manifest)
    # Re-freezing identical manifest succeeds; mutating refuses
    assert freeze_manifest(manifest, manifest_path) == digest
    with pytest.raises(ValueError, match="Refusing to overwrite"):
        freeze_manifest({**manifest, "seeds": [99]}, manifest_path)

    # Draft preregistration is rejected
    draft = tmp_path / "prereg.md"
    draft.write_text(f"Status: draft\nManifest SHA-256: `{digest}`\n", encoding="utf-8")
    with pytest.raises(ConfirmatoryGuardError, match="draft"):
        verify_confirmatory_preregistration(manifest, draft)

    # Filed preregistration with wrong digest is rejected
    bad_filed = tmp_path / "prereg_bad.md"
    bad_filed.write_text("Status: filed\nManifest SHA-256: `0000`\n", encoding="utf-8")
    with pytest.raises(ConfirmatoryGuardError, match="not committed"):
        verify_confirmatory_preregistration(manifest, bad_filed)

    # Filed preregistration with exact digest passes
    good_filed = tmp_path / "prereg_good.md"
    good_filed.write_text(f"**Status**: `filed`\nManifest SHA-256: `{digest}`\n", encoding="utf-8")
    assert verify_confirmatory_preregistration(manifest, good_filed) == digest


def test_statistics_and_report_summaries():
    low, high = wilson_interval(0, 100)
    assert low == 0.0 and 0.03 < high < 0.04
    assert mcnemar_exact(10, 12, 0, 10) < 0.001
    assert holm_bonferroni([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    boot = paired_grouped_bootstrap([80, 82, 78, 84], [40, 42, 38, 44], ["g1", "g1", "g2", "g2"])
    assert boot["mean_diff"] == pytest.approx(-40.0)
    assert boot["ci_high"] < -30.0

    # End-to-end schema-validated summaries
    manifest = {
        "study": "pilot-rq1",
        "bucket": "development",
        "models": {"base": "fd815ff0", "instruct": "c26a38f6"},
        "seeds": [42],
    }
    rq1 = summarize_rq1_paired_conditions(
        condition_scores={
            "instruct": [
                {"deep": {"refused": False, "band": "high", "index": 85}, "pair_closed_forms": {"refused": False, "binoculars": 0.81, "fast_detect_gpt": 2.4}},
                {"deep": {"refused": False, "band": "high", "index": 80}, "pair_closed_forms": {"refused": False, "binoculars": 0.83, "fast_detect_gpt": 2.1}},
            ],
            "ablate_agnostic": [
                {"deep": {"refused": False, "band": "low", "index": 20}, "pair_closed_forms": {"refused": False, "binoculars": 0.95, "fast_detect_gpt": 0.3}},
                {"deep": {"refused": False, "band": "low", "index": 25}, "pair_closed_forms": {"refused": False, "binoculars": 0.94, "fast_detect_gpt": 0.4}},
            ],
        },
        groups=["g1", "g2"],
        backend="mlx-cuda-q4",
        code_revision="64016d0",
        manifest=manifest,
        duration_seconds=3.2,
    )
    assert rq1["metrics"]["conditions"]["instruct"]["deep_high_count"] == 2
    assert rq1["metrics"]["conditions"]["ablate_agnostic"]["deep_high_count"] == 0

    rq4 = summarize_rq4_latency_and_agreement(
        per_signal_latencies={"causal_kl": [1.2, 1.4], "attention_rollout": [0.1, 0.12]},
        per_signal_agreements={"attention_rollout": [{"spearman_rho": 0.7, "precision_at_k": 0.5}]},
        backend="mlx-cuda-q4",
        code_revision="64016d0",
        manifest=manifest,
        duration_seconds=2.5,
    )
    assert rq4["metrics"]["signals"]["attention_rollout"]["spearman_rho_mean"] == pytest.approx(0.7)

    rng = np.random.default_rng(1)
    v = np.array([1.0, 0.0, 0.0, 0.0])
    sig = summarize_signature_stability(
        base_means_small={0: [rng.normal(0, 0.1, 4) for _ in range(5)]},
        instruct_means_small={0: [rng.normal(0, 0.1, 4) + v for _ in range(5)]},
        base_means_large={0: [rng.normal(0, 0.1, 4) for _ in range(10)]},
        instruct_means_large={0: [rng.normal(0, 0.1, 4) + v for _ in range(10)]},
        backend="mlx-cuda-q4",
        code_revision="64016d0",
        manifest=manifest,
        duration_seconds=1.1,
        small_n=5,
        large_n=10,
    )
    assert sig["metrics"]["mean_cosine"] > 0.95
