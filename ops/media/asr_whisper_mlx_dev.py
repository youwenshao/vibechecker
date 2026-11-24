"""Measure Whisper large-v3 MLX on the existing local development inputs."""

import argparse
import json
import os
import subprocess
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from vibechecker_eval.asr_data import ACCENTS, Prediction, inventory, validate_splits
from vibechecker_eval.asr_metrics import wer
from vibechecker_eval.registry import sha256
from vibechecker_media.asr import Recognition, _samples, _timed_word, recognize_recording
from vibechecker_media.audio import AudioChunk, AudioError, verify_lecture
from vibechecker_media.text import normalized_words

CONFIGURATION = Path("eval/asr/whisper-mlx.json")


class WhisperMlx:
    supports_glossary = False

    def __init__(self, weights: Path):
        from mlx_whisper import transcribe

        self.transcribe = transcribe
        self.weights = str(weights.resolve())

    def recognize(self, chunk: AudioChunk, _terms: tuple[str, ...]) -> Recognition:
        result = self.transcribe(
            _samples(chunk),
            path_or_hf_repo=self.weights,
            language="en",
            task="transcribe",
            verbose=None,
            fp16=True,
            temperature=0.0,
            condition_on_previous_text=False,
            word_timestamps=True,
        )
        words = tuple(
            word
            for segment in result["segments"]
            for item in segment.get("words", ())
            if (word := _timed_word(item["word"].strip(), float(item["start"]), float(item["end"])))
            is not None
        )
        return Recognition(result["text"], words)


def timing(result: Recognition, duration_ms: int) -> dict:
    hypothesis_words = len(normalized_words(result.text))
    timed_words = sum(len(normalized_words(word.text)) for word in result.words)
    return {
        "hypothesis_words": hypothesis_words,
        "timed_words": timed_words,
        "timed_fraction": timed_words / hypothesis_words if hypothesis_words else None,
        "valid_bounded_intervals": bool(result.words)
        and all(0 <= word.start_ms < word.end_ms <= duration_ms for word in result.words),
        "monotonic_word_starts": bool(result.words)
        and all(
            first.start_ms <= second.start_ms
            for first, second in zip(result.words, result.words[1:])
        ),
    }


def apptek(provider: WhisperMlx, manifest: Path, spec: dict) -> dict:
    digest = sha256(manifest)
    if digest != spec["apptek_dev_sha256"]:
        raise ValueError("expected the original frozen AppTek development inventory")
    rows = inventory(manifest)
    groups = validate_splits(rows)
    checked = [(row, row.checked_audio(manifest.parent)) for row in rows]
    if {row.split for row in rows} != {"dev"} or {row.accent for row in rows} != set(ACCENTS):
        raise ValueError("expected the five development accent slices")
    predictions, observations = {}, {}
    for row, path in checked:
        chunks = 0

        def count(_end_ms):
            nonlocal chunks
            chunks += 1

        start = perf_counter()
        result = recognize_recording(provider, path, on_chunk=count)
        seconds = perf_counter() - start
        predictions[row.id, "plain"] = Prediction(
            id=row.id, arm="plain", text=result.text, seconds=seconds
        )
        observations[row.accent] = {
            "audio_seconds": row.seconds,
            "recognition_seconds": seconds,
            "chunks": chunks,
            **timing(result, round(row.seconds * 1000)),
        }
    for accent, item in observations.items():
        item["wer"] = wer([row for row in rows if row.accent == accent], predictions, groups)
    return {
        "inventory_sha256": digest,
        "wer": wer(rows, predictions, groups),
        "accents": observations,
    }


def court(provider: WhisperMlx, audio: Path, spec: dict) -> dict:
    digest = sha256(audio)
    if digest != spec["court_opus_sha256"]:
        raise ValueError("expected the archived two-hour court development fixture")
    chunks, next_progress_ms = 0, 300_000

    def progress(end_ms):
        nonlocal chunks, next_progress_ms
        chunks += 1
        if end_ms >= next_progress_ms:
            print(f"Processed through {end_ms / 60_000:.1f} audio minutes", flush=True)
            next_progress_ms += 300_000

    with audio.open("rb") as stream:
        start = perf_counter()
        duration_ms = verify_lecture(stream, reserved_seconds=7200, checkpoint=lambda: None)
        verified = perf_counter()
        result = recognize_recording(provider, stream, on_chunk=progress)
        finished = perf_counter()
    if duration_ms != 7_200_000:
        raise ValueError("decoded court audio duration differs")
    return {
        "audio_sha256": digest,
        "audio_seconds": duration_ms / 1000,
        "chunks": chunks,
        "verification_seconds": verified - start,
        "recognition_seconds": finished - verified,
        **timing(result, duration_ms),
    }


def run(args) -> dict:
    if (
        not args.output.resolve().is_relative_to(Path("eval/data").resolve())
        or args.output.exists()
    ):
        raise ValueError("choose a fresh output under ignored eval/data")
    configuration = json.loads(CONFIGURATION.read_bytes())
    observed_versions = {
        name: version(name)
        for name in (*configuration["runtime"], "numpy", "numba", "webrtcvad-wheels")
    }
    if any(observed_versions[name] != value for name, value in configuration["runtime"].items()):
        raise ValueError("installed MLX runtime differs from the pinned configuration")
    if (args.model_dir / "weights.safetensors").exists():
        raise ValueError("an alternate weights file would override the verified checkpoint")
    if any(
        sha256(args.model_dir / name) != sha
        for name, sha in configuration["weights_sha256"].items()
    ):
        raise ValueError("Whisper MLX weights differ from the pinned configuration")
    decoder = subprocess.run(
        ["ffmpeg", "-version"], capture_output=True, text=True, check=True, timeout=10
    ).stdout.splitlines()[0]
    os.environ["HF_HUB_OFFLINE"] = "1"
    started = perf_counter()
    import mlx.core as mx

    mx.set_default_device(mx.gpu)
    provider = WhisperMlx(args.model_dir)
    initialized = perf_counter()
    measurement, input_path = (
        (apptek, args.apptek_inventory) if args.apptek_inventory else (court, args.court_opus)
    )
    observed = measurement(provider, input_path, configuration)
    finished = perf_counter()
    return {
        "protocol": "RFC-007",
        "split": "dev",
        "configuration_sha256": sha256(CONFIGURATION),
        "benchmark_sha256": sha256(Path(__file__)),
        "adapter_sha256": sha256(Path(recognize_recording.__code__.co_filename)),
        "decoder": decoder,
        "runtime": observed_versions,
        "metal_device": mx.device_info()["device_name"],
        "runtime_setup_seconds": initialized - started,
        "total_wall_seconds": finished - started,
        "measurements": observed,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--apptek-inventory", type=Path)
    source.add_argument("--court-opus", type=Path)
    args = parser.parse_args()
    try:
        report = run(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf8") as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write("\n")
    except (
        AudioError,
        ImportError,
        OSError,
        RuntimeError,
        KeyError,
        ValueError,
        subprocess.SubprocessError,
    ):
        parser.exit(1, "Could not validate or complete local Whisper MLX development inference.\n")


if __name__ == "__main__":
    main()
