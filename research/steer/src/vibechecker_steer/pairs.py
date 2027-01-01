"""Contrastive pair CSV (UTF-8 BOM) and JSONL reader and validator (Chinese & English)."""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

from .cache import normalized_fingerprint

PAIR_COLUMNS = (
    "pair_id",
    "axis",
    "language",
    "register",
    "script",
    "positive_text",
    "negative_text",
    "author",
    "checker",
)

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


@dataclass(frozen=True)
class ContrastivePair:
    pair_id: str
    axis: str
    language: str
    register: str
    script: str
    positive_text: str
    negative_text: str
    author: str
    checker: str


@dataclass(frozen=True)
class PairValidationResult:
    valid: bool
    pair_count: int
    axes: dict[str, int]
    errors: tuple[str, ...]


def read_contrastive_pairs(path: Path) -> list[ContrastivePair]:
    """Read contrastive pairs from UTF-8-BOM CSV or JSONL."""
    src = Path(path)
    suffix = src.suffix.lower()
    rows: list[dict[str, str]] = []
    if suffix == ".csv":
        with src.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                rows.append({k: (v or "").strip() for k, v in row.items() if k is not None})
    elif suffix in {".jsonl", ".ndjson"}:
        with src.open("r", encoding="utf-8-sig") as handle:
            for line in handle:
                if line.strip():
                    raw = json.loads(line)
                    rows.append({str(k): str(v or "").strip() for k, v in raw.items()})
    else:
        raise ValueError(f"Unsupported contrastive pairs format {src.suffix!r}; use .csv or .jsonl")

    pairs: list[ContrastivePair] = []
    for idx, row in enumerate(rows):
        missing = [col for col in PAIR_COLUMNS if col not in row]
        if missing:
            raise ValueError(f"Row {idx}: missing columns {missing}")
        pairs.append(ContrastivePair(**{col: row[col] for col in PAIR_COLUMNS}))
    return pairs


def write_contrastive_pairs_csv(pairs: Sequence[ContrastivePair], path: Path) -> None:
    """Write contrastive pairs as UTF-8 with BOM so Excel opens Chinese text cleanly."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(PAIR_COLUMNS))
        writer.writeheader()
        for pair in pairs:
            writer.writerow({col: getattr(pair, col) for col in PAIR_COLUMNS})


def _text_length_units(text: str, language: str) -> int:
    if language.lower().startswith("zh"):
        return len(re.sub(r"\s+", "", text))
    return len(text.split())


def check_chinese_script_consistency(text: str, expected_script: str) -> tuple[bool, float]:
    """Check whether CJK text matches expected script ('Hant' or 'Hans') using OpenCC."""
    if expected_script not in {"Hant", "Hans"}:
        return True, 0.0
    cjk_chars = _CJK_RE.findall(text)
    if not cjk_chars:
        return False, 1.0
    from opencc import OpenCC

    # For Traditional ('Hant'), s2t should leave text unchanged (diff ~ 0) whereas t2s changes it.
    # For Simplified ('Hans'), t2s should leave text unchanged.
    conv = OpenCC("s2t") if expected_script == "Hant" else OpenCC("t2s")
    converted = conv.convert(text)
    diffs = sum(1 for a, b in zip(text, converted, strict=False) if a != b) + abs(
        len(text) - len(converted)
    )
    mismatch_rate = diffs / max(len(cjk_chars), 1)
    # Allow up to 2% regional variant edge cases (e.g. HK vs Taiwan glyphs), flag real script mixes
    return mismatch_rate <= 0.02, float(mismatch_rate)


def validate_contrastive_pairs(
    pairs: Sequence[ContrastivePair],
    *,
    allowed_axes: Collection[str] | None = None,
    eval_fingerprints: Collection[str] = (),
    min_length_ratio: float = 0.5,
) -> PairValidationResult:
    """Validate fields, axes, second checker, length ratio, script consistency and eval overlap."""
    errors: list[str] = []
    seen_ids: set[str] = set()
    axis_counts: dict[str, int] = {}
    eval_fps = set(eval_fingerprints)
    allowed = set(allowed_axes) if allowed_axes is not None else None

    for idx, pair in enumerate(pairs):
        label = pair.pair_id or f"row_{idx}"
        for col in PAIR_COLUMNS:
            if not getattr(pair, col):
                errors.append(f"{label}: empty required field {col!r}")
        if pair.pair_id in seen_ids:
            errors.append(f"{label}: duplicate pair_id")
        seen_ids.add(pair.pair_id)

        if allowed is not None and pair.axis not in allowed:
            errors.append(f"{label}: undeclared axis {pair.axis!r}")
        axis_counts[pair.axis] = axis_counts.get(pair.axis, 0) + 1

        if pair.author and pair.checker and pair.author.casefold() == pair.checker.casefold():
            errors.append(f"{label}: checker must be a second annotator distinct from author")

        pos_len = _text_length_units(pair.positive_text, pair.language)
        neg_len = _text_length_units(pair.negative_text, pair.language)
        if pos_len == 0 or neg_len == 0:
            errors.append(f"{label}: empty positive or negative text")
        else:
            ratio = min(pos_len, neg_len) / max(pos_len, neg_len)
            if ratio < min_length_ratio:
                errors.append(
                    f"{label}: length ratio {ratio:.2f} below minimum {min_length_ratio:.2f}"
                )

        if pair.positive_text and pair.negative_text:
            fp_pos = normalized_fingerprint(pair.positive_text)
            fp_neg = normalized_fingerprint(pair.negative_text)
            if fp_pos == fp_neg:
                errors.append(f"{label}: positive_text and negative_text are identical")
            if fp_pos in eval_fps or fp_neg in eval_fps:
                errors.append(f"{label}: text overlaps with evaluation corpus fingerprints")

        if pair.script in {"Hant", "Hans"}:
            for side, text in (("positive_text", pair.positive_text), ("negative_text", pair.negative_text)):
                ok, rate = check_chinese_script_consistency(text, pair.script)
                if not ok:
                    errors.append(
                        f"{label}: {side} inconsistent with declared script {pair.script} "
                        f"(mismatch_rate={rate:.3f})"
                    )

    return PairValidationResult(
        valid=len(errors) == 0,
        pair_count=len(pairs),
        axes=dict(sorted(axis_counts.items())),
        errors=tuple(errors),
    )
