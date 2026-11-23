"""Enable study admission only for a passing, costed narration configuration."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .narration import ELEVENLABS_GEORGE, ElevenModel
from .release import read_release


@dataclass(frozen=True)
class StudyRelease:
    version: str
    model: ElevenModel
    locales: tuple[str, ...]
    monthly_drafts: int
    monthly_renders: int


def read_study_release(path: str, asr_path: str) -> StudyRelease:
    try:
        asr = read_release(asr_path)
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
            or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", version)
            or voice["provider"] != "elevenlabs"
            or voice["voice_id"] != ELEVENLABS_GEORGE
            or voice["provenance"] != "premade"
            or model not in {"eleven_v4", "eleven_flash_v2_5"}
            or candidate["passed"] is not True
            or candidate["voice_id"] != voice["voice_id"]
            or candidate["locales"] != locales
            or not isinstance(locales, list)
            or not 1 <= len(locales) <= 2
            or len(set(locales)) != len(locales)
            or not set(locales) <= {"en", "zh-HK"}
            or (model == "eleven_flash_v2_5" and locales != ["en"])
            or any(type(value) is not int or not 0 < value < 2**31 for value in (drafts, renders))
        ):
            raise ValueError
        return StudyRelease(version, model, tuple(locales), drafts, renders)
    except (OSError, KeyError, TypeError, ValueError):
        raise ValueError("study video release report is unavailable or ineligible") from None
