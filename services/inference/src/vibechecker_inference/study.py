"""CPU ingress for private storyboard drafts and signed study-video jobs."""

from __future__ import annotations

import asyncio
import base64
import os
import re
from contextlib import asynccontextmanager
from typing import Protocol

import httpx
from fastapi import FastAPI, Request
from pydantic import ValidationError
from starlette.responses import JSONResponse, Response, StreamingResponse
from vibechecker_media.asr import AsrError
from vibechecker_media.deepseek import DeepSeek
from vibechecker_media.envelope import seal_media
from vibechecker_media.generated_storyboard import Storyboard
from vibechecker_media.generated_study_render import StudyRenderRequest
from vibechecker_media.storyboard import StoryboardError, generate_storyboard
from vibechecker_media.study_release import StudyRelease, read_study_release

from .auth import Authenticator
from .generated_study_capability import StudyCapability
from .generated_study_draft import StudyDraftRequest
from .generated_study_event import StudyVideoEvent
from .media import ID, OWNER

COLLECTION = "/v1/study-videos"
DRAFT = COLLECTION + "/draft"
CAPABILITIES = COLLECTION + "/capabilities"
EVENTS = re.compile(f"{COLLECTION}/{ID}/events")
MAX_BODY = 240_000


class StudyUnavailable(Exception):
    """Opaque upstream failure."""


def _capabilities(release: StudyRelease) -> dict:
    return StudyCapability(
        locales=list(release.locales),
        monthlyDrafts=release.monthly_drafts,
        monthlyRenders=release.monthly_renders,
        provider=release.provider,
    ).model_dump(mode="json")


class StudyStore(Protocol):
    release: StudyRelease

    async def reserve(self, request: StudyDraftRequest) -> str: ...
    async def draft(self, request: StudyDraftRequest) -> Storyboard: ...
    async def enqueue(self, request: StudyRenderRequest) -> str: ...
    async def status(self, job: str, owner: str) -> dict | None: ...


class SupabaseStudyStore:
    def __init__(self, endpoint: str, token: str, key: bytes, llm_key: str, release: StudyRelease):
        self.release, self.key, self.llm_key = release, key, llm_key
        headers = {"apikey": token}
        if not token.startswith("sb_secret_"):
            headers["authorization"] = f"Bearer {token}"
        self.db = httpx.AsyncClient(
            base_url=f"{endpoint.rstrip('/')}/rest/v1/",
            headers=headers,
            timeout=8,
            trust_env=False,
        )

    @classmethod
    def from_env(cls):
        try:
            release = read_study_release(
                os.environ["STUDY_RELEASE_REPORT"], os.environ["MEDIA_RELEASE_REPORT"]
            )
            key = base64.b64decode(os.environ["MEDIA_KEK"], validate=True)
            if len(key) != 32 or not os.environ["DEEPSEEK_API_KEY"]:
                raise ValueError
            return cls(
                os.environ["SUPABASE_URL"],
                os.environ["SUPABASE_SERVICE_ROLE_KEY"],
                key,
                os.environ["DEEPSEEK_API_KEY"],
                release,
            )
        except (KeyError, ValueError):
            return None

    async def _json(self, method: str, path: str, **kwargs):
        try:
            result = await self.db.request(method, path, **kwargs)
            return result.raise_for_status().json()
        except (httpx.HTTPError, ValueError):
            raise StudyUnavailable from None

    async def reserve(self, request: StudyDraftRequest) -> str:
        return await self._json(
            "POST",
            "rpc/reserve_study_draft",
            json={
                "p_draft": request.draftId,
                "p_owner": request.ownerId,
                "p_allowance": self.release.monthly_drafts,
            },
        )

    async def draft(self, request: StudyDraftRequest) -> Storyboard:
        def run():
            with httpx.Client(timeout=32, trust_env=False) as client:
                board, _usage = generate_storyboard(
                    DeepSeek(client, self.llm_key),
                    kind=request.source.kind,
                    text=request.source.text,
                    locale=request.locale,
                )
                return board

        return await asyncio.to_thread(run)

    async def enqueue(self, request: StudyRenderRequest) -> str:
        envelope = seal_media(
            request.model_dump_json().encode(),
            self.key,
            request.ownerId,
            request.jobId,
            "study-render",
        )
        return await self._json(
            "POST",
            "rpc/enqueue_study_video",
            json={
                "p_job": request.jobId,
                "p_owner": request.ownerId,
                "p_release": self.release.version,
                "p_allowance": self.release.monthly_renders,
                "p_envelope": envelope,
            },
        )

    async def status(self, job: str, owner: str) -> dict | None:
        data = await self._json(
            "GET",
            "study_video_jobs",
            params={
                "select": "status,stage,progress,error_code",
                "id": f"eq.{job}",
                "owner_id": f"eq.{owner}",
                "expires_at": "gt.now",
                "limit": "1",
            },
        )
        if not isinstance(data, list) or len(data) > 1 or (data and not isinstance(data[0], dict)):
            raise StudyUnavailable
        return data[0] if data else None


def _json_response(data: dict, status: int = 200):
    return JSONResponse(data, status_code=status, headers={"cache-control": "private, no-store"})


