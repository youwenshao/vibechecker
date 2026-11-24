"""Run a local development timing trial with the lecture worker's decoder and ASR."""

import argparse
import hashlib
import json
import subprocess
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from vibechecker_media.asr import ParakeetTdtV2, recognize_recording
from vibechecker_media.audio import verify_lecture


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(audio, models, output, *, reserved_seconds, threads, vad):
    if not output.resolve().is_relative_to(Path("eval/data").resolve()):
        raise ValueError("trial observations must be under ignored eval/data")
    configuration = {
        "candidate": "parakeet-tdt-0.6b-v2",
        "precision": "int8",
        "provider": "CPUExecutionProvider",
        "threads": threads,
        "vad": vad,
        "decoder": subprocess.run(
            ["ffmpeg", "-version"], capture_output=True, text=True, check=True, timeout=10
        ).stdout.splitlines()[0],
        "runtime": {name: version(name) for name in ("onnx-asr", "onnxruntime")},
        "artifact_sha256": {
            path.name: sha256(path) for path in sorted(models.iterdir()) if path.is_file()
        },
        "audio_sha256": sha256(audio),
        "word_ends": "last token start plus one encoder frame, capped at chunk end",
    }
    output.mkdir(parents=True, exist_ok=False)
    (output / "configuration.json").write_text(json.dumps(configuration, indent=2) + "\n")
    start = perf_counter()
    provider = ParakeetTdtV2(models, intra_threads=threads)
    initialized = perf_counter()
    elapsed, chunks, checkpoint_ms = 0.0, 0, 300_000

    def progress(end_ms):
        nonlocal chunks, checkpoint_ms
        chunks += 1
        if end_ms >= checkpoint_ms:
            print(f"Processed through {end_ms / 60000:.1f} audio minutes", flush=True)
            checkpoint_ms += 300_000

    if reserved_seconds is not None:
        with audio.open("rb") as stream:
            duration_ms = verify_lecture(stream, reserved_seconds, lambda: None)
            elapsed = perf_counter() - initialized
            print(f"Upload verification completed in {elapsed:.2f}s", flush=True)
            recognized = recognize_recording(provider, stream, vad=vad, on_chunk=progress)
    else:
        duration_ms = None
        recognized = recognize_recording(provider, audio, vad=vad, on_chunk=progress)
    finished = perf_counter()
    stats = {
        "development_only": True,
        "decoded_duration_ms": duration_ms,
        "chunks": chunks,
        "initialization_seconds": initialized - start,
        "verification_seconds": elapsed,
        "decode_and_recognition_seconds": finished - initialized - elapsed,
        "local_total_seconds": finished - start,
    }
    observation = {
        **stats,
        "text": recognized.text,
        "words": [
            {"text": word.text, "start_ms": word.start_ms, "end_ms": word.end_ms}
            for word in recognized.words
        ],
    }
    (output / "observation.json").write_text(
        json.dumps(observation, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(stats), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("models", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reserved-seconds", type=int)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--no-vad", action="store_true", help="Send silence directly to ASR")
    args = parser.parse_args()
    run(
        args.audio,
        args.models,
        args.output,
        reserved_seconds=args.reserved_seconds,
        threads=args.threads,
        vad=not args.no_vad,
    )
