from __future__ import annotations

import random
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    field_serializer,
    model_validator,
)
from vibechecker_media.text import normalized_words

from .registry import sha256

SEED = 20261124
ACCENTS = ("chinese", "indian", "scottish", "southern-us", "general-american")
ACCENT_MIN_GROUPS = 8
ACCENT_MIN_WORDS = 2000
PROSPECTIVE_MIN_RECORDINGS = 20
PROSPECTIVE_MAX_RECORDINGS = 30
PROSPECTIVE_MIN_GROUPS = 20
GLOSSARY_MIN_OCCURRENCES = 100
SILENCE_MIN_SECONDS = 1200
LONG_FORM_SOURCES = frozenset({"nptel", "earnings21"})
TWO_HOUR_SECONDS = 7200
SOURCES = (
    "l2-arctic",
    "apptek",
    "edacc",
    "svarah",
    "speechocean762",
    "synthetic-glossary",
    "synthetic-nonspeech",
    "but-reverbdb",
    "demand-room-tone",
    "nptel",
    "coraal-atl",
    "coraal-vld",
    "coraal-prv",
    "dass2019",
    "earnings21",
    "prospective",
)
CANDIDATES = (
    "scribe-v3",
    "assemblyai-stt-3.7",
    "gemini-3.5-transcribe",
    "soniox-async-v6",
    "nova-3",
    "speechmatics-enhanced",
    "azure-llm-speech-202609",
    "deepseek-asr",
    "nemotron-3.5-transcribe",
    "qwen3-asr-1.7b",
    "granite-speech-5.0-2b",
    "cohere-transcribe-03-2026",
    "canary-qwen-2.5b",
    "parakeet-tdt-0.6b-v2",
    "sov-transcribe-1",
    "whisper-large-v3",
)
HOSTED = frozenset(CANDIDATES[:8])
OpaqueId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]{0,79}$")]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Seconds = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Split = Literal["dev", "test", "prospective"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class TimedWord(Record):
    text: str = Field(min_length=1, repr=False)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_interval(self):
        if self.end_ms <= self.start_ms:
            raise ValueError("word interval must be positive")
        return self


class Recording(Record):
    id: OpaqueId
    source: OpaqueId
    audio: str = Field(repr=False)
    audio_sha256: Digest
    speakers: tuple[OpaqueId, ...] = Field(min_length=1)
    session: OpaqueId
    accent: OpaqueId | None = None
    kind: Literal["speech", "silence", "long", "lecture"] = "speech"
    seconds: Seconds = Field(gt=0)
    reference: str = Field(repr=False)
    terms: tuple[Term, ...] = Field(default=(), max_length=100, repr=False)
    allowed_hosted: frozenset[OpaqueId] = frozenset()
    first_reference: str = Field(default="", repr=False)
    last_reference: str = Field(default="", repr=False)
    anchors: tuple[TimedWord, ...] = Field(default=(), repr=False)
    split: Split | None = None
    development_only: bool = False
    consent_sha256: Digest | None = None

    @field_serializer("allowed_hosted", when_used="json")
    def serialize_allowed_hosted(self, value):
        return sorted(value)

    @model_validator(mode="after")
    def validate_recording(self):
        if self.source not in SOURCES or (self.accent is not None and self.accent not in ACCENTS):
            raise ValueError("unknown source or accent")
        if not self.allowed_hosted <= HOSTED:
            raise ValueError("unknown hosted processor permission")
        if (self.source == "prospective") != (self.kind == "lecture"):
            raise ValueError("prospective records must be lectures")
        if self.consent_sha256 is not None and self.source != "prospective":
            raise ValueError("lecture consent applies only to prospective records")
        if self.development_only and (
            self.source == "prospective" or self.split not in {None, "dev"}
        ):
            raise ValueError("development-only recordings cannot be held out")
        if self.source == "speechocean762" and (not self.development_only or self.allowed_hosted):
            raise ValueError("Speechocean762 is restricted to local development diagnostics")
        if self.source == "dass2019" and (
            not self.development_only
            or self.allowed_hosted
            or self.accent != "southern-us"
            or self.kind != "speech"
        ):
            raise ValueError("DASS2019 is restricted to local Southern US speech development")
        if self.source == "synthetic-glossary" and (
            not self.development_only or self.allowed_hosted
        ):
            raise ValueError("synthetic glossary recordings are restricted to local development")
        if (not self.reference.strip()) != (self.kind == "silence"):
            raise ValueError("expected an empty reference for silence and speech words otherwise")
        if self.kind == "silence" and self.terms:
            raise ValueError("silence cannot have glossary terms")
        if self.source == "synthetic-nonspeech" and (
            self.kind != "silence" or not self.development_only or self.allowed_hosted
        ):
            raise ValueError("synthetic non-speech is restricted to local silence diagnostics")
        if self.source in {"but-reverbdb", "demand-room-tone"} and self.kind != "silence":
            raise ValueError("the room-tone intake contains silence controls only")
        if self.kind == "long" and (
            self.seconds < 1800
            or not self.first_reference.strip()
            or not self.last_reference.strip()
            or not self.anchors
        ):
            raise ValueError("long audio needs two 15-minute references and timed anchors")
        if any(word.end_ms > self.seconds * 1000 for word in self.anchors):
            raise ValueError("anchor outside recording")
        return self

    def checked_audio(self, root: Path) -> Path:
        try:
            path = (root / self.audio).resolve(strict=True)
            if path.is_relative_to(root.resolve()) and sha256(path) == self.audio_sha256:
                return path
        except OSError:
            pass
        raise ValueError("recording missing or checksum does not match")


