import json
from collections import Counter
from pathlib import Path

import pytest
from vibechecker_eval.tts_anchors import ANCHOR_HASH, score_anchors
from vibechecker_eval.tts_dev import BANK_HASH, EvaluationError, read_bank
from vibechecker_eval.tts_listening import score_ratings
from vibechecker_eval.tts_metrics import prepare_listening, term_counts, timing_counts

BANK = Path(__file__).resolve().parents[1] / "tts/scripts.json"


def test_spelling_alternatives_preserve_expected_occurrences():
    script = {
        "text": "The result is six volts. Six volts is the answer.",
        "terms": [["six volts", "6 volts"], ["answer"]],
    }
    assert term_counts(script, "Six volts, followed by 6 volts; that is the answer.") == (3, 3)
    assert term_counts(script, "6 volts, that is the answer.", numeric=True) == (1, 2)


def test_turbo_frames_stitch_relative_timing_and_detect_out_of_bounds():
    frames = [
        {"chars": ["a", " "], "char_start_times_ms": [0, 50], "char_durations_ms": [50, 50]},
        {"chars": ["b"], "char_start_times_ms": [0], "char_durations_ms": [60]},
    ]
    result = timing_counts("eleven_v4_turbo", "a b", frames, 0.16)
    assert result["timed_units"] == result["reference_units"] == 2
    assert result["caption_usable"] is True
    assert timing_counts("eleven_v4_turbo", "a b", frames, 0.04)["caption_usable"] is False


def test_kokoro_timeline_can_end_with_a_zero_duration_punctuation_marker():
    timeline = [
        {"phoneme": "ɑ", "start": 0.0, "end": 0.9},
        {"phoneme": ".", "start": 0.9, "end": 0.9},
    ]
    result = timing_counts("kokoro-onnx-int8", "a.", timeline, 1.0)
    assert result["valid_timeline"] is True and result["timed_units"] == 1
    timeline[1]["phoneme"] = "ɑ"
    assert timing_counts("kokoro-onnx-int8", "a.", timeline, 1.0)["valid_timeline"] is False


def test_listening_deck_balances_combinations_and_keeps_model_labels_private(tmp_path):
    models = ["eleven_v4", "eleven_flash_v2_5", "kokoro-onnx-int8"]
    samples = tmp_path / "audio"
    scripts = read_bank(BANK)
    for name in models:
        store = samples / name / "playback"
        store.mkdir(parents=True)
        for row in scripts:
            (store / (row["id"] + ".wav")).write_bytes(b"fixture")
    target = tmp_path / "deck"
    prepare_listening(BANK, samples, models, target)
    key = json.loads((target / "private-map.json").read_text(encoding="utf-8"))
    counts = Counter(
        (row["script"], *sorted([row["a"], row["b"]])) for row in key["tasks"].values()
    )
    assert len(counts) == 36 and set(counts.values()) == {1}
    placements = Counter((row["a"], row["b"]) for row in key["tasks"].values())
    assert len(placements) == 6 and set(placements.values()) == {6}
    assert len(list((target / "listener").glob("*.wav"))) == 72
    for form in (target / "listener").glob("*.html"):
        page = form.read_text(encoding="utf-8")
        assert all(name not in page for name in models)
        assert all(row["id"] not in page for row in scripts)


def test_ratings_score_ties_reverse_positions_and_reject_duplicate_rows(tmp_path):
    mapping = tmp_path / "key.json"
    mapping.write_text(
        json.dumps(
            {
                "script_bank": BANK_HASH,
                "split": "development",
                "tasks": {
                    "01": {"a": "model-a", "b": "model-b", "script": "one"},
                    "02": {"a": "model-b", "b": "model-a", "script": "two"},
                },
            }
        ),
        encoding="utf-8",
    )
    data = tmp_path / "ratings.csv"
    csv = "listener,task,preference,clarity_a,clarity_b\nid-1,01,tie,3,3\nid-2,02,B,2,5\n"
    data.write_text(csv, encoding="utf-8")
    report = score_ratings(mapping, [data])
    [result] = report["comparisons"]
    assert (result["wins"], result["ties"], result["losses"]) == (1, 1, 0)
    assert result["tie_weighted_preference"] == 0.75
    assert result["mean_clarity_first"] == 4 and result["mean_clarity_second"] == 2.5
    assert result["interval95_listener_script"] is not None
    assert "id-1" not in str(report)
    data.write_text(csv + "id-1,01,A,5,1\n", encoding="utf-8")
    with pytest.raises(EvaluationError, match="duplicate"):
        score_ratings(mapping, [data])


def test_held_out_timings_count_absent_and_invalid_anchors_separately(tmp_path):
    anchors = BANK.with_name("held-out-anchors.json")
    clip = "1" * 24
    manifest = tmp_path / "clip-map.json"
    manifest.write_text(
        json.dumps(
            {
                "anchors_sha256": ANCHOR_HASH,
                "split": "held_out",
                "clips": {
                    clip: {"candidate": "fixture", "script": "eigensystem", "duration_ms": 1000}
                },
            }
        ),
        encoding="utf-8",
    )
    human = tmp_path / "human.csv"
    estimates = tmp_path / "estimates.csv"
    header = "clip,anchor,start_ms,end_ms\n"
    human.write_text(
        header + f"{clip},eigenvector,100,300\n{clip},matrix,400,600\n"
        f"{clip},eigenvalue,650,800\n{clip},negative,,\n",
        encoding="utf-8",
    )
    estimates.write_text(
        header + f"{clip},eigenvector,80,350\n{clip},matrix,330,400\n"
        f"{clip},eigenvalue,690,830\n{clip},negative,1000,1100\n",
        encoding="utf-8",
    )
    report = score_anchors(BANK, anchors, manifest, human, estimates)
    result = report["candidates"]["fixture"]
    assert report["expected_anchors_per_candidate"] == 48
    assert result["human_labeled"] == 3 and result["human_marked_absent"] == 1
    assert (
        result["paired"] == 2
        and result["estimated_nonmonotonic"] == result["estimated_invalid"] == 1
    )
    assert result["start_error"] == {"median_absolute_ms": 30, "p95_absolute_ms": 40}
    assert result["end_error"] == {"median_absolute_ms": 40, "p95_absolute_ms": 50}
    assert clip not in str(report)
