"""Signed admission and content-free status for asynchronous transcription jobs."""

from __future__ import annotations

import asyncio
import base64
import os
import re
from typing import Protocol

import httpx
from fastapi import FastAPI, Request
from pydantic import ValidationError
from starlette.responses import JSONResponse, StreamingResponse
from vibechecker_media.envelope import seal_media
from vibechecker_media.generated_transcription_request import TranscriptionJobRequest
from vibechecker_media.release import Release, read_release

from .generated_transcription_event import TranscriptionEvent

COLLECTION = "/v1/transcriptions"
CAPABILITIES = f"{COLLECTION}/capabilities"
ID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
EVENTS = re.compile(f"{COLLECTION}/{ID}/events")
OWNER = re.compile(ID)


class MediaUnavailable(Exception):
    pass


class MediaStore(Protocol):
    async def enqueue(self, request: TranscriptionJobRequest) -> str: ...
    async def status(self, job_id: str, owner_id: str) -> dict | None: ...


class SupabaseMediaStore:
    def __init__(
        self, endpoint: str, token: str, key: bytes, allowance_seconds: int, release: Release
    ):
        self.key = key
        self.allowance_seconds = allowance_seconds
        self.release = release
        headers = {"apikey": token}
        if not token.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {token}"
        self.client = httpx.AsyncClient(
            base_url=f"{endpoint.rstrip('/')}/rest/v1/",
            headers=headers,
            timeout=8,
            trust_env=False,
        )

    @classmethod
    def from_env(cls):
        try:
            release = read_release(os.environ["MEDIA_RELEASE_REPORT"])
            seconds = release.monthly_audio_seconds
            if cap := os.getenv("MEDIA_MONTHLY_AUDIO_SECONDS"):
                seconds = min(seconds, int(cap))
            key = base64.b64decode(os.environ["MEDIA_KEK"], validate=True)
            if seconds <= 0 or len(key) != 32:
                raise ValueError
            return cls(
                os.environ["SUPABASE_URL"],
                os.environ["SUPABASE_SERVICE_ROLE_KEY"],
                key,
                seconds,
                release,
            )
        except (KeyError, ValueError):
            return None

    async def _json(self, method: str, path: str, **kwargs):
        try:
            response = await self.client.request(method, path, **kwargs)
            return response.raise_for_status().json()
        except (httpx.HTTPError, ValueError):
            raise MediaUnavailable from None

    async def enqueue(self, request: TranscriptionJobRequest) -> str:
        envelope = seal_media(
            request.model_dump_json().encode(),
            self.key,
            request.ownerId,
            request.jobId,
            "transcription-request",
        )
        result = await self._json(
            "POST",
            "rpc/enqueue_transcription",
            json={
                "p_job": request.jobId,
                "p_owner": request.ownerId,
                "p_audio_seconds": (request.durationMs + 999) // 1000,
                "p_allowance_seconds": self.allowance_seconds,
                "p_envelope": envelope,
            },
        )
        if result not in (
            "queued",
            "exists",
            "audio_missing",
            "quota_exceeded",
            "job_conflict",
            "invalid_request",
        ):
            raise MediaUnavailable
        return result

    async def status(self, job_id: str, owner_id: str) -> dict | None:
        rows = await self._json(
            "GET",
            "media_jobs",
            params={
                "select": "status,stage,progress,error_code",
                "id": f"eq.{job_id}",
                "owner_id": f"eq.{owner_id}",
                "limit": "1",
            },
        )
        if not isinstance(rows, list) or len(rows) > 1 or (rows and not isinstance(rows[0], dict)):
            raise MediaUnavailable
        return rows[0] if rows else None


def _event(job_id: str, row: dict | None):
    args = {"jobId": job_id}
    match row:
        case {"status": "queued"}:
            args.update(type="queued")
        case {"status": "processing", "stage": str(stage), "progress": int(percent)}:
            args.update(type="progress", stage=stage, percent=percent)
        case {"status": "processing", "stage": str(stage)}:
            args.update(type="stage", stage=stage)
        case {"status": "complete"}:
            args.update(type="done")
        case {"status": "failed", "error_code": str(code)}:
            args.update(type="error", code=code)
        case _:
            args.update(type="error", code="processing_failed")
    try:
        return TranscriptionEvent.model_validate(args).root
    except ValidationError:
        return TranscriptionEvent.model_validate(
            {"jobId": job_id, "type": "error", "code": "processing_failed"}
        ).root


def register_media_routes(app: FastAPI):
    @app.get(CAPABILITIES)
    async def capabilities():
        store = app.state.media
        if not isinstance(store, SupabaseMediaStore):
            return JSONResponse({"code": "media_unavailable"}, status_code=503)
        return JSONResponse(
            {
                "monthlyAudioSeconds": store.allowance_seconds,
                "primary": store.release.primary,
                "fallback": store.release.fallback,
            },
            headers={"cache-control": "no-store"},
        )

    @app.post(COLLECTION)
    async def enqueue(request: Request):
        store: MediaStore | None = app.state.media
        if store is None:
            return JSONResponse({"code": "media_unavailable"}, status_code=503)
        try:
            data = TranscriptionJobRequest.model_validate_json(
                request.state.verified_body, strict=True
            )
        except ValidationError:
            return JSONResponse({"code": "invalid_request"}, status_code=400)
        if data.objectKey != f"{data.ownerId}/{data.jobId}.opus":
            return JSONResponse({"code": "invalid_request"}, status_code=400)
        try:
            result = await store.enqueue(data)
        except MediaUnavailable:
            return JSONResponse({"code": "media_unavailable"}, status_code=503)
        if result in ("queued", "exists"):
            return JSONResponse({"jobId": data.jobId}, status_code=202)
        refusals = {
            "audio_missing": 404,
            "quota_exceeded": 429,
            "job_conflict": 409,
            "invalid_request": 400,
        }
        if result in refusals:
            return JSONResponse({"code": result}, status_code=refusals[result])
        return JSONResponse({"code": "media_unavailable"}, status_code=503)

    @app.get(COLLECTION + "/{job_id}/events")
    async def events(job_id: str, request: Request):
        store: MediaStore | None = app.state.media
        if store is None:
            return JSONResponse({"code": "media_unavailable"}, status_code=503)
        owner = request.query_params.get("owner", "")
        if not OWNER.fullmatch(owner) or request.url.query != f"owner={owner}":
            return JSONResponse({"code": "invalid_request"}, status_code=400)
        try:
            first = await store.status(job_id, owner)
        except MediaUnavailable:
            return JSONResponse({"code": "media_unavailable"}, status_code=503)
        if first is None:
            return JSONResponse({"code": "not_found"}, status_code=404)

        async def stream():
            row, previous = first, None
            for _ in range(25):
                event = _event(job_id, row)
                line = event.model_dump_json()
                if line != previous:
                    yield (line + "\n").encode()
                    previous = line
                if event.type in {"done", "error"}:
                    return
                await asyncio.sleep(1)
                try:
                    row = await store.status(job_id, owner)
                except MediaUnavailable:
                    return

        return StreamingResponse(
            stream(),
            media_type="application/x-ndjson",
            headers={"cache-control": "no-store", "x-accel-buffering": "no"},
        )
