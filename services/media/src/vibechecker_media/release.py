import json
import re
from dataclasses import dataclass
from pathlib import Path

SUPPORTED_WORKER_MODELS = frozenset({"scribe-v3", "assemblyai-stt-3.7", "whisper-large-v3"})


@dataclass(frozen=True)
class Release:
    version: str
    primary: str
    fallback: str


def read_release(path: str) -> Release:
    """Load the operator's frozen held-out ASR report."""
    try:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        primary, fallback = report["primary"], report["fallback"]
        models, version = report["candidates"], report["version"]
        if (
            report["protocol"] != "RFC-007"
            or report["release_ready"] is not True
            or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", version)
            or primary == fallback
            or not {primary, fallback} <= SUPPORTED_WORKER_MODELS
            or models[primary]["passed"] is not True
            or models[fallback]["passed"] is not True
            or models[primary]["domain"] == models[fallback]["domain"]
        ):
            raise ValueError
        return Release(version, primary, fallback)
    except (OSError, KeyError, TypeError, ValueError):
        raise ValueError("media release report is unavailable or ineligible") from None
