"""Tests for eval research corpus access and reserved-cohort exclusions."""

import json

import pytest

from vibechecker_eval.loaders import Example, fingerprint
from vibechecker_eval.research_access import (
    DEFAULT_PROSPECTIVE_RESERVATION,
    eligible_research_examples,
    filter_research_examples,
    load_prospective_reservation_hashes,
)
from vibechecker_eval.source_groups import source_key


def _make_reservation(tmp_path, pairs):
    path = tmp_path / "prospective.json"
    path.write_text(json.dumps({"members": pairs}), encoding="utf-8")
    return path


def _ex(
    text: str,
    *,
    label: int = 0,
    dataset: str = "asap",
    split: str = "train",
    source_group: str | None = None,
) -> Example:
    return Example(
        text=text,
        label=label,
        dataset=dataset,
        split=split,
        genre="essay",
        writer="unknown",
        generator="human" if label == 0 else "gpt4",
        attack="none",
        source_group=source_group,
    )


def test_default_prospective_reservation_loads():
    docs, groups = load_prospective_reservation_hashes(DEFAULT_PROSPECTIVE_RESERVATION)
    assert len(docs) == 512
    assert len(groups) == 512


def test_rejects_test_split_and_invalid_labels(tmp_path):
    res = _make_reservation(tmp_path, [["a" * 64, "b" * 64]])
    with pytest.raises(ValueError, match="test"):
        list(filter_research_examples([], splits=("train", "test"), reservation_path=res))
    with pytest.raises(ValueError):
        list(filter_research_examples([], splits=(), reservation_path=res))
    with pytest.raises(ValueError):
        list(filter_research_examples([], labels=(2,), reservation_path=res))


def test_excludes_test_aliases_prospective_and_withheld_calibration_controls(tmp_path):
    keep_train = _ex("Clean train human essay alpha.", dataset="asap", split="train")
    keep_cal_asap = _ex("Clean calibration asap human essay.", dataset="asap", split="calibration")
    keep_cal_ellipse = _ex(
        "Clean calibration ellipse human essay.", dataset="ellipse", split="calibration"
    )
    keep_train_raid_human = _ex(
        "Train raid human passage.", dataset="raid", split="train", source_group="raid:t1"
    )
    keep_cal_raid_ai = _ex(
        "Calibration raid generated passage.",
        label=1,
        dataset="raid",
        split="calibration",
        source_group="raid:c_ai",
    )

    # 1. Test split must never be yielded
    drop_test = _ex("Final fold essay.", dataset="asap", split="test")

    # 2. Human source alias across splits quarantines both groups (and AI variants)
    alias_text = "Shared passage appearing under two publisher groups."
    drop_alias_train_human = _ex(
        alias_text, dataset="raid", split="train", source_group="raid:alias_a"
    )
    drop_alias_train_ai = _ex(
        "Generated continuation for aliased group.",
        label=1,
        dataset="raid",
        split="train",
        source_group="raid:alias_a",
    )
    drop_alias_test_human = _ex(
        alias_text, dataset="liang/hewlett", split="test", source_group="liang:alias_b"
    )

    # 3. Prospective reservation guards by both document hash and group hash
    reserved_doc_row = _ex(
        "Duplicate of a prospective reserved document.", dataset="asap", split="train"
    )
    reserved_group_row = _ex(
        "Different text in a prospective reserved group.",
        dataset="raid",
        split="train",
        source_group="raid:reserved_grp",
    )
    res_path = _make_reservation(
        tmp_path,
        [
            [fingerprint(reserved_doc_row.text), "0" * 64],
            ["1" * 64, fingerprint(source_key(reserved_group_row))],
        ],
    )

    # 4. Withheld calibration human controls for raid, raid-attacks, persuade
    drop_cal_raid_human = _ex(
        "Calibration raid human control.", dataset="raid", split="calibration", source_group="raid:c1"
    )
    drop_cal_raid_att_human = _ex(
        "Calibration raid-attacks human control.",
        dataset="raid-attacks",
        split="calibration",
        source_group="raid:c2",
    )
    drop_cal_persuade_human = _ex(
        "Calibration persuade human control.", dataset="persuade", split="calibration"
    )

    rows = [
        keep_train,
        keep_cal_asap,
        keep_cal_ellipse,
        keep_train_raid_human,
        keep_cal_raid_ai,
        drop_test,
        drop_alias_train_human,
        drop_alias_train_ai,
        drop_alias_test_human,
        reserved_doc_row,
        reserved_group_row,
        drop_cal_raid_human,
        drop_cal_raid_att_human,
        drop_cal_persuade_human,
    ]

    first = list(filter_research_examples(rows, reservation_path=res_path))
    second = list(filter_research_examples(rows, reservation_path=res_path))
    assert first == second
    assert first == [
        keep_train,
        keep_cal_asap,
        keep_cal_ellipse,
        keep_train_raid_human,
        keep_cal_raid_ai,
    ]

    human_only = list(filter_research_examples(rows, labels=(0,), reservation_path=res_path))
    assert human_only == [
        keep_train,
        keep_cal_asap,
        keep_cal_ellipse,
        keep_train_raid_human,
    ]


def test_eligible_research_examples_streams_via_examples(monkeypatch, tmp_path):
    keep = _ex("Eligible essay from mocked loader.", dataset="asap", split="train")
    drop = _ex("Test essay from mocked loader.", dataset="asap", split="test")
    res_path = _make_reservation(tmp_path, [["a" * 64, "b" * 64]])

    calls = 0

    def fake_examples(datasets, cache):
        nonlocal calls
        calls += 1
        yield keep
        yield drop

    monkeypatch.setattr("vibechecker_eval.research_access.examples", fake_examples)
    got = list(eligible_research_examples(["dummy"], tmp_path, reservation_path=res_path))
    assert got == [keep]
    assert calls == 2
