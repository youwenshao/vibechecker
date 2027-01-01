"""Tests for Chinese-strand tooling: registry, pairs + OpenCC, blind ratings, alpha, memorization."""

import csv

import numpy as np
import pytest

from vibechecker_steer.cache import ResearchCache, normalized_fingerprint
from vibechecker_steer.memorization import score_verbatim_overlap
from vibechecker_steer.pairs import (
    ContrastivePair,
    read_contrastive_pairs,
    validate_contrastive_pairs,
    write_contrastive_pairs_csv,
)
from vibechecker_steer.ratings import (
    PassageForRating,
    export_blind_packet,
    import_rating_sheets,
    krippendorff_alpha,
    ratings_to_matrix,
)
from vibechecker_steer.research_registry import validate_registry_data


def test_research_registry_validation():
    good = {
        "sources": [
            {
                "id": "hk-prose-2026",
                "source": "Consented HK essays",
                "version": "2026-12",
                "license": "research-consent",
                "commercial_ok": False,
                "share_alike": False,
                "use": "evaluation",
                "language": "zh-HK",
                "script": "Hant",
                "register": "modern_prose",
                "research_use_rights": "Consented academic research only",
                "derived_features_publishable": True,
                "provenance_dates": "2025-2026",
                "memorization_risk": "low",
                "consent_status": "obtained",
                "pdpo_compliant": True,
            }
        ]
    }
    parsed = validate_registry_data(good)
    assert len(parsed) == 1 and parsed[0].script == "Hant"

    bad_pending = {
        "sources": [{**good["sources"][0], "consent_status": "pending", "use": "evaluation"}]
    }
    with pytest.raises(ValueError, match="pending consent"):
        validate_registry_data(bad_pending)

    bad_pdpo = {"sources": [{**good["sources"][0], "pdpo_compliant": False, "use": "evaluation"}]}
    with pytest.raises(ValueError, match="pdpo_compliant"):
        validate_registry_data(bad_pdpo)


def test_contrastive_pairs_csv_bom_opencc_and_overlap(tmp_path):
    good_pair = ContrastivePair(
        pair_id="zh-hanxu-001",
        axis="hanxu_vs_zhibai",
        language="zh-HK",
        register="modern_prose",
        script="Hant",
        positive_text="窗外微雨未歇，案頭茶煙漸散，遠山只剩一抹淡青。",
        negative_text="外面一直在下小雨，桌上的茶已經涼了，我看著遠處的山感到非常寂寞。",
        author="researcher_a",
        checker="annotator_b",
    )
    csv_path = tmp_path / "pairs.csv"
    write_contrastive_pairs_csv(
        [good_pair],
        csv_path,
    )
    # Confirm UTF-8 BOM is present for Excel compatibility
    assert csv_path.read_bytes().startswith(b"\xef\xbb\xbf")
    reloaded = read_contrastive_pairs(csv_path)
    assert reloaded == [good_pair]

    res = validate_contrastive_pairs(reloaded, allowed_axes={"hanxu_vs_zhibai"})
    assert res.valid is True
    assert res.axes == {"hanxu_vs_zhibai": 1}

    # Mixed Simplified characters declared as Hant must be caught by OpenCC
    mixed_script = ContrastivePair(
        pair_id="zh-bad-script",
        axis="hanxu_vs_zhibai",
        language="zh-HK",
        register="modern_prose",
        script="Hant",
        positive_text="这间图书馆里的风声和灯光都很安静，让人想起了过去的岁月。",
        negative_text="這間圖書館裡的風聲和燈光都很安靜，讓人想起了過去的歲月。",
        author="researcher_a",
        checker="annotator_b",
    )
    res_script = validate_contrastive_pairs([mixed_script])
    assert res_script.valid is False
    assert any("inconsistent with declared script Hant" in e for e in res_script.errors)

    # Same author/checker and eval fingerprint overlap must both fail
    same_checker = ContrastivePair(**{**good_pair.__dict__, "checker": "researcher_a"})
    eval_fp = {normalized_fingerprint(good_pair.positive_text)}
    res_overlap = validate_contrastive_pairs([same_checker], eval_fingerprints=eval_fp)
    assert res_overlap.valid is False
    assert any("second annotator" in e for e in res_overlap.errors)
    assert any("overlaps with evaluation" in e for e in res_overlap.errors)


def test_krippendorff_alpha_matches_published_textbook_values():
    # Krippendorff (2011) "Computing Krippendorff's Alpha-Reliability", 4 observers x 12 units
    n = np.nan
    table = np.array(
        [
            [1, 2, 3, 3, 2, 1, 4, 1, 2, n, n, n],
            [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, n, 3],
            [n, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, n],
            [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, n],
        ],
        dtype=np.float64,
    )
    assert krippendorff_alpha(table, level="nominal") == pytest.approx(0.7434, abs=1e-3)
    assert krippendorff_alpha(table, level="ordinal") == pytest.approx(0.8153, abs=1e-3)
    assert krippendorff_alpha(table, level="interval") == pytest.approx(0.8491, abs=1e-3)


def test_blind_rating_packet_export_and_import(tmp_path):
    cache = ResearchCache(tmp_path / ".cache")
    passages = [
        PassageForRating("src1", "instruct", "zh-HK", "modern_prose", "第一段散文樣本文字。"),
        PassageForRating("src2", "steered", "zh-HK", "modern_prose", "第二段散文樣本文字。"),
        PassageForRating("src3", "base", "zh-HK", "modern_prose", "第三段散文樣本文字。"),
    ]
    csv_path, jsonl_path, key_path = export_blind_packet(passages, "pkt01", tmp_path / "out", cache)
    assert key_path.parent == cache.keys_dir
    packet_text = csv_path.read_text(encoding="utf-8-sig")
    # Condition labels must never leak into blind packet
    assert "instruct" not in packet_text and "steered" not in packet_text

    # Simulate two raters filling in the blind CSV
    rows = list(csv.DictReader(csv_path.open("r", encoding="utf-8-sig")))
    for rater, delta in (("r1", 0), ("r2", 0)):
        out_sheet = tmp_path / f"{rater}.csv"
        with out_sheet.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            for idx, r in enumerate(rows):
                filled = dict(r)
                filled["rater_id"] = rater
                filled["literary_quality"] = str(min(5, 2 + idx + delta))
                filled["register_fidelity"] = str(min(5, 3 + (idx % 2)))
                filled["originality"] = str(min(5, 1 + idx))
                writer.writerow(filled)

    imported = import_rating_sheets([tmp_path / "r1.csv", tmp_path / "r2.csv"])
    mat, raters, items = ratings_to_matrix(imported["literary_quality"])
    assert len(raters) == 2 and len(items) == 3
    assert krippendorff_alpha(mat, level="ordinal") == pytest.approx(1.0)


def test_memorization_verbatim_overlap_en_and_zh():
    ref_zh = "床前明月光疑是地上霜舉頭望明月低頭思故鄉"
    exact = score_verbatim_overlap(ref_zh, ref_zh, language="zh")
    assert exact.flagged is True
    assert exact.ngram_overlap == pytest.approx(1.0)

    novel = score_verbatim_overlap("山中無曆日寒盡不知年秋風吹葉落", ref_zh, language="zh")
    assert novel.flagged is False
    assert novel.ngram_overlap == 0.0

    ref_en = "it was the best of times it was the worst of times it was the age of wisdom"
    en_match = score_verbatim_overlap(ref_en, ref_en, language="en")
    assert en_match.flagged is True
