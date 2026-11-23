"""On-demand ASR development probes, isolated from essay inference."""

import os
import re
from pathlib import Path
from time import perf_counter

import modal

app = modal.App("vibechecker-media")
assets = modal.Volume.from_name("vibechecker-media-eval")
provider_secret = modal.Secret.from_name("vibechecker-media")
dependencies = ["httpx==0.28.1", "webrtcvad-wheels==2.0.14.post1", "rapidfuzz==3.14.6"]
cpu = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("ffmpeg")
    .pip_install(*dependencies)
    .add_local_python_source("vibechecker_media")
)
cuda = (
    modal.Image.from_registry("nvidia/cuda:12.3.2-cudnn9-runtime-ubuntu22.04", add_python="3.12")
    .apt_install("ffmpeg")
    .pip_install(*dependencies, "faster-whisper==1.2.1", "ctranslate2==4.9.1")
    .add_local_python_source("vibechecker_media")
)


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
