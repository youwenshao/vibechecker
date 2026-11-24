"""Compose validated Manim panels, licensed local backgrounds, and timed narration."""

from __future__ import annotations

import math
import secrets
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .generated_storyboard import Storyboard

_FPS = 30
_MAX_FRAMES = 90 * _FPS
_FILE_INPUT = ("-protocol_whitelist", "file,pipe")


class StudyVideoError(Exception):
    """A fixed render error code suitable for a status event."""


@dataclass(frozen=True, repr=False)
class Caption:
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True, repr=False)
class NarratedScene:
    audio: Path
    captions: tuple[Caption, ...]


@dataclass(frozen=True)
class Background:
    id: str
    file: Path


def select_backgrounds(registered: Sequence[Background], count: int) -> tuple[Background, ...]:
    if len({clip.id for clip in registered}) < min(count, 2):
        raise StudyVideoError("background_unavailable")
    result: list[Background] = []
    for _ in range(count):
        options = [clip for clip in registered if not result or clip.id != result[-1].id]
        result.append(secrets.choice(options))
    return tuple(result)


def _process(args: list[str], cwd: Path, *, timeout: int = 180):
    try:
        return subprocess.run(args, cwd=cwd, check=True, capture_output=True, timeout=timeout)
    except (subprocess.SubprocessError, OSError):
        raise StudyVideoError("composition_failed") from None


def _audio_duration_ms(path: Path, cwd: Path) -> int:
    if not path.is_file():
        raise StudyVideoError("narration_unavailable")
    result = _process(
        [
            "ffprobe",
            "-v",
            "error",
            *_FILE_INPUT,
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path.resolve()),
        ],
        cwd,
    )
    try:
        ms = math.ceil(float(result.stdout.strip()) * 1000)
    except (ValueError, OverflowError):
        raise StudyVideoError("narration_unavailable") from None
    if not 0 < ms <= 90_000:
        raise StudyVideoError("narration_too_long")
    return ms


def _ass_time(milliseconds: int) -> str:
    total, centiseconds = divmod(milliseconds // 10, 100)
    minutes, seconds = divmod(total, 60)
    return f"0:{minutes:02}:{seconds:02}.{centiseconds:02}"


def checked_caption_text(audio_ms: int, captions: tuple[Caption, ...]) -> list[str]:
    if not captions or len(captions) > 150:
        raise StudyVideoError("caption_timing_unavailable")
    previous = 0
    bodies = []
    plain_text = str.maketrans({"\\": "＼", "{": "｛", "}": "｝", "\x00": None})
    for cue in captions:
        if not (
            type(cue.start_ms) is int
            and type(cue.end_ms) is int
            and isinstance(cue.text, str)
            and previous <= cue.start_ms < cue.end_ms <= audio_ms + 100
            and cue.end_ms - cue.start_ms >= 20
            and len(cue.text) <= 120
            and cue.text.strip()
        ):
            raise StudyVideoError("caption_timing_unavailable")
        previous = cue.end_ms
        if cue.start_ms >= audio_ms:
            raise StudyVideoError("caption_timing_unavailable")
        body = " ".join(cue.text.translate(plain_text).split())
        if not body:
            raise StudyVideoError("caption_timing_unavailable")
        bodies.append(body)
    return bodies


def _write_captions(path: Path, duration_ms: int, audio_ms: int, captions: tuple[Caption, ...]):
    events = [f"Dialogue: 0,0:00:00.00,{_ass_time(duration_ms)},Disclosure,,0,0,0,,AI-narrated"]
    for cue, body in zip(captions, checked_caption_text(audio_ms, captions), strict=True):
        events.append(
            f"Dialogue: 0,{_ass_time(cue.start_ms)},{_ass_time(min(cue.end_ms, duration_ms))},"
            f"Narration,,0,0,0,,{body}"
        )
    path.write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding\n"
        "Style: Narration,Noto Sans CJK HK,53,&H00FFFFFF,&H00FFFFFF,&H00151217,&H00151217,"
        "-1,0,0,0,100,100,0,0,3,10,0,2,100,100,168,1\n"
        "Style: Disclosure,Noto Sans CJK HK,26,&H00FFFFFF,&H00FFFFFF,&H00151217,&H00151217,"
        "-1,0,0,0,100,100,0,0,3,7,0,1,55,55,55,1\n\n"
        "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
        + "\n".join(events)
        + "\n",
        encoding="utf-8",
    )


