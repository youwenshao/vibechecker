"""Prepare an offline review of a pinned NPTEL recording and its publisher transcript."""

import argparse
import json
import re
import subprocess
import wave
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from vibechecker_eval.registry import sha256
from vibechecker_media.text import normalized_words

from ops.media.long_review_packet import (
    PROMPT_BAND_MS,
    WINDOW_MS,
    bind_packet,
    read_review,
    write_packet,
)

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "eval/asr/nptel-review-source.json"
SAMPLE_RATE = 16_000
WINDOW_FRAMES = WINDOW_MS * SAMPLE_RATE // 1000
SLIDE = re.compile(r"\(Refer Slide Time:\s*([0-9]+):([0-5][0-9])\)")


def publisher_draft(pdf: Path, duration_ms: int) -> list[tuple[int, int, str]]:
    from pypdf import PdfReader

    pages = []
    for index, page in enumerate(PdfReader(pdf).pages, start=1):
        lines = page.extract_text().strip().splitlines()
        if lines[-1].strip() != str(index):
            raise ValueError("unexpected transcript pagination")
        pages.append(" ".join(lines[6:-1] if index == 1 else lines[:-1]))
    sections = SLIDE.split(re.sub(r"\s+", " ", " ".join(pages)))
    starts = [0]
    texts = [sections[0].strip()]
    for minutes, seconds, text in zip(sections[1::3], sections[2::3], sections[3::3], strict=True):
        starts.append((int(minutes) * 60 + int(seconds)) * 1000)
        texts.append(text.strip())
    if len(starts) < 2 or not all(
        left < right for left, right in zip(starts, starts[1:] + [duration_ms], strict=True)
    ):
        raise ValueError("publisher slide markers must increase within the decoded recording")
    return list(zip(starts, starts[1:] + [duration_ms], texts, strict=True))


def draft_window(sections: list[tuple[int, int, str]], start_ms: int) -> tuple[str, list[dict]]:
    end_ms = start_ms + WINDOW_MS
    draft, prompts = [], []
    for left, right, text in sections:
        if left >= end_ms or right <= start_ms:
            continue
        draft.append(text)
        if left == 0 or not (start_ms <= left < right <= end_ms):
            continue
        words = normalized_words(text)
        counts = Counter(words)
        cue = max(
            (word for word in words[:25] if len(word) >= 6 and counts[word] == 1),
            key=len,
            default="",
        )
        if cue:
            prompts.append(
                {
                    "id": f"slide-{left}",
                    "word": cue,
                    "cue_start_ms": max(0, left - start_ms - 3_000),
                    "cue_end_ms": min(right, left + PROMPT_BAND_MS) - start_ms,
                }
            )
    if not draft or not prompts:
        raise ValueError("both windows need publisher draft text and slide-based prompts")
    return "\n\n".join(draft), prompts


def prepare(source: Path, scratch: Path) -> tuple[list[tuple[Path, dict]], dict, dict]:
    config = json.loads(SOURCE.read_bytes())
    assets = {}
    for role in ("recording", "transcript"):
        entry = config[role]
        path = source / entry["filename"]
        if path.stat().st_size != entry["bytes"] or sha256(path) != entry["sha256"]:
            raise ValueError("NPTEL input differs from the pinned publisher file")
        assets[role] = path

    decoded = scratch / "lecture.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(assets["recording"]),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-c:a",
            "pcm_s16le",
            str(decoded),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=180,
    )
    prepared, window_checks = [], {}
    with wave.open(str(decoded), "rb") as audio:
        frames = audio.getnframes()
        seconds = frames / SAMPLE_RATE
        if (
            frames < 2 * WINDOW_FRAMES
            or abs(seconds - config["recording"]["published_audio_seconds"]) > 1
        ):
            raise ValueError("unexpected NPTEL recording length")
        sections = publisher_draft(assets["transcript"], frames * 1000 // SAMPLE_RATE)
        for name, first in (("first", 0), ("last", frames - WINDOW_FRAMES)):
            offset_ms = first * 1000 // SAMPLE_RATE
            draft, prompts = draft_window(sections, offset_ms)
            path = scratch / f"{name}-15m.wav"
            audio.setpos(first)
            samples = audio.readframes(WINDOW_FRAMES)
            if len(samples) != WINDOW_FRAMES * 2:
                raise ValueError("incomplete PCM window")
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, SAMPLE_RATE, WINDOW_FRAMES, "NONE", "not compressed"))
                wav.writeframes(samples)
            checksum = sha256(path)
            prepared.append(
                (
                    path,
                    {
                        "id": name,
                        "title": f"{name.capitalize()} 15 minutes",
                        "wav": path.name,
                        "sha256": checksum,
                        "source_start_ms": offset_ms,
                        "draft": draft,
                        "prompts": prompts,
                    },
                )
            )
            window_checks[name] = {
                "start_sample": first,
                "end_sample_exclusive": first + WINDOW_FRAMES,
                "audio_sha256": checksum,
                "draft_words": len(normalized_words(draft)),
                "prompts": len(prompts),
            }

    recording_id = f"{config['course_id']}-{config['lesson_id']}"
    data = bind_packet(
        {
            "title": f"NPTEL {config['title']} reference review",
            "source": config["course_url"],
            "recording_id": recording_id,
            "recording_sha256": config["recording"]["sha256"],
            "source_manifest_sha256": sha256(SOURCE),
            "review_filename": f"nptel-{recording_id}-review.json",
            "use_search_bands": True,
            "draft_help": "Listen to each full window and correct the publisher transcript. "
            "The draft includes whole slide sections that overlap the cut. "
            "Trim words outside the audio and transcribe everything audible within it.",
            "windows": [window for _, window in prepared],
        }
    )
    return (
        prepared,
        data,
        {
            "recording_id": recording_id,
            "recording_sha256": config["recording"]["sha256"],
            "transcript_sha256": config["transcript"]["sha256"],
            "decoded_frames": frames,
            "decoded_seconds": seconds,
            "publisher_slide_markers": len(sections) - 1,
            "window_checks": window_checks,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    private = (ROOT / "eval/data").resolve()
    source, output = args.source.resolve(), args.output.resolve()
    review = args.review.resolve() if args.review else None
    if not all(path.is_relative_to(private) for path in (source, output, review or source)):
        parser.error("source and review files belong under ignored eval/data")
    try:
        with TemporaryDirectory(dir=output.parent) as scratch:
            prepared, data, stats = prepare(source, Path(scratch))
            if review is None:
                print(json.dumps({**write_packet(prepared, data, output), **stats}, indent=2))
                return
            reviewer, references, anchors = read_review(data, review)
            result = {
                "packet_sha256": data["packet_sha256"],
                "recording_id": stats["recording_id"],
                "recording_sha256": stats["recording_sha256"],
                "reviewer": reviewer,
                "first_reference": references["first"],
                "last_reference": references["last"],
                "anchors": anchors,
            }
            with output.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            print(json.dumps({"windows": len(references), "anchors": len(anchors)}))
    except (
        AttributeError,
        IndexError,
        KeyError,
        OSError,
        TypeError,
        ValueError,
        wave.Error,
        subprocess.SubprocessError,
    ):
        parser.exit(1, "The NPTEL inputs or saved review did not validate.\n")


if __name__ == "__main__":
    main()
