"""Measure a pinned two-hour lecture through the local worker with offline HTTP doubles."""

import argparse
import json
import platform
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from itertools import pairwise
from pathlib import Path
from time import perf_counter

import httpx
from vibechecker_eval.registry import sha256
from vibechecker_eval.tts_dev import write_json
from vibechecker_media.asr import ParakeetTdtV2
from vibechecker_media.deepseek import DeepSeek
from vibechecker_media.envelope import open_media, seal_media
from vibechecker_media.generated_transcript import Transcript
from vibechecker_media.queue import Claim, Queue
from vibechecker_media.release import Release
from vibechecker_media.text import normalized_words
from vibechecker_media.worker import Worker

from ops.media.asr_postprocess_replay import JOB, KEY, OWNER, RequestReplay

PIN = Path("eval/reports/asr-v0/nist-handbook-133-parakeet-development.json")
DURATION_SECONDS = 7200
MODEL = "parakeet-tdt-0.6b-v2"
STAGES = ("transcribing", "cleaning", "summarizing", "translating", "saving")


class OfflineQueue:
    def __init__(self, audio: bytes, post_processing: RequestReplay):
        self.audio = audio
        self.post_processing = post_processing
        self.stage_times: dict[str, float] = {}
        self.envelope = None
        self.claim = Claim(
            message_id=1,
            attempt=1,
            job_id=JOB,
            owner_id=OWNER,
            audio_seconds=DURATION_SECONDS,
            audio_deadline=datetime.now(UTC) + timedelta(hours=1),
            envelope=seal_media(
                json.dumps(
                    {
                        "jobId": JOB,
                        "ownerId": OWNER,
                        "objectKey": f"{OWNER}/{JOB}.opus",
                        "durationMs": DURATION_SECONDS * 1000,
                        "glossary": [],
                        "options": {"summaryAndNotes": True, "translateZhHK": True},
                    }
                ).encode(),
                KEY,
                OWNER,
                JOB,
                "transcription-request",
            ),
        )

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == (
            f"/storage/v1/object/authenticated/lecture-audio/{self.claim.object_key}"
        ):
            self.stage_times["download"] = perf_counter()
            return httpx.Response(200, content=self.audio)
        payload = json.loads(request.content)
        if request.method == "DELETE" and path == "/storage/v1/object/lecture-audio":
            if self.envelope is None or payload != {"prefixes": [self.claim.object_key]}:
                raise ValueError("source deletion must follow the encrypted result")
            self.stage_times["delete"] = perf_counter()
            return httpx.Response(200, json=[])
        if request.method != "POST":
            raise ValueError("unexpected offline queue request")
        if path == "/rest/v1/rpc/claim_transcription" and payload == {}:
            self.stage_times["claim"] = perf_counter()
            return httpx.Response(200, json=self.claim.model_dump(mode="json"))
        if any(payload.get(key) != value for key, value in self.claim.fence.items()):
            raise ValueError("worker changed the lease identity")
        if path == "/rest/v1/rpc/checkpoint_transcription":
            if payload["p_defer"]:
                raise ValueError("the offline worker should complete its queue lease")
            if stage := payload["p_stage"]:
                self.stage_times.setdefault(stage, perf_counter())
                self.post_processing.progress(stage, payload["p_progress"])
            return httpx.Response(200, json=True)
        if path == "/rest/v1/rpc/finish_transcription":
            if payload["p_error"] or payload["p_provider"] != MODEL or not payload["p_envelope"]:
                raise ValueError("expected a successful Parakeet transcript")
            self.envelope = payload["p_envelope"]
            self.stage_times["finish"] = perf_counter()
            return httpx.Response(200, json=True)
        raise ValueError("unexpected offline queue procedure")


