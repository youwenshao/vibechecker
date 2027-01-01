"""Single source of truth for research-safe corpus access outside reserved eval cohorts."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator, Sequence
from pathlib import Path

from .loaders import Example, examples, fingerprint
from .source_groups import human_source_aliases, source_key

ALLOWED_SPLITS = frozenset({"train", "calibration"})
ALLOWED_LABELS = frozenset({0, 1})
WITHHELD_CALIBRATION_HUMAN_DATASETS = frozenset({"raid", "raid-attacks", "persuade"})
DEFAULT_PROSPECTIVE_RESERVATION = (
    Path(__file__).resolve().parents[2]
    / "reports"
    / "phase-1"
    / "prospective-audit-reservation.json"
)


def load_prospective_reservation_hashes(
    reservation_path: Path = DEFAULT_PROSPECTIVE_RESERVATION,
) -> tuple[frozenset[str], frozenset[str]]:
    """Return (document_hashes, source_group_hashes) reserved by the prospective audit plan."""
    path = Path(reservation_path)
    if not path.is_file():
        raise FileNotFoundError(f"Prospective reservation manifest not found: {path}")
    plan = json.loads(path.read_text(encoding="utf-8"))
    members = plan.get("members")
    if not isinstance(members, list) or not members:
        raise ValueError(f"Invalid prospective reservation manifest: {path}")
    doc_hashes: set[str] = set()
    group_hashes: set[str] = set()
    for pair in members:
        if not (isinstance(pair, list) and len(pair) == 2):
            raise ValueError(f"Malformed member entry in prospective reservation: {pair!r}")
        doc_hashes.add(str(pair[0]))
        group_hashes.add(str(pair[1]))
    return frozenset(doc_hashes), frozenset(group_hashes)


def _validate_filters(
    splits: Sequence[str],
    labels: Sequence[int],
) -> tuple[frozenset[str], frozenset[int]]:
    split_set = frozenset(splits)
    if not split_set or not split_set.issubset(ALLOWED_SPLITS):
        forbidden = sorted(split_set - ALLOWED_SPLITS)
        raise ValueError(
            f"Research access allows only {sorted(ALLOWED_SPLITS)}; got invalid splits {forbidden or list(splits)}"
        )
    label_set = frozenset(labels)
    if not label_set or not label_set.issubset(ALLOWED_LABELS):
        raise ValueError(
            f"Research access allows only labels {sorted(ALLOWED_LABELS)}; got {list(labels)}"
        )
    return split_set, label_set


def filter_research_examples(
    stream_source: Iterable[Example] | Callable[[], Iterable[Example]],
    *,
    splits: Sequence[str] = ("train", "calibration"),
    labels: Sequence[int] = (0, 1),
    reservation_path: Path = DEFAULT_PROSPECTIVE_RESERVATION,
) -> Iterator[Example]:
    """Yield eligible train/calibration examples from a stream while enforcing all eval exclusions.

    Exclusions:
    1. Never yields the ``test`` split (validation, final test fold, or prospective audit).
    2. Drops every source group quarantined by ``human_source_aliases`` across all splits.
    3. Drops any document hash or source-group hash listed in the prospective reservation.
    4. Drops all RAID (``raid``, ``raid-attacks``) and ``persuade`` human rows in ``calibration``,
       a strict superset of the withheld specificity controls.
    """
    allowed_splits, allowed_labels = _validate_filters(splits, labels)
    reserved_docs, reserved_group_hashes = load_prospective_reservation_hashes(reservation_path)

    if callable(stream_source):
        aliases = human_source_aliases(stream_source())
        items: Iterable[Example] = stream_source()
    else:
        buffered = list(stream_source)
        aliases = human_source_aliases(buffered)
        items = buffered

    for item in items:
        if item.split not in allowed_splits:
            continue
        if item.label not in allowed_labels:
            continue
        if (
            item.split == "calibration"
            and item.label == 0
            and item.dataset in WITHHELD_CALIBRATION_HUMAN_DATASETS
        ):
            continue
        doc_id = fingerprint(item.text)
        if doc_id in reserved_docs:
            continue
        group = source_key(item, document_id=doc_id)
        if group in aliases.groups:
            continue
        if group in reserved_group_hashes or fingerprint(group) in reserved_group_hashes:
            continue
        yield item


def eligible_research_examples(
    datasets,
    cache,
    *,
    splits: Sequence[str] = ("train", "calibration"),
    labels: Sequence[int] = (0, 1),
    reservation_path: Path = DEFAULT_PROSPECTIVE_RESERVATION,
) -> Iterator[Example]:
    """Yield eligible train and calibration examples from registered eval datasets."""
    return filter_research_examples(
        lambda: examples(datasets, cache),
        splits=splits,
        labels=labels,
        reservation_path=reservation_path,
    )
