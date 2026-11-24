import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

SUPPORTED_WORKER_MODELS = frozenset({"scribe-v3", "assemblyai-stt-3.7", "whisper-large-v3"})


@dataclass(frozen=True)
class Release:
    version: str
    primary: str
    fallback: str
    monthly_audio_seconds: int


def read_release(path: str) -> Release:
    """Load the operator's frozen held-out ASR report."""
    return read_release_evidence(path)[0]


def read_release_evidence(path: str) -> tuple[Release, dict, str]:
    try:
        payload = Path(path).read_bytes()
        report = json.loads(payload)
        primary, fallback = report["primary"], report["fallback"]
        models, version = report["candidates"], report["version"]
        allowance = report["monthly_audio_seconds"]
        if (
            report["protocol"] != "RFC-007"
            or report["release_ready"] is not True
            or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", version)
            or primary == fallback
            or not {primary, fallback} <= SUPPORTED_WORKER_MODELS
            or models[primary]["passed"] is not True
            or models[fallback]["passed"] is not True
            or models[primary]["domain"] == models[fallback]["domain"]
            or type(allowance) is not int
            or not 0 < allowance < 2**31
        ):
            raise ValueError
        return Release(version, primary, fallback, allowance), report, sha256(payload).hexdigest()
    except (OSError, KeyError, TypeError, ValueError):
        raise ValueError("media release report is unavailable or ineligible") from None
