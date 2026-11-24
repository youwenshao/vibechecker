"""Enable study admission only for a passing, costed narration configuration."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .kokoro_narration import KOKORO_MODEL, KOKORO_VOICE
from .narration import ELEVEN_V4_TURBO, ELEVENLABS_GEORGE, ElevenModel
from .release import read_release_evidence

STUDY_STOCK_VOICES = {
    ("elevenlabs", "eleven_v4", ELEVENLABS_GEORGE, "premade"),
    ("elevenlabs", ELEVEN_V4_TURBO, ELEVENLABS_GEORGE, "premade"),
    ("elevenlabs", "eleven_flash_v2_5", ELEVENLABS_GEORGE, "premade"),
    ("kokoro", KOKORO_MODEL, KOKORO_VOICE, "stock"),
}


@dataclass(frozen=True)
class StudyRelease:
    version: str
    model: ElevenModel | Literal["kokoro-onnx-int8"]
    locales: tuple[str, ...]
    monthly_drafts: int
    monthly_renders: int

    @property
    def provider(self) -> Literal["elevenlabs", "kokoro"]:
        return "kokoro" if self.model == KOKORO_MODEL else "elevenlabs"


def read_study_release(path: str, asr_path: str) -> StudyRelease:
    try:
        asr, asr_report, asr_digest = read_release_evidence(asr_path)
        asr_candidate = asr_report["candidates"][asr.primary]
        asr_artifact = asr_candidate["artifact"]
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        version, voice = report["version"], report["selected_voice"]
        model, locales = voice["model"], voice["locales"]
        candidate = report["candidates"][model]
        drafts, renders = report["monthly_drafts"], report["monthly_renders"]
        if (
            report["protocol"] != "RFC-008"
            or report["release_ready"] is not True
            or report["asr_release_version"] != asr.version
            or report["asr_round_trip_model"] != asr.primary
            or report["asr_release_sha256"] != asr_digest
            or asr_candidate["runtime_verified"] is not True
            or not re.fullmatch(r"[a-f0-9]{64}", asr_artifact)
            or report["asr_round_trip_artifact"] != asr_artifact
            or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", version)
            or (voice["provider"], model, voice["voice_id"], voice["provenance"])
            not in STUDY_STOCK_VOICES
            or candidate["passed"] is not True
            or candidate["voice_id"] != voice["voice_id"]
            or candidate["locales"] != locales
            or not isinstance(locales, list)
            or not 1 <= len(locales) <= 2
            or len(set(locales)) != len(locales)
            or not set(locales) <= {"en", "zh-HK"}
            or (model != "eleven_v4" and locales != ["en"])
            or any(type(value) is not int or not 0 < value < 2**31 for value in (drafts, renders))
        ):
            raise ValueError
        return StudyRelease(version, model, tuple(locales), drafts, renders)
    except (OSError, KeyError, TypeError, ValueError):
        raise ValueError("study video release report is unavailable or ineligible") from None
