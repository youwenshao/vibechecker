"""Prepare a deterministic adult read-speech diagnostic from OpenSLR 101."""

import argparse
import io
import json
import random
import tarfile
import wave
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from vibechecker_eval.asr_data import SEED, Recording
from vibechecker_eval.registry import sha256 as file_sha256

SOURCE = "speechocean762"
ARCHIVE_SHA256 = "876c34b828c2ebcc35ba2ff1ba5947d50e6b0162fc4a4af91db0942422b3bdd5"
SPEAKER_SAMPLE = 24
UTTERANCES_PER_SPEAKER = 2
PRIVATE = Path("eval/data")


def _metadata(archive_path: Path) -> tuple[dict[str, int], dict[str, list[tuple[str, str]]]]:
    tables = {}
    names = ("spk2age", "utt2spk", "text")
    needed = {f"{SOURCE}/{split}/{name}" for split in ("train", "test") for name in names}
    with tarfile.open(archive_path, "r|gz") as archive:
        for member in archive:
            if member.isfile() and member.name in needed:
                with archive.extractfile(member) as entry:
                    tables[member.name] = dict(
                        line.split(maxsplit=1) for line in entry.read().decode().splitlines()
                    )
    ages = {}
    speech = defaultdict(list)
    for split in ("train", "test"):
        speaker_age, speaker_by_utterance, prompts = (
            tables[f"{SOURCE}/{split}/{name}"] for name in names
        )
        if speaker_by_utterance.keys() != prompts.keys():
            raise ValueError("publisher prompts and utterance metadata disagree")
        for speaker, value in speaker_age.items():
            age = int(value)
            if ages.setdefault(speaker, age) != age:
                raise ValueError("publisher age metadata disagree")
        for utterance, speaker in speaker_by_utterance.items():
            speech[speaker].append((utterance, prompts[utterance]))
    return ages, speech


def _extract(
    archive_path: Path, output: Path, chosen: dict[str, tuple[str, str, str]]
) -> list[Recording]:
    rows = []
    with tarfile.open(archive_path, "r|gz") as archive:
        for member in archive:
            if member.name not in chosen:
                continue
            if not member.isfile():
                raise ValueError("unexpected audio member")
            utterance, speaker, prompt = chosen[member.name]
            with archive.extractfile(member) as entry:
                pcm_file = entry.read()
            with wave.open(io.BytesIO(pcm_file)) as audio:
                if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (
                    16000,
                    1,
                    2,
                ):
                    raise ValueError("expected original mono 16 kHz PCM16")
                seconds = audio.getnframes() / audio.getframerate()
            recording_id = f"{SOURCE}-{utterance}"
            filename = f"{recording_id}.wav"
            (output / filename).write_bytes(pcm_file)
            rows.append(
                Recording(
                    id=recording_id,
                    source=SOURCE,
                    audio=filename,
                    audio_sha256=sha256(pcm_file).hexdigest(),
                    speakers=(f"{SOURCE}-speaker-{speaker}",),
                    session=recording_id,
                    accent="chinese",
                    seconds=seconds,
                    reference=prompt,
                    development_only=True,
                )
            )
    if len(rows) != len(chosen):
        raise ValueError("incomplete adult audio sample")
    return sorted(rows, key=lambda row: row.id)


def prepare(archive_path: Path, output: Path) -> dict:
    if not output.resolve().is_relative_to(PRIVATE.resolve()):
        raise ValueError("intake belongs under ignored eval/data")
    if file_sha256(archive_path) != ARCHIVE_SHA256:
        raise ValueError("archive checksum does not match")
    ages, speech = _metadata(archive_path)
    eligible = sorted(speaker for speaker in speech if ages[speaker] >= 18)
    rng = random.Random(SEED)
    chosen = {}
    for speaker in rng.sample(eligible, SPEAKER_SAMPLE):
        for utterance, prompt in rng.sample(sorted(speech[speaker]), UTTERANCES_PER_SPEAKER):
            path = f"{SOURCE}/WAVE/SPEAKER{speaker}/{utterance}.WAV"
            chosen[path] = utterance, speaker, prompt
    output.mkdir(parents=True, exist_ok=False)
    rows = _extract(archive_path, output, chosen)
    (output / "inventory.json").write_text(
        json.dumps([row.model_dump(mode="json") for row in rows], indent=2) + "\n",
        encoding="utf8",
    )
    return {
        "source": SOURCE,
        "archive_sha256": ARCHIVE_SHA256,
        "seed": SEED,
        "publisher_speakers": len(speech),
        "publisher_utterances": sum(map(len, speech.values())),
        "eligible_adult_speakers": len(eligible),
        "eligible_adult_utterances": sum(len(speech[speaker]) for speaker in eligible),
        "sampled_speakers": SPEAKER_SAMPLE,
        "sampled_utterances": len(rows),
        "sampled_seconds": round(sum(row.seconds for row in rows), 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.archive, args.output), indent=2))
    except (KeyError, OSError, ValueError, tarfile.TarError, wave.Error):
        parser.exit(2, "Speechocean762 intake could not prepare the pinned adult sample.\n")


if __name__ == "__main__":
    main()
