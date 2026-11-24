"""Process one leased recording without exposing user content in job state."""

from __future__ import annotations

import base64
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from shutil import which
from tempfile import TemporaryFile
from threading import Event, Thread

import httpx

from .asr import AsrError, AssemblyAsr, Recognition, Recognizer, Scribe, WhisperLargeV3
from .asr_runtime import Settings, check_installed
from .audio import AudioChunk, AudioError, verify_lecture
from .deepgram import Nova3
from .deepseek import DeepSeek
from .envelope import open_media
from .generated_transcription_request import TranscriptionJobRequest
from .pipeline import transcribe_lecture
from .queue import AudioExpired, Claim, Queue, QueueUnavailable
from .release import Release, read_release_evidence, serving_configurations


class LeaseLost(Exception):
    pass


class WorkerDeferred(Exception):
    pass


class WorkerConfiguration(Exception):
    """Configuration failed before claiming any audio."""


class CudaWhisper:
    supports_glossary = True

    def __init__(self, weights: Path):
        if not (weights / "model.bin").is_file():
            raise WorkerConfiguration
        self.weights = weights
        self.model: WhisperLargeV3 | None = None

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        if self.model is None:
            self.model = WhisperLargeV3(self.weights, device="cuda", compute_type="int8_float16")
        return self.model.recognize(chunk, terms)


class Worker:
    def __init__(
        self,
        queue: Queue,
        release: Release,
        key: bytes,
        primary: Recognizer,
        fallback: Recognizer,
        llm: DeepSeek,
        permitted: Callable[[], bool],
    ):
        self.queue, self.release, self.key = queue, release, key
        self.primary, self.fallback, self.llm = primary, fallback, llm
        self.permitted = permitted

    @contextmanager
    def _keep_lease(self, claim: Claim) -> Iterator[Event]:
        stop, lost = Event(), Event()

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

    def _request(self, claim: Claim) -> TranscriptionJobRequest:
        payload = open_media(
            claim.envelope or {}, self.key, claim.owner_id, claim.job_id, "transcription-request"
        )
        request = TranscriptionJobRequest.model_validate_json(payload, strict=True)
        if (
            request.jobId != claim.job_id
            or request.ownerId != claim.owner_id
            or request.objectKey != claim.object_key
            or (request.durationMs + 999) // 1000 != claim.audio_seconds
        ):
            raise ValueError("inconsistent transcription request")
        return request

    def _finish(self, claim: Claim, **result) -> str:
        if not self.queue.finish(claim, version=self.release.version, **result):
            return "lease_lost"
        try:
            self.queue.delete_audio(claim)
        except QueueUnavailable:
            # The terminal job still qualifies for the scheduled Storage sweep.
            return "cleanup_pending"
        return "finished"

    def run_one(self) -> str:
        try:
            if not self.permitted() or (claim := self.queue.claim()) is None:
                return "idle"
            return self._process(claim)
        except QueueUnavailable:
            return "retry"

    def _process(self, claim: Claim) -> str:
        try:
            with self._keep_lease(claim) as lost, TemporaryFile("w+b") as audio:

                def checkpoint():
                    if lost.is_set():
                        raise LeaseLost
                    if claim.audio_deadline is None or datetime.now(UTC) >= claim.audio_deadline:
                        raise AudioExpired
                    if not self.permitted():
                        raise WorkerDeferred

                def progress(stage: str, percent: int | None):
                    checkpoint()
                    if not self.queue.checkpoint(claim, stage, percent=percent):
                        raise LeaseLost

                checkpoint()
                request = self._request(claim)
                self.queue.download(claim, audio, checkpoint)
                duration = verify_lecture(audio, claim.audio_seconds, checkpoint)
                result = transcribe_lecture(
                    audio,
                    job_id=claim.job_id,
                    owner_id=claim.owner_id,
                    media_key=self.key,
                    duration_ms=duration,
                    glossary=tuple(item.root for item in request.glossary),
                    primary=self.primary,
                    fallback=self.fallback,
                    llm=self.llm,
                    summary_and_notes=request.options.summaryAndNotes,
                    translate_zh_hk=request.options.translateZhHK,
                    progress=progress,
                    checkpoint=checkpoint,
                )
                checkpoint()
            if lost.is_set():
                return "lease_lost"
        except WorkerDeferred:
            return "deferred" if self.queue.checkpoint(claim, defer=True) else "lease_lost"
        except LeaseLost:
            return "lease_lost"
        except AudioExpired:
            return self._finish(claim, error="audio_expired")
        except AudioError as error:
            code = "processing_failed" if str(error) == "decoder_unavailable" else "audio_invalid"
            return self._finish(claim, error=code)
        except AsrError:
            return self._finish(claim, error="provider_unavailable")
        except QueueUnavailable:
            raise
        except Exception:  # noqa: BLE001 - never expose provider, decoder or request diagnostics.
            return self._finish(claim, error="processing_failed")
        provider = self.release.fallback if result.used_fallback else self.release.primary
        return self._finish(claim, envelope=result.envelope, provider=provider)


