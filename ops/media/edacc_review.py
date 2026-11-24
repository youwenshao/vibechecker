"""Screen EdAcc's aligned human references and stage local review clips."""

import argparse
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

DATASET = "edinburghcstr/edacc"
REVISION = "d9ae7bd344f0562b766ec93ee5ce8f2f9568ce66"
HUB = "https://huggingface.co"
VIEWER = "https://datasets-server.huggingface.co"
ARCHIVE = "https://datashare.ed.ac.uk/server/api/core/bitstreams/819f726e-1a65-4b3c-88d2-efdf0a7021ce/content"
ARCHIVE_SIZE = 5_916_732_170
PREFIX_SIZE = 8 * 1024**2
PREFIX_SHA256 = "6f493e252aa05b362f23acecd53fd07315e0b49e99c3969842103ecca6226963"
ANNOTATIONS = {"text", "utt2spk", "segments", "stm", "conv.list"}
COLUMNS = ["speaker", "text", "accent", "raw_accent", "l1"]
ACCENTS = {
    "Chinese": "chinese",
    "Indian English": "indian",
    "Mainstream US English": None,
    "Scottish English": "scottish",
}
PRIVATE = Path("eval/data")
GROUP_WORD_FLOOR = 340
MAX_SHARD_BYTES = 8 * 1024**2
MAX_CLIP_BYTES = 2 * 1024**2
PAGE_SIZE = 100


def byte_range(client, url: str, start: int, stop: int, size: int) -> bytes:
    bounds = f"{start}-{stop - 1}"
    with client.stream(
        "GET",
        url,
        params={"metadata-range": bounds},
        headers={"Range": f"bytes={bounds}", "Accept-Encoding": "identity"},
    ) as response:
        if (
            response.status_code != 206
            or response.headers.get("Content-Range") != f"bytes {bounds}/{size}"
        ):
            raise ValueError("publisher returned an unexpected byte range")
        data = bytearray()
        for block in response.iter_bytes():
            data.extend(block)
            if len(data) > stop - start:
                raise ValueError("publisher response exceeds the requested byte range")
        if len(data) != stop - start:
            raise ValueError("publisher byte range is incomplete")
        return bytes(data)


class Shard(io.RawIOBase):
    def __init__(self, client, url: str, size: int):
        self.client, self.url, self.size = client, url, size
        self.position = self.transferred = 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        position = (0, self.position, self.size)[whence] + offset
        if position < 0:
            raise ValueError("invalid seek")
        self.position = position
        return position

    def read(self, size=-1):
        start = self.position
        stop = self.size if size < 0 else min(self.size, start + size)
        if stop <= start:
            return b""
        if self.transferred + stop - start > MAX_SHARD_BYTES:
            raise ValueError("metadata ranges exceed the per-shard bound")
        data = byte_range(self.client, self.url, start, stop, self.size)
        self.position = stop
        self.transferred += len(data)
        return data


def archive_annotations(prefix: bytes) -> dict[str, str]:
    if sha256(prefix).hexdigest() != PREFIX_SHA256:
        raise ValueError("EdAcc archive prefix differs")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(prefix), mode="r|gz") as archive:
        for member in archive:
            if member.name == "edacc_v1.0/data":
                break
            name = member.name.removeprefix("edacc_v1.0/test/")
            if member.isfile() and name in ANNOTATIONS:
                with archive.extractfile(member) as source:
                    files[name] = source.read().decode("utf8")
    if files.keys() != ANNOTATIONS:
        raise ValueError("original test annotations are incomplete")
    return files