def run(args) -> dict:
    pinned = json.loads(PIN.read_bytes())["configuration"]
    if sha256(args.audio) != pinned["audio_sha256"] or any(
        sha256(args.model_dir / name) != digest
        for name, digest in pinned["artifact_sha256"].items()
    ):
        raise ValueError("expected the original NIST upload and Parakeet weights")
    post_processing = RequestReplay(args.deepseek_model_dir)
    queue = OfflineQueue(args.audio.read_bytes(), post_processing)
    threads = pinned["threads"]
    with (
        httpx.Client(
            base_url="http://local-queue.invalid",
            transport=httpx.MockTransport(queue),
            trust_env=False,
        ) as queue_client,
        httpx.Client(
            transport=httpx.MockTransport(post_processing), trust_env=False
        ) as provider_client,
    ):
        started = perf_counter()
        model = ParakeetTdtV2(args.model_dir, intra_threads=threads)
        initialized = perf_counter()
        worker = Worker(
            Queue(queue_client),
            Release("local-replay", MODEL, "offline-fallback", DURATION_SECONDS),
            KEY,
            model,
            model,
            DeepSeek(provider_client, "offline-replay"),
            lambda: True,
        )
        if worker.run_one() != "finished":
            raise ValueError("the offline worker did not finish")
        finished = perf_counter()
    events = ("claim", "download", *STAGES, "finish", "delete")
    if tuple(queue.stage_times) != events or queue.envelope is None:
        raise ValueError("the full offline worker timeline is required")
    transcript = Transcript.model_validate_json(
        open_media(queue.envelope, KEY, OWNER, JOB, "transcript")
    )
    words = [word for segment in transcript.segments for word in segment.words]
    if (
        transcript.durationMs != DURATION_SECONDS * 1000
        or not words
        or not transcript.summary
        or not transcript.notes
        or len(transcript.zhHK or []) != len(transcript.paragraphs)
        or any(not 0 <= word.startMs < word.endMs <= transcript.durationMs for word in words)
        or any(left.startMs > right.startMs for left, right in pairwise(words))
    ):
        raise ValueError("the completed worker output has an incomplete transcript")
    return {
        "protocol": "RFC-007",
        "measurement": "development_worker_replay",
        "date": datetime.now(UTC).date().isoformat(),
        "hardware": platform.processor(),
        "platform": platform.platform(),
        "configured_candidate": MODEL,
        "concurrency": 1,
        "cold_model_start": True,
        "audio_sha256": pinned["audio_sha256"],
        "verified_audio_seconds": DURATION_SECONDS,
        "runtime_packages": {
            name: version(name) for name in ("onnx-asr", "onnxruntime", "webrtcvad-wheels")
        },
        "artifact_sha256": pinned["artifact_sha256"],
        "threads": threads,
        "wall_seconds": round(finished - started, 3),
        "model_initialization_seconds": round(initialized - started, 3),
        "event_offsets_seconds": {
            stage: round(when - started, 3) for stage, when in queue.stage_times.items()
        },
        "post_processing": {
            stage: {
                "simulated_requests": len(requests),
                "local_prompt_tokens": sum(request["prompt_tokens"] for request in requests),
            }
            for stage, requests in post_processing.requests.items()
        },
        "segments": len(transcript.segments),
        "normalized_timed_words": sum(len(normalized_words(word.text)) for word in words),
        "encrypted_transcript_verified": True,
        "storage_and_queue": "offline HTTP double",
        "post_processing_backend": "offline HTTP double",
        "live_provider_requests": 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for role in ("audio", "model-dir", "deepseek-model-dir", "output"):
        parser.add_argument(f"--{role}", required=True, type=Path)
    args = parser.parse_args()
    if (
        not args.output.resolve().is_relative_to(Path("eval/data").resolve())
        or args.output.exists()
    ):
        parser.error("choose a new output file under ignored eval/data")
    try:
        report = run(args)
        write_json(args.output, report)
        print(f"Offline two-hour worker replay completed in {report['wall_seconds']:.3f} seconds.")
    except (OSError, TypeError, ValueError):
        parser.exit(1, "The offline worker replay could not be completed.\n")


if __name__ == "__main__":
    main()
