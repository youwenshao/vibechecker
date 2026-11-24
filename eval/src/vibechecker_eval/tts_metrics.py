"""Score measured development audio and prepare an anonymized listening deck."""

from __future__ import annotations

import argparse
import json
import math
import random
import secrets
import shutil
import statistics
import subprocess
import unicodedata
import wave
from collections import Counter
from itertools import combinations, pairwise
from pathlib import Path

from vibechecker_media.asr import AsrError, ParakeetTdtV2, recognize_recording
from vibechecker_media.audio import AudioError
from vibechecker_media.narration import NarrationError, character_captions
from vibechecker_media.text import normalized_words

from .tts_dev import (
    BANK_HASH,
    CANDIDATES,
    GGUF,
    OUT_ROOT,
    EvaluationError,
    digest,
    read_bank,
    write_json,
)
from .tts_listening import score_ratings


def _matches(tokens: list[str], variants: list[list[str]]) -> int:
    # Allow spellings to vary between occurrences without double-counting an overlap.
    longest = sorted((value for value in variants if value), key=len, reverse=True)
    count = i = 0
    while i < len(tokens):
        match = next((value for value in longest if tokens[i : i + len(value)] == value), None)
        count += match is not None
        i += len(match) if match else 1
    return count


def term_counts(script: dict, recognized: str, *, numeric: bool = False) -> tuple[int, int]:
    reference = normalized_words(script["text"])
    hypothesis = normalized_words(recognized)
    recalled = expected = 0
    for variants in script["terms"]:
        if numeric and not any(any(char.isdecimal() for char in term) for term in variants):
            continue
        patterns = [normalized_words(item) for item in variants]
        count = _matches(reference, patterns[:1])
        expected += count
        recalled += min(count, _matches(hypothesis, patterns))
    return recalled, expected


def _turbo_alignment(frames: list) -> dict:
    characters, begins, ends = [], [], []
    offset = 0
    for frame in frames:
        chars = frame["chars"]
        if not isinstance(chars, list):
            raise TypeError
        frame_length = 0
        for char, start, duration in zip(
            chars, frame["char_start_times_ms"], frame["char_durations_ms"], strict=True
        ):
            if type(start) is not int or type(duration) is not int or min(start, duration) < 0:
                raise ValueError
            characters.append(char)
            begins.append((offset + start) / 1000)
            ends.append((offset + start + duration) / 1000)
            frame_length = max(frame_length, start + duration)
        offset += frame_length
    return {
        "characters": characters,
        "character_start_times_seconds": begins,
        "character_end_times_seconds": ends,
    }


def timing_counts(candidate: str, text: str, observed: object, duration: float) -> dict:
    if candidate == "magpie-nemo-f16" or candidate in GGUF:
        return {
            "format": "none",
            "timed_units": 0,
            "reference_units": None,
            "valid_timeline": False,
            "caption_usable": None,
        }
    if candidate == "kokoro-onnx-int8":
        timeline = observed if isinstance(observed, list) else []
        intervals = [(unit["start"], unit["end"]) for unit in timeline]
        positive = sum(0 <= start < end <= duration + 0.1 for start, end in intervals)
        # The native timeline also contains zero-duration punctuation markers.
        markers = sum(
            0 <= unit["start"] == unit["end"] <= duration + 0.1
            and bool(unit["phoneme"])
            and all(unicodedata.category(char).startswith("P") for char in unit["phoneme"])
            for unit in timeline
        )
        monotonic = all(right[0] >= left[1] for left, right in pairwise(intervals))
        return {
            "format": "phonemes",
            "timed_units": positive,
            "reference_units": None,
            "valid_timeline": monotonic and positive > 0 and positive + markers == len(intervals),
            "caption_usable": None,
        }

    reference_units = sum(char.isalnum() for char in text)
    result = {
        "format": "characters",
        "timed_units": 0,
        "reference_units": reference_units,
        "valid_timeline": False,
        "caption_usable": False,
    }
    try:
        alignment = _turbo_alignment(observed) if isinstance(observed, list) else observed
        characters = alignment["characters"]
        if "".join(characters) != text:
            return result
        pairs = zip(
            characters,
            alignment["character_start_times_seconds"],
            alignment["character_end_times_seconds"],
            strict=True,
        )
        result["timed_units"] = sum(
            char.isalnum() and 0 <= start < end <= duration + 0.1 for char, start, end in pairs
        )
        captions = character_captions(text, alignment)
        result["valid_timeline"] = captions[-1].end_ms <= round(duration * 1000) + 100
        result["caption_usable"] = result["valid_timeline"]
    except (KeyError, TypeError, ValueError, NarrationError):
        pass
    return result