class Candidate(Record):
    id: OpaqueId
    artifact: Digest
    domain: OpaqueId
    glossary: bool
    predictions_file: Digest
    inventory_sha256: Digest | None = None
    cost_per_hour: Seconds | None = None
    cost_reviewed: bool = False
    serving_runtime_seconds: Seconds | None = None
    runtime_verified: bool = False

    @model_validator(mode="after")
    def validate_candidate(self):
        if self.id not in CANDIDATES:
            raise ValueError("candidate is outside RFC 007")
        return self


class Prediction(Record):
    id: OpaqueId
    arm: Literal["plain", "glossary"] = "plain"
    text: str = Field(repr=False)
    seconds: Seconds
    words: tuple[TimedWord, ...] = Field(default=(), repr=False)


def inventory(path: Path) -> list[Recording]:
    rows = TypeAdapter(list[Recording]).validate_json(path.read_bytes())
    if not rows or len({row.id for row in rows}) != len(rows):
        raise ValueError("inventory is empty or contains duplicate recording IDs")
    if len({row.audio_sha256 for row in rows}) != len(rows):
        raise ValueError("duplicate audio must be resolved before freezing the inventory")
    return sorted(rows, key=lambda row: row.id)


def _group_roots(rows: list[Recording]) -> list[int]:
    """Take the transitive closure of shared speakers, sessions and audio."""
    parent = list(range(len(rows)))

    def root(recording: int) -> int:
        while parent[recording] != recording:
            parent[recording] = parent[parent[recording]]
            recording = parent[recording]
        return recording

    owners = {}
    for index, row in enumerate(rows):
        keys = [("session", row.session), ("audio", row.audio_sha256)]
        keys.extend(("speaker", speaker) for speaker in row.speakers)
        for key in keys:
            left, right = sorted((root(owners.setdefault(key, index)), root(index)))
            parent[right] = left
    return [root(index) for index in range(len(rows))]


def groups_for(rows: list[Recording]) -> dict[str, str]:
    ordered = sorted(rows, key=lambda row: row.id)
    return {
        row.id: ordered[root].id for row, root in zip(ordered, _group_roots(ordered), strict=True)
    }


def _cover_silence(members: list[int], splits: dict[int, Split], seconds: Counter) -> None:
    """Keep the seeded group count and change as few assignments as possible."""
    held_out = sum(duration for group, duration in seconds.items() if splits[group] == "test")
    if held_out >= SILENCE_MIN_SECONDS:
        return
    shortest_test = sorted((group for group in members if splits[group] == "test"), key=seconds.get)
    longest_dev = sorted(
        (group for group in members if splits[group] == "dev"), key=seconds.get, reverse=True
    )
    swaps = []
    for outgoing, incoming in zip(shortest_test, longest_dev):
        gain = seconds[incoming] - seconds[outgoing]
        if gain <= 0:
            break
        swaps.append((outgoing, incoming))
        held_out += gain
        if held_out >= SILENCE_MIN_SECONDS:
            for outgoing, incoming in swaps:
                splits[outgoing], splits[incoming] = "dev", "test"
            return


