"""Audit DASS2019 and stage Southern US speech for private reference review."""

import argparse
import hashlib
import io
import json
import random
import re
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

import httpx
from vibechecker_eval.asr_data import SEED, Recording
from vibechecker_eval.registry import sha256 as file_sha256
from vibechecker_media.text import normalized_words

PUBLISHER = "https://www.lap.uga.edu/Projects/DASS2019/Speakers/"
PRIVATE = Path("eval/data")
WORDS_PER_SPEAKER = 340
SOURCE_HEADER_BYTES = 1024
SOURCE_RATE = 48_000
CLIP_RATE = 16_000
REVIEW_SHA256 = "3eb36183fa002778f1716e7af8cf04c7a3e03765d995f84b8624aa6a418df116"
DEVELOPMENT_INTERVIEWS = 4


@dataclass(frozen=True)
class Turn:
    start_ms: int
    end_ms: int
    text: str
    words: int


@dataclass(frozen=True)
class Reel:
    speaker: str
    number: str
    transcript_sha256: str
    turns: tuple[Turn, ...]

    @property
    def audio_url(self) -> str:
        return f"{PUBLISHER}{self.speaker}/Audio/{self.speaker}_{self.number}_hpf.wav"


def _publisher_file(client: httpx.Client, cache: Path, directory: str, filename: str) -> Path:
    path = cache / filename
    if path.is_file():
        return path
    with client.stream("GET", PUBLISHER + directory) as response:
        response.raise_for_status()
        payload = bytearray()
        for chunk in response.iter_bytes():
            payload.extend(chunk)
            if len(payload) > 2 * 1024 * 1024:
                raise ValueError("unexpected publisher transcript size")
    with TemporaryDirectory(dir=cache) as scratch:
        temp = Path(scratch) / filename
        temp.write_bytes(payload)
        temp.replace(path)
    return path


def _read_reel(transcript: Path, speaker: str, number: str) -> Reel:
    root = ElementTree.parse(transcript).getroot()
    audio_name = re.split(r"[/\\]", root.attrib["audio_filename"])[-1]
    if not re.fullmatch(rf"{speaker}_{number}(?:_hpf)?(?:\.wav)?", audio_name, re.IGNORECASE):
        return Reel(speaker, number, file_sha256(transcript), ())
    primary = [
        node.attrib["id"]
        for node in root.findall("Speakers/Speaker")
        if node.attrib.get("name", "").strip().casefold() == speaker.casefold()
    ]
    if len(primary) != 1:
        return Reel(speaker, number, file_sha256(transcript), ())

    turns = []
    end_of_previous_turn = 0
    for node in root.findall("./Episode/Section/Turn"):
        start = round(float(node.attrib["startTime"]) * 1000)
        end = round(float(node.attrib["endTime"]) * 1000)
        if start < end_of_previous_turn or end < start:
            return Reel(speaker, number, file_sha256(transcript), ())
        end_of_previous_turn = end
        if node.attrib.get("speaker") != primary[0] or not 1500 <= end - start <= 30_000:
            continue
        if any(child.tag != "Sync" for child in node):
            continue
        reference = " ".join(" ".join(node.itertext()).split())
        if re.search(r"[{}#\[\]<>]", reference):
            continue
        words = len(normalized_words(reference))
        if words >= 4:
            turns.append(Turn(start, end, reference, words))
    return Reel(speaker, number, file_sha256(transcript), tuple(turns))


def _sample(turns: tuple[Turn, ...]) -> tuple[Turn, ...]:
    words = 0
    for index, turn in enumerate(turns):
        words += turn.words
        if words >= WORDS_PER_SPEAKER:
            return turns[: index + 1]
    return ()


