"""Prepare independent first and last 15-minute reviews for pinned Earnings21 calls."""

import argparse
import csv
import json
import math
import subprocess
import wave
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from rapidfuzz.distance import Levenshtein
from vibechecker_eval.registry import sha256
from vibechecker_media.text import normalized_words

from .long_review_packet import PROMPT_BAND_MS, WINDOW_MS, bind_packet, read_review, write_packet

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "eval/asr/earnings21-review-sources.json"
SAMPLE_RATE = 16_000
WINDOW_FRAMES = WINDOW_MS * SAMPLE_RATE // 1000
PUBLISHER = "https://github.com/revdotcom/speech-datasets"


def catalog_groups(source: Path) -> tuple[dict[str, float], dict[str, frozenset[str]]]:
    """Join exact multiword names and companies across the entire publisher catalog."""
    identities = defaultdict(set)
    with (source / "speaker-metadata.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            name = normalized_words(row["speaker_name"])
            if len(name) >= 2:
                identities[row["file_id"]].add(("speaker", *name))
    durations = {}
    with (source / "earnings21-file-metadata.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            recording = row["file_id"]
            durations[recording] = float(row["audio_length"])
            identities[recording].add(("company", *normalized_words(row["company_name"])))
    by_identity = defaultdict(set)
    for recording in durations:
        for identity in identities[recording]:
            by_identity[identity].add(recording)
    groups = {}
    for recording in durations:
        if recording in groups:
            continue
        members = {recording}
        pending = [recording]
        while pending:
            item = pending.pop()
            linked = set().union(*(by_identity[key] for key in identities[item])) - members
            pending.extend(linked)
            members.update(linked)
        group = frozenset(members)
        groups.update(dict.fromkeys(group, group))
    return durations, groups


def pinned_call(source: Path, recording: str) -> tuple[dict, dict]:
    config = json.loads(SOURCES.read_bytes())
    if recording not in config["recordings"]:
        raise ValueError("choose one of the pinned review recordings")
    for name, entry in config["paths"].items():
        if "/" in name and not name.startswith(recording + "/"):
            continue
        file = (source / name).resolve()
        if (
            not file.is_relative_to(source)
            or file.stat().st_size != entry["bytes"]
            or sha256(file) != entry["sha256"]
        ):
            raise ValueError("publisher input differs from the pinned source")
    durations, groups = catalog_groups(source)
    exposed = groups[config["excluded_development_recording"]]
    remaining = set(durations) - exposed
    selected = []
    for identifier in sorted(durations, key=lambda item: (-durations[item], item)):
        if identifier in remaining and durations[identifier] >= 1800:
            selected.append(identifier)
            remaining -= groups[identifier]
        if len(selected) == len(config["recordings"]):
            break
    if selected != config["recordings"]:
        raise ValueError("catalog selection or development group has changed")
    return config, {
        "catalog_calls": len(durations),
        "calls_linked_to_development": len(exposed),
        "calls_linked_to_this_recording": len(groups[recording]),
        "published_duration_seconds": durations[recording],
    }


def reference_tokens(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if lines[0].split("|")[:4] != ["token", "speaker", "ts", "endTs"]:
        raise ValueError("unexpected publisher transcript header")
    # Timing columns are unused here. The pinned human text contains a stray punctuation cell.
    return [line.split("|", 1)[0] for line in lines[1:]]


def matched_times(words: list[str], path: Path) -> dict[int, tuple[int, int]]:
    recognized, times = [], []
    previous = -1.0
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        _, _, start_text, duration_text, word, _ = line.split()
        start, duration = float(start_text), float(duration_text)
        if not math.isfinite(start + duration) or start < max(previous, 0) or duration < 0:
            raise ValueError("unexpected legacy CTM timing")
        previous = start
        if word.startswith(("<", "[")):
            continue
        tokens = normalized_words(word)
        recognized.extend(tokens)
        times.extend([(round(start * 1000), round((start + duration) * 1000))] * len(tokens))
    matched = {}
    for edit in Levenshtein.opcodes(words, recognized):
        if edit.tag == "equal":
            for index, interval in enumerate(
                times[edit.dest_start : edit.dest_end], edit.src_start
            ):
                matched[index] = interval
    if not matched:
        raise ValueError("legacy transcript did not align to the human reference")
    return matched


def draft_and_prompts(
    name: str,
    offset_ms: int,
    original: list[str],
    words: list[str],
    token_indexes: list[int],
    matches: tuple[dict[int, tuple[int, int]], dict[int, tuple[int, int]]],
) -> tuple[str, list[dict]]:
    relevant = [
        index
        for track in matches
        for index, (start, end) in track.items()
        if start < offset_ms + WINDOW_MS and end > offset_ms
    ]
    if not relevant:
        raise ValueError("no matched words in the review window")
    # Include the source edge and neighboring human text at the uncertain cut point.
    lo = 0 if name == "first" else max(0, token_indexes[min(relevant)] - 8)
    hi = min(len(original), token_indexes[max(relevant)] + 9) if name == "first" else len(original)
    prompts = []
    for band in range(0, WINDOW_MS, PROMPT_BAND_MS):
        start, stop = offset_ms + band, offset_ms + band + PROMPT_BAND_MS
        left, right = (
            {index for index, (onset, end) in track.items() if start <= onset < end <= stop}
            for track in matches
        )
        search = left | right
        if not search:
            continue
        first, last = min(search), max(search)
        counts = Counter(words[first : last + 1])
        candidates = [
            index
            for index in left & right
            if words[index].isalpha() and len(words[index]) >= 4 and counts[words[index]] == 1
        ]
        if candidates:
            best = min(candidates, key=lambda index: (abs(2 * index - first - last), index))
            prompts.append(
                {
                    "id": f"{name}-{band // PROMPT_BAND_MS + 1:02}",
                    "word": words[best],
                    "cue_start_ms": band,
                    "cue_end_ms": band + PROMPT_BAND_MS,
                }
            )
    if not prompts:
        raise ValueError("no common search bands for the fixed window")
    return " ".join(original[lo:hi]), prompts


def prepare(
    source: Path, recording: str, scratch: Path
) -> tuple[list[tuple[Path, dict]], dict, dict]:
    config, stats = pinned_call(source, recording)
    local = source / recording
    original = reference_tokens(local / "reference.nlp")
    normalized = [
        (word, index)
        for index, token in enumerate(original)
        if not token.startswith(("<", "["))
        for word in normalized_words(token)
    ]
    words = [word for word, _ in normalized]
    indexes = [index for _, index in normalized]
    matches = (matched_times(words, local / "rev.ctm"), matched_times(words, local / "kaldi.ctm"))
    pcm = scratch / "audio.pcm"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(local / "audio.mp3"),
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-f",
            "s16le",
            str(pcm),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=180,
    )
    frames, trailing = divmod(pcm.stat().st_size, 2)
    if (
        trailing
        or frames < 2 * WINDOW_FRAMES
        or abs(frames / SAMPLE_RATE - stats["published_duration_seconds"]) > 1
    ):
        raise ValueError("decoded duration differs from the publisher catalog")
    prepared, window_stats = [], {}
    for name, start in (("first", 0), ("last", frames - WINDOW_FRAMES)):
        offset_ms = start * 1000 // SAMPLE_RATE
        draft, prompts = draft_and_prompts(name, offset_ms, original, words, indexes, matches)
        wave_path = scratch / f"{name}-15m.wav"
        with pcm.open("rb") as raw, wave.open(str(wave_path), "wb") as wav:
            raw.seek(start * 2)
            wav.setparams((1, 2, SAMPLE_RATE, WINDOW_FRAMES, "NONE", "not compressed"))
            wav.writeframes(raw.read(WINDOW_FRAMES * 2))
        checksum = sha256(wave_path)
        prepared.append(
            (
                wave_path,
                {
                    "id": name,
                    "title": f"{name.capitalize()} 15 minutes",
                    "wav": wave_path.name,
                    "sha256": checksum,
                    "source_start_ms": offset_ms,
                    "draft": draft,
                    "prompts": prompts,
                },
            )
        )
        window_stats[name] = {
            "start_sample": start,
            "end_sample_exclusive": start + WINDOW_FRAMES,
            "audio_sha256": checksum,
            "draft_words": len(normalized_words(draft)),
            "prompts": len(prompts),
        }
    data = bind_packet(
        {
            "title": f"Earnings21 call {recording} reference review",
            "source": f"{PUBLISHER}/tree/{config['revision']}/earnings21",
            "recording_id": recording,
            "recording_sha256": config["paths"][f"{recording}/audio.mp3"]["sha256"],
            "source_manifest_sha256": sha256(SOURCES),
            "review_filename": f"earnings21-{recording}-review.json",
            "use_search_bands": True,
            "windows": [window for _, window in prepared],
        }
    )
    return (
        prepared,
        data,
        {
            **stats,
            "recording_id": recording,
            "decoded_seconds": frames / SAMPLE_RATE,
            "decoded_frames": frames,
            "window_checks": window_stats,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("recording")
    parser.add_argument("output", type=Path)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    private = (ROOT / "eval/data").resolve()
    source, output = args.source.resolve(), args.output.resolve()
    review_file = args.review.resolve() if args.review else None
    if not all(path.is_relative_to(private) for path in (source, output, review_file or source)):
        parser.error("source and review files belong under ignored eval/data")
    try:
        with TemporaryDirectory(dir=output.parent) as scratch:
            prepared, data, stats = prepare(source, args.recording, Path(scratch))
            if review_file is None:
                print(json.dumps({**write_packet(prepared, data, output), **stats}, indent=2))
            else:
                reviewer, references, anchors = read_review(data, review_file)
                result = {
                    "packet_sha256": data["packet_sha256"],
                    "recording_id": data["recording_id"],
                    "recording_sha256": data["recording_sha256"],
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
        IndexError,
        KeyError,
        AttributeError,
        TypeError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
        wave.Error,
    ):
        parser.exit(1, "The Earnings21 inputs or saved review did not validate.\n")


if __name__ == "__main__":
    main()