def _normalized_audio(source: Path, target: Path) -> float:
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(source),
                "-vn",
                "-af",
                "loudnorm=I=-16:LRA=11:TP=-1.5,aresample=24000",
                "-ac",
                "1",
                "-ar",
                "24000",
                "-c:a",
                "pcm_s16le",
                str(target),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        with wave.open(str(target), "rb") as wav:
            seconds = wav.getnframes() / wav.getframerate()
        if not 0 < seconds <= 90:
            raise ValueError
    except (OSError, subprocess.SubprocessError, ValueError, wave.Error):
        raise EvaluationError("sample audio is invalid") from None
    return seconds


def _read_observation(candidate_root: Path, script: dict):
    index = candidate_root / (script["id"] + ".json")
    row = json.loads(index.read_text(encoding="utf-8")) if index.is_file() else None
    if row is None:
        return {"status": "missing"}, None
    if row["status"] != "complete":
        return row, None
    if row["script"] != script["id"] or row["format"] not in {"mp3", "wav"}:
        raise EvaluationError("invalid sample manifest")
    source = index.with_suffix("." + row["format"])
    if digest(source) != row["audio_sha256"]:
        raise EvaluationError("audio checksum mismatch")
    return row, source


def _p95(values: list[float]) -> float | None:
    return sorted(values)[math.ceil(len(values) * 0.95) - 1] if values else None


def _latency(values: list[float]) -> dict:
    return {
        "samples": len(values),
        "median": statistics.median(values) if values else None,
        "p95_nearest_rank": _p95(values),
    }


def summarize(samples: list[dict]) -> dict:
    finished = [sample for sample in samples if sample["status"] == "complete"]
    recognized = [sample for sample in finished if "terms_recalled" in sample]
    timing = [sample["timing"] for sample in finished]
    reference_units = sum(row["reference_units"] or 0 for row in timing)
    term_total = sum(sample["reference_terms"] for sample in samples)
    recovered = sum(sample["terms_recalled"] for sample in recognized)
    number_total = sum(sample["reference_numbers"] for sample in samples)
    numbers = sum(sample["numbers_recalled"] for sample in recognized)
    credits = [sample["credits"] for sample in samples if sample.get("credits") is not None]
    audio = sum(sample["audio_seconds"] for sample in finished)
    wall = sum(sample["seconds"] for sample in finished)
    return {
        "scripts": len(samples),
        "completed": len(finished),
        "statuses": dict(Counter(sample["status"] for sample in samples)),
        "asr_scored": len(recognized),
        "terms_recovered": recovered,
        "reference_terms": term_total,
        "recall": recovered / term_total if term_total else None,
        "numbers_recovered": numbers,
        "reference_numbers": number_total,
        "number_recall": numbers / number_total if number_total else None,
        "audio_seconds": audio,
        "synthesis_wall_seconds": wall,
        "wall_seconds_per_narrated_minute": 60 * wall / audio if audio else None,
        "request_wall_seconds": _latency([sample["seconds"] for sample in finished]),
        "first_audio_seconds": _latency(
            [
                sample["first_audio_seconds"]
                for sample in finished
                if sample.get("first_audio_seconds") is not None
            ]
        ),
        "reported_credits": sum(credits) if credits else None,
        "credit_headers": len(credits),
        "submitted_characters": sum(sample.get("input_characters", 0) for sample in samples),
        "reported_model_revisions": sorted(
            {sample["revision"] for sample in finished if sample["revision"]}
        ),
        "timing": {
            "format": timing[0]["format"] if timing else None,
            "units_timed": sum(row["timed_units"] for row in timing),
            "reference_units": reference_units or None,
            "valid_timelines": sum(row["valid_timeline"] for row in timing),
            "caption_usable_scripts": sum(row["caption_usable"] is True for row in timing)
            if reference_units
            else None,
        },
    }


def score(bank: Path, inputs: Path, assets: Path, candidates: list[str], output: Path):
    scripts = read_bank(bank)
    results = {}
    recognizer = ParakeetTdtV2(assets)
    for candidate in candidates:
        root = inputs / candidate
        configuration = json.loads((root / "configuration.json").read_text(encoding="utf-8"))
        if configuration["script_bank"] != BANK_HASH or configuration["split"] != "development":
            raise EvaluationError("configuration does not match frozen development scripts")
        tracks = root / "playback"
        tracks.mkdir(exist_ok=True)
        samples = []
        for script in scripts:
            observation, media = _read_observation(root, script)
            _, reference_terms = term_counts(script, "")
            _, reference_numbers = term_counts(script, "", numeric=True)
            row = {
                "reference_terms": reference_terms,
                "reference_numbers": reference_numbers,
                **observation,
            }
            if media:
                track = tracks / (script["id"] + ".wav")
                audio_seconds = _normalized_audio(media, track)
                row["audio_seconds"] = audio_seconds
                row["timing"] = timing_counts(
                    candidate, script["text"], observation["timing"], audio_seconds
                )
                try:
                    recognition = recognize_recording(recognizer, track)
                    row["terms_recalled"], _ = term_counts(script, recognition.text)
                    row["numbers_recalled"], _ = term_counts(script, recognition.text, numeric=True)
                except (AsrError, AudioError):
                    pass
            samples.append(row)
        results[candidate] = {**summarize(samples), "configuration": configuration["configuration"]}
        print(f"{candidate}: {results[candidate]['asr_scored']} round trips scored")
    write_json(
        output,
        {
            "protocol": "RFC-008",
            "split": "development",
            "script_bank": BANK_HASH,
            "round_trip": "parakeet-tdt-0.6b-v2-int8-cpu",
            "candidates": results,
        },
    )


