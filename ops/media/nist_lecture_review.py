"""Stage the published NIST Handbook 133 recording for verbatim reference review."""

import argparse
import json
import re
import subprocess
import wave
from hashlib import sha256 as hash_bytes
from html import unescape
from pathlib import Path

from vibechecker_eval.registry import sha256
from vibechecker_media.audio import AudioError, verify_lecture
from vibechecker_media.text import normalized_words

PAGE = "https://www.nist.gov/video/overview-nist-handbook-133-checking-net-contents-packaged-goods"
ENTRY = "https://cdnsecakmi.kaltura.com/p/684682/sp/68468200/playManifest/entryId/1_ld94m7t8"
VIDEO_SHA256 = "2e417e99edcc5614f04bc19cd9aecd217b91194be6bbea231870c93ef23ca6e0"
CAPTIONS_SHA256 = "1857cd7cbfe587893b3c2a6ec6500d33d77bd5b60262f7a9192de0fb5813c117"
SAMPLE_RATE = 16_000
WINDOW_FRAMES = 900 * SAMPLE_RATE
UPLOAD_SECONDS = 7200
CUE_TIME = re.compile(r"(\d{2}:\d{2}:\d{2}\.\d{3}) --> (\d{2}:\d{2}:\d{2}\.\d{3})(?: .*)?")


def milliseconds(timecode: str) -> int:
    hours, minutes, seconds, millis = map(int, re.split("[:.]", timecode))
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis


def publisher_captions(source: Path) -> list[tuple[int, int, str]]:
    fragments = [source / f"caption-{index:03}.vtt" for index in range(26)]
    digest = hash_bytes(b"".join(bytes.fromhex(sha256(path)) for path in fragments)).hexdigest()
    if digest != CAPTIONS_SHA256:
        raise ValueError("publisher caption fragments changed")
    cues = set()
    for path in fragments:
        header, *blocks = re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip())
        if header != "WEBVTT":
            raise ValueError("expected an absolute publisher timeline")
        for block in blocks:
            first, *lines = block.splitlines()
            timing = CUE_TIME.fullmatch(first)
            if timing is None or not lines:
                raise ValueError("unexpected publisher caption fragment")
            start, end = map(milliseconds, timing.groups())
            text = unescape(re.sub(r"<[^>]+>", "", " ".join(lines)))
            if not 0 <= start < end:
                raise ValueError("invalid publisher caption interval")
            cues.add((start, end, text))
    return sorted(cues)


def ffmpeg(*arguments: str) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-protocol_whitelist",
            "file,pipe",
            *arguments,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=180,
    )


def stage_window(waveform, windows: Path, name: str, start: int, cues):
    end = start + WINDOW_FRAMES
    path = windows / f"{name}-15-minutes.wav"
    waveform.setpos(start)
    data = waveform.readframes(WINDOW_FRAMES)
    if len(data) != 2 * WINDOW_FRAMES:
        raise ValueError("incomplete waveform window")
    with wave.open(str(path), "wb") as excerpt:
        excerpt.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        excerpt.writeframes(data)
    samples_per_ms = SAMPLE_RATE // 1000
    found = [
        {
            "start_ms": cue_start,
            "end_ms": cue_end,
            "publisher_text": caption,
            "crosses_boundary": cue_start * samples_per_ms < start
            or cue_end * samples_per_ms > end,
        }
        for cue_start, cue_end, caption in cues
        if cue_start * samples_per_ms < end and cue_end * samples_per_ms > start
    ]
    return {
        "wav": path.name,
        "sha256": sha256(path),
        "start_sample": start,
        "end_sample_exclusive": end,
        "caption_cues": found,
    }


def stage(source: Path, output: Path) -> dict:
    video = source / "nist-handbook-133-360p.mp4"
    if sha256(video) != VIDEO_SHA256:
        raise ValueError("publisher MP4 changed")
    cues = publisher_captions(source)
    output.mkdir(parents=True, exist_ok=False)
    pcm = output / "lecture-16khz.wav"
    opus = output / "lecture-first-two-hours.ogg"
    ffmpeg(
        "-i",
        str(video),
        "-map",
        "0:a:0",
        "-map_metadata",
        "-1",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        "-fflags",
        "+bitexact",
        str(pcm),
    )
    ffmpeg(
        "-i",
        str(pcm),
        "-t",
        str(UPLOAD_SECONDS),
        "-c:a",
        "libopus",
        "-b:a",
        "24000",
        "-map_metadata",
        "-1",
        "-fflags",
        "+bitexact",
        "-flags:a",
        "+bitexact",
        str(opus),
    )
    with opus.open("rb") as upload:
        verified_ms = verify_lecture(upload, UPLOAD_SECONDS, lambda: None)
    upload_frames = UPLOAD_SECONDS * SAMPLE_RATE
    with wave.open(str(pcm), "rb") as waveform:
        frames = waveform.getnframes()
        if (
            (waveform.getnchannels(), waveform.getsampwidth(), waveform.getframerate())
            != (1, 2, SAMPLE_RATE)
            or frames < upload_frames
            or verified_ms != UPLOAD_SECONDS * 1000
        ):
            raise ValueError("expected at least two hours of verified mono audio")
        if not cues or max(end for _, end, _ in cues) * (SAMPLE_RATE // 1000) > frames:
            raise ValueError("publisher captions exceed the decoded audio timeline")
        windows = {
            "first": stage_window(waveform, output, "first", 0, cues),
            "last": stage_window(waveform, output, "last", frames - WINDOW_FRAMES, cues),
            "upload_last": stage_window(
                waveform, output, "upload-last", upload_frames - WINDOW_FRAMES, cues
            ),
        }
    common = {
        "source_page": PAGE,
        "source_mp4": f"{ENTRY}/format/url/protocol/https/flavorParamId/487041/video.mp4",
        "source_mp4_sha256": VIDEO_SHA256,
        "source_hls": f"{ENTRY}/format/applehttp/protocol/https/a.m3u8",
        "caption_fragment_count": 26,
        "ordered_caption_fragment_hash_sha256": CAPTIONS_SHA256,
        "full_audio_frames_16khz": frames,
        "full_audio_seconds": frames / SAMPLE_RATE,
        "full_audio_sha256": sha256(pcm),
        "upload_sha256": sha256(opus),
        "upload_verified_duration_ms": verified_ms,
        "caption_cues": len(cues),
        "publisher_caption_words": sum(len(normalized_words(caption)) for _, _, caption in cues),
        "human_verified": False,
        "hosted_provider_requests": 0,
    }
    (output / "review.json").write_text(
        json.dumps({**common, "windows": windows}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    summaries = {}
    for name, window in windows.items():
        rows = window.pop("caption_cues")
        summaries[name] = {
            **window,
            "complete_cues": sum(not row["crosses_boundary"] for row in rows),
            "boundary_cues": sum(row["crosses_boundary"] for row in rows),
            "complete_cue_words": sum(
                len(normalized_words(row["publisher_text"]))
                for row in rows
                if not row["crosses_boundary"]
            ),
        }
    return {**common, "windows": summaries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    root = Path("eval/data").resolve()
    if not all(path.is_relative_to(root) for path in (source, output)):
        parser.error("source files and review bundles belong under ignored eval/data")
    try:
        print(json.dumps(stage(source, output), indent=2))
    except (AudioError, OSError, ValueError, subprocess.SubprocessError, wave.Error):
        parser.exit(2, "Could not stage the pinned publisher recording and captions.\n")


if __name__ == "__main__":
    main()
