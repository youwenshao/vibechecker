"""Build and read the curated local study-video background catalog."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .study_video import Background, StudyVideoError, _process

# Original VibeChecker graphics rendered using FFmpeg's gradient source.
_DESIGNS = (
    ("night-study", "Night study", "0x14123A", "0x54409A", "0x917BE8", 1234),
    ("sepia-paper", "Sepia paper", "0x211A12", "0x62513C", "0xAB8E64", 4567),
    ("green-light", "Green light", "0x161D08", "0x374617", "0xA3BF39", 7890),
)
_CLIP_SECONDS = 12


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare_backgrounds(directory: Path) -> Path:
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for slug, title, first, second, third, seed in _DESIGNS:
        target = directory / (slug + ".mp4")
        gradient = (
            f"gradients=s=720x640:r=30:d={_CLIP_SECONDS}:n=3:"
            f"c0={first}:c1={second}:c2={third}:seed={seed}:t=radial:speed=0.05"
        )
        _process(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                gradient,
                "-an",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-preset",
                "veryfast",
                "-crf",
                "22",
                "-pix_fmt",
                "yuv420p",
                str(target),
            ],
            directory,
        )
        entries.append(
            {
                "id": slug,
                "title": title,
                "duration_seconds": _CLIP_SECONDS,
                "source": "Original procedural VibeChecker graphic",
                "attribution": "VibeChecker",
                "license": "VibeChecker original asset for use in study-video exports",
                "sha256": _digest(target),
            }
        )
    catalog = directory / "catalog.json"
    catalog.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return catalog


def load_backgrounds(catalog: Path) -> tuple[Background, ...]:
    clips = []
    try:
        entries = json.loads(catalog.read_text(encoding="utf-8"))
        if not isinstance(entries, list) or not entries:
            raise ValueError
        for entry in entries:
            slug = entry["id"]
            if (
                not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", slug)
                or any(
                    not entry[key].strip() for key in ("title", "source", "license", "attribution")
                )
                or entry["duration_seconds"] <= 0
            ):
                raise ValueError
            path = catalog.parent / (slug + ".mp4")
            if path.is_symlink() or _digest(path) != entry["sha256"]:
                raise ValueError
            clips.append(Background(slug, path))
        if len({clip.id for clip in clips}) != len(clips):
            raise ValueError
    except (KeyError, AttributeError, OSError, TypeError, ValueError):
        raise StudyVideoError("background_unavailable") from None
    return tuple(clips)
