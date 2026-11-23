from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, BinaryIO
from uuid import UUID

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from .audio import AudioError
from .envelope import Envelope

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
Id = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$")]


class QueueUnavailable(Exception):
    """Opaque transport failure. The lease remains recoverable."""


class AudioExpired(Exception):
    """The complete source upload is no longer available."""


class Claim(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    message_id: int = Field(gt=0)
    attempt: int = Field(gt=0)
    job_id: Id
    owner_id: Id
    audio_seconds: int = Field(gt=0, le=10_800)
    audio_deadline: AwareDatetime | None
    envelope: dict | None = Field(repr=False)

    @property
    def object_key(self) -> str:
        return f"{UUID(self.owner_id)}/{UUID(self.job_id)}.opus"

    @property
    def fence(self) -> dict:
        return {"p_message": self.message_id, "p_attempt": self.attempt, "p_job": self.job_id}


class Queue:
    def __init__(self, client: httpx.Client):
        self.client = client

    def _rpc(self, procedure: str, payload: dict):
        try:
            response = self.client.post(f"/rest/v1/rpc/{procedure}", json=payload)
            return response.raise_for_status().json()
        except (httpx.HTTPError, ValueError):
            raise QueueUnavailable from None

    def claim(self) -> Claim | None:
        row = self._rpc("claim_transcription", {})
        try:
            return None if row is None else Claim.model_validate(row)
        except ValueError:
            raise QueueUnavailable from None

    def pending(self) -> bool:
        return self._rpc("transcription_queue_ready", {}) is True

    def checkpoint(
        self,
        claim: Claim,
        stage: str | None = None,
        *,
        defer: bool = False,
        percent: int | None = None,
    ) -> bool:
        result = self._rpc(
            "checkpoint_transcription",
            {
                **claim.fence,
                "p_stage": stage,
                "p_defer": defer,
                "p_progress": percent,
            },
        )
        return result is True

    def finish(
        self,
        claim: Claim,
        *,
        envelope: Envelope | None = None,
        provider: str | None = None,
        version: str,
        error: str | None = None,
    ) -> bool:
        result = self._rpc(
            "finish_transcription",
            {
                **claim.fence,
                "p_envelope": envelope,
                "p_provider": provider,
                "p_version": version,
                "p_error": error,
            },
        )
        return result is True

    def download(self, claim: Claim, recording: BinaryIO, checkpoint: Callable[[], None]) -> None:
        size = 0
        try:
            with self.client.stream(
                "GET", f"/storage/v1/object/authenticated/lecture-audio/{claim.object_key}"
            ) as response:
                if response.status_code in (404, 410):
                    raise AudioExpired
                # Some Storage versions send a 400 with a 404 in the JSON response.
                if response.status_code == 400:
                    try:
                        response.read()
                        missing = str(response.json().get("statusCode")) == "404"
                    except (ValueError, AttributeError):
                        missing = False
                    if missing:
                        raise AudioExpired
                response.raise_for_status()
                for chunk in response.iter_bytes(chunk_size=256 * 1024):
                    checkpoint()
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        raise AudioError("invalid_audio")
                    recording.write(chunk)
        except httpx.HTTPError:
            raise QueueUnavailable from None
        if size == 0:
            raise AudioError("invalid_audio")

    def delete_audio(self, claim: Claim) -> None:
        try:
            response = self.client.request(
                "DELETE", "/storage/v1/object/lecture-audio", json={"prefixes": [claim.object_key]}
            )
            if response.status_code != 404:
                response.raise_for_status()
        except httpx.HTTPError:
            raise QueueUnavailable from None
