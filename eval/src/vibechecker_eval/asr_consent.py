"""Curator-reviewed permission for the prospective lecture comparison."""

from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path

from pydantic import TypeAdapter, field_serializer

from .asr_data import (
    PROSPECTIVE_MAX_RECORDINGS,
    PROSPECTIVE_MIN_GROUPS,
    PROSPECTIVE_MIN_RECORDINGS,
    Digest,
    OpaqueId,
    Record,
    Recording,
    groups_for,
)


class ConsentError(ValueError):
    """An operator-facing error without recording identifiers or private fields."""


class LectureGrant(Record):
    evidence_sha256: Digest
    audio_sha256: Digest
    reference_sha256: Digest
    acquired_on: date
    valid_through: date | None
    processors: frozenset[OpaqueId]

    @field_serializer("processors", when_used="json")
    def serialize_processors(self, value):
        return sorted(value)

    def verified_digest(self, row: Recording) -> str:
        today = datetime.now(UTC).date()
        if self.acquired_on > today or (
            self.valid_through is not None and today > self.valid_through
        ):
            raise ConsentError("lecture consent is outside its approved dates")
        if (
            self.audio_sha256 != row.audio_sha256
            or self.reference_sha256 != sha256(row.reference.encode("utf8")).hexdigest()
            or self.processors != {"local", *row.allowed_hosted}
        ):
            raise ConsentError(
                "lecture consent does not cover the recording, reference or processors"
            )
        return sha256(self.model_dump_json().encode("utf8")).hexdigest()


def read_grants(path: Path) -> dict[str, LectureGrant]:
    return TypeAdapter(dict[OpaqueId, LectureGrant]).validate_json(path.read_bytes())


def grant_for(row: Recording, grants: dict[str, LectureGrant]) -> LectureGrant:
    grant = grants.get(row.id)
    if grant is None:
        raise ConsentError("lecture consent is missing from the current register")
    return grant


def checked_grant(row: Recording, grants: dict[str, LectureGrant]) -> LectureGrant:
    grant = grant_for(row, grants)
    if grant.verified_digest(row) != row.consent_sha256:
        raise ConsentError("lecture consent differs from the frozen grant")
    return grant


def check_cohort(rows: list[Recording]) -> None:
    if (
        not PROSPECTIVE_MIN_RECORDINGS <= len(rows) <= PROSPECTIVE_MAX_RECORDINGS
        or len(set(groups_for(rows).values())) < PROSPECTIVE_MIN_GROUPS
    ):
        raise ConsentError(
            "prospective cohort needs 20–30 lectures and at least 20 independent groups"
        )


def verify_cohort(rows: list[Recording], path: Path) -> date:
    check_cohort(rows)
    grants = read_grants(path)
    return max(checked_grant(row, grants).acquired_on for row in rows)