def _speaker_reels(client: httpx.Client, cache: Path, speaker: str) -> tuple[Reel, ...]:
    directory = f"{speaker}/xml/"
    index = _publisher_file(client, cache, directory, f"{speaker}-index.html")
    numbers = sorted(
        set(re.findall(rf'href="{speaker}_(\d+[a-z]?)\.xml"', index.read_text())),
        key=lambda number: (int(number.rstrip("abcdefghijklmnopqrstuvwxyz")), number),
    )
    if not numbers:
        raise ValueError("no indexed reel transcripts for speaker")
    reels = []
    for number in numbers:
        filename = f"{speaker}_{number}.xml"
        source = _publisher_file(client, cache, directory + filename, filename)
        reel = _read_reel(source, speaker, number)
        reels.append(reel)
        if _sample(reel.turns):
            break
    return tuple(reels)


def _range(
    client: httpx.Client, url: str, start: int, end: int, etag: str | None = None
) -> tuple[bytes, str, int]:
    limits = f"{start}-{end - 1}"
    headers = {"Range": f"bytes={limits}", "Accept-Encoding": "identity"}
    if etag is not None:
        headers["If-Match"] = etag
    with client.stream("GET", url, params={"dass_range": limits}, headers=headers) as response:
        byte_range = re.fullmatch(
            rf"bytes {limits}/(\d+)", response.headers.get("Content-Range", "")
        )
        actual_etag = response.headers.get("ETag", "")
        if (
            response.status_code != 206
            or byte_range is None
            or not actual_etag
            or (etag is not None and actual_etag != etag)
            or response.headers.get("Content-Length") != str(end - start)
        ):
            raise ValueError("publisher did not return the requested audio range")
        data = response.read()
    if len(data) != end - start:
        raise ValueError("incomplete audio range")
    return data, actual_etag, int(byte_range[1])


def _save_wave(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, CLIP_RATE, 0, "NONE", "not compressed"))
        output.writeframes(pcm)


def _audio_ranges(
    client: httpx.Client, url: str, etag: str, size: int, spans: list[tuple[int, int]]
) -> list[bytes]:
    # Apache can serve disjoint byte ranges in one request. Leave intervening turns behind.
    ranges = [f"{start}-{end - 1}" for start, end in spans]
    if len(ranges) == 1:
        data, _, observed_size = _range(client, url, *spans[0], etag)
        if observed_size != size:
            raise ValueError("publisher WAV length changed")
        return [data]
    expected = {
        f"bytes {limits}/{size}": end - start
        for limits, (start, end) in zip(ranges, spans, strict=True)
    }
    headers = {
        "Range": "bytes=" + ",".join(ranges),
        "Accept-Encoding": "identity",
        "If-Match": etag,
    }
    payload = bytearray()
    maximum = sum(expected.values()) + 1024 * len(ranges)
    with client.stream("GET", url, params={"dass_range": ranges[0]}, headers=headers) as response:
        mime = response.headers.get("Content-Type", "")
        if (
            response.status_code != 206
            or not mime.lower().startswith("multipart/byteranges;")
            or response.headers.get("ETag") != etag
        ):
            raise ValueError("publisher did not return the requested audio ranges")
        for chunk in response.iter_bytes():
            payload.extend(chunk)
            if len(payload) > maximum:
                raise ValueError("publisher audio ranges exceeded their bounds")
    message = BytesParser().parsebytes(f"Content-Type: {mime}\r\n\r\n".encode() + payload)
    if not message.is_multipart():
        raise ValueError("publisher audio ranges are malformed")
    clips = {}
    for part in message.get_payload():
        label = part.get("Content-Range", "")
        data = part.get_payload(decode=True)
        if label not in expected or label in clips or data is None or len(data) != expected[label]:
            raise ValueError("publisher returned unexpected audio range data")
        clips[label] = data
    if set(clips) != set(expected):
        raise ValueError("publisher audio ranges are incomplete")
    return [clips[label] for label in expected]


def _resample(source_pcm: bytes) -> bytes:
    return subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "s16le",
            "-ar",
            str(SOURCE_RATE),
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-ar",
            str(CLIP_RATE),
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=source_pcm,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
    ).stdout


