"""Stage room background for listening, or export reviewed clips for the ASR inventory."""

import argparse
import io
import json
import tarfile
import wave
from collections import Counter
from hashlib import sha256 as hash_bytes
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import webrtcvad
from vibechecker_eval.asr_data import Recording
from vibechecker_eval.registry import sha256
from vibechecker_eval.tts_dev import write_json

from .asr_whisper_parity import private

ARCHIVE = "https://merlin.fit.vutbr.cz/ReverbDB/BUT_ReverbDB_rel_19_06_RIR-Only.tgz"
ETAG = '"22ad5de1d-58a92c6c861a7"'
PREFIX_BYTES = 128 * 1024**2
PREFIX_SHA256 = "818052f0cf235a73e90bbd705c854889e27b8281e6ef2b7ee077d1199b2c2628"
REVIEW_CONTENT_SHA256 = "edda6cf36585439c15c78291772257b4759f3ef37b67ebb0457f7f54f66a5328"
REVIEW_FIELDS = ("contains_speech_or_music", "room_tone_confirmed", "reviewer")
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


def read_pinned_review(sheet: Path, expected_sha256: str) -> list[dict]:
    review = json.loads(sheet.read_bytes())
    if not isinstance(review, dict) or not isinstance(review.get("recordings"), list):
        raise TypeError("invalid listening sheet")
    rows = review["recordings"]
    if any(not isinstance(row, dict) for row in rows):
        raise TypeError("invalid listening sheet")
    baseline = {
        **review,
        "recordings": [{**row, **dict.fromkeys(REVIEW_FIELDS)} for row in rows],
    }
    canonical = json.dumps(
        baseline, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    if hash_bytes(canonical).hexdigest() != expected_sha256:
        raise ValueError("the listening sheet differs from the pinned review outside the decisions")
    return rows


def approved_rows(rows: list[dict]):
    for row in rows:
        if row.get("room_tone_confirmed") is True and row.get("contains_speech_or_music") is False:
            reviewer = row.get("reviewer")
            if not isinstance(reviewer, str) or not reviewer.strip():
                raise ValueError("a confirmed clip is missing its reviewer")
            yield row


def reviewed_recordings(sheet: Path, audio_root: Path) -> list[Recording]:
    recordings = []
    room = f"but-reverbdb-{ROOM.lower()}"
    for row in approved_rows(read_pinned_review(sheet, REVIEW_CONTENT_SHA256)):
        filename = Path(row["audio"])
        path = (sheet.parent / filename).resolve()
        recording = Recording(
            id=f"{room}-{filename.stem.lower()}",
            source="but-reverbdb",
            kind="silence",
            audio=path.relative_to(audio_root).as_posix(),
            audio_sha256=row["audio_sha256"],
            seconds=row["samples"] / RATE,
            reference="",
            speakers=(room,),
            session=f"{room}-{row['source_session'].lower()}",
        )
        recording.checked_audio(audio_root)
        recordings.append(recording)
    if not recordings:
        raise ValueError("no clips have affirmative listening decisions")
    return recordings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="archive prefix or reviewed listening sheet")
    parser.add_argument("output", type=Path)
    parser.add_argument("--admit-reviewed", action="store_true")
    parser.add_argument("--audio-root", type=Path, default=Path("eval/data"))
    args = parser.parse_args()
    try:
        source, output = private(args.source), private(args.output)
        if args.admit_reviewed:
            rows = reviewed_recordings(source, private(args.audio_root))
            with output.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump([row.model_dump(mode="json") for row in rows], stream, indent=2)
                stream.write("\n")
            print(f"Exported {len(rows)} reviewed clips for the ASR inventory.")
            return
        summary = stage(source, output)
    except (OSError, EOFError, TypeError, ValueError, tarfile.TarError, wave.Error) as error:
        parser.exit(1, f"Room tone evidence could not be prepared. {error}\n")
    print(f"Staged {summary['candidate_seconds']:.3f} seconds for room tone review.")


if __name__ == "__main__":
    main()
