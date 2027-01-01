"""Blind rating packet export/import and Krippendorff's alpha (ordinal, interval, nominal)."""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

from .cache import ResearchCache, text_sha256

DEFAULT_DIMENSIONS = ("literary_quality", "register_fidelity", "originality")


@dataclass(frozen=True)
class PassageForRating:
    source_id: str
    condition: str
    language: str
    register: str
    text: str


def export_blind_packet(
    passages: Sequence[PassageForRating],
    packet_id: str,
    out_dir: Path,
    cache: ResearchCache,
    *,
    seed: int = 42,
    dimensions: Sequence[str] = DEFAULT_DIMENSIONS,
) -> tuple[Path, Path, Path]:
    """Export blind CSV (UTF-8 BOM) and JSONL rating packets; keep condition key in cache only."""
    if not passages:
        raise ValueError("Cannot export empty rating packet")
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(passages)).tolist()

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    csv_path = out_root / f"{packet_id}.csv"
    jsonl_path = out_root / f"{packet_id}.jsonl"

    cache.keys_dir.mkdir(parents=True, exist_ok=True)
    key_path = cache.keys_dir / f"{packet_id}.key.json"

    key_rows: list[dict[str, Any]] = []
    packet_rows: list[dict[str, Any]] = []

    for blind_idx, src_idx in enumerate(order, start=1):
        item = passages[src_idx]
        item_id = f"{packet_id}-{blind_idx:04d}"
        text_digest = cache.put_text(item.text)
        key_rows.append(
            {
                "item_id": item_id,
                "source_id": item.source_id,
                "condition": item.condition,
                "text_sha256": text_digest,
            }
        )
        row: dict[str, Any] = {
            "packet_id": packet_id,
            "item_id": item_id,
            "rater_id": "",
            "language": item.language,
            "register": item.register,
            "passage_text": item.text,
        }
        for dim in dimensions:
            row[dim] = ""
        row["notes"] = ""
        packet_rows.append(row)

    fieldnames = ["packet_id", "item_id", "rater_id", "language", "register", "passage_text", *dimensions, "notes"]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(packet_rows)

    with jsonl_path.open("w", encoding="utf-8") as handle:
        for row in packet_rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    key_payload = {
        "packet_id": packet_id,
        "seed": seed,
        "dimensions": list(dimensions),
        "packet_csv_sha256": text_sha256(csv_path.read_text(encoding="utf-8-sig")),
        "items": key_rows,
    }
    key_path.write_text(json.dumps(key_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return csv_path, jsonl_path, key_path


def import_rating_sheets(
    paths: Sequence[Path],
    *,
    dimensions: Sequence[str] = DEFAULT_DIMENSIONS,
    min_score: float = 1.0,
    max_score: float = 5.0,
) -> dict[str, dict[str, dict[str, float]]]:
    """Import rater CSV/JSONL files into ``{dimension: {rater_id: {item_id: score}}}``."""
    out: dict[str, dict[str, dict[str, float]]] = {dim: {} for dim in dimensions}
    for path in paths:
        src = Path(path)
        rows: list[dict[str, Any]] = []
        if src.suffix.lower() == ".csv":
            with src.open("r", encoding="utf-8-sig", newline="") as handle:
                rows.extend(csv.DictReader(handle))
        elif src.suffix.lower() in {".jsonl", ".ndjson"}:
            with src.open("r", encoding="utf-8-sig") as handle:
                for line in handle:
                    if line.strip():
                        rows.append(json.loads(line))
        else:
            raise ValueError(f"Unsupported rating sheet format: {src}")

        for idx, row in enumerate(rows):
            rater = str(row.get("rater_id", "")).strip()
            item_id = str(row.get("item_id", "")).strip()
            if not rater or not item_id:
                raise ValueError(f"{src} row {idx}: missing rater_id or item_id")
            for dim in dimensions:
                raw_val = row.get(dim)
                if raw_val is None or str(raw_val).strip() == "":
                    continue
                score = float(raw_val)
                if not (min_score <= score <= max_score):
                    raise ValueError(
                        f"{src} row {idx} ({item_id}, {dim}): score {score} outside [{min_score}, {max_score}]"
                    )
                out[dim].setdefault(rater, {})[item_id] = score
    return out


def ratings_to_matrix(by_rater: dict[str, dict[str, float]]) -> tuple[np.ndarray, list[str], list[str]]:
    """Convert ``{rater_id: {item_id: score}}`` to (raters x items) array with NaN for missing."""
    raters = sorted(by_rater)
    items = sorted({item for scores in by_rater.values() for item in scores})
    mat = np.full((len(raters), len(items)), np.nan, dtype=np.float64)
    item_idx = {item: j for j, item in enumerate(items)}
    for i, rater in enumerate(raters):
        for item, score in by_rater[rater].items():
            mat[i, item_idx[item]] = float(score)
    return mat, raters, items


def krippendorff_alpha(
    reliability_data: np.ndarray,
    *,
    level: Literal["nominal", "ordinal", "interval"] = "ordinal",
) -> float:
    """Compute Krippendorff's alpha (2011) over a (n_coders, n_units) matrix with NaN missing values."""
    data = np.asarray(reliability_data, dtype=np.float64)
    if data.ndim != 2:
        raise ValueError(f"Expected 2D (coders x units) array, got shape {data.shape}")

    # Keep only units rated by at least 2 coders (pairable units)
    pairable_units: list[np.ndarray] = []
    for u in range(data.shape[1]):
        vals = data[:, u]
        valid = vals[~np.isnan(vals)]
        if valid.size >= 2:
            pairable_units.append(valid)

    if not pairable_units:
        raise ValueError("No units have at least two ratings")

    all_vals = np.concatenate(pairable_units)
    categories = np.unique(all_vals)
    if categories.size == 1:
        return 1.0

    cat_to_idx = {float(v): i for i, v in enumerate(categories)}
    k = categories.size

    # Coincidence matrix O (k x k)
    coincidence = np.zeros((k, k), dtype=np.float64)
    for vals in pairable_units:
        m_u = vals.size
        indices = [cat_to_idx[float(v)] for v in vals]
        # Every ordered pair (i != j) contributes 1 / (m_u - 1)
        weight = 1.0 / (m_u - 1.0)
        for a_pos in range(m_u):
            ca = indices[a_pos]
            for b_pos in range(m_u):
                if a_pos != b_pos:
                    coincidence[ca, indices[b_pos]] += weight

    n_c = coincidence.sum(axis=1)
    n_total = float(n_c.sum())
    if n_total <= 1.0:
        return 1.0

    # Expected coincidence matrix E
    expected = np.outer(n_c, n_c)
    np.fill_diagonal(expected, n_c * (n_c - 1.0))
    expected /= n_total - 1.0

    # Metric difference matrix delta^2(c, k)
    delta2 = np.zeros((k, k), dtype=np.float64)
    if level == "nominal":
        delta2 = np.ones((k, k), dtype=np.float64) - np.eye(k, dtype=np.float64)
    elif level == "interval":
        diff = categories[:, None] - categories[None, :]
        delta2 = diff * diff
    elif level == "ordinal":
        # Krippendorff (2011): delta_ordinal^2(c, k) = (sum_{g=c..k} n_g - (n_c + n_k)/2)^2
        cumsum = np.cumsum(n_c)
        for c in range(k):
            for j in range(c + 1, k):
                span_sum = cumsum[j] - (cumsum[c - 1] if c > 0 else 0.0)
                val = span_sum - 0.5 * (n_c[c] + n_c[j])
                delta2[c, j] = val * val
                delta2[j, c] = val * val
    else:
        raise ValueError(f"Unsupported measurement level: {level!r}")

    d_obs = float(np.sum(coincidence * delta2))
    d_exp = float(np.sum(expected * delta2))
    if d_exp == 0.0:
        return 1.0
    return float(1.0 - d_obs / d_exp)
