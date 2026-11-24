"""Bind cost and capacity measurements to the frozen RFC-007 comparison."""

from datetime import date
from fractions import Fraction
from itertools import pairwise
from typing import Annotated, Literal

from pydantic import Field, StrictBool, StringConstraints, model_validator

from .asr_data import HOSTED, TWO_HOUR_SECONDS, Digest, OpaqueId, Record, Recording

Positive = Annotated[int, Field(strict=True, gt=0, lt=2**63)]
Count = Annotated[int, Field(strict=True, ge=0, lt=2**63)]
WallSeconds = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
USD_MICROS = 1_000_000


class LectureCharges(Record):
    recognition: Count
    retries_and_failures: Count
    glossary: Count
    worker: Count
    startup: Count
    post_processing: Count
    storage: Count
    egress: Count


class PostProcessingTokens(Record):
    uncached_input: Count
    cached_input: Count
    output: Count


class LectureWorkload(Record):
    completed_audio_seconds: Positive
    failed_audio_seconds: Count
    billed_recognition_seconds: Count
    llm_tokens: PostProcessingTokens
    concurrency: Positive
    monthly_audio_capacity_seconds: Positive
    costs_usd_micros: LectureCharges

    def rate(self) -> Fraction:
        return Fraction(
            sum(self.costs_usd_micros.model_dump().values()), self.completed_audio_seconds
        )

    def cost_per_hour(self) -> float:
        return float(self.rate() * 3600 / USD_MICROS)


class TwoHourTrial(Record):
    measurement: Literal["serving"]
    audio_sha256: Digest
    measured_on: date
    hardware: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    concurrency: Positive
    cold_start: StrictBool
    transcribing_at_seconds: WallSeconds
    cleaning_at_seconds: WallSeconds
    saving_at_seconds: WallSeconds
    wall_seconds: WallSeconds

    @model_validator(mode="after")
    def check_timeline(self):
        stages = (
            self.transcribing_at_seconds,
            self.cleaning_at_seconds,
            self.saving_at_seconds,
            self.wall_seconds,
        )
        if any(start >= end for start, end in pairwise(stages)):
            raise ValueError("expected ordered timestamps through the saved transcript")
        return self


class CandidateOperations(Record):
    artifact: Digest
    two_hour_trial: TwoHourTrial | None = None
    two_hour_wall_seconds: WallSeconds | None = None
    workload: LectureWorkload


class FallbackOperations(Record):
    primary: OpaqueId
    fallback: OpaqueId
    workload: LectureWorkload


class Operations(Record):
    inventory_sha256: Digest
    pricing_as_of: date
    budget_approved: StrictBool
    retention_reviewed: StrictBool
    members_covered: Positive
    monthly_budget_usd_micros: Count
    monthly_fixed_usd_micros: Count
    candidates: dict[OpaqueId, CandidateOperations]
    failover: FallbackOperations | None = None

    def check_binding(
        self, inventory_digest: str, shortlist: dict[str, str], rows: list[Recording]
    ) -> None:
        if self.inventory_sha256 != inventory_digest or any(
            shortlist.get(name) != item.artifact for name, item in self.candidates.items()
        ):
            raise ValueError("operational evidence differs from the frozen comparison")
        audio = {
            row.audio_sha256: row
            for row in rows
            if row.split == "test" and row.kind == "long" and row.seconds >= TWO_HOUR_SECONDS
        }
        for candidate, evidence in self.candidates.items():
            if trial := evidence.two_hour_trial:
                row = audio.get(trial.audio_sha256)
                if row is None or (candidate in HOSTED and candidate not in row.allowed_hosted):
                    raise ValueError(
                        "two-hour serving evidence needs a permitted frozen test recording"
                    )
        if self.failover and (
            self.failover.primary == self.failover.fallback
            or {self.failover.primary, self.failover.fallback} - self.candidates.keys()
        ):
            raise ValueError("fallback measurements require two measured configurations")

    def limits(self, primary: str, fallback: str) -> dict | None:
        failover = self.failover
        if (
            not self.budget_approved
            or not self.retention_reviewed
            or failover is None
            or (failover.primary, failover.fallback) != (primary, fallback)
        ):
            return None
        workloads = (
            self.candidates[primary].workload,
            self.candidates[fallback].workload,
            failover.workload,
        )
        rate = max(workload.rate() for workload in workloads)
        capacity = min(workload.monthly_audio_capacity_seconds for workload in workloads)
        variable_budget = self.monthly_budget_usd_micros - self.monthly_fixed_usd_micros
        if variable_budget < 0:
            return None
        allowed = min(capacity, variable_budget // rate) if rate else capacity
        monthly = allowed // self.members_covered
        if not 0 < monthly < 2**31:
            return None
        return {
            "monthly_audio_seconds": monthly,
            "monthly_audio_capacity_seconds": capacity,
            "planned_monthly_audio_seconds": allowed,
            "conservative_cost_usd_per_audio_hour": float(rate * 3600 / USD_MICROS),
            "projected_monthly_usd": {
                str(hours): float(
                    (self.monthly_fixed_usd_micros + rate * 3600 * hours) / USD_MICROS
                )
                for hours in (1000, 10_000, 100_000)
            },
        }
