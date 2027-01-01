"""Schema-guarded report writer that rejects free text before writing (RFC-011)."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "steer-report-v1"
ALLOWED_BACKENDS = frozenset({"mlx-metal-q4", "mlx-cuda-q4", "mlx-cuda-bf16", "mlx-cpu"})
REQUIRED_TOP_LEVEL_KEYS = frozenset(
    {
        "schema_version",
        "study",
        "backend",
        "code_revision",
        "manifest_sha256",
        "models",
        "seeds",
        "duration_seconds",
        "metrics",
    }
)
HEX_RE = re.compile(r"^[0-9a-f]{7,64}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9._:/@+-]{1,80}$")
ISO_TS_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)
FORBIDDEN_KEY_NAMES = frozenset(
    {
        "text",
        "essay",
        "prompt",
        "prefix",
        "continuation",
        "completion",
        "passage",
        "raw_text",
        "document",
        "response",
        "output_text",
        "excerpt",
        "snippet",
    }
)


class ReportTextLeakError(ValueError):
    """Raised when a report payload contains free text or a forbidden text field."""


def _is_safe_string(value: str) -> bool:
    if not value:
        return True
    if any(ch.isspace() for ch in value):
        return False
    return bool(HEX_RE.match(value) or ISO_TS_RE.match(value) or TOKEN_RE.match(value))


def _check_value(value: Any, path: str) -> None:
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ReportTextLeakError(f"Non-finite float at {path}: {value!r}")
        return
    if isinstance(value, str):
        if not _is_safe_string(value):
            raise ReportTextLeakError(
                f"Free-text or unsafe string rejected at {path} (len={len(value)})"
            )
        return
    if isinstance(value, list):
        for idx, item in enumerate(value):
            _check_value(item, f"{path}[{idx}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or not _is_safe_string(key):
                raise ReportTextLeakError(f"Unsafe dict key at {path}: {key!r}")
            if key.casefold() in FORBIDDEN_KEY_NAMES:
                raise ReportTextLeakError(f"Forbidden text-bearing key at {path}.{key}")
            _check_value(item, f"{path}.{key}")
        return
    raise ReportTextLeakError(f"Unsupported report value type at {path}: {type(value).__name__}")


def validate_report(report: dict[str, Any]) -> dict[str, Any]:
    """Validate report schema and ensure no free text or forbidden fields are present."""
    if not isinstance(report, dict):
        raise ReportTextLeakError("Report must be a JSON object")
    missing = sorted(REQUIRED_TOP_LEVEL_KEYS - set(report.keys()))
    if missing:
        raise ValueError(f"Report missing required keys: {missing}")
    if report["schema_version"] != SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported schema_version {report['schema_version']!r}; expected {SCHEMA_VERSION!r}"
        )
    if report["backend"] not in ALLOWED_BACKENDS:
        raise ValueError(
            f"Invalid backend {report['backend']!r}; expected one of {sorted(ALLOWED_BACKENDS)}"
        )
    if not isinstance(report["code_revision"], str) or not HEX_RE.match(report["code_revision"]):
        raise ValueError(f"code_revision must be a git hex SHA, got {report['code_revision']!r}")
    if not isinstance(report["manifest_sha256"], str) or len(report["manifest_sha256"]) != 64:
        raise ValueError("manifest_sha256 must be a 64-character hex SHA-256 digest")
    if not isinstance(report["duration_seconds"], (int, float)) or report["duration_seconds"] < 0:
        raise ValueError("duration_seconds must be a non-negative number")
    if not isinstance(report["seeds"], list) or not all(
        isinstance(s, int) and not isinstance(s, bool) for s in report["seeds"]
    ):
        raise ValueError("seeds must be a list of integers")
    _check_value(report, "root")
    return report


def canonical_report_bytes(report: dict[str, Any]) -> bytes:
    validate_report(report)
    return (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")


def write_report(report: dict[str, Any], path: Path) -> str:
    """Validate and write a numeric-only JSON report atomically; return its SHA-256 digest."""
    data = canonical_report_bytes(report)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(out)
    return hashlib.sha256(data).hexdigest()
