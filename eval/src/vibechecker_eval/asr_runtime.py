"""Capture an ASR runtime configuration and open evaluation recognizers."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

import httpx
from vibechecker_media import asr
from vibechecker_media.asr_runtime import MODELS, Settings, capture
from vibechecker_media.azure_speech import AZURE_CANDIDATE, AzureLlmSpeech
from vibechecker_media.deepgram import Nova3
from vibechecker_media.gemini_transcribe import GEMINI_CANDIDATE, GeminiTranscribe
from vibechecker_media.soniox import SonioxAsyncV6
from vibechecker_media.speechmatics import SpeechmaticsEnhanced

from .registry import sha256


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
    if name == GEMINI_CANDIDATE:
        return GeminiTranscribe(client, credentials("GEMINI_API_KEY"))
    if name == "nova-3":
        if not settings.zero_retention:
            raise asr.AsrError("unsupported_model_configuration")
        return Nova3(client, credentials("DEEPGRAM_API_KEY"))
    if name == "soniox-async-v6":
        return SonioxAsyncV6(client, credentials("SONIOX_API_KEY"))
    if name == "speechmatics-enhanced":
        return SpeechmaticsEnhanced(client, credentials("SPEECHMATICS_API_KEY"))
    if name == AZURE_CANDIDATE:
        if settings.azure_region is None:
            raise asr.AsrError("missing_azure_region")
        return AzureLlmSpeech(client, credentials("AZURE_SPEECH_KEY"), settings.azure_region)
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
    parser.add_argument("--azure-region")


def settings_from_args(args) -> Settings:
    region = args.azure_region
    if args.candidate == AZURE_CANDIDATE and region is None:
        try:
            region = credentials("AZURE_SPEECH_REGION")
        except asr.AsrError:
            raise asr.AsrError("missing_azure_region") from None
    return Settings.from_args(args, azure_region=region)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, choices=MODELS)
    parser.add_argument("--output", required=True, type=Path)
    add_settings_arguments(parser)
    args = parser.parse_args(argv)
    try:
        snapshot = capture(settings_from_args(args), args.model_dir)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf8", newline="\n") as file:
            json.dump(snapshot, file, indent=2, allow_nan=False)
            file.write("\n")
        print(f"ASR artifact SHA-256 {sha256(args.output)}")
    except asr.AsrError as error:
        parser.exit(2, f"Could not freeze the ASR runtime configuration ({error}).\n")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, ImportError):
        parser.exit(2, "Could not freeze the ASR runtime configuration.\n")


if __name__ == "__main__":
    main()