def _cover_long_form(
    members: list[int], grouped: dict[int, list[Recording]], splits: dict[int, Split]
) -> None:
    """Add the fewest eligible groups that cover the available long-form evidence."""
    evidence = defaultdict(set)
    for group in members:
        for row in grouped[group]:
            if row.kind != "long" or not (
                normalized_words(row.first_reference) and normalized_words(row.last_reference)
            ):
                continue
            if row.source in LONG_FORM_SOURCES:
                evidence[group].add(row.source)
            if row.seconds >= TWO_HOUR_SECONDS:
                evidence[group].add("two-hour")

    covered = set().union(
        *(labels for group, labels in evidence.items() if splits[group] == "test")
    )
    representatives = {}
    for group, labels in evidence.items():
        missing = frozenset(labels - covered)
        if missing:
            representatives.setdefault(missing, group)

    target = set().union(*representatives)
    # There are at most seven distinct combinations of the three requirements.
    for count in range(1, len(target) + 1):
        for choice in combinations(representatives, count):
            if set().union(*choice) == target:
                for labels in choice:
                    splits[representatives[labels]] = "test"
                return


def assign_splits(
    rows: list[Recording], *, development_exposures: tuple[Recording, ...] = ()
) -> list[Recording]:
    if any(row.split != "dev" for row in development_exposures):
        raise ValueError("exposure inventories must contain only development recordings")
    ordered = sorted(rows, key=lambda row: row.id)
    roots = _group_roots([*ordered, *development_exposures])
    groups = {row.id: root for row, root in zip(ordered, roots[: len(ordered)], strict=True)}
    exposed = set(roots[len(ordered) :])
    exposed.update(groups[row.id] for row in rows if row.development_only)
    grouped = defaultdict(list)
    for row in rows:
        grouped[groups[row.id]].append(row)
    strata = defaultdict(list)
    splits: dict[int, Split] = {}
    for group, examples in sorted(grouped.items()):
        sources = {row.source == "prospective" for row in examples}
        if True in sources and (False in sources or group in exposed):
            raise ValueError("prospective groups overlap public or development recordings")
        if True in sources:
            splits[group] = "prospective"
        elif group in exposed:
            splits[group] = "dev"
        else:
            counts = Counter(row.accent or row.kind for row in examples)
            stratum = min(counts, key=lambda key: (-counts[key], key))
            strata[stratum].append(group)
    rng = random.Random(SEED)
    seeded_strata = [members for _, members in sorted(strata.items())]
    for members in seeded_strata:
        rng.shuffle(members)
        cutoff = max(1, round(len(members) * 0.3)) if len(members) > 1 else 0
        for index, group in enumerate(members):
            splits[group] = "test" if index < cutoff else "dev"
    silence_seconds = Counter()
    for row in rows:
        if row.kind == "silence":
            silence_seconds[groups[row.id]] += row.seconds
    _cover_silence(strata.get("silence", []), splits, silence_seconds)
    _cover_long_form([group for members in seeded_strata for group in members], grouped, splits)
    return [
        row.model_copy(
            update={"split": splits[groups[row.id]], "development_only": groups[row.id] in exposed}
        )
        for row in rows
    ]


def validate_splits(rows: list[Recording]) -> dict[str, str]:
    groups = groups_for(rows)
    splits = {}
    for row in rows:
        if row.split is None or (row.split == "prospective") != (row.source == "prospective"):
            raise ValueError("inventory split is not frozen")
        if row.development_only and row.split != "dev":
            raise ValueError("development-only recordings cannot be held out")
        group = groups[row.id]
        if splits.setdefault(group, row.split) != row.split:
            raise ValueError("speaker, session or audio overlap between splits")
    return groups