def capture(root: Path):
    from pyarrow import parquet

    if root.exists():
        raise ValueError("EdAcc metadata output already exists")
    root.parent.mkdir(parents=True, exist_ok=True)
    with (
        TemporaryDirectory(dir=root.parent) as scratch,
        httpx.Client(timeout=45, trust_env=False, follow_redirects=True) as client,
    ):
        destination = Path(scratch) / "metadata"
        destination.mkdir()
        prefix = byte_range(client, ARCHIVE, 0, PREFIX_SIZE, ARCHIVE_SIZE)
        archive_annotations(prefix)
        (destination / "publisher-prefix.gz").write_bytes(prefix)
        info = (
            client.get(
                f"{HUB}/api/datasets/{DATASET}/revision/{REVISION}", params={"blobs": "true"}
            )
            .raise_for_status()
            .json()
        )
        shards = [item for item in info["siblings"] if item["rfilename"].endswith(".parquet")]
        if info["sha"] != REVISION or len(shards) != 16:
            raise ValueError("unexpected EdAcc shard catalog")

        def read(item):
            name = item["rfilename"]
            url = f"{HUB}/datasets/{DATASET}/resolve/{REVISION}/{name}"
            with Shard(client, url, item["size"]) as source:
                table = parquet.ParquetFile(source, pre_buffer=False)
                rows = table.read(columns=COLUMNS, use_threads=False).to_pylist()
            target = destination / (Path(name).stem + ".jsonl")
            with target.open("x", encoding="utf8", newline="\n") as output:
                for row in rows:
                    output.write(json.dumps(row, ensure_ascii=False) + "\n")
            return {
                "shard": name,
                "source_sha256": item["lfs"]["sha256"],
                "projection_sha256": file_sha256(target),
                "bytes_transferred": source.transferred,
            }

        with ThreadPoolExecutor(max_workers=4) as workers:
            receipts = list(workers.map(read, shards))
        write_json(destination / "capture.json", {"revision": REVISION, "shards": receipts})
        destination.rename(root)


def metadata(root: Path):
    capture_receipt = json.loads((root / "capture.json").read_bytes())
    combined = defaultdict(list)
    if capture_receipt["revision"] != REVISION or len(capture_receipt["shards"]) != 16:
        raise ValueError("EdAcc projection receipt differs")
    for item in sorted(capture_receipt["shards"], key=lambda row: row["shard"]):
        name = Path(item["shard"]).stem
        source = root / (name + ".jsonl")
        if file_sha256(source) != item["projection_sha256"]:
            raise ValueError("EdAcc metadata projection differs")
        combined[name.split("-", 1)[0]].extend(
            map(json.loads, source.read_text(encoding="utf8").splitlines())
        )
    if {name: len(rows) for name, rows in combined.items()} != {"test": 9289, "validation": 9848}:
        raise ValueError("EdAcc cannot be joined to the original annotation set")
    return combined, capture_receipt


@dataclass(frozen=True)
class Turn:
    index: int
    reference: str
    publisher_reference: str
    speaker: str
    recording: str
    start_ms: int
    end_ms: int
    accent: str
    ignored: bool


def milliseconds(value: str) -> int:
    return int(Decimal(value) * 1000)


def original_turns(files: dict[str, str], rows: list[dict]) -> list[Turn]:
    speakers = dict(line.split() for line in files["utt2spk"].splitlines())
    labels = {}
    for line in files["stm"].splitlines():
        recording, _, speaker, start, end, _, label = line.split(maxsplit=6)
        labels[recording, speaker, milliseconds(start), milliseconds(end)] = label
    spans = {}
    for line in files["segments"].splitlines():
        key, recording, start, end = line.split()
        spans[key] = (recording, milliseconds(start), milliseconds(end))
    turns = []
    originals = files["text"].splitlines()
    for index, (line, row) in enumerate(zip(originals, rows, strict=True)):
        key, text = line.split(maxsplit=1)
        recording, start, end = spans[key]
        speaker = speakers[key]
        if speaker != row["speaker"]:
            raise ValueError("mirror speaker order differs from the publisher")
        label = labels[recording, speaker, start, end]
        turns.append(
            Turn(
                index,
                row["text"],
                text,
                speaker,
                recording,
                start,
                end,
                row["accent"],
                label == "IGNORE_TIME_SEGMENT_IN_SCORING",
            )
        )
    if len(labels) != len(turns) or len(spans) != len(turns) or len(speakers) != len(turns):
        raise ValueError("publisher test annotations do not join one-to-one")
    return turns


