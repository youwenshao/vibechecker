"""Join pinned TIE Shorts metadata to the NPTEL2020 Pure Set for local review."""

import argparse
import csv
import io
import json
import re
import subprocess
import tarfile
import wave
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from vibechecker_eval.registry import sha256 as file_sha256
from vibechecker_eval.tts_dev import write_json
from vibechecker_media.text import normalized_words

DATASET = "raianand/TIE_shorts"
REVISION = "28c53e285feae86f4ba25d8aaeca4fd0c709784c"
HUB = "https://huggingface.co"
RELEASE = f"{HUB}/datasets/{DATASET}/resolve/{REVISION}"
METADATA_BYTES = 6_373_015
METADATA_SHA256 = "432639d2731ed9136bde2a147f01dc20bfaf9bdd77f71fd047ebd3c8ea0f2e87"
CARD_SHA256 = "bbb5fc780d0102147ee55b867d839e21a4f5546013dd68f0cebc0f05ff3eb446"
PURE_SET_SHA256 = "cad8b68cce78adb4af2b432a2112d43c4c4425b0762564db20a03c3263bc051e"
HISTORICAL_LICENSE = "Creative Commons Attribution license (reuse allowed)"
PRIVATE = Path("eval/data")
PCM_RATE = 16_000
DURATION_TOLERANCE_MS = 100


@dataclass(frozen=True)
class Clip:
    video: str
    speaker: str
    publisher_split: str
    reference: str
    start: str
    end: str
    metadata_seconds: Decimal

    @property
    def source_path(self):
        return f"audio/{self.video}.mp3"


def read_bounded(client: httpx.Client, url: str, size: int) -> bytes:
    content = bytearray()
    with client.stream("GET", url) as response:
        response.raise_for_status()
        for block in response.iter_bytes():
            content.extend(block)
            if len(content) > size:
                raise ValueError("TIE download exceeds its published size")
    if len(content) != size:
        raise ValueError("TIE download is incomplete")
    return bytes(content)


def publisher_metadata(client: httpx.Client):
    metadata = read_bounded(client, f"{RELEASE}/Metadata.csv", METADATA_BYTES)
    if sha256(metadata).hexdigest() != METADATA_SHA256:
        raise ValueError("unexpected TIE metadata checksum")
    card = read_bounded(client, f"{RELEASE}/README.md", 9059)
    if sha256(card).hexdigest() != CARD_SHA256:
        raise ValueError("unexpected TIE source card checksum")
    clips = []
    for row in csv.DictReader(io.StringIO(metadata.decode("utf-8-sig"))):
        clip = Clip(
            video=row["ID"],
            speaker=row["Speaker ID"],
            publisher_split=row["split"],
            reference=row["Transcript"],
            start=row["Start Time"],
            end=row["End Time"],
            metadata_seconds=Decimal(row["Speech Duration (seconds)"]),
        )
        if (
            not re.fullmatch(r"[\w-]{11}", clip.video, re.ASCII)
            or not re.fullmatch(r"\d+", clip.speaker, re.ASCII)
            or row["audio_path"] != clip.source_path
            or clip.publisher_split not in {"train", "test", "validate"}
        ):
            raise ValueError("unexpected TIE video, audio, speaker or split identifier")
        clips.append(clip)
    if len({clip.video for clip in clips}) != len(clips):
        raise ValueError("TIE metadata repeats a video identifier")

    release = (
        client.get(f"{HUB}/api/datasets/{DATASET}/revision/{REVISION}", params={"blobs": "true"})
        .raise_for_status()
        .json()
    )
    if release["sha"] != REVISION:
        raise ValueError("TIE audio catalog revision differs")
    lfs_objects = {
        item["rfilename"]: item["lfs"]
        for item in release["siblings"]
        if item["rfilename"].startswith("audio/") and "lfs" in item
    }
    return clips, lfs_objects, release["cardData"]["license"]