def _stage_reel(
    client: httpx.Client, reel: Reel, turns: tuple[Turn, ...], output: Path
) -> list[dict]:
    header, etag, size = _range(client, reel.audio_url, 0, SOURCE_HEADER_BYTES)
    stream = io.BytesIO(header)
    with wave.open(stream, "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (SOURCE_RATE, 1, 2):
            raise ValueError("unexpected publisher WAV format")
        data_start = stream.tell()
        data_end = data_start + wav.getnframes() * 2

    bytes_per_ms = SOURCE_RATE // 1000 * 2
    spans = [
        (data_start + turn.start_ms * bytes_per_ms, data_start + turn.end_ms * bytes_per_ms)
        for turn in turns
    ]
    if spans[-1][1] > min(data_end, size):
        raise ValueError("transcript offsets exceed publisher WAV")
    # The server may coalesce adjacent byte ranges. Request each continuous span once.
    coalesced = []
    for start, stop in spans:
        if coalesced and coalesced[-1][1] == start:
            coalesced[-1] = (coalesced[-1][0], stop)
        else:
            coalesced.append((start, stop))
    delivered = iter(
        zip(coalesced, _audio_ranges(client, reel.audio_url, etag, size, coalesced), strict=True)
    )
    source_start = source_stop = 0
    rows = []
    for turn, (start, stop) in zip(turns, spans, strict=True):
        if stop > source_stop:
            (source_start, source_stop), contiguous_pcm = next(delivered)
        source_pcm = contiguous_pcm[start - source_start : stop - source_start]
        clip = _resample(source_pcm)
        if len(clip) != (turn.end_ms - turn.start_ms) * (CLIP_RATE // 1000 * 2):
            raise ValueError("resampled audio duration differs from the requested turn")
        identifier = f"dass-{reel.speaker}-{reel.number}-{turn.start_ms}"
        path = output / "audio" / f"{identifier}.wav"
        _save_wave(path, clip)
        rows.append(
            {
                "id": identifier,
                "speaker": f"dass-{reel.speaker}",
                "session": f"dass-{reel.speaker}-interview",
                "audio": path.relative_to(output).as_posix(),
                "audio_sha256": file_sha256(path),
                "source_url": reel.audio_url,
                "source_etag": etag,
                "source_range": [start, stop],
                "source_range_sha256": hashlib.sha256(source_pcm).hexdigest(),
                "source_transcript_sha256": reel.transcript_sha256,
                "source_start_ms": turn.start_ms,
                "source_end_ms": turn.end_ms,
                "seconds": (turn.end_ms - turn.start_ms) / 1000,
                "published_reference": turn.text,
                "verbatim_reference": None,
                "reviewer": None,
                "allowed_hosted": [],
            }
        )
    return rows


def _summary(reels: list[Reel], groups: list[tuple[Reel, tuple[Turn, ...]]]) -> dict:
    return {
        "publisher_speakers": len({reel.speaker for reel in reels}),
        "reels_inspected": len(reels),
        "reels_with_clean_turns": sum(bool(reel.turns) for reel in reels),
        "speakers_with_enough_reference_words": len(groups),
        "selected_reference_words": sum(turn.words for _, turns in groups for turn in turns),
        "selected_turns": sum(len(turns) for _, turns in groups),
        "selected_audio_seconds": sum(
            turn.end_ms - turn.start_ms for _, turns in groups for turn in turns
        )
        / 1000,
        "reviewed_recordings": 0,
    }


def prepare(cache: Path, output: Path, stage_speakers: int) -> dict:
    if any(not path.resolve().is_relative_to(PRIVATE.resolve()) for path in (cache, output)):
        raise ValueError("cache and review output belong under ignored eval/data")
    if output.exists() or stage_speakers < 0:
        raise ValueError("invalid staging request")
    cache.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with (
        httpx.Client(timeout=50, trust_env=False) as client,
        ThreadPoolExecutor(max_workers=4) as workers,
        TemporaryDirectory(dir=output.parent) as scratch,
    ):
        index = _publisher_file(client, cache, "", "publisher-index.html")
        speakers = sorted(set(re.findall(r'href="(\d{3}[A-Z]?)/"', index.read_text())))
        if len(speakers) != 64:
            raise ValueError("unexpected publisher informant directory")
        reels = [
            reel
            for batch in workers.map(
                lambda speaker: _speaker_reels(client, cache, speaker), speakers
            )
            for reel in batch
        ]
        groups = [(reel, turns) for reel in reels if (turns := _sample(reel.turns))]
        if stage_speakers > len(groups):
            raise ValueError("requested more speakers than the screened inventory")
        summary = _summary(reels, groups)
        stage = Path(scratch) / "review"
        stage.mkdir()
        (stage / "audio").mkdir()
        random.Random(SEED).shuffle(groups)
        rows = [
            row
            for batch in workers.map(
                lambda item: _stage_reel(client, *item, stage), groups[:stage_speakers]
            )
            for row in batch
        ]
        manifest = {
            "source": "DASS2019",
            "publisher": PUBLISHER,
            "seed": SEED,
            "words_per_speaker": WORDS_PER_SPEAKER,
            "transcripts": [
                {"speaker": reel.speaker, "reel": reel.number, "sha256": reel.transcript_sha256}
                for reel in reels
            ],
            "rows": sorted(rows, key=lambda row: row["id"]),
        }
        manifest_file = stage / "review.json"
        manifest_file.write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf8", newline="\n"
        )
        summary.update(
            {
                "staged_speakers": stage_speakers,
                "staged_clips": len(rows),
                "staged_reference_words": sum(
                    len(normalized_words(row["published_reference"])) for row in rows
                ),
                "staged_audio_seconds": round(sum(row["seconds"] for row in rows), 3),
                "review_manifest_sha256": file_sha256(manifest_file),
            }
        )
        (stage / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf8")
        stage.rename(output)
    return summary


def development_inventory(sheet: Path, audio_root: Path) -> list[Recording]:
    payload = sheet.read_bytes()
    if hashlib.sha256(payload).hexdigest() != REVIEW_SHA256:
        raise ValueError("expected the pinned DASS2019 review manifest")
    data = json.loads(payload)
    if data["source"] != "DASS2019" or data["seed"] != SEED:
        raise ValueError("unexpected DASS2019 source or seed")
    rows = data["rows"]
    speakers = sorted({row["speaker"].lower() for row in rows})
    reserved = set(random.Random(SEED).sample(speakers, DEVELOPMENT_INTERVIEWS))
    recordings = []
    for row in rows:
        speaker = row["speaker"].lower()
        if speaker not in reserved:
            continue
        path = (sheet.parent / row["audio"]).resolve()
        recording = Recording(
            id=row["id"].lower(),
            source="dass2019",
            audio=path.relative_to(audio_root).as_posix(),
            audio_sha256=row["audio_sha256"],
            speakers=(speaker,),
            session=row["session"].lower(),
            accent="southern-us",
            seconds=row["seconds"],
            reference=row["published_reference"],
            development_only=True,
        )
        recording.checked_audio(audio_root)
        recordings.append(recording)
    return recordings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--stage-speakers", type=int, default=0)
    actions.add_argument("--development-inventory", action="store_true")
    args = parser.parse_args()
    try:
        if args.development_inventory:
            audio_root = PRIVATE.resolve()
            source, output = args.cache.resolve(), args.output.resolve()
            if not all(path.is_relative_to(audio_root) for path in (source, output)):
                raise ValueError("development data belong under ignored eval/data")
            rows = development_inventory(source, audio_root)
            with output.open("x", encoding="utf8", newline="\n") as stream:
                json.dump([row.model_dump(mode="json") for row in rows], stream, indent=2)
                stream.write("\n")
            print(
                f"Prepared {len(rows)} clips from {DEVELOPMENT_INTERVIEWS} development interviews."
            )
        else:
            print(json.dumps(prepare(args.cache, args.output, args.stage_speakers), indent=2))
    except (
        ElementTree.ParseError,
        httpx.HTTPError,
        KeyError,
        OSError,
        ValueError,
        wave.Error,
        subprocess.SubprocessError,
    ):
        parser.exit(2, "Could not prepare the DASS2019 review inventory.\n")


if __name__ == "__main__":
    main()