def linked_recordings(turns: list[Turn]):
    by_recording = defaultdict(list)
    by_speaker = defaultdict(set)
    for turn in turns:
        by_recording[turn.recording].append(turn)
        by_speaker[turn.speaker].add(turn.recording)
    groups = {}
    group_speakers = defaultdict(set)
    for recording in sorted(by_recording):
        todo = {recording} - groups.keys()
        while todo:
            current = todo.pop()
            groups[current] = recording
            for turn in by_recording[current]:
                group_speakers[recording].add(turn.speaker)
                todo.update(by_speaker[turn.speaker] - groups.keys())
    return by_recording, groups, group_speakers, by_speaker


def screen(root: Path):
    combined, receipt = metadata(root)
    files = archive_annotations((root / "publisher-prefix.gz").read_bytes())
    turns = original_turns(files, combined["test"])
    recordings, groups, speakers, appearances = linked_recordings(turns)
    if len(recordings) != 40 or len(speakers) != 30:
        raise ValueError("publisher test recordings and independent groups differ")
    counts = {accent: Counter() for accent in ACCENTS}
    available = defaultdict(list)
    omissions = Counter()
    for turn in turns:
        if turn.accent not in ACCENTS:
            continue
        group = groups[turn.recording]
        counts[turn.accent][group] += 0
        words = normalized_words(turn.reference)
        if turn.ignored:
            omissions["publisher_excluded"] += 1
        elif len(words) < 4 or not 1500 <= turn.end_ms - turn.start_ms <= 30_000:
            omissions["duration_or_words"] += 1
        elif re.search(r"[<>\[\]]", turn.reference) or re.search(
            r"[<>\[\]]", turn.publisher_reference
        ):
            omissions["transcriber_tags"] += 1
        elif words != normalized_words(turn.publisher_reference):
            omissions["reference_differs"] += 1
        elif any(
            other.speaker != turn.speaker
            and max(other.start_ms, turn.start_ms) < min(other.end_ms, turn.end_ms)
            for other in recordings[turn.recording]
        ):
            omissions["overlapping_other_speaker"] += 1
        else:
            counts[turn.accent][group] += len(words)
            available[turn.accent, group].append((turn, len(words)))

    selected = []
    for accent, by_group in counts.items():
        for group, words in sorted(by_group.items()):
            if words < GROUP_WORD_FLOOR:
                continue
            total = 0
            for turn, count in sorted(available[accent, group], key=lambda item: item[0].index):
                selected.append((turn, group, sorted(speakers[group])))
                total += count
                if total >= GROUP_WORD_FLOOR:
                    break
    mirror_counts = defaultdict(set)
    raw_controls = {}
    split_speakers = {}
    for split, rows in combined.items():
        split_speakers[split] = {row["speaker"] for row in rows}
        for row in rows:
            mirror_counts[row["accent"]].add(row["speaker"].rsplit("-", 1)[0])
            if row["accent"] == "Mainstream US English":
                raw_controls[row["speaker"]] = row["raw_accent"].strip().lower()
    audit = {
        "protocol": "RFC-007",
        "source": DATASET,
        "revision": REVISION,
        "publisher_prefix_sha256": PREFIX_SHA256,
        "metadata_receipt_sha256": file_sha256(root / "capture.json"),
        "metadata_bytes_transferred": sum(x["bytes_transferred"] for x in receipt["shards"]),
        "publisher_test_recordings": len(recordings),
        "publisher_test_connected_groups": len(speakers),
        "publisher_cross_split_speaker_ids": len(
            split_speakers["test"] & split_speakers["validation"]
        ),
        "publisher_test_speakers_in_multiple_recordings": sum(
            len(x) > 1 for x in appearances.values()
        ),
        "publisher_test_rows": len(turns),
        "exact_normalized_mirror_matches": sum(
            normalized_words(t.reference) == normalized_words(t.publisher_reference) for t in turns
        ),
        "raw_control_labels_exact_general_american": sum(
            x in {"general american", "general american english"} for x in raw_controls.values()
        ),
        "screen_exclusions": dict(omissions),
        "accents": {
            accent: {
                "mirror_pair_tags": len(mirror_counts[accent]),
                "publisher_test_connected_groups": len(counts[accent]),
                "groups_with_340_screened_words": sum(
                    w >= GROUP_WORD_FLOOR for w in counts[accent].values()
                ),
                "screened_words": sum(counts[accent].values()),
                "screened_turns": sum(len(available[accent, group]) for group in counts[accent]),
            }
            for accent in ACCENTS
        },
        "planned_review_clips": len(selected),
        "planned_review_seconds": sum(turn.end_ms - turn.start_ms for turn, _, _ in selected)
        / 1000,
    }
    return audit, selected


