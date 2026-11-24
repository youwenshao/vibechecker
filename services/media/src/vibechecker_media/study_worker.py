"""Lease and render one encrypted job without logging user or provider content."""

from __future__ import annotations

import base64
import os
import tempfile
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from threading import Event, Thread

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .envelope import open_media
from .generated_storyboard import Storyboard
from .generated_study_render import StudyRenderRequest
from .kokoro_narration import KOKORO_MODEL, KokoroNarration
from .narration import ElevenLabsNarration, NarrationError, TimedSpeech
from .queue import Id, QueueUnavailable
from .study_backgrounds import load_backgrounds
from .study_credentials import study_video_signer
from .study_release import StudyRelease, read_study_release
from .study_video import (
    Background,
    NarratedScene,
    StudyVideoError,
    render_study_video,
    study_duration_ms,
)

_ERRORS = {
    "caption_timing_unavailable",
    "narration_too_long",
    "animation_failed",
    "composition_failed",
    "signing_failed",
}


class LeaseLost(Exception):
    pass


class StudyConfiguration(Exception):
    pass


class Claim(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    message_id: int = Field(gt=0)
    attempt: int = Field(gt=0, le=3)
    job_id: Id
    owner_id: Id
    release_version: str
    envelope: dict = Field(repr=False)

    @property
    def object_key(self) -> str:
        return f"{self.owner_id}/{self.job_id}/{self.attempt}.mp4"

    @property
    def fence(self) -> dict:
        return {"p_message": self.message_id, "p_attempt": self.attempt, "p_job": self.job_id}


class StudyQueue:
    def __init__(self, client: httpx.Client):
        self.client = client

    def _rpc(self, procedure: str, payload: dict):
        try:
            return (
                self.client.post(f"/rest/v1/rpc/{procedure}", json=payload)
                .raise_for_status()
                .json()
            )
        except (httpx.HTTPError, ValueError):
            raise QueueUnavailable from None

    def claim(self) -> Claim | None:
        row = self._rpc("claim_study_video", {})
        try:
            return None if row is None else Claim.model_validate(row)
        except ValueError:
            raise QueueUnavailable from None

    def pending(self) -> bool:
        return self._rpc("study_video_queue_ready", {}) is True

    def ready_count(self, limit: int) -> int:
        count = self._rpc("study_video_queue_ready_count", {"p_limit": limit})
        if type(count) is not int or not 0 <= count <= limit:
            raise QueueUnavailable
        return count

    def checkpoint(
        self, claim: Claim, stage: str | None = None, percent: int | None = None
    ) -> bool:
        return (
            self._rpc(
                "checkpoint_study_video",
                {
                    **claim.fence,
                    "p_stage": stage,
                    "p_progress": percent,
                },
            )
            is True
        )

    def finish(
        self, claim: Claim, *, duration: int | None = None, error: str | None = None
    ) -> bool:
        return (
            self._rpc(
                "finish_study_video",
                {
                    **claim.fence,
                    "p_duration": duration,
                    "p_error": error,
                },
            )
            is True
        )

    def upload(self, claim: Claim, video: Path) -> None:
        length = video.stat().st_size
        if not 0 < length <= 50 * 1024 * 1024:
            raise StudyVideoError("composition_failed")
        try:
            with video.open("rb") as source:
                self.client.post(
                    f"/storage/v1/object/study-videos/{claim.object_key}",
                    headers={
                        "content-type": "video/mp4",
                        "cache-control": "private, no-store",
                        "content-length": str(length),
                        "x-upsert": "false",
                    },
                    content=source,
                ).raise_for_status()
        except (httpx.HTTPError, OSError):
            raise QueueUnavailable from None

    def delete_attempt(self, claim: Claim) -> None:
        try:
            self.client.request(
                "DELETE",
                "/storage/v1/object/study-videos",
                json={"prefixes": [claim.object_key]},
            ).raise_for_status()
        except httpx.HTTPError:
            # The orphan sweep also removes uploads from interrupted attempts.
            pass


class StudyWorker:
    def __init__(
        self,
        queue: StudyQueue,
        release: StudyRelease,
        key: bytes,
        narration: ElevenLabsNarration | KokoroNarration,
        backgrounds: tuple[Background, ...],
        sign: Callable[[Path, Path], None],
    ):
        self.queue, self.release, self.key = queue, release, key
        self.narration, self.backgrounds, self.sign = narration, backgrounds, sign

    @contextmanager
    def _lease(self, claim: Claim) -> Iterator[Event]:
        lost, stop = Event(), Event()

        def renew():
            while not stop.wait(20):
                try:
                    if self.queue.checkpoint(claim):
                        continue
                except QueueUnavailable:
                    pass
                lost.set()
                return

        heartbeat = Thread(target=renew, daemon=True)
        heartbeat.start()
        try:
            yield lost
        finally:
            stop.set()
            heartbeat.join()

    def _storyboard(self, claim: Claim) -> Storyboard:
        if claim.release_version != self.release.version:
            raise ValueError("release mismatch")
        raw = open_media(claim.envelope, self.key, claim.owner_id, claim.job_id, "study-render")
        request = StudyRenderRequest.model_validate_json(raw, strict=True)
        if (
            request.ownerId != claim.owner_id
            or request.jobId != claim.job_id
            or request.storyboard.locale not in self.release.locales
            or request.narrationProvider not in (None, self.release.provider)
        ):
            raise ValueError("inconsistent render request")
        return Storyboard.model_validate_json(request.storyboard.model_dump_json(), strict=True)

    def _process(self, claim: Claim) -> str:
        try:
            with (
                self._lease(claim) as lost,
                tempfile.TemporaryDirectory(prefix="study-job-") as directory,
            ):
                work = Path(directory)

                def progress(stage: str, percent: int | None = None):
                    if lost.is_set() or not self.queue.checkpoint(claim, stage, percent):
                        raise LeaseLost

                storyboard = self._storyboard(claim)
                tracks = []
                for index, scene in enumerate(storyboard.scenes):
                    progress("narrating", index * 100 // len(storyboard.scenes))
                    speech: TimedSpeech = self.narration.synthesize(
                        scene.narration, locale=storyboard.locale
                    )
                    audio = work / f"{index}.{speech.format}"
                    audio.write_bytes(speech.audio)
                    tracks.append(NarratedScene(audio, speech.captions))
                video = render_study_video(
                    storyboard,
                    tracks,
                    self.backgrounds,
                    work / "final.mp4",
                    sign=self.sign,
                    progress=progress,
                )
                duration = study_duration_ms(video)
                progress("saving")
                self.queue.upload(claim, video)
                if not self.queue.finish(claim, duration=duration):
                    # A committed success is never ambiguous on an explicit false result.
                    self.queue.delete_attempt(claim)
                    return "lease_lost"
                return "finished"
        except LeaseLost:
            return "lease_lost"
        except QueueUnavailable:
            raise
        except NarrationError as error:
            code = (
                "caption_timing_unavailable" if str(error) in _ERRORS else "narration_unavailable"
            )
        except StudyVideoError as error:
            code = str(error) if str(error) in _ERRORS else "render_failed"
        except Exception:  # noqa: BLE001 - never expose provider or local diagnostics.
            code = "render_failed"
        return "failed" if self.queue.finish(claim, error=code) else "lease_lost"

    def run_one(self) -> str:
        try:
            claim = self.queue.claim()
            return self._process(claim) if claim else "idle"
        except QueueUnavailable:
            return "retry"


@contextmanager
def configured_study_queue() -> Iterator[StudyQueue]:
    try:
        endpoint, key = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    except KeyError:
        raise StudyConfiguration from None
    headers = {"apikey": key}
    if not key.startswith("sb_secret_"):
        headers["authorization"] = f"Bearer {key}"
    with httpx.Client(base_url=endpoint, headers=headers, timeout=30, trust_env=False) as client:
        yield StudyQueue(client)


@contextmanager
def configured_study_worker() -> Iterator[StudyWorker]:
    with ExitStack() as resources:
        try:
            release = read_study_release(
                os.environ["STUDY_RELEASE_REPORT"], os.environ["MEDIA_RELEASE_REPORT"]
            )
            key = base64.b64decode(os.environ["MEDIA_KEK"], validate=True)
            if len(key) != 32:
                raise ValueError
            sign = study_video_signer(
                key_pem=os.environ["STUDY_C2PA_KEY_PEM"].encode(),
                cert_chain_pem=os.environ["STUDY_C2PA_CERT_CHAIN_PEM"],
                timestamp_url=os.getenv("STUDY_C2PA_TIMESTAMP_URL") or None,
                trust_anchors_pem=os.getenv("STUDY_C2PA_TRUST_ANCHORS_PEM") or None,
            )
            backgrounds = load_backgrounds(Path(os.environ["STUDY_BACKGROUND_CATALOG"]))
            if release.model == KOKORO_MODEL:
                narration = KokoroNarration(Path(os.environ["STUDY_KOKORO_ASSETS"]))
            else:
                provider_key = os.environ["ELEVENLABS_API_KEY"]
                provider = resources.enter_context(httpx.Client(timeout=45, trust_env=False))
                narration = ElevenLabsNarration(provider, provider_key, release.model)
        except (KeyError, ValueError, NarrationError, StudyVideoError):
            raise StudyConfiguration from None
        queue = resources.enter_context(configured_study_queue())
        yield StudyWorker(queue, release, key, narration, backgrounds, sign)