def pure_set_videos(path: Path):
    if file_sha256(path) != PURE_SET_SHA256:
        raise ValueError("unexpected NPTEL2020 Pure Set archive checksum")
    videos = set()
    credited = set()
    with tarfile.open(path, mode="r|gz") as archive:
        for entry in archive:
            if entry.isfile() and entry.name.endswith(".json"):
                with archive.extractfile(entry) as metadata:
                    video = json.load(metadata)["metadata"]
                videos.add(video["id"])
                if video["license"] == HISTORICAL_LICENSE:
                    credited.add(video["id"])
    return videos, credited


def summarize(clips, lfs_objects, source_tag, videos, credited):
    split_count = Counter(clip.publisher_split for clip in clips)
    split_speakers = defaultdict(set)
    eligible_words = Counter()
    linked = defaultdict(set)
    word_counts = {}
    eligible = []
    for clip in clips:
        split_speakers[clip.publisher_split].add(clip.speaker)
        words = len(normalized_words(clip.reference))
        word_counts[clip.video] = words
        if item := lfs_objects.get(clip.source_path):
            linked[item["sha256"]].add(clip.speaker)
            if Decimal("1.5") <= clip.metadata_seconds <= 30 and words >= 4:
                eligible_words[clip.speaker] += words
                eligible.append(clip)
    candidates = [clip for clip in eligible if clip.video in credited]
    covered_speakers = Counter()
    for clip in candidates:
        covered_speakers[clip.speaker] += word_counts[clip.video]
    audit = {
        "source": DATASET,
        "revision": REVISION,
        "metadata_bytes": METADATA_BYTES,
        "metadata_sha256": METADATA_SHA256,
        "pure_set_archive_sha256": PURE_SET_SHA256,
        "hub_license_tag": source_tag,
        "dataset_card_sha256": CARD_SHA256,
        "dataset_card_license_text": "CC BY-SA 2.0",
        "publisher_clips": len(clips),
        "publisher_speakers": len({clip.speaker for clip in clips}),
        "publisher_reference_words": sum(word_counts.values()),
        "publisher_clip_rows_over_30_seconds": sum(clip.metadata_seconds > 30 for clip in clips),
        "publisher_splits": {
            split: {"clips": split_count[split], "speaker_ids": len(speakers)}
            for split, speakers in split_speakers.items()
        },
        "publisher_test_speakers_in_train": len(split_speakers["test"] & split_speakers["train"]),
        "publisher_validation_speakers_in_train": len(
            split_speakers["validate"] & split_speakers["train"]
        ),
        "publisher_clip_rows_missing_lfs_sha256": sum(
            c.source_path not in lfs_objects for c in clips
        ),
        "lfs_digests_linking_multiple_speakers": sum(
            len(speakers) > 1 for speakers in linked.values()
        ),
        "eligible_metadata_speakers_with_340_words": sum(
            words >= 340 for words in eligible_words.values()
        ),
        "same_video_as_pure_set": sum(c.video in videos for c in clips),
        "same_video_as_historical_attribution_label": sum(c.video in credited for c in clips),
        "review_candidate_clips": len(candidates),
        "review_candidate_speakers": len(covered_speakers),
        "review_candidate_speakers_with_340_words": sum(
            words >= 340 for words in covered_speakers.values()
        ),
        "review_candidate_reference_words": sum(covered_speakers.values()),
        "review_candidate_metadata_seconds": float(sum(c.metadata_seconds for c in candidates)),
    }
    return audit, candidates


