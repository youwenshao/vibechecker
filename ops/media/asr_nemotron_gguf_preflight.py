"""Check whether the pinned Nemotron GGUF can transcribe on the local CPU."""

import argparse
import json
import subprocess
import tarfile
from hashlib import file_digest
from pathlib import Path
from resource import RUSAGE_CHILDREN, getrusage
from tempfile import TemporaryDirectory
from time import perf_counter


def verify(path: Path, digest: str) -> None:
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Checksum mismatch for {path.name}")


def probe(args, configuration: dict, directory: Path) -> dict:
    runtime = configuration["runtime"]
    decoding = configuration["decoding"]
    preflight = configuration["preflight"]
    archive = args.assets / "runtime" / runtime["archive"]
    weights = args.assets / "weights"
    verify(archive, runtime["archive_sha256"])
    verify(args.audio, preflight["audio_sha256"])
    for name, checksum in configuration["weights_sha256"].items():
        verify(weights / name, checksum)
    with tarfile.open(archive) as bundle:
        bundle.extractall(directory, filter="data")
    binary = directory / archive.name.removesuffix(".tar.gz") / "bin" / "nemo-speech"
    response = directory / "transcript.json"
    command = [
        str(binary),
        "transcribe",
        str(args.audio),
        "--model",
        str(weights / configuration["decoder"]),
        "--salm-encoder",
        str(weights / configuration["encoder"]),
        "--device",
        decoding["device"],
        "--language",
        decoding["language"],
        "--instruction",
        decoding["instruction"],
        "--format",
        "json",
        "--output",
        str(response),
    ]
    if decoding["word_times"]:
        command.append("--word-times")
    for name, value in decoding["overrides"].items():
        command.extend((f"--{name}", str(value)))
    started = perf_counter()
    subprocess.run(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=runtime["timeout_seconds"],
        check=True,
    )
    elapsed = perf_counter() - started
    transcript = json.loads(response.read_bytes())
    words = transcript["words"]
    valid_times = [
        word for word in words if 0 <= word["start"] < word["end"] <= preflight["seconds"]
    ]
    return {
        "transcript_words": len(transcript["text"].split()),
        "native_timed_words": len(words),
        "valid_timed_words": len(valid_times),
        "wall_seconds": elapsed,
        "peak_rss_bytes": getrusage(RUSAGE_CHILDREN).ru_maxrss * 1024,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configuration", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    args = parser.parse_args()
    configuration = json.loads(args.configuration.read_bytes())
    try:
        with TemporaryDirectory() as temporary:
            result = probe(args, configuration, Path(temporary))
    except subprocess.TimeoutExpired:
        parser.exit(1, "Nemotron CPU preflight timed out.\n")
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"Nemotron CPU preflight exited with status {error.returncode}.\n")
    print(json.dumps(result, indent=2))
    if not result["transcript_words"] or not result["valid_timed_words"]:
        parser.exit(1, "Nemotron CPU preflight returned no text or valid native word times.\n")


if __name__ == "__main__":
    main()
