"""Capture and verify the recognizer configuration used by locked ASR runs."""

from __future__ import annotations

import argparse
import inspect
import json
import os
import subprocess
from hashlib import sha256 as hash_bytes
from importlib.metadata import version
from pathlib import Path
from typing import Literal

import httpx
from vibechecker_media import asr, audio

from .asr_data import Record
from .registry import sha256

MODELS = {
    "scribe-v3": asr.Scribe,
    "assemblyai-stt-3.7": asr.AssemblyAsr,
    "whisper-large-v3": asr.WhisperLargeV3,
    "parakeet-tdt-0.6b-v2": asr.ParakeetTdtV2,
}
_FILES = {
    "whisper-large-v3": (
        "config.json",
        "model.bin",
        "preprocessor_config.json",
        "tokenizer.json",
        "vocabulary.json",
    ),
    "parakeet-tdt-0.6b-v2": (
        "config.json",
        "decoder_joint-model.int8.onnx",
        "encoder-model.int8.onnx",
        "nemo128.onnx",
        "vocab.txt",
    ),
}
_PACKAGES = {
    "whisper-large-v3": ("faster-whisper", "ctranslate2", "numpy", "tokenizers"),
    "parakeet-tdt-0.6b-v2": ("onnx-asr", "onnxruntime", "numpy"),
    "scribe-v3": ("httpx",),
    "assemblyai-stt-3.7": ("httpx",),
}


class Settings(Record):
    candidate: Literal[
        "scribe-v3", "assemblyai-stt-3.7", "whisper-large-v3", "parakeet-tdt-0.6b-v2"
    ]
    device: Literal["cpu", "cuda"] = "cpu"
    precision: Literal["int8", "float16", "int8_float16"] = "int8"
    parakeet_threads: int | None = None
    zero_retention: bool = False

    @classmethod
    def from_args(cls, args) -> Settings:
        return cls(
            candidate=args.candidate,
            device=args.device,
            precision=args.precision,
            parakeet_threads=args.parakeet_threads,
            zero_retention=args.zero_retention,
        )


def capture(settings: Settings, model_dir: Path | None) -> dict:
    name = settings.candidate
    files = _FILES.get(name, ())
    if (
        bool(files) != (model_dir is not None)
        or (name != "whisper-large-v3" and (settings.device, settings.precision) != ("cpu", "int8"))
        or (settings.zero_retention and name != "scribe-v3")
        or (
            settings.parakeet_threads is not None
            and (name != "parakeet-tdt-0.6b-v2" or settings.parakeet_threads < 1)
        )
    ):
        raise ValueError("ASR settings do not match the selected adapter")

    package_names = (*_PACKAGES[name], "webrtcvad-wheels")
    try:
        decoder = subprocess.run(
            ["ffmpeg", "-version"], capture_output=True, text=True, check=True, timeout=10
        ).stdout.splitlines()[0]
        runtimes = {package: version(package) for package in package_names}
    except (OSError, ImportError, IndexError, subprocess.SubprocessError):
        raise ValueError("ASR decoder or runtime is unavailable") from None
    return {
        "protocol": "RFC-007",
        "settings": settings.model_dump(mode="json"),
        "implementation": {
            "recognizer": sha256(Path(inspect.getfile(MODELS[name]))),
            "audio": sha256(Path(inspect.getfile(audio))),
        },
        "weights": {file: sha256(model_dir / file) for file in files} if model_dir else {},
        "runtime": runtimes,
        "decoder": decoder,
    }


def read_verified(path: Path, expected: str, model_dir: Path | None) -> Settings:
    payload = path.read_bytes()
    if hash_bytes(payload).hexdigest() != expected:
        raise ValueError("ASR runtime configuration checksum differs")
    document = json.loads(payload)
    settings = Settings.model_validate(
        document.get("settings") if isinstance(document, dict) else None
    )
    if capture(settings, model_dir) != document:
        raise ValueError("ASR runtime, adapter or weights differ from the frozen artifact")
    return settings


def credentials(name: str) -> str:
    if value := os.environ.get(name):
        return value
    env = Path.cwd() / ".env.local"
    if env.is_file():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.strip().removeprefix("export ").partition("=")
            if key.strip() == name and value.strip():
                return value.strip().strip("'\"")
    raise asr.AsrError("missing_provider_key")


def open_recognizer(
    settings: Settings, model_dir: Path | None, client: httpx.Client
) -> asr.Recognizer:
    name = settings.candidate
    if name == "scribe-v3":
        return asr.Scribe(
            client, credentials("ELEVENLABS_API_KEY"), zero_retention=settings.zero_retention
        )
    if name == "assemblyai-stt-3.7":
        return asr.AssemblyAsr(client, credentials("ASSEMBLYAI_API_KEY"))
    if model_dir is None:
        raise asr.AsrError("missing_local_model")
    if name == "parakeet-tdt-0.6b-v2":
        if settings.device != "cpu" or settings.precision != "int8":
            raise asr.AsrError("unsupported_model_configuration")
        return asr.ParakeetTdtV2(model_dir, intra_threads=settings.parakeet_threads)
    return asr.WhisperLargeV3(model_dir, device=settings.device, compute_type=settings.precision)


def add_settings_arguments(parser) -> None:
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--parakeet-threads", type=int)
    parser.add_argument("--device", default="cpu", choices=("cpu", "cuda"))
    parser.add_argument("--precision", default="int8", choices=("int8", "float16", "int8_float16"))
    parser.add_argument("--zero-retention", action="store_true")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, choices=MODELS)
    parser.add_argument("--output", required=True, type=Path)
    add_settings_arguments(parser)
    args = parser.parse_args(argv)
    try:
        snapshot = capture(Settings.from_args(args), args.model_dir)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf8", newline="\n") as file:
            json.dump(snapshot, file, indent=2, allow_nan=False)
            file.write("\n")
        print(f"ASR artifact SHA-256 {sha256(args.output)}")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, ImportError):
        parser.exit(2, "Could not freeze the ASR runtime configuration.\n")


if __name__ == "__main__":
    main()
