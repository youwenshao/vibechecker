"""Research corpus registry schema and validator (RFC-011 / Chinese strand handoff)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY_PATH = (
    PACKAGE_ROOT / "registry.yaml"
    if (PACKAGE_ROOT / "registry.yaml").is_file()
    else Path(__file__).resolve().parent / "registry.yaml"
)

ALLOWED_USES = frozenset({"calibration", "evaluation", "contrastive", "excluded"})
ALLOWED_SCRIPTS = frozenset({"Latin", "Hant", "Hans", "mixed"})
ALLOWED_MEMORIZATION_RISK = frozenset({"low", "medium", "high"})
ALLOWED_CONSENT = frozenset({"not_applicable", "pending", "obtained"})
ALLOWED_REGISTERS = frozenset(
    {
        "academic_essay",
        "modern_prose",
        "fiction",
        "classical_prose",
        "classical_poetry",
        "other",
    }
)


@dataclass(frozen=True)
class ResearchSource:
    id: str
    source: str
    version: str
    license: str
    commercial_ok: bool
    share_alike: bool
    use: str
    language: str
    script: str
    register: str
    research_use_rights: str
    derived_features_publishable: bool
    provenance_dates: str
    memorization_risk: str
    consent_status: str
    pdpo_compliant: bool


REQUIRED_FIELDS = (
    "id",
    "source",
    "version",
    "license",
    "commercial_ok",
    "share_alike",
    "use",
    "language",
    "script",
    "register",
    "research_use_rights",
    "derived_features_publishable",
    "provenance_dates",
    "memorization_risk",
    "consent_status",
    "pdpo_compliant",
)


def validate_registry_data(raw: dict[str, Any]) -> list[ResearchSource]:
    if not isinstance(raw, dict) or "sources" not in raw or not isinstance(raw["sources"], list):
        raise ValueError("Research registry must contain a top-level 'sources' list")

    sources: list[ResearchSource] = []
    seen_ids: set[str] = set()
    errors: list[str] = []

    for idx, entry in enumerate(raw["sources"]):
        if not isinstance(entry, dict):
            errors.append(f"sources[{idx}]: entry must be a mapping")
            continue
        missing = [f for f in REQUIRED_FIELDS if f not in entry or entry[f] is None]
        if missing:
            errors.append(f"sources[{idx}] ({entry.get('id', '?')}): missing fields {missing}")
            continue

        sid = str(entry["id"]).strip()
        if not sid:
            errors.append(f"sources[{idx}]: empty id")
            continue
        if sid in seen_ids:
            errors.append(f"sources[{idx}]: duplicate id {sid!r}")
            continue
        seen_ids.add(sid)

        if entry["use"] not in ALLOWED_USES:
            errors.append(f"{sid}: invalid use {entry['use']!r}; expected {sorted(ALLOWED_USES)}")
        if entry["script"] not in ALLOWED_SCRIPTS:
            errors.append(
                f"{sid}: invalid script {entry['script']!r}; expected {sorted(ALLOWED_SCRIPTS)}"
            )
        if entry["register"] not in ALLOWED_REGISTERS:
            errors.append(
                f"{sid}: invalid register {entry['register']!r}; expected {sorted(ALLOWED_REGISTERS)}"
            )
        if entry["memorization_risk"] not in ALLOWED_MEMORIZATION_RISK:
            errors.append(
                f"{sid}: invalid memorization_risk {entry['memorization_risk']!r}; "
                f"expected {sorted(ALLOWED_MEMORIZATION_RISK)}"
            )
        if entry["consent_status"] not in ALLOWED_CONSENT:
            errors.append(
                f"{sid}: invalid consent_status {entry['consent_status']!r}; "
                f"expected {sorted(ALLOWED_CONSENT)}"
            )
        for bool_field in (
            "commercial_ok",
            "share_alike",
            "derived_features_publishable",
            "pdpo_compliant",
        ):
            if not isinstance(entry[bool_field], bool):
                errors.append(f"{sid}: field {bool_field!r} must be boolean")

        if entry["consent_status"] == "pending" and entry["use"] != "excluded":
            errors.append(f"{sid}: source with pending consent must have use='excluded'")
        if not entry["pdpo_compliant"] and entry["use"] != "excluded":
            errors.append(f"{sid}: source failing pdpo_compliant must have use='excluded'")

        if not errors:
            sources.append(
                ResearchSource(
                    id=sid,
                    source=str(entry["source"]),
                    version=str(entry["version"]),
                    license=str(entry["license"]),
                    commercial_ok=bool(entry["commercial_ok"]),
                    share_alike=bool(entry["share_alike"]),
                    use=str(entry["use"]),
                    language=str(entry["language"]),
                    script=str(entry["script"]),
                    register=str(entry["register"]),
                    research_use_rights=str(entry["research_use_rights"]),
                    derived_features_publishable=bool(entry["derived_features_publishable"]),
                    provenance_dates=str(entry["provenance_dates"]),
                    memorization_risk=str(entry["memorization_risk"]),
                    consent_status=str(entry["consent_status"]),
                    pdpo_compliant=bool(entry["pdpo_compliant"]),
                )
            )

    if errors:
        raise ValueError("Invalid research registry:\n- " + "\n- ".join(errors))
    return sources


def load_research_registry(path: Path = DEFAULT_REGISTRY_PATH) -> list[ResearchSource]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return validate_registry_data(raw)
