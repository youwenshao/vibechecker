import json

import pytest

from ops.media.earnings21_review import catalog_groups, draft_and_prompts, reference_tokens
from ops.media.long_review_packet import read_review


def test_publisher_catalog_links_development_calls_transitively(tmp_path):
    (tmp_path / "speaker-metadata.csv").write_text(
        "file_id,speaker_name\na,Jane Analyst\nb,Jane Analyst\nc,Sam Researcher\nd,Operator\n",
        encoding="utf-8",
    )
    (tmp_path / "earnings21-file-metadata.csv").write_text(
        "file_id,company_name,audio_length\na,Alpha,5300\nb,Beta,5100\nc,Beta,4900\nd,Delta,4800\n",
        encoding="utf-8",
    )
    _, groups = catalog_groups(tmp_path)
    assert groups["a"] == groups["c"] == {"a", "b", "c"}
    assert groups["d"] == {"d"}


def test_prompt_needs_both_tracks_in_same_band_and_exposes_only_band():
    words = ["report", "assets", "report", "income", "balance"]
    estimates = (
        {0: (10, 100), 1: (110, 200), 2: (210, 300), 3: (45_001, 45_200)},
        {0: (12, 102), 1: (112, 203), 2: (214, 315), 3: (44_600, 44_800)},
    )
    draft, prompts = draft_and_prompts("first", 0, words, words, list(range(5)), estimates)
    assert draft == "report assets report income balance"
    assert prompts == [
        {"id": "first-01", "word": "assets", "cue_start_ms": 0, "cue_end_ms": 45_000}
    ]


def test_original_reference_ignores_publisher_timing_columns(tmp_path):
    path = tmp_path / "reference.nlp"
    path.write_text("token|speaker|ts|endTs|punctuation\nbalance|1||.|\n", encoding="utf-8")
    assert reference_tokens(path) == ["balance"]


def test_long_review_rejects_wrong_band_and_exports_absolute_times(tmp_path):
    data = {"packet_sha256": "fixture", "use_search_bands": True, "windows": []}
    rows = []
    for name, offset in (("first", 0), ("last", 3_000_001)):
        prompt = {
            "id": name + "-02",
            "word": "balance",
            "cue_start_ms": 45_000,
            "cue_end_ms": 90_000,
        }
        data["windows"].append(
            {"id": name, "sha256": name, "source_start_ms": offset, "prompts": [prompt]}
        )
        rows.append(
            {
                "id": name,
                "audio_sha256": name,
                "source_start_ms": offset,
                "reference": "Check the balance.",
                "verified": True,
                "anchors": [
                    {
                        "id": prompt["id"],
                        "word": "balance",
                        "start_ms": 51_000,
                        "end_ms": 51_350,
                        "missing": False,
                    }
                ],
            }
        )
    path = tmp_path / "review.json"
    review = {"packet_sha256": "fixture", "reviewer": "fixture", "windows": rows}
    path.write_text(json.dumps(review), encoding="utf-8")
    _, references, anchors = read_review(data, path)
    assert references.keys() == {"first", "last"}
    assert [a["start_ms"] for a in anchors] == [51_000, 3_051_001]
    rows[1]["anchors"][0]["start_ms"] = 44_999
    path.write_text(json.dumps(review), encoding="utf-8")
    with pytest.raises(ValueError, match="valid word interval"):
        read_review(data, path)
    rows[1]["anchors"][0].update(missing=True, start_ms=None, end_ms=None)
    path.write_text(json.dumps(review), encoding="utf-8")
    with pytest.raises(ValueError, match="each window"):
        read_review(data, path)