def viewer_assets(client: httpx.Client, turns: list[Turn]) -> dict[int, str]:
    pages = defaultdict(dict)
    for turn in turns:
        pages[turn.index // PAGE_SIZE][turn.index] = turn

    def read_page(entry):
        page, wanted = entry
        result = (
            client.get(
                f"{VIEWER}/rows",
                params={
                    "dataset": DATASET,
                    "config": "default",
                    "split": "test",
                    "offset": page * PAGE_SIZE,
                    "length": PAGE_SIZE,
                },
            )
            .raise_for_status()
            .json()
        )
        if result["num_rows_total"] != 9289:
            raise ValueError("EdAcc viewer test size differs")
        urls = {}
        for result_row in result["rows"]:
            index = result_row["row_idx"]
            if index not in wanted:
                continue
            turn = wanted[index]
            row = result_row["row"]
            if (row["speaker"], row["text"], row["accent"]) != (
                turn.speaker,
                turn.reference,
                turn.accent,
            ):
                raise ValueError(f"EdAcc viewer row {index} differs from the pinned mirror")
            (audio,) = row["audio"]
            url = httpx.URL(audio["src"])
            if (url.scheme, url.netloc) != ("https", b"datasets-server.huggingface.co"):
                raise ValueError("EdAcc clip URL is outside the dataset viewer")
            urls[index] = str(url)
        if urls.keys() != wanted.keys():
            raise ValueError("EdAcc viewer page is incomplete")
        return urls

    urls = {}
    with ThreadPoolExecutor(max_workers=4) as workers:
        for assets in workers.map(read_page, pages.items()):
            urls.update(assets)
    return urls


def download_clip(client: httpx.Client, url: str, turn: Turn, output: Path) -> dict:
    source = bytearray()
    with client.stream("GET", url) as response:
        response.raise_for_status()
        for block in response.iter_bytes():
            source.extend(block)
            if len(source) > MAX_CLIP_BYTES:
                raise ValueError("EdAcc source clip exceeds the byte bound")
    with wave.open(io.BytesIO(source)) as original:
        if (original.getframerate(), original.getnchannels(), original.getsampwidth()) != (
            32000,
            1,
            2,
        ):
            raise ValueError(f"EdAcc viewer row {turn.index} has an unexpected PCM format")
        original_frames = original.getnframes()
        if abs(original_frames - 32 * (turn.end_ms - turn.start_ms)) > 1:
            raise ValueError(f"EdAcc viewer row {turn.index} has an unexpected duration")
        if len(original.readframes(original_frames)) != 2 * original_frames:
            raise ValueError(f"EdAcc viewer row {turn.index} has incomplete PCM")
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "wav",
            "-i",
            "pipe:0",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            "-fflags",
            "+bitexact",
            str(output),
        ],
        input=source,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=30,
    )
    with wave.open(str(output)) as converted:
        frames = converted.getnframes()
        if (converted.getframerate(), converted.getnchannels(), converted.getsampwidth()) != (
            16000,
            1,
            2,
        ):
            raise ValueError("unexpected staged PCM format")
        if abs(2 * frames - original_frames) > 1:
            raise ValueError("staged PCM differs in duration")
    return {
        "source_audio_sha256": sha256(source).hexdigest(),
        "source_audio_bytes": len(source),
        "audio_sha256": file_sha256(output),
        "seconds": frames / 16_000,
    }


