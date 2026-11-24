import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from vibechecker_eval import tts_release_report as release_report
from vibechecker_eval.tts_anchors import ANCHOR_HASH
from vibechecker_eval.tts_dev import BANK_HASH, EvaluationError, read_bank, write_json
from vibechecker_eval.tts_holdout import _read_shortlist, freeze
from vibechecker_eval.tts_metrics import term_counts
from vibechecker_eval.tts_roundtrip import ROUND_TRIP_METRIC, Clip, phase3_binding
from vibechecker_media.narration import _caption_break
from vibechecker_media.study_release import read_study_release

BANK = Path(__file__).resolve().parents[1] / "tts/scripts.json"
ANCHORS = BANK.with_name("held-out-anchors.json")
KOKORO, ELEVEN = "kokoro-onnx-int8", "eleven_v4"


def _clips(root, scripts):
    for model in (ELEVEN, KOKORO):
        for script in scripts:
            text = script["text"]
            cues = []
            index = elapsed = 0
            while index < len(text):
                end = _caption_break(text, index)
                cues.append(
                    {"start_ms": elapsed, "end_ms": elapsed + 100, "text": text[index:end].strip()}
                )
                index = end
                elapsed += 100
            yield Clip(model, script, root / "audio.wav", 1000, {"captions": cues})