def _unavailable():
    return _json_response({"code": "video_unavailable"}, 503)


def _event(job: str, row: dict | None):
    fields = {"jobId": job}
    match row:
        case {"status": "queued"}:
            fields.update(type="queued")
        case {"status": "processing", "stage": str(stage), "progress": int(percent)}:
            fields.update(type="progress", stage=stage, percent=percent)
        case {"status": "processing", "stage": str(stage)}:
            fields.update(type="stage", stage=stage)
        case {"status": "complete"}:
            fields.update(type="done")
        case {"status": "failed", "error_code": str(code)}:
            fields.update(type="error", code=code)
        case _:
            fields.update(type="error", code="render_failed")
    try:
        return StudyVideoEvent.model_validate(fields).root
    except ValidationError:
        return StudyVideoEvent.model_validate(
            {"type": "error", "jobId": job, "code": "render_failed"}
        ).root


def create_study_app(*, store: StudyStore | None = None, secret: bytes | None = None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.auth = Authenticator(
            secret if secret is not None else os.environ["INFERENCE_HMAC_SECRET"].encode()
        )
        configured = SupabaseStudyStore.from_env() if store is None else None
        app.state.study = store or configured
        try:
            yield
        finally:
            if configured:
                await configured.db.aclose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        path = request.url.path
        events = EVENTS.fullmatch(path) is not None
        if path not in {COLLECTION, DRAFT, CAPABILITIES} and not events:
            return Response(status_code=404)
        if request.url.query and not events:
            return Response(status_code=400)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY:
                return Response(status_code=413)
            body.extend(chunk)
        signed = f"{path}?{request.url.query}" if events else path
        if not app.state.auth.verify(request.headers, request.method, signed, body):
            return Response(status_code=403)
        request.state.body = bytes(body)
        return await call_next(request)

    @app.get(CAPABILITIES)
    async def capabilities():
        study = app.state.study
        if study is None:
            return _unavailable()
        return _json_response(_capabilities(study.release))

    @app.post(DRAFT)
    async def draft(request: Request):
        study: StudyStore | None = app.state.study
        if study is None:
            return _unavailable()
        try:
            data = StudyDraftRequest.model_validate_json(request.state.body, strict=True)
        except ValidationError:
            return _json_response({"code": "invalid_request"}, 400)
        if data.locale not in study.release.locales:
            return _json_response({"code": "language_unavailable"}, 400)
        try:
            accepted = await study.reserve(data)
            if accepted == "quota_exceeded":
                return _json_response({"code": accepted}, 429)
            if accepted == "draft_exists":
                return _json_response({"code": accepted}, 409)
            if accepted != "reserved":
                return _unavailable()
            result = await study.draft(data)
            return _json_response({"storyboard": result.model_dump(mode="json")})
        except StoryboardError:
            return _json_response({"code": "draft_failed"}, 422)
        except (StudyUnavailable, AsrError):
            return _unavailable()

    @app.post(COLLECTION)
    async def enqueue(request: Request):
        study: StudyStore | None = app.state.study
        if study is None:
            return _unavailable()
        try:
            data = StudyRenderRequest.model_validate_json(request.state.body, strict=True)
        except ValidationError:
            return _json_response({"code": "invalid_request"}, 400)
        release = study.release
        if data.narrationProvider is None:
            return _json_response({"code": "invalid_request"}, 400)
        if data.narrationProvider != release.provider:
            return _json_response(
                {"code": "narration_provider_changed", "capability": _capabilities(release)}, 409
            )
        if data.storyboard.locale not in release.locales:
            return _json_response({"code": "language_unavailable"}, 400)
        try:
            result = await study.enqueue(data)
        except StudyUnavailable:
            return _unavailable()
        if result in ("queued", "exists"):
            return _json_response({"jobId": data.jobId}, 202)
        statuses = {"quota_exceeded": 429, "job_conflict": 409, "invalid_request": 400}
        return (
            _json_response({"code": result}, statuses[result])
            if result in statuses
            else _unavailable()
        )

    @app.get(COLLECTION + "/{job}/events")
    async def progress(job: str, request: Request):
        study: StudyStore | None = app.state.study
        if study is None:
            return _unavailable()
        owner = request.query_params.get("owner", "")
        if not OWNER.fullmatch(owner) or request.url.query != f"owner={owner}":
            return _json_response({"code": "invalid_request"}, 400)
        try:
            first = await study.status(job, owner)
        except StudyUnavailable:
            return _unavailable()
        if first is None:
            return _json_response({"code": "not_found"}, 404)

        async def stream():
            row, previous = first, None
            for _ in range(25):
                event = _event(job, row)
                line = event.model_dump_json()
                if line != previous:
                    yield (line + "\n").encode()
                    previous = line
                if event.type in {"done", "error"}:
                    return
                await asyncio.sleep(1)
                try:
                    row = await study.status(job, owner)
                except StudyUnavailable:
                    return

        return StreamingResponse(
            stream(),
            media_type="application/x-ndjson",
            headers={
                "cache-control": "private, no-store",
                "x-accel-buffering": "no",
            },
        )

    return app