def stage(root: Path, output: Path) -> dict:
    audit, selected = screen(root)
    if output.exists():
        raise ValueError("EdAcc review output already exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    with (
        TemporaryDirectory(dir=output.parent) as scratch,
        httpx.Client(
            timeout=60, trust_env=False, transport=httpx.HTTPTransport(retries=2)
        ) as client,
    ):
        urls = viewer_assets(client, [turn for turn, _, _ in selected])
        destination = Path(scratch) / "review"
        audio_dir = destination / "audio"
        audio_dir.mkdir(parents=True)

        def write_clip(item):
            turn, group, speakers = item
            clip = audio_dir / f"edacc-test-{turn.index:05d}.wav"
            return {
                "id": clip.stem,
                "audio": clip.relative_to(destination).as_posix(),
                **download_clip(client, urls[turn.index], turn, clip),
                "publisher_accent": turn.accent,
                "candidate_accent": ACCENTS[turn.accent],
                "publisher_recording": turn.recording,
                "publisher_group": group,
                "speaker": turn.speaker,
                "linked_speakers": speakers,
                "source_start_ms": turn.start_ms,
                "source_end_ms": turn.end_ms,
                "publisher_reference": turn.publisher_reference,
                "verbatim_reference": None,
                "reviewer": None,
                "allowed_hosted": [],
            }

        with ThreadPoolExecutor(max_workers=8) as workers:
            rows = list(workers.map(write_clip, selected))
        write_json(
            destination / "review.json",
            {
                "source": DATASET,
                "source_revision": REVISION,
                "publisher_prefix_sha256": PREFIX_SHA256,
                "metadata_receipt_sha256": audit["metadata_receipt_sha256"],
                "review_status": "pending",
                "rows": rows,
            },
        )
        destination.rename(output)
    return {
        **audit,
        "staged_clips": len(rows),
        "staged_independent_groups": len({row["publisher_group"] for row in rows}),
        "staged_seconds": round(sum(row["seconds"] for row in rows), 3),
        "staged_reference_words": sum(
            len(normalized_words(turn.publisher_reference)) for turn, _, _ in selected
        ),
        "viewer_clip_bytes_transferred": sum(row["source_audio_bytes"] for row in rows),
        "review_manifest_sha256": file_sha256(output / "review.json"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("capture", help="capture pinned publisher and mirror metadata")
    commands.add_parser("screen", help="summarize the local candidate groups")
    commands.add_parser("stage", help="fetch and stage the screened review clips").add_argument(
        "output", type=Path
    )
    args = parser.parse_args()
    paths = (args.metadata, args.output) if args.command == "stage" else (args.metadata,)
    if any(not path.resolve().is_relative_to(PRIVATE.resolve()) for path in paths):
        parser.error("EdAcc data belongs under ignored eval/data")
    try:
        if args.command == "capture":
            capture(args.metadata)
        else:
            result = (
                stage(args.metadata, args.output)
                if args.command == "stage"
                else screen(args.metadata)[0]
            )
            print(json.dumps(result, indent=2))
    except (httpx.HTTPError, OSError, subprocess.SubprocessError, wave.Error, tarfile.TarError):
        parser.exit(2, "EdAcc intake could not read or stage its source files.\n")
    except ValueError as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
