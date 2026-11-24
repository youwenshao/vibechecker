"""Prepare an offline human review packet for the pinned two-hour NIST upload."""

import argparse
import json
import wave
from pathlib import Path

from vibechecker_eval.registry import sha256
from vibechecker_media.text import normalized_words

from ops.media.long_review_packet import (
    PROMPT_BAND_MS,
    WINDOW_MS,
    bind_packet,
    read_review,
    write_packet,
)
from ops.media.nist_lecture_review import CAPTIONS_SHA256, PAGE, SAMPLE_RATE, VIDEO_SHA256

WINDOWS = {"first": ("First 15 minutes", 0), "upload_last": ("Last 15 minutes", 6_300_000)}


def prepare_window(source: Path, manifest: dict, name: str) -> tuple[Path, dict]:
    title, offset_ms = WINDOWS[name]
    row = manifest["windows"][name]
    wav = (source / row["wav"]).resolve()
    if not wav.is_relative_to(source) or sha256(wav) != row["sha256"]:
        raise ValueError("window checksum does not match")
    with wave.open(str(wav), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (
            1,
            2,
            SAMPLE_RATE,
        ):
            raise ValueError("unexpected review audio format")
        frames = audio.getnframes()
    expected_start = offset_ms * SAMPLE_RATE // 1000
    if (
        frames != WINDOW_MS * SAMPLE_RATE // 1000
        or row["start_sample"] != expected_start
        or row["end_sample_exclusive"] != expected_start + frames
    ):
        raise ValueError("review window is not aligned to the two-hour upload")

    cues = [cue for cue in row["caption_cues"] if not cue["crosses_boundary"]]
    prompts = []
    for band in range(0, WINDOW_MS, PROMPT_BAND_MS):
        start, end = offset_ms + band, offset_ms + band + PROMPT_BAND_MS
        candidates = sorted(
            (cue for cue in cues if start <= cue["start_ms"] < cue["end_ms"] <= end),
            key=lambda cue: abs(cue["start_ms"] + cue["end_ms"] - start - end),
        )
        for cue in candidates:
            words = normalized_words(cue["publisher_text"])
            if len(words) < 4:
                continue
            unique = [i for i, word in enumerate(words) if words.count(word) == 1]
            if not unique:
                continue
            word = words[min(unique, key=lambda i: abs(i - len(words) // 2))]
            prompts.append(
                {
                    "id": f"{name}-{band // PROMPT_BAND_MS + 1:02}",
                    "word": word,
                    "cue_start_ms": cue["start_ms"] - offset_ms,
                    "cue_end_ms": cue["end_ms"] - offset_ms,
                }
            )
            break
    return wav, {
        "id": name,
        "title": title,
        "wav": wav.name,
        "sha256": row["sha256"],
        "source_start_ms": offset_ms,
        "draft": "\n".join(cue["publisher_text"] for cue in cues),
        "prompts": prompts,
    }


def packet_data(source: Path) -> tuple[list[tuple[Path, dict]], dict]:
    manifest_file = source / "review.json"
    manifest = json.loads(manifest_file.read_bytes())
    upload = (source / "lecture-first-two-hours.ogg").resolve()
    if (
        manifest["source_mp4_sha256"] != VIDEO_SHA256
        or manifest["ordered_caption_fragment_hash_sha256"] != CAPTIONS_SHA256
        or manifest["upload_verified_duration_ms"] != 7_200_000
        or not upload.is_relative_to(source)
        or sha256(upload) != manifest["upload_sha256"]
    ):
        raise ValueError("packet requires the pinned NIST upload and captions")
    prepared = [prepare_window(source, manifest, name) for name in WINDOWS]
    data = {
        "source": PAGE,
        "upload_sha256": manifest["upload_sha256"],
        "source_manifest_sha256": sha256(manifest_file),
        "windows": [window for _, window in prepared],
    }
    return prepared, bind_packet(data)


def stage_packet(source: Path, output: Path) -> dict:
    prepared, data = packet_data(source)
    return write_packet(prepared, data, output)


def collect_review(source: Path, review_file: Path, output: Path) -> dict:
    _, data = packet_data(source)
    reviewer, references, anchors = read_review(data, review_file)

    result = {
        "packet_sha256": data["packet_sha256"],
        "upload_sha256": data["upload_sha256"],
        "reviewer": reviewer,
        "first_reference": references["first"],
        "last_reference": references["upload_last"],
        "anchors": anchors,
    }
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return {
        "packet_sha256": data["packet_sha256"],
        "windows": len(references),
        "anchors": len(anchors),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--review", type=Path, help="Check a downloaded review and export labels")
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    root = Path("eval/data").resolve()
    paths = [source, output] if args.review is None else [source, output, args.review.resolve()]
    if any(not path.is_relative_to(root) for path in paths):
        parser.error("source and review files must be under ignored eval/data")
    try:
        summary = (
            stage_packet(source, output)
            if args.review is None
            else collect_review(source, args.review.resolve(), output)
        )
        print(json.dumps(summary, indent=2))
    except (AttributeError, OSError, KeyError, TypeError, ValueError, wave.Error):
        parser.exit(1, "The NIST packet or completed review did not validate.\n")


if __name__ == "__main__":
    main()
