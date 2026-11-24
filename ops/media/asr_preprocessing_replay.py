"""Compare the lecture worker's verified duration, PCM and provider audio across hosts."""

import argparse
import json
import platform
import re
import subprocess
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from vibechecker_media.asr_runtime import Settings, capture
from vibechecker_media.asr_runtime import sha256 as file_sha256
from vibechecker_media.audio import AudioError, _frames, audio_chunks, verify_lecture

PRIVATE = Path("eval/data")
PROTOCOL = "RFC-007"


def private(path: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(PRIVATE.resolve()):
        raise ValueError("preprocessing replay inputs and captures belong under ignored eval/data")
    return resolved


def capture_upload(path: Path, reserved_seconds: int) -> dict:
    with path.open("rb") as recording:
        start = perf_counter()
        duration = verify_lecture(recording, reserved_seconds, lambda: None)
        verified = perf_counter()
        chunks = [
            [chunk.start_ms, chunk.duration_ms, sha256(chunk.wav()).hexdigest()]
            for chunk in audio_chunks(recording)
        ]
        chunked = perf_counter()
        pcm = sha256()
        for frame in _frames(recording):
            pcm.update(frame)
    return {
        "duration_ms": duration,
        "pcm_sha256": pcm.hexdigest(),
        "chunks": chunks,
        "verify_seconds": round(verified - start, 3),
        "chunk_seconds": round(chunked - verified, 3),
    }


def record(manifest: Path) -> dict:
    payload = manifest.read_bytes()
    inputs = json.loads(payload)
    observations = {}
    for label, item in inputs.items():
        path = private(manifest.parent / item["audio"])
        reserved_seconds = item["reserved_seconds"]
        if (
            not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", label)
            or not path.is_relative_to(manifest.parent)
            or type(reserved_seconds) is not int
            or not 0 < reserved_seconds <= 10_800
            or path.stat().st_size == 0
        ):
            raise ValueError("invalid preprocessing replay fixture")
        digest = file_sha256(path)
        if digest != item["audio_sha256"]:
            raise ValueError("preprocessing replay upload checksum differs")
        observations[label] = {
            "audio_sha256": digest,
            "audio_bytes": path.stat().st_size,
            "reserved_seconds": reserved_seconds,
            **capture_upload(path, reserved_seconds),
        }
    if not observations:
        raise ValueError("preprocessing replay requires at least one fixture")
    probe = subprocess.run(
        ["ffprobe", "-version"], capture_output=True, text=True, check=True, timeout=10
    ).stdout.splitlines()[0]
    return {
        "protocol": PROTOCOL,
        "manifest_sha256": sha256(payload).hexdigest(),
        "host": {"system": platform.system(), "architecture": platform.machine()},
        "runtime": capture(Settings(candidate="scribe-v3", zero_retention=True), None),
        "ffprobe": probe,
        "fixtures": observations,
    }


def compare(baseline: Path, alternate: Path) -> dict:
    payloads = [path.read_bytes() for path in (baseline, alternate)]
    reports = [json.loads(payload) for payload in payloads]
    first, second = reports
    comparison = first["fixtures"]
    if (
        any(report["protocol"] != PROTOCOL for report in reports)
        or first["manifest_sha256"] != second["manifest_sha256"]
        or comparison.keys() != second["fixtures"].keys()
        or not comparison
    ):
        raise ValueError("preprocessing captures used different fixtures")

    matches = {}
    for label, source in comparison.items():
        target = second["fixtures"][label]
        inputs = ("audio_sha256", "audio_bytes", "reserved_seconds")
        if any(source[key] != target[key] for key in inputs):
            raise ValueError("preprocessing captures used different upload bytes or reservations")
        source_chunks = {(start, length): digest for start, length, digest in source["chunks"]}
        target_chunks = {(start, length): digest for start, length, digest in target["chunks"]}
        if len(source_chunks) != len(source["chunks"]) or len(target_chunks) != len(
            target["chunks"]
        ):
            raise ValueError("preprocessing capture repeated a chunk")
        common = source_chunks.keys() & target_chunks.keys()
        same_duration = source["duration_ms"] == target["duration_ms"]
        same_pcm = source["pcm_sha256"] == target["pcm_sha256"]
        identical_input = same_duration and same_pcm and source["chunks"] == target["chunks"]
        matches[label] = {
            **{key: source[key] for key in inputs},
            "duration_ms": [source["duration_ms"], target["duration_ms"]],
            "decoded_pcm_matches": same_pcm,
            "chunks": [len(source_chunks), len(target_chunks)],
            "matching_chunk_boundaries": len(common),
            "matching_chunk_wavs": sum(source_chunks[key] == target_chunks[key] for key in common),
            "verify_seconds": [source["verify_seconds"], target["verify_seconds"]],
            "chunk_seconds": [source["chunk_seconds"], target["chunk_seconds"]],
            "prepared_input_identical": identical_input,
        }
    return {
        "protocol": PROTOCOL,
        "split": "development",
        "manifest_sha256": first["manifest_sha256"],
        "captures_sha256": [sha256(payload).hexdigest() for payload in payloads],
        "hosts": [
            {key: report[key] for key in ("host", "runtime", "ffprobe")} for report in reports
        ],
        "runtime_fields_differing": sorted(
            key for key, value in first["runtime"].items() if second["runtime"].get(key) != value
        ),
        "fixtures": matches,
        "all_prepared_inputs_identical": all(
            row["prepared_input_identical"] for row in matches.values()
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("capture")
    run.add_argument("manifest", type=Path)
    run.add_argument("output", type=Path)
    check = actions.add_parser("compare")
    check.add_argument("baseline", type=Path)
    check.add_argument("alternate", type=Path)
    check.add_argument("--enforce", action="store_true", help="Require identical prepared inputs")
    args = parser.parse_args()
    try:
        if args.action == "capture":
            output = private(args.output)
            if output.exists():
                raise ValueError("capture already exists")
            data = record(private(args.manifest))
            with output.open("x", encoding="utf8", newline="\n") as file:
                file.write(json.dumps(data, indent=2) + "\n")
        else:
            result = compare(private(args.baseline), private(args.alternate))
            print(json.dumps(result, indent=2))
            return int(args.enforce and not result["all_prepared_inputs_identical"])
    except (AudioError, KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        parser.exit(2, "Could not verify or compare the preprocessing captures.\n")


if __name__ == "__main__":
    raise SystemExit(main())