@contextmanager
def configured_queue() -> Iterator[Queue]:
    try:
        token, url = os.environ["SUPABASE_SERVICE_ROLE_KEY"], os.environ["SUPABASE_URL"]
        if not token or not httpx.URL(url).host:
            raise ValueError
    except (KeyError, ValueError, httpx.InvalidURL):
        raise WorkerConfiguration from None
    headers = {"apikey": token}
    if not token.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {token}"
    with httpx.Client(base_url=url, headers=headers, timeout=8, trust_env=False) as storage:
        yield Queue(storage)


@contextmanager
def configured_worker(
    runtime: str,
    permitted: Callable[[], bool] = lambda: True,
    *,
    submit_permitted: Callable[[], bool] | None = None,
) -> Iterator[Worker]:
    """The runtime must be able to serve both models named in RFC-007 evidence."""
    try:
        release, report, _ = read_release_evidence(os.environ["MEDIA_RELEASE_REPORT"])
        key = base64.b64decode(os.environ["MEDIA_KEK"], validate=True)
        deepseek_key = os.environ["DEEPSEEK_API_KEY"]
        configurations = serving_configurations(report)
        if (
            runtime != release.worker_profile
            or len(key) != 32
            or not deepseek_key
            or not which("ffmpeg")
            or not which("ffprobe")
        ):
            raise ValueError
        weights = Path(os.environ["MEDIA_WHISPER_WEIGHTS"]) if runtime == "whisper" else None
        for settings, snapshot in configurations.values():
            if settings.candidate == "scribe-v3":
                retention_override = os.getenv("MEDIA_SCRIBE_ZERO_RETENTION")
                expected_retention = "1" if settings.zero_retention else "0"
                if retention_override not in (None, "", expected_retention):
                    raise ValueError
            model_dir = weights if settings.candidate == "whisper-large-v3" else None
            check_installed(settings, snapshot, model_dir)
    except (KeyError, OSError, ValueError):
        raise WorkerConfiguration from None

    allow_submission = submit_permitted if submit_permitted is not None else permitted

    def before_provider_call(request: httpx.Request) -> None:
        # Check each submission, including AssemblyAI's separate upload and start requests.
        # Polling and deleting an accepted transcript must be able to finish.
        if request.method == "POST" and not allow_submission():
            raise WorkerDeferred

    with (
        configured_queue() as queue,
        httpx.Client(
            timeout=60, trust_env=False, event_hooks={"request": [before_provider_call]}
        ) as providers,
    ):

        def provider_key(name: str) -> str:
            value = os.getenv(name)
            if not value:
                raise WorkerConfiguration
            return value

        def recognizer(settings: Settings) -> Recognizer:
            if settings.candidate == "scribe-v3":
                return Scribe(
                    providers,
                    provider_key("ELEVENLABS_API_KEY"),
                    zero_retention=settings.zero_retention,
                )
            if settings.candidate == "assemblyai-stt-3.7":
                return AssemblyAsr(providers, provider_key("ASSEMBLYAI_API_KEY"))
            if settings.candidate == "nova-3":
                return Nova3(providers, provider_key("DEEPGRAM_API_KEY"))
            assert weights is not None
            return CudaWhisper(weights)

        try:
            primary, fallback = (recognizer(settings) for settings, _ in configurations.values())
        except (AsrError, KeyError):
            raise WorkerConfiguration from None
        yield Worker(
            queue, release, key, primary, fallback, DeepSeek(providers, deepseek_key), permitted
        )