def prepare_listening(bank: Path, inputs: Path, candidates: list[str], deck: Path):
    scripts = read_bank(bank)
    tracks = {
        (row["id"], model): inputs / model / "playback" / (row["id"] + ".wav")
        for row in scripts
        for model in candidates
    }
    write_listening_deck(
        scripts, candidates, tracks, deck, {"split": "development", "script_bank": BANK_HASH}
    )


def write_listening_deck(
    scripts: list[dict],
    candidates: list[str],
    tracks: dict[tuple[str, str], Path],
    deck: Path,
    experiment: dict,
) -> None:
    if len(set(candidates)) < 2 or len(set(candidates)) != len(candidates):
        raise EvaluationError("listening requires distinct candidate configurations")
    pairs = list(combinations(sorted(candidates), 2))
    if not all(
        (track := tracks.get((row["id"], model))) and track.is_file()
        for row in scripts
        for model in candidates
    ):
        raise EvaluationError("listening requires a complete normalized comparison")
    deck.mkdir(parents=True, exist_ok=False)
    playback = deck / "listener"
    playback.mkdir()
    template = Path(__file__).with_name("tts_listening.html").read_text(encoding="utf-8")
    order = random.Random(secrets.randbits(64))
    order.shuffle(pairs)
    slots = list(range(len(scripts)))
    reversed_slots = {pair: set(order.sample(slots, len(slots) // 2)) for pair in pairs}
    mapping = {}
    # Each form contributes one pair per script. Across the forms, every script covers every pair.
    for form in range(len(pairs)):
        rows = []
        for slot, script in enumerate(scripts):
            script_id = script["id"]
            pair = pairs[(slot + form) % len(pairs)]
            if slot in reversed_slots[pair]:
                pair = pair[::-1]
            task = secrets.token_hex(12)
            names = [secrets.token_hex(12) + ".wav" for _ in pair]
            for candidate, name in zip(pair, names, strict=True):
                shutil.copyfile(tracks[script_id, candidate], playback / name)
            mapping[task] = {"script": script_id, "a": pair[0], "b": pair[1], "form": form + 1}
            rows.append({"task": task, "a": names[0], "b": names[1]})
        order.shuffle(rows)
        page = template.replace("__TASKS__", json.dumps(rows))
        (playback / f"form-{form + 1}.html").write_text(page, encoding="utf-8")
    write_json(
        deck / "private-map.json",
        {**experiment, "tasks": mapping},
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", type=Path, default=Path("eval/tts/scripts.json"))
    parser.add_argument("--input", type=Path, default=OUT_ROOT)
    commands = parser.add_subparsers(dest="action", required=True)
    measure = commands.add_parser("score")
    measure.add_argument("--asr-assets", type=Path, required=True)
    measure.add_argument("--output", type=Path, required=True)
    deck = commands.add_parser("prepare-listening")
    deck.add_argument("--output", type=Path, required=True)
    ratings = commands.add_parser("score-listening")
    ratings.add_argument("--private-map", type=Path, required=True)
    ratings.add_argument("--ratings", type=Path, nargs="+", required=True)
    ratings.add_argument("--output", type=Path, required=True)
    for command in (measure, deck):
        command.add_argument(
            "--candidates", nargs="+", choices=CANDIDATES, default=list(CANDIDATES)
        )
    args = parser.parse_args(argv)
    try:
        if args.action == "score":
            score(args.bank, args.input, args.asr_assets, args.candidates, args.output)
        elif args.action == "prepare-listening":
            prepare_listening(args.bank, args.input, args.candidates, args.output)
        else:
            write_json(args.output, score_ratings(args.private_map, args.ratings))
    except (EvaluationError, AsrError, OSError):
        parser.exit(1, "Could not process the narration measurements.\n")


if __name__ == "__main__":
    main()