def stage_clip(client, clip: Clip, item: dict, output: Path):
    size = item["size"]
    if not 0 < size <= 1024**2:
        raise ValueError("TIE source clip exceeds the retrieval bound")
    source = read_bounded(client, f"{RELEASE}/{clip.source_path}", size)
    if sha256(source).hexdigest() != item["sha256"]:
        raise ValueError("TIE audio checksum differs from the pinned catalog")
    pcm = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "mp3",
            "-i",
            "pipe:0",
            "-ac",
            "1",
            "-ar",
            str(PCM_RATE),
            "-c:a",
            "pcm_s16le",
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=source,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=30,
    ).stdout
    if not pcm or len(pcm) % 2:
        raise ValueError("TIE clip did not decode to whole PCM frames")
    duration_ms = Decimal(len(pcm) * 1000) / (2 * PCM_RATE)
    delta_ms = abs(duration_ms - 1000 * clip.metadata_seconds)
    if delta_ms > DURATION_TOLERANCE_MS:
        return None

    name = f"tie-{sha256(clip.video.encode()).hexdigest()[:16]}.wav"
    target = output / "audio" / name
    with wave.open(str(target), "wb") as wav:
        wav.setparams((1, 2, PCM_RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return {
        "id": target.stem,
        "source_video_id": clip.video,
        "publisher_speaker_id": clip.speaker,
        "source_start": clip.start,
        "source_end": clip.end,
        "audio": target.relative_to(output).as_posix(),
        "audio_sha256": file_sha256(target),
        "source_audio_sha256": item["sha256"],
        "source_audio_bytes": size,
        "seconds": float(duration_ms / 1000),
        "absolute_duration_delta_ms": float(delta_ms),
        "historical_video_license_label": HISTORICAL_LICENSE,
        "publisher_reference": clip.reference,
        "verbatim_reference": None,
        "reviewer": None,
        "allowed_hosted": [],
    }


def intake(pure_set: Path, output: Path | None) -> dict:
    videos, credited = pure_set_videos(pure_set)
    with httpx.Client(timeout=45, trust_env=False, follow_redirects=True) as client:
        clips, catalog, source_tag = publisher_metadata(client)
        audit, candidates = summarize(clips, catalog, source_tag, videos, credited)
        if output is None:
            return audit
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output.parent) as scratch:
            destination = Path(scratch) / "review"
            (destination / "audio").mkdir(parents=True)

            def fetch(clip):
                return stage_clip(client, clip, catalog[clip.source_path], destination)

            with ThreadPoolExecutor(max_workers=8) as workers:
                staged = list(workers.map(fetch, candidates))
            rows = [row for row in staged if row is not None]
            if not rows:
                raise ValueError("no TIE clip matched its expected duration")
            write_json(
                destination / "review.json",
                {
                    "source": DATASET,
                    "source_revision": REVISION,
                    "metadata_sha256": METADATA_SHA256,
                    "pure_set_archive_sha256": PURE_SET_SHA256,
                    "review_status": "pending",
                    "rows": rows,
                },
            )
            destination.rename(output)

    return {
        **audit,
        "staged_clips": len(rows),
        "staged_speaker_ids": len({row["publisher_speaker_id"] for row in rows}),
        "staged_reference_words": sum(
            len(normalized_words(row["publisher_reference"])) for row in rows
        ),
        "staged_seconds": round(sum(row["seconds"] for row in rows), 3),
        "staged_source_audio_bytes": sum(row["source_audio_bytes"] for row in rows),
        "max_staged_duration_delta_ms": max(row["absolute_duration_delta_ms"] for row in rows),
        "excluded_duration_mismatch": len(candidates) - len(rows),
        "review_manifest_sha256": file_sha256(output / "review.json"),
        "reviewed_clips": 0,
        "frozen_split_assignments": 0,
        "recognition_runs": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pure_set", type=Path)
    parser.add_argument(
        "--output", type=Path, help="Stage the indicated clips under ignored eval/data"
    )
    args = parser.parse_args()
    if args.output is not None and (
        not args.output.resolve().is_relative_to(PRIVATE.resolve()) or args.output.exists()
    ):
        parser.error("review output must be a new directory under ignored eval/data")
    try:
        print(json.dumps(intake(args.pure_set, args.output), indent=2))
    except (httpx.HTTPError, OSError, tarfile.TarError, ValueError, subprocess.SubprocessError):
        parser.exit(2, "TIE Shorts intake could not verify or stage its source files.\n")


if __name__ == "__main__":
    main()
