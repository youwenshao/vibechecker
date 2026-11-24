"""Stage and export the four publisher DEMAND indoor room-tone reviews."""

import argparse
import io
import json
import wave
from hashlib import file_digest, md5, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from vibechecker_eval.asr_data import Recording
from vibechecker_eval.registry import sha256 as file_sha256
from vibechecker_eval.tts_dev import write_json

from .asr_whisper_parity import private
from .but_room_tone_review import (
    FRAMES,
    RATE,
    REVIEW_FIELDS,
    approved_rows,
    read_pinned_review,
    screen,
)

SOURCE = "https://zenodo.org/records/1227121"
ENVIRONMENTS = {
    "DKITCHEN": "7ffbf52d7f4699f96927846103dc8788",
    "DLIVING": "46741384d9e434a0bd8b3ec1830b6052",
    "DWASHING": "7e5ee9437ce9409c5f9a779b6212a240",
    "OOFFICE": "7b61cc2d182d5a654cb9c3101ddd4041",
}
CHANNEL = "ch01.wav"
WINDOWS = 5
SOURCE_FRAMES = WINDOWS * FRAMES + 64
REVIEW_CONTENT_SHA256 = "23f73265852ff3745969a7eae06cf6a43a678509f026d8b0eb606606f7dbf098"


def stage(corpus: Path, output: Path) -> None:
    if output.exists():
        raise ValueError("choose a fresh review directory")
    recordings, archives = [], []
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as scratch:
        review = Path(scratch) / "review"
        (review / "audio").mkdir(parents=True)
        for room, checksum in ENVIRONMENTS.items():
            path = corpus / f"{room}_16k.zip"
            with path.open("rb") as stream:
                if file_digest(stream, lambda: md5(usedforsecurity=False)).hexdigest() != checksum:
                    raise ValueError("archive differs from the publisher's checksum")
            with ZipFile(path) as archive:
                member = archive.getinfo(f"{room}/{CHANNEL}")
                if not WINDOWS * FRAMES * 2 < member.file_size <= WINDOWS * FRAMES * 2 + 4096:
                    raise ValueError("unexpected publisher WAV size")
                raw = archive.read(member)
            with wave.open(io.BytesIO(raw)) as audio:
                if (
                    audio.getnchannels(),
                    audio.getsampwidth(),
                    audio.getframerate(),
                    audio.getnframes(),
                ) != (1, 2, RATE, SOURCE_FRAMES):
                    raise ValueError("expected five minutes of publisher mono 16 kHz PCM")
                for index in range(WINDOWS):
                    pcm = audio.readframes(FRAMES)
                    if len(pcm) != 2 * FRAMES or pcm == bytes(2 * FRAMES):
                        raise ValueError("missing or empty publisher PCM")
                    relative = f"audio/{room.lower()}-{index + 1:02}.wav"
                    with wave.open(str(review / relative), "wb") as wav:
                        wav.setparams((1, 2, RATE, FRAMES, "NONE", "not compressed"))
                        wav.writeframes(pcm)
                    positives = screen(pcm)
                    recordings.append(
                        {
                            "room": room,
                            "start_ms": index * 60_000,
                            "samples": FRAMES,
                            "audio": relative,
                            "audio_sha256": file_sha256(review / relative),
                            "pcm_sha256": sha256(pcm).hexdigest(),
                            "vad_positive_frames": len(positives),
                            **dict.fromkeys(REVIEW_FIELDS),
                        }
                    )
            archives.append(
                {
                    "room": room,
                    "archive": f"{SOURCE}/files/{path.name}?download=1",
                    "publisher_md5": checksum,
                    "archive_sha256": file_sha256(path),
                    "publisher_wav_sha256": sha256(raw).hexdigest(),
                    "publisher_samples": SOURCE_FRAMES,
                }
            )
        if len({row["pcm_sha256"] for row in recordings}) != len(recordings):
            raise ValueError("the selected room windows repeat PCM")
        write_json(
            review / "review.json",
            {
                "source": SOURCE,
                "license": "CC-BY-SA-3.0",
                "channel": CHANNEL,
                "archives": archives,
                "recordings": recordings,
                "candidate_seconds": len(recordings) * FRAMES // RATE,
            },
        )
        read_pinned_review(review / "review.json", REVIEW_CONTENT_SHA256)
        review.rename(output)


def reviewed_recordings(sheet: Path, audio_root: Path) -> list[Recording]:
    recordings = []
    for row in approved_rows(read_pinned_review(sheet, REVIEW_CONTENT_SHA256)):
        room = f"demand-{row['room'].lower()}"
        audio = (sheet.parent / row["audio"]).resolve()
        recording = Recording(
            id=f"{room}-{row['start_ms']}",
            source="demand-room-tone",
            kind="silence",
            audio=audio.relative_to(audio_root).as_posix(),
            audio_sha256=row["audio_sha256"],
            seconds=row["samples"] / RATE,
            reference="",
            speakers=(room,),
            session=room,
        )
        recording.checked_audio(audio_root)
        recordings.append(recording)
    if not recordings:
        raise ValueError("no clips have affirmative listening decisions")
    return recordings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="publisher ZIP directory or reviewed sheet")
    parser.add_argument("output", type=Path)
    parser.add_argument("--admit-reviewed", action="store_true")
    parser.add_argument("--audio-root", type=Path, default=Path("eval/data"))
    args = parser.parse_args()
    try:
        source, output = private(args.source), private(args.output)
        if args.admit_reviewed:
            rows = reviewed_recordings(source, private(args.audio_root))
            with output.open("x", encoding="utf8", newline="\n") as stream:
                json.dump([row.model_dump(mode="json") for row in rows], stream, indent=2)
                stream.write("\n")
        else:
            stage(source, output)
        print(output)
    except (BadZipFile, EOFError, KeyError, TypeError, ValueError, OSError, wave.Error):
        parser.exit(1, "Could not validate the DEMAND recording archives or review sheet.\n")


if __name__ == "__main__":
    main()
