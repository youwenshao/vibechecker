"""Stage Scottish VCTK 0.92 audio for local verbatim reference review."""

import argparse
import io
import json
import random
import subprocess
import wave
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZipInfo

import httpx
from vibechecker_eval.asr_data import SEED
from vibechecker_eval.registry import sha256 as file_sha256
from vibechecker_media.text import normalized_words

ARCHIVE = "https://datashare.ed.ac.uk/server/api/core/bitstreams/535f4286-e54c-4038-838c-a02285e32cb2/content"
ARCHIVE_SIZE = 11747302977
TAIL_START = ARCHIVE_SIZE - 24 * 1024 * 1024
TAIL_SHA256 = "1a9a8294342c5c3999589a45488db0fadd4d0c1e6f44f7aaa9287db58858c5bf"
METADATA_SHA256 = "ee6447edab776828e0c2e726c04a4965c4602c32047b14fac2f5294d18728eee"
BLOCK_SIZE = 4 * 1024 * 1024
WORDS_PER_SPEAKER = 320
COMMON_PROMPT_MIN_SPEAKERS = 15
PRIVATE = Path("eval/data")


class PublisherArchive(io.RawIOBase):
    """Read the ZIP with bounded, locally cached publisher ranges."""

    def __init__(self, client: httpx.Client, cache: Path):
        self.client = client
        self.cache = cache
        self.position = 0
        cache.mkdir(parents=True, exist_ok=True)
        self.tail = self._range(TAIL_START, ARCHIVE_SIZE, "zip-tail.bin").read_bytes()
        if sha256(self.tail).hexdigest() != TAIL_SHA256:
            raise ValueError("unexpected publisher archive directory")

    def _range(self, start: int, stop: int, filename: str) -> Path:
        path = self.cache / filename
        if path.is_file() and path.stat().st_size == stop - start:
            return path
        limits = f"{start}-{stop - 1}"
        with self.client.stream(
            "GET",
            ARCHIVE,
            params={"range_audit": limits},
            headers={"Range": f"bytes={limits}", "Accept-Encoding": "identity"},
        ) as response:
            if (
                response.status_code != 206
                or response.headers.get("Content-Range") != f"bytes {limits}/{ARCHIVE_SIZE}"
                or response.headers.get("Content-Length") != str(stop - start)
            ):
                raise ValueError("publisher server did not return the exact requested range")
            data = response.read()
        if len(data) != stop - start:
            raise ValueError("publisher range is incomplete")
        with TemporaryDirectory(dir=self.cache) as scratch:
            download = Path(scratch) / filename
            download.write_bytes(data)
            download.replace(path)
        return path

    def _block(self, index: int) -> Path:
        start = index * BLOCK_SIZE
        return self._range(start, min(start + BLOCK_SIZE, TAIL_START), f"block-{index}.bin")

    def prefetch(self, entries: list[ZipInfo]) -> None:
        blocks = set()
        for entry in entries:
            # Include the local header, filename and ZIP extra fields before compressed data.
            start = entry.header_offset
            stop = min(start + entry.compress_size + 131100, TAIL_START)
            if start < stop:
                blocks.update(range(start // BLOCK_SIZE, (stop - 1) // BLOCK_SIZE + 1))
        with ThreadPoolExecutor(max_workers=4) as workers:
            list(workers.map(self._block, sorted(blocks)))

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        self.position = (0, self.position, ARCHIVE_SIZE)[whence] + offset
        if self.position < 0:
            raise ValueError("invalid archive position")
        return self.position

    def read(self, size: int = -1) -> bytes:
        remaining = ARCHIVE_SIZE - self.position
        stop = self.position + (remaining if size < 0 else min(remaining, size))
        data = bytearray()
        while self.position < min(stop, TAIL_START):
            index, offset = divmod(self.position, BLOCK_SIZE)
            with self._block(index).open("rb") as block:
                block.seek(offset)
                chunk = block.read(min(stop - self.position, BLOCK_SIZE - offset))
            if not chunk:
                raise ValueError("cached block is incomplete")
            data.extend(chunk)
            self.position += len(chunk)
        if self.position < stop:
            data.extend(self.tail[self.position - TAIL_START : stop - TAIL_START])
            self.position = stop
        return bytes(data)


@dataclass(frozen=True)
class Prompt:
    speaker: str
    id: str
    text: str
    tokens: tuple[str, ...]
    audio: ZipInfo


def _scottish_speakers(archive: ZipFile) -> set[str]:
    metadata = archive.read("speaker-info.txt")
    if sha256(metadata).hexdigest() != METADATA_SHA256:
        raise ValueError("unexpected speaker metadata")
    rows = [line.split(maxsplit=4) for line in metadata.decode().splitlines()[1:] if line.strip()]
    return {row[0] for row in rows if row[3].casefold() == "scottish" and int(row[1]) >= 18}


def _sample(archive: ZipFile) -> tuple[list[Prompt], int, int, int]:
    scottish = _scottish_speakers(archive)
    by_utterance = {}
    prompt_files = []
    for entry in archive.infolist():
        path = PurePosixPath(entry.filename)
        if path.parent.name not in scottish:
            continue
        if "txt" in path.parts and path.suffix == ".txt":
            prompt_files.append((path, entry))
        elif path.name.endswith("_mic1.flac"):
            by_utterance[path.stem.removesuffix("_mic1")] = entry
    all_prompts = []
    owners = defaultdict(set)
    for path, entry in prompt_files:
        if audio := by_utterance.get(path.stem):
            text = archive.read(entry).decode("utf-8-sig").strip()
            tokens = tuple(normalized_words(text))
            if tokens:
                all_prompts.append(Prompt(path.parent.name, path.stem, text, tokens, audio))
                owners[tokens].add(path.parent.name)
    common = {
        tokens for tokens, speakers in owners.items() if len(speakers) >= COMMON_PROMPT_MIN_SPEAKERS
    }
    eligible = defaultdict(list)
    for prompt in all_prompts:
        if prompt.tokens not in common:
            eligible[prompt.speaker].append(prompt)
    rng = random.Random(SEED)
    selected = []
    used = set()
    for speaker in sorted(scottish):
        ordered = sorted(eligible[speaker], key=lambda prompt: prompt.audio.header_offset)
        start = rng.randrange(len(ordered))
        words = 0
        for prompt in ordered[start:] + ordered[:start]:
            if prompt.tokens in used:
                continue
            selected.append(prompt)
            used.add(prompt.tokens)
            words += len(prompt.tokens)
            if words >= WORDS_PER_SPEAKER:
                break
        if words < WORDS_PER_SPEAKER:
            raise ValueError("one speaker has too few nonrepeated reference words")
    return selected, len(scottish), len(all_prompts), len(common)


def _stage(archive: ZipFile, selected: list[Prompt], output: Path) -> list[dict]:
    output.mkdir()
    audio_dir = output / "audio"
    audio_dir.mkdir()
    rows = []
    for prompt in selected:
        path = audio_dir / f"vctk-{prompt.id}.wav"
        flac = archive.read(prompt.audio)
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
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
                str(path),
            ],
            input=flac,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        with wave.open(str(path)) as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
                raise ValueError("unexpected staged PCM format")
            seconds = wav.getnframes() / wav.getframerate()
            if not seconds:
                raise ValueError("staged audio is empty")
        rows.append(
            {
                "id": f"vctk-{prompt.id}",
                "speaker": f"vctk-{prompt.speaker}",
                "audio": path.relative_to(output).as_posix(),
                "audio_sha256": file_sha256(path),
                "source_member": prompt.audio.filename,
                "source_audio_sha256": sha256(flac).hexdigest(),
                "seconds": seconds,
                "published_prompt": prompt.text,
                "verbatim_reference": None,
                "reviewer": None,
            }
        )
    return rows


def prepare(cache: Path, output: Path) -> dict:
    if any(not path.resolve().is_relative_to(PRIVATE.resolve()) for path in (cache, output)):
        raise ValueError("staging and archive cache belong under ignored eval/data")
    if output.exists():
        raise ValueError("review output already exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    with (
        httpx.Client(timeout=90, follow_redirects=True) as client,
        PublisherArchive(client, cache) as source,
        ZipFile(source) as archive,
        TemporaryDirectory(dir=output.parent) as scratch,
    ):
        selected, speakers, paired, common = _sample(archive)
        source.prefetch([prompt.audio for prompt in selected])
        stage = Path(scratch) / "review"
        rows = _stage(archive, selected, stage)
        review = {
            "source": "CSTR VCTK version 0.92",
            "publisher_archive": ARCHIVE,
            "publisher_zip_tail_sha256": TAIL_SHA256,
            "seed": SEED,
            "rows": sorted(rows, key=lambda row: row["id"]),
        }
        (stage / "review.json").write_text(
            json.dumps(review, indent=2) + "\n", encoding="utf8", newline="\n"
        )
        stage.rename(output)
    return {
        "speakers": speakers,
        "publisher_paired_utterances": paired,
        "excluded_common_prompt_types": common,
        "selected_utterances": len(rows),
        "selected_prompt_words": sum(len(prompt.tokens) for prompt in selected),
        "minimum_prompt_words_per_speaker": WORDS_PER_SPEAKER,
        "selected_seconds": round(sum(row["seconds"] for row in rows), 3),
        "review_manifest_sha256": file_sha256(output / "review.json"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.cache, args.output), indent=2))
    except (
        BadZipFile,
        httpx.HTTPError,
        OSError,
        ValueError,
        wave.Error,
        subprocess.SubprocessError,
    ):
        parser.exit(2, "VCTK review intake could not prepare the pinned archive.\n")


if __name__ == "__main__":
    main()
