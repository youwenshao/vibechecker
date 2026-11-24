"""Stage publisher-labelled room background for local listening review."""

import argparse
import io
import tarfile
import wave
from collections import Counter
from hashlib import sha256 as hash_bytes
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import webrtcvad
from vibechecker_eval.registry import sha256
from vibechecker_eval.tts_dev import write_json

from .asr_whisper_parity import private

ARCHIVE = "https://merlin.fit.vutbr.cz/ReverbDB/BUT_ReverbDB_rel_19_06_RIR-Only.tgz"
ETAG = '"22ad5de1d-58a92c6c861a7"'
PREFIX_BYTES = 128 * 1024**2
PREFIX_SHA256 = "818052f0cf235a73e90bbd705c854889e27b8281e6ef2b7ee077d1199b2c2628"
ROOM = "VUT_FIT_L207"
SESSIONS = {"SpkID01_20171223_S": 2, "SpkID01_20171225_T": 24}
RATE = 16_000
FRAMES = 60 * RATE
VAD_FRAME_MS = 20
VAD_FRAME_BYTES = RATE * 2 * VAD_FRAME_MS // 1000
VAD_MODE = 0


def selected_paths() -> dict[str, tuple[str, int]]:
    return {
        f"./{ROOM}/MicID01/{session}/01/silence/silence_16kHz_60sec.v{version:02d}.wav": (
            session,
            version,
        )
        for session, count in SESSIONS.items()
        for version in range(count)
    }


def check_wave(recording: bytes) -> bytes:
    with wave.open(io.BytesIO(recording), "rb") as source:
        frames = source.getnframes()
        if (
            source.getnchannels(),
            source.getsampwidth(),
            source.getframerate(),
        ) != (1, 2, RATE) or abs(frames - FRAMES) > RATE // 100:
            raise ValueError("expected one minute of 16 kHz mono PCM")
        pcm = source.readframes(frames)
    if len(pcm) != frames * 2 or pcm == bytes(frames * 2):
        raise ValueError("truncated waveform or all-zero samples")
    return pcm


def screen(pcm: bytes) -> list[int]:
    detector = webrtcvad.Vad(VAD_MODE)
    return [
        offset // VAD_FRAME_BYTES * VAD_FRAME_MS
        for offset in range(0, len(pcm) - VAD_FRAME_BYTES + 1, VAD_FRAME_BYTES)
        if detector.is_speech(pcm[offset : offset + VAD_FRAME_BYTES], RATE)
    ]


def stage(prefix: Path, output: Path) -> dict:
    if prefix.stat().st_size != PREFIX_BYTES or sha256(prefix) != PREFIX_SHA256:
        raise ValueError("the archive prefix differs from the pinned room tone source")
    if output.exists():
        raise ValueError("choose a fresh review directory")
    expected = selected_paths()
    rows = []
    pcm_hashes = set()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as scratch:
        review = Path(scratch) / "review"
        recordings = review / "audio"
        recordings.mkdir(parents=True)
        with tarfile.open(prefix, "r|gz") as archive:
            for member in archive:
                if member.name not in expected:
                    continue
                if not member.isfile() or not 1_920_000 <= member.size <= 1_932_288:
                    raise ValueError("unexpected archive entry for a selected WAV")
                with archive.extractfile(member) as stream:
                    recording = stream.read()
                pcm = check_wave(recording)
                pcm_hash = hash_bytes(pcm).hexdigest()
                if pcm_hash in pcm_hashes:
                    raise ValueError("the selected microphone recordings repeat PCM")
                pcm_hashes.add(pcm_hash)
                session, take = expected.pop(member.name)
                relative = Path("audio") / f"{session}-{take:02d}.wav"
                (review / relative).write_bytes(recording)
                positives = screen(pcm)
                rows.append(
                    {
                        "publisher_path": member.name,
                        "source_session": session,
                        "audio": relative.as_posix(),
                        "audio_sha256": hash_bytes(recording).hexdigest(),
                        "pcm_sha256": pcm_hash,
                        "samples": len(pcm) // 2,
                        "vad_positive_frames": len(positives),
                        "vad_last_positive_ms": positives[-1] if positives else None,
                        "contains_speech_or_music": None,
                        "room_tone_confirmed": None,
                        "reviewer": None,
                    }
                )
                if not expected:
                    break
        if expected:
            raise ValueError("the archive prefix has missing review recordings")
        summary = {
            "archive_url": ARCHIVE,
            "archive_etag": ETAG,
            "prefix_sha256": PREFIX_SHA256,
            "prefix_bytes": PREFIX_BYTES,
            "license": "CC-BY-4.0",
            "room": ROOM,
            "microphone": "01",
            "clips_per_session": dict(Counter(row["source_session"] for row in rows)),
            "candidate_seconds": sum(row["samples"] for row in rows) / RATE,
            "confirmed_seconds": 0,
            "listening_triage": {
                "detector": "webrtcvad-wheels",
                "version": version("webrtcvad-wheels"),
                "mode": VAD_MODE,
                "frame_ms": VAD_FRAME_MS,
                "positive_frame_seconds": sum(row["vad_positive_frames"] for row in rows)
                * VAD_FRAME_MS
                / 1000,
                "recordings_positive_at_or_after_one_second": sum(
                    (row["vad_last_positive_ms"] or 0) >= 1000 for row in rows
                ),
            },
        }
        write_json(review / "review.json", {**summary, "recordings": rows})
        summary["review_manifest_sha256"] = sha256(review / "review.json")
        write_json(review / "summary.json", summary)
        review.rename(output)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        summary = stage(private(args.prefix), private(args.output))
    except (OSError, EOFError, ValueError, tarfile.TarError, wave.Error) as error:
        parser.exit(1, f"Room tone review could not be staged. {error}\n")
    print(f"Staged {summary['candidate_seconds']:.3f} seconds for room tone review.")


if __name__ == "__main__":
    main()