def _compose_scene(panel: Path, background: Path, frames: int, directory: Path, output: Path):
    filters = (
        "[0:v]fps=30,tpad=stop_mode=clone:stop_duration=1,setsar=1[top];"
        "[1:v]fps=30,scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960,"
        "setsar=1[below];[top][below]vstack,ass=captions.ass[video]"
    )
    _process(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-y",
            "-filter_complex_threads",
            "1",
            *_FILE_INPUT,
            "-i",
            str(panel),
            *_FILE_INPUT,
            "-stream_loop",
            "-1",
            "-i",
            str(background.resolve()),
            "-filter_complex",
            filters,
            "-map",
            "[video]",
            "-an",
            "-frames:v",
            str(frames),
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            str(output),
        ],
        directory,
    )


def _merge(
    work: Path, clips: Sequence[Path], narration: Sequence[NarratedScene], frames: Sequence[int]
):
    listing = work / "scenes.ffconcat"
    listing.write_text(
        "ffconcat version 1.0\n" + "".join(f"file {clip.name}\n" for clip in clips),
        encoding="ascii",
    )
    audio_args = []
    audio_filters = []
    for index, (track, count) in enumerate(zip(narration, frames, strict=True)):
        audio_args.extend([*_FILE_INPUT, "-i", str(track.audio.resolve())])
        audio_filters.append(
            f"[{index + 1}:a:0]aresample=48000,aformat=channel_layouts=mono,asetpts=PTS-STARTPTS,"
            f"apad,atrim=end_sample={count * 1600}[voice{index}]"
        )
    joined = "".join(f"[voice{i}]" for i in range(len(audio_filters)))
    audio_filters.append(
        f"{joined}concat=n={len(audio_filters)}:v=0:a=1,loudnorm=I=-16:LRA=11:TP=-1.5,"
        "aresample=48000[audio]"
    )
    output = work / "unsigned.mp4"
    _process(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "1",
            *_FILE_INPUT,
            "-i",
            listing.name,
            *audio_args,
            "-filter_complex",
            ";".join(audio_filters),
            "-map",
            "0:v:0",
            "-map",
            "[audio]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-t",
            f"{sum(frames) / _FPS:.6f}",
            "-map_metadata",
            "-1",
            "-movflags",
            "+faststart",
            str(output),
        ],
        work,
    )
    return output


def render_study_video(
    storyboard: Storyboard,
    narration: Sequence[NarratedScene],
    backgrounds: Sequence[Background],
    destination: Path,
    *,
    sign: Callable[[Path, Path], None],
    progress: Callable[[str, int | None], None] = lambda _stage, _percent: None,
) -> Path:
    """Write the final video only after composition and credential signing succeed."""
    from .study_visuals import VisualRenderError, render_study_scene

    if len(narration) != len(storyboard.scenes):
        raise StudyVideoError("narration_unavailable")
    chosen = select_backgrounds(backgrounds, len(storyboard.scenes))
    target = destination.resolve()
    with tempfile.TemporaryDirectory(prefix="study-", dir=target.parent) as directory:
        work = Path(directory)
        durations = [_audio_duration_ms(track.audio, work) for track in narration]
        frames = [
            max(scene.seconds * _FPS, math.ceil(length * _FPS / 1000))
            for scene, length in zip(storyboard.scenes, durations, strict=True)
        ]
        if sum(frames) > _MAX_FRAMES:
            raise StudyVideoError("narration_too_long")
        panels, clips = [], []
        for index, scene in enumerate(storyboard.scenes):
            progress("animating", index * 100 // len(storyboard.scenes))
            scene_dir = work / f"scene-{index}"
            scene_dir.mkdir()
            _write_captions(
                scene_dir / "captions.ass",
                math.floor(frames[index] * 1000 / _FPS),
                durations[index],
                narration[index].captions,
            )
            try:
                panels.append(render_study_scene(scene, scene_dir, frames[index]))
            except VisualRenderError:
                raise StudyVideoError("animation_failed") from None
        for index, panel in enumerate(panels):
            progress("composing", index * 100 // len(panels))
            clip = work / f"clip-{index}.mp4"
            _compose_scene(panel, chosen[index].file, frames[index], work / f"scene-{index}", clip)
            clips.append(clip)
        video = _merge(work, clips, narration, frames)
        signed = work / "signed.mp4"
        progress("signing", None)
        try:
            sign(video, signed)
        except Exception:  # noqa: BLE001 - SDK failures can carry input paths or private material.
            raise StudyVideoError("signing_failed") from None
        if not signed.is_file() or not signed.stat().st_size:
            raise StudyVideoError("signing_failed")
        signed.replace(target)
    return target


def study_duration_ms(path: Path) -> int:
    result = _process(
        [
            "ffprobe",
            "-v",
            "error",
            *_FILE_INPUT,
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path.resolve()),
        ],
        path.parent,
    )
    try:
        duration = math.ceil(float(result.stdout.strip()) * 1000)
    except (ValueError, OverflowError):
        raise StudyVideoError("composition_failed") from None
    if not 1 <= duration <= 90_000:
        raise StudyVideoError("composition_failed")
    return duration
