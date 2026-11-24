"""Fingerprint the ASR adapter, decoder, dependencies and local weights."""

from __future__ import annotations

import inspect
import json
import re
import subprocess
from hashlib import file_digest
from hashlib import sha256 as hash_bytes
from importlib.metadata import version
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator

from . import asr, audio
from .azure_speech import AZURE_CANDIDATE, AZURE_PROFILE, AZURE_REGION, AzureLlmSpeech
from .deepgram import NOVA_3_REVISION, Nova3
from .gemini_transcribe import GEMINI_CANDIDATE, GEMINI_PROFILE, GeminiTranscribe
from .soniox import SONIOX_REVISION, SonioxAsyncV6
from .speechmatics import SPEECHMATICS_PROFILE, SpeechmaticsEnhanced


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


MODELS = {
    "scribe-v3": asr.Scribe,
    "assemblyai-stt-3.7": asr.AssemblyAsr,
    GEMINI_CANDIDATE: GeminiTranscribe,
    "nova-3": Nova3,
    "soniox-async-v6": SonioxAsyncV6,
    "speechmatics-enhanced": SpeechmaticsEnhanced,
    AZURE_CANDIDATE: AzureLlmSpeech,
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
    GEMINI_CANDIDATE: ("httpx",),
    "nova-3": ("httpx",),
    "soniox-async-v6": ("httpx",),
    "speechmatics-enhanced": ("httpx",),
    AZURE_CANDIDATE: ("httpx",),
}
_PROVIDER_REVISIONS = {
    GEMINI_CANDIDATE: GEMINI_PROFILE,
    "nova-3": NOVA_3_REVISION,
    "soniox-async-v6": SONIOX_REVISION,
    "speechmatics-enhanced": SPEECHMATICS_PROFILE,
    AZURE_CANDIDATE: AZURE_PROFILE,
}


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, strict=True)

    candidate: Literal[
        "scribe-v3",
        "assemblyai-stt-3.7",
        "gemini-3.5-transcribe",
        "nova-3",
        "soniox-async-v6",
        "speechmatics-enhanced",
        "azure-llm-speech-202609",
        "whisper-large-v3",
        "parakeet-tdt-0.6b-v2",
    ]
    device: Literal["cpu", "cuda"] = "cpu"
    precision: Literal["int8", "float16", "int8_float16"] = "int8"
    parakeet_threads: int | None = None
    zero_retention: bool = False
    azure_region: str | None = Field(default=None, pattern=f"^{AZURE_REGION}$")

    @model_validator(mode="after")
    def validate_azure_region(self):
        if (self.candidate == AZURE_CANDIDATE) != (self.azure_region is not None):
            raise ValueError("Azure Speech requires an explicit region for its runtime snapshot")
        return self

    @model_serializer(mode="wrap")
    def serialize_settings(self, handler):
        fields = handler(self)
        if self.azure_region is None:
            fields.pop("azure_region", None)
        return fields

    @classmethod
    def from_args(cls, args, *, azure_region: str | None = None) -> Settings:
        return cls(
            candidate=args.candidate,
            device=args.device,
            precision=args.precision,
            parakeet_threads=args.parakeet_threads,
            zero_retention=args.zero_retention,
            azure_region=azure_region,
        )


def capture(settings: Settings, model_dir: Path | None) -> dict:
    name = settings.candidate
    files = _FILES.get(name, ())
    if (
        bool(files) != (model_dir is not None)
        or (name != "whisper-large-v3" and (settings.device, settings.precision) != ("cpu", "int8"))
        or (settings.zero_retention and name not in {"scribe-v3", "nova-3"})
        or (name == "nova-3" and not settings.zero_retention)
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
    adapter_hash = sha256(Path(inspect.getfile(MODELS[name])))
    revision = _PROVIDER_REVISIONS.get(name)
    if revision is not None:
        # These adapters share request parsing and recognition types with the main ASR module.
        shared_hash = sha256(Path(inspect.getfile(asr)))
        adapter_hash = hash_bytes(bytes.fromhex(adapter_hash + shared_hash)).hexdigest()
    return {
        "protocol": "RFC-007",
        "settings": settings.model_dump(mode="json"),
        "implementation": {
            "recognizer": adapter_hash,
            "audio": sha256(Path(inspect.getfile(audio))),
        },
        "weights": {file: sha256(model_dir / file) for file in files} if model_dir else {},
        "runtime": runtimes,
        "decoder": decoder,
        **({"provider_revision": revision.copy()} if revision is not None else {}),
    }


def serving_profile(settings: Settings) -> str | None:
    """Return the deployed profile for an exact supported recognizer configuration."""
    if settings.parakeet_threads is not None:
        return None
    device = (settings.device, settings.precision)
    if settings.candidate == "whisper-large-v3":
        return (
            "whisper"
            if device == ("cuda", "int8_float16") and not settings.zero_retention
            else None
        )
    if device == ("cpu", "int8") and (
        settings.candidate == "scribe-v3"
        or (settings.candidate == "assemblyai-stt-3.7" and not settings.zero_retention)
        or (settings.candidate == "nova-3" and settings.zero_retention)
    ):
        return "hosted"
    return None


def parse_snapshot(payload: bytes) -> tuple[Settings, dict]:
    document = json.loads(payload)
    if (
        not isinstance(document, dict)
        or "settings" not in document
        or document.get("protocol") != "RFC-007"
    ):
        raise ValueError("invalid ASR runtime configuration")
    settings = Settings.model_validate(document["settings"])
    if settings.model_dump(mode="json") != document["settings"]:
        raise ValueError("incomplete ASR runtime settings")
    name = settings.candidate
    fields = {"protocol", "settings", "implementation", "weights", "runtime", "decoder"}
    if revision := _PROVIDER_REVISIONS.get(name):
        fields.add("provider_revision")
        if document.get("provider_revision") != revision or settings.zero_retention != (
            name == "nova-3"
        ):
            raise ValueError(
                "ASR provider revision or retention differs from the frozen configuration"
            )
    if document.keys() != fields:
        raise ValueError("invalid ASR runtime configuration")
    for field, keys, pattern in (
        ("implementation", {"recognizer", "audio"}, r"[a-f0-9]{64}"),
        ("weights", set(_FILES.get(name, ())), r"[a-f0-9]{64}"),
        ("runtime", {*_PACKAGES[name], "webrtcvad-wheels"}, r"[A-Za-z0-9._+!-]{1,128}"),
    ):
        values = document[field]
        if (
            not isinstance(values, dict)
            or values.keys() != keys
            or any(
                not isinstance(value, str) or not re.fullmatch(pattern, value)
                for value in values.values()
            )
        ):
            raise ValueError("invalid ASR runtime metadata")
    decoder = document["decoder"]
    if not isinstance(decoder, str) or not re.fullmatch(r"ffmpeg [ -~]{1,240}", decoder):
        raise ValueError("invalid ASR decoder version")
    return settings, document


def read_snapshot(payload: bytes, expected: str) -> tuple[Settings, dict]:
    if hash_bytes(payload).hexdigest() != expected:
        raise ValueError("ASR runtime configuration checksum differs")
    return parse_snapshot(payload)


def check_installed(settings: Settings, snapshot: dict, model_dir: Path | None) -> None:
    if capture(settings, model_dir) != snapshot:
        raise ValueError("ASR runtime, adapter or weights differ from the frozen artifact")


def read_verified(path: Path, expected: str, model_dir: Path | None) -> Settings:
    settings, document = read_snapshot(path.read_bytes(), expected)
    check_installed(settings, document, model_dir)
    return settings
