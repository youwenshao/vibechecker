"""Lecture queue workers and ASR probes, isolated from essay inference."""

import os
import re
from pathlib import Path
from time import perf_counter

import modal

app = modal.App("vibechecker-media")
assets = modal.Volume.from_name("vibechecker-media-eval")
provider_secret = modal.Secret.from_name("vibechecker-media")
dependencies = [
    "httpx==0.28.1",
    "webrtcvad-wheels==2.0.14.post1",
    "rapidfuzz==3.14.6",
    "pydantic==2.14.4",
    "cryptography==50.0.2",
]
cpu = (
    modal.Image.debian_slim(python_version="3.12").apt_install("ffmpeg").pip_install(*dependencies)
)
if decoder_dir := os.getenv("MEDIA_HOSTED_DECODER_DIR"):
    for name in ("ffmpeg", "ffprobe"):
        binary = Path(decoder_dir) / name
        with binary.open("rb") as source:
            header = source.read(20)
        if header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\x3e\x00":
            raise ValueError("The hosted decoder must be built for Linux x86-64")
        cpu = cpu.add_local_file(binary, f"/opt/vibechecker/decoder/{name}", copy=True)
    cpu = cpu.dockerfile_commands(
        [
            "RUN chmod 0755 /opt/vibechecker/decoder/ffmpeg /opt/vibechecker/decoder/ffprobe",
            "ENV PATH=/opt/vibechecker/decoder:${PATH}",
        ]
    )
cpu = cpu.add_local_python_source("vibechecker_media")
cuda = (
    modal.Image.from_registry("nvidia/cuda:12.3.2-cudnn9-runtime-ubuntu22.04", add_python="3.12")
    .apt_install("ffmpeg")
    .pip_install(*dependencies, "faster-whisper==1.2.1", "ctranslate2==4.9.1")
    .add_local_python_source("vibechecker_media")
)

# Scheduled deployment requires a locally verified report. Probes remain on demand.
mode = os.getenv("MEDIA_MODAL_MODE", "")
release_path = "/opt/vibechecker/media-release.json"
if mode:
    from vibechecker_media.release import read_release

    source_report = os.environ["MEDIA_RELEASE_REPORT"]
    release = read_release(source_report)
    if mode != release.worker_profile:
        raise ValueError("Modal worker mode does not match the selected ASR pair")
    cpu = cpu.add_local_file(source_report, release_path)
    cuda = cuda.add_local_file(source_report, release_path)

runtime_secret = modal.Secret.from_dict({"MEDIA_MODAL_MODE": mode})
weights = modal.Volume.from_name("vibechecker-media-weights")


def _consume(runtime: str):
    from vibechecker_media.worker import WorkerConfiguration, configured_worker

    os.environ["MEDIA_RELEASE_REPORT"] = release_path
    try:
        with configured_worker(runtime) as worker:
            return worker.run_one()
    except WorkerConfiguration:
        return "configuration_unavailable"


@app.function(image=cpu, secrets=[provider_secret], timeout=10_800, max_containers=4)
def consume_hosted():
    return _consume("hosted")


@app.function(
    image=cuda,
    gpu="L4",
    volumes={"/media-weights": weights} if mode == "whisper" else {},
    secrets=[provider_secret],
    timeout=10_800,
    max_containers=1,
)
def consume_whisper():
    return _consume("whisper")


@app.function(
    image=cpu,
    secrets=[provider_secret, runtime_secret],
    timeout=60,
    max_containers=1,
    schedule=modal.Period(minutes=1) if mode else None,
)
def dispatch_transcription():
    from vibechecker_media.queue import QueueUnavailable
    from vibechecker_media.worker import WorkerConfiguration, configured_queue

    target = os.getenv("MEDIA_MODAL_MODE")
    if target not in ("whisper", "hosted"):
        return "disabled"
    try:
        with configured_queue() as queue:
            if not queue.pending():
                return "idle"
    except (WorkerConfiguration, QueueUnavailable):
        return "queue_unavailable"
    run = consume_whisper if target == "whisper" else consume_hosted
    if run.get_current_stats().backlog:
        return "worker_busy"
    run.spawn()
    return "dispatched"


def _probe(provider, opaque_id: str):
    from rapidfuzz.distance import Levenshtein
    from vibechecker_media.asr import AsrError, recognize_recording
    from vibechecker_media.audio import AudioError
    from vibechecker_media.text import normalized_words

    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", opaque_id):
        return {"error": "invalid_sample"}
    root = Path("/media-eval/approved-development")
    try:
        reference = normalized_words((root / f"{opaque_id}.txt").read_text(encoding="utf8"))
        if not reference:
            return {"error": "invalid_reference"}
        start = perf_counter()
        result = recognize_recording(provider, root / f"{opaque_id}.wav")
        return {
            "errors": Levenshtein.distance(reference, normalized_words(result.text)),
            "reference_words": len(reference),
            "timed_words": len(result.words),
            "elapsed_s": perf_counter() - start,
        }
    except (OSError, UnicodeError):
        return {"error": "sample_unavailable"}
    except (AsrError, AudioError) as error:
        return {"error": str(error)}


@app.function(image=cuda, gpu="L4", volumes={"/media-eval": assets}, timeout=1800)
def whisper_probe(opaque_id: str):
    from vibechecker_media.asr import AsrError, WhisperLargeV3

    try:
        provider = WhisperLargeV3(
            Path("/media-eval/weights/whisper-large-v3-edaa852ec7e145841d8ffdb056a99866b5f0a478"),
            device="cuda",
            compute_type="int8_float16",
        )
    except AsrError as error:
        return {"error": str(error)}
    return _probe(provider, opaque_id)


@app.function(
    image=cpu,
    volumes={"/media-eval": assets},
    secrets=[provider_secret],
    timeout=1800,
)
def hosted_probe(candidate: str, opaque_id: str):
    import httpx
    from vibechecker_media.asr import AssemblyAsr, DeepSeekAsr, Scribe

    providers = {
        "scribe-v3": (Scribe, "ELEVENLABS_API_KEY"),
        "assemblyai-stt-3.7": (AssemblyAsr, "ASSEMBLYAI_API_KEY"),
        "deepseek-asr": (DeepSeekAsr, "DEEPSEEK_API_KEY"),
    }
    if candidate not in providers or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", opaque_id):
        return {"error": "invalid_sample_or_provider"}
    permissions = Path("/media-eval/approved-development") / f"{opaque_id}.processors"
    try:
        if candidate not in permissions.read_text(encoding="utf8").splitlines():
            return {"error": "processor_not_approved"}
    except (OSError, UnicodeError):
        return {"error": "processor_not_approved"}
    provider, env_name = providers[candidate]
    if not (key := os.environ.get(env_name)):
        return {"error": "missing_provider_key"}
    with httpx.Client(timeout=30, trust_env=False) as client:
        return _probe(provider(client, key), opaque_id)