@pytest.fixture
def assembled_inputs(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    freeze(BANK, ANCHORS, workspace, [ELEVEN, KOKORO])
    shortlist = _read_shortlist(workspace)
    review = workspace / "review"
    review.mkdir()
    (review / "observations.json").touch()
    scripts = read_bank(BANK, "held_out")
    terms = sum(term_counts(script, "")[1] for script in scripts)
    numbers = sum(term_counts(script, "", numeric=True)[1] for script in scripts)
    identity = {
        "split": "held_out",
        "script_bank": BANK_HASH,
        "shortlist_sha256": shortlist.sha256,
        "comparison_sha256": "c" * 64,
    }
    review_inputs = {
        "listening_map_sha256": "5" * 64,
        "caption_map_sha256": "6" * 64,
        "caption_estimates_sha256": "7" * 64,
    }
    monkeypatch.setattr(
        release_report,
        "read_comparison",
        lambda *_: (
            {**identity, "anchors_sha256": ANCHOR_HASH, "review_inputs": review_inputs},
            list(_clips(workspace, scripts)),
        ),
    )
    candidate = {"passed": True, "domain": "one", "artifact": "a" * 64, "runtime_verified": True}
    asr = tmp_path / "asr.json"
    write_json(
        asr,
        {
            "protocol": "RFC-007",
            "version": "asr-test",
            "release_ready": True,
            "monthly_audio_seconds": 1800,
            "primary": "scribe-v3",
            "fallback": "assemblyai-stt-3.7",
            "candidates": {
                "scribe-v3": candidate,
                "assemblyai-stt-3.7": {**candidate, "domain": "two"},
            },
        },
    )
    recognition = {
        "scripts": 12,
        "asr_scored": 12,
        "failed": 0,
        "audio_seconds": 12.0,
        "recognition_wall_seconds": 3.0,
        "terms_recovered": terms,
        "reference_terms": terms,
        "terms_recall": 1.0,
        "numbers_recovered": numbers,
        "reference_numbers": numbers,
        "numbers_recall": 1.0,
    }
    write_json(
        workspace / "round-trip.json",
        {
            **identity,
            **phase3_binding(asr),
            "anchors_sha256": ANCHOR_HASH,
            "metric": ROUND_TRIP_METRIC,
            "status": "complete",
            "candidates": {
                ELEVEN: recognition,
                KOKORO: {
                    **recognition,
                    "terms_recovered": terms - 1,
                    "terms_recall": (terms - 1) / terms,
                },
            },
        },
    )
    listening = tmp_path / "listening.json"
    votes = {
        "first": ELEVEN,
        "second": KOKORO,
        "ratings": 12,
        "listeners": 3,
        "scripts": 12,
        "wins": 3,
        "ties": 2,
        "losses": 7,
        "tie_weighted_preference": 4 / 12,
        "interval95_listener_script": [0.1, 0.7],
        "mean_clarity_first": 4.0,
        "mean_clarity_second": 4.0,
        "planned_tasks": 12,
        "rated_tasks": 12,
    }
    write_json(
        listening,
        {
            **identity,
            "listening_map_sha256": review_inputs["listening_map_sha256"],
            "comparisons": [votes],
        },
    )
    timing = tmp_path / "timing.json"
    error = {"median_absolute_ms": 40, "p95_absolute_ms": 90}
    caption = {
        "clips": 12,
        "human_labeled": 48,
        "human_marked_absent": 0,
        "human_unlabeled": 0,
        "estimated_valid": 48,
        "estimated_missing": 0,
        "estimated_invalid": 0,
        "estimated_nonmonotonic": 0,
        "paired": 48,
        "paired_fraction_of_human_labeled": 1.0,
        "start_error": error,
        "end_error": error,
    }
    write_json(
        timing,
        {
            **identity,
            "caption_map_sha256": review_inputs["caption_map_sha256"],
            "caption_estimates_sha256": review_inputs["caption_estimates_sha256"],
            "anchors_sha256": ANCHOR_HASH,
            "expected_clips_per_candidate": 12,
            "expected_anchors_per_candidate": 48,
            "candidates": {ELEVEN: caption, KOKORO: caption},
        },
    )
    operations = tmp_path / "operations.json"
    write_json(
        operations,
        {
            **identity,
            "consented_student_study": True,
            "pricing_as_of": "2026-11-24",
            "members_covered": 10,
            "draft_budget_usd_micros": 120_000,
            "render_budget_usd_micros": 300_000,
            "draft": {
                "successful_jobs": 20,
                "failed_jobs": 2,
                "monthly_attempt_capacity": 1500,
                "costs_usd_micros": {"storyboard": 2000, "fixed_share": 0},
            },
            "renders": {
                model: {
                    "configuration_sha256": release_report.configuration_digest(
                        shortlist.candidates[model]
                    ),
                    "successful_jobs": 10,
                    "failed_jobs": 2,
                    "monthly_attempt_capacity": 80,
                    "concurrency": 2,
                    "rendered_ms": 120_000,
                    "attempt_wall_ms": 100_000,
                    "costs_usd_micros": {
                        "narration": 5000,
                        "alignment": 0,
                        "worker": 25000,
                        "signing": 0,
                        "storage": 0,
                        "egress": 0,
                        "fixed_share": 0,
                    },
                }
                for model in (ELEVEN, KOKORO)
            },
            "rights": {
                ELEVEN: {
                    "provider": "elevenlabs",
                    "voice_id": shortlist.candidates[ELEVEN]["voice"],
                    "provenance": "premade",
                    "approved": True,
                    "source": "https://example.test/voice",
                },
                KOKORO: {
                    "provider": "kokoro",
                    "voice_id": "af_heart",
                    "provenance": "stock",
                    "approved": True,
                    "source": "https://example.test/stock",
                },
            },
        },
    )
    return SimpleNamespace(
        workspace=workspace,
        asr_report=asr,
        listening=listening,
        timing=timing,
        operations=operations,
        bank=BANK,
        anchors=ANCHORS,
        version="tts-test",
    )


def test_release_ranks_preference_then_recall_and_sets_budget_limits(assembled_inputs, tmp_path):
    args = assembled_inputs
    report = release_report.assemble(args)
    assert report["release_ready"] and report["selected_voice"]["model"] == KOKORO
    assert report["monthly_drafts"] == 120 and report["monthly_renders"] == 8
    assert report["candidates"][KOKORO]["cost"]["render_usd_micros_per_success"] == 3000
    assert report["listening_comparisons"][0]["listeners"] == 3
    output = tmp_path / "release.json"
    write_json(output, report)
    assert read_study_release(str(output), str(args.asr_report)).model == KOKORO

    ratings = json.loads(args.listening.read_bytes())
    ratings["comparisons"][0].update(wins=6, ties=0, losses=6, tie_weighted_preference=0.5)
    write_json(args.listening, ratings)
    assert release_report.assemble(args)["selected_voice"]["model"] == ELEVEN


def test_release_blocks_missing_evidence_and_rejects_mismatched_comparisons(assembled_inputs):
    args = assembled_inputs
    timing = json.loads(args.timing.read_bytes())
    write_json(args.timing, {**timing, "comparison_sha256": "d" * 64})
    with pytest.raises(EvaluationError, match="another narration comparison"):
        release_report.assemble(args)
    write_json(args.timing, {**timing, "caption_estimates_sha256": "0" * 64})
    with pytest.raises(EvaluationError, match="scoring inputs differ"):
        release_report.assemble(args)
    args.timing = None
    report = release_report.assemble(args)
    assert not report["release_ready"] and report["selected_voice"] is None
    assert "human_caption_timing" in report["missing_evidence"]

    path = args.workspace / "round-trip.json"
    round_trip = json.loads(path.read_bytes())
    round_trip["asr_round_trip_artifact"] = "d" * 64
    write_json(path, round_trip)
    with pytest.raises(EvaluationError, match="another Phase 3 release or runtime"):
        release_report.assemble(args)


def test_zero_dollar_cost_still_uses_measured_capacity():
    sample = release_report.MeasuredCosts(
        successful_jobs=2,
        failed_jobs=0,
        monthly_attempt_capacity=19,
        costs_usd_micros={"worker": 0},
    )
    assert release_report._allowance(sample, 0, 4) == 4
