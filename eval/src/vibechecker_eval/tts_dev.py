"""Synthesize the frozen RFC-008 development set with a bounded credit budget."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import subprocess
import tempfile
import wave
from collections.abc import Callable
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import httpx
from vibechecker_media.kokoro_narration import KOKORO_FILES, KOKORO_MODEL, KOKORO_VOICE
from vibechecker_media.narration import ELEVENLABS_GEORGE, ElevenLabsNarration, NarrationError

BANK_HASH = "b7c3a309b9d6a1da68e7a26eaf107189a5f87409228462a2a6ece383c198414c"
HOSTED = ("eleven_v4", "eleven_v4_turbo", "eleven_flash_v2_5")
GGUF = {
    "qwen3-tts-ryan-q8": {
        "model": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
        "upstream_revision": "0c0e3051f131929182e2c023b9537f8b1c68adfe",
        "export": "sakasegawa/Qwen3-TTS-12Hz-1.7B-CustomVoice-GGUF",
        "revision": "a72e6c6575d67652488cdffc1c863215a9899978",
        "runtime": "speech.cpp 0.11.2",
        "runtime_archive_sha256": "e04de4380d8a0f1bdd61b1c61b7075363a7cadc78d31d40f64187750b0c39a7d",
        "executable_sha256": "e34eeb083306e7b01ecf16be89eb901f6308d6c6c20ee6f2ecd545aa22e1580e",
        "runtime_libraries": {
            "libspeech.so.4": "9e28a25382044a808da7dd506b0533e944981b09f1acedc0b7d36c75c49bd198",
        },
        "assets": {
            "Qwen3-TTS-12Hz-1.7B-CustomVoice-Q8_0.gguf": "1bc0ef69547c003507b6536639a6080c8856382f4d0963b15d4475528330592d",
        },
        "voice": "ryan",
        "language": "en",
    },
    "voxcpm2-q8": {
        "model": "openbmb/VoxCPM2",
        "export": "ggml-org/VoxCPM2-GGUF",
        "revision": "7ea3060b0878d56dc14325b24daadd18de7a943c",
        "runtime": "llama.cpp b12651",
        "runtime_archive_sha256": "17b242259181d5b1b1f7719aba27929700a8b0dab39bfaef1b971a992b397b38",
        "executable_sha256": "9a7171d544cf693896cc675d14ebc9c03336870c0b0be99c06b6e6028fdc3b1f",
        "assets": {
            "VoxCPM2-Q8_0.gguf": "b09cd3afab454f23922632fd474aa0d5d667e128e8bf36e81e77ec7e71fac64b",
            "mmproj-VoxCPM2-BF16.gguf": "2d0be367461d11e12a8544487491936a8f1d61d70d5313bb25dd50a4693be2ee",
        },
        "voice_description": "A calm adult narrator with clear American English and an even pace",
        "temperature": 1.0,
        "frame_limit": 560,
    },
}
CANDIDATES = (*HOSTED, KOKORO_MODEL, "magpie-nemo-f16", *GGUF)
MAGPIE_REVISION = "19806879b16d3f2ccf28fb112b1bcd16a3c7923e"
MAGPIE_CODEC_REVISION = "fc00890b604aa2de298d2641ffc6c5f6caf8c4d7"
OUT_ROOT = Path("eval/data/tts-v0")


class EvaluationError(Exception):
    pass


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_bank(path: Path, split: str = "development") -> list[dict]:
    source = path.read_text(encoding="utf-8")
    if hashlib.sha256(source.encode()).hexdigest() != BANK_HASH:
        raise EvaluationError("script bank hash mismatch")
    return [item for item in json.loads(source)["scripts"] if item["split"] == split]


def write_json(path: Path, data: object):
    partial = path.with_suffix(path.suffix + ".partial")
    partial.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    partial.replace(path)


def local_key() -> str:
    if key := os.getenv("ELEVENLABS_API_KEY"):
        return key
    path = Path(".env.local")
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("ELEVENLABS_API_KEY="):
                return line.partition("=")[2].strip().strip("\"'")
    raise EvaluationError("ElevenLabs key unavailable")


def included_balance(client: httpx.Client, key: str, budget: int):
    headers = {"xi-api-key": key}
    try:
        subscription = client.get("https://api.elevenlabs.io/v1/user/subscription", headers=headers)
        voice = client.get(
            f"https://api.elevenlabs.io/v1/voices/{ELEVENLABS_GEORGE}", headers=headers
        )
        account = subscription.raise_for_status().json()
        if (
            account["can_extend_character_limit"] is not False
            or account["character_limit"] - account["character_count"] < budget
            or voice.raise_for_status().json().get("category") != "premade"
        ):
            raise ValueError
    except (httpx.HTTPError, TypeError, ValueError, KeyError):
        raise EvaluationError(
            "included balance and premade voice could not both be verified"
        ) from None


@dataclass(repr=False)
class Sample:
    audio: bytes
    format: str
    timing: dict | list | None = None
    credits: int | None = None
    revision: str | None = None
    first_audio_seconds: float | None = None


def turbo_speech(key: str, text: str) -> Sample:
    from websockets.exceptions import WebSocketException
    from websockets.sync.client import connect

    url = (
        "wss://api.elevenlabs.io/v1/text-to-dialogue/stream-input"
        "?model_id=eleven_v4_turbo&output_format=mp3_44100_128&sync_alignment=true"
    )
    start = perf_counter()
    chunks, timing = [], []
    elapsed = None
    try:
        with connect(
            url,
            additional_headers={"xi-api-key": key},
            open_timeout=8,
            close_timeout=2,
            max_size=4_000_000,
            proxy=None,
        ) as socket:
            socket.send(json.dumps({"voices": [ELEVENLABS_GEORGE]}))
            socket.send(json.dumps({"inputs": [{"text": text, "voice_id": ELEVENLABS_GEORGE}]}))
            socket.send('{"close_socket":true}')
            revision = socket.response.headers.get("x-model-version")
            for _ in range(256):
                message = json.loads(socket.recv(timeout=max(0.01, 40 - (perf_counter() - start))))
                if audio := message.get("audio"):
                    if elapsed is None:
                        elapsed = perf_counter() - start
                    chunks.append(base64.b64decode(audio, validate=True))
                if frame := message.get("alignment"):
                    timing.append(frame)
                if message.get("is_final") is True and chunks:
                    return Sample(
                        b"".join(chunks),
                        "mp3",
                        timing,
                        revision=revision,
                        first_audio_seconds=elapsed,
                    )
                if message.get("error") or perf_counter() - start >= 40:
                    break
    except (WebSocketException, ValueError, OSError, TypeError):
        raise EvaluationError("stream failed") from None
    raise EvaluationError("stream ended without final audio")


def _wav_bytes(values, sample_rate: int) -> bytes:
    from io import BytesIO

    import numpy as np

    data = BytesIO()
    with wave.open(data, "wb") as audio:
        audio.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
        audio.writeframes((np.clip(values, -1, 1) * 32767).astype("<i2").tobytes())
    return data.getvalue()


def _kokoro(directory: Path):
    from kokoro_onnx import Kokoro

    for file, expected in KOKORO_FILES.items():
        if digest(directory / file) != expected:
            raise EvaluationError("Kokoro artifact checksum mismatch")
    synth = Kokoro(str(directory / "kokoro-v1.0.int8.onnx"), str(directory / "voices-v1.0.bin"))

    def generate(text):
        audio, rate, frames = synth.create_timed(text, voice=KOKORO_VOICE, speed=1.0, lang="en-us")
        timing = [asdict(item) for item in frames] if frames else None
        return Sample(_wav_bytes(audio, rate), "wav", timing, revision="model-files-v1.1")

    return generate


def _hosted(client: httpx.Client, key: str, model: str):
    if model == "eleven_v4_turbo":
        return lambda text: turbo_speech(key, text)
    adapter = ElevenLabsNarration(client, key, model)

    def generate(text):
        speech = adapter.request_speech(text, locale="en")
        return Sample(
            speech.mp3, "mp3", speech.alignment, speech.character_credits, speech.revision
        )

    return generate


def _wav_synthesis(
    command: Callable[[str, Path], list[str]], revision: str, *, env: dict[str, str] | None = None
):
    def generate(text):
        with tempfile.TemporaryDirectory(prefix="narration-eval-") as directory:
            wav = Path(directory) / "sample.wav"
            try:
                subprocess.run(
                    command(text, wav),
                    env=env,
                    check=True,
                    capture_output=True,
                    timeout=180,
                )
                audio = wav.read_bytes()
            except (OSError, subprocess.SubprocessError):
                raise EvaluationError("local synthesis failed") from None
            if not audio.startswith(b"RIFF"):
                raise EvaluationError("local synthesis did not produce a WAV")
            return Sample(audio, "wav", revision=revision)

    return generate


def _magpie(
    executable: Path,
    *,
    assets: tuple[Path, Path, Path] | None = None,
    env: dict[str, str] | None = None,
):
    executable = executable.resolve()
    local = []
    if assets is not None:
        for flag, asset in zip(
            ("--magpie-model", "--codec-model", "--tokenizer-dir"), assets, strict=True
        ):
            local.extend((flag, str(asset.resolve())))
    return _wav_synthesis(
        lambda text, wav: [
            str(executable),
            "synthesize",
            text,
            "--device",
            "cpu",
            "--voice",
            "Aria",
            "--language",
            "en-US",
            "--seed",
            "20261124",
            *local,
            "--output",
            str(wav),
        ],
        MAGPIE_REVISION,
        env=env,
    )


def _gguf(candidate: str, directory: Path, executable: Path):
    settings = configuration(candidate)
    executable = executable.resolve()
    files = {executable: settings["executable_sha256"]}
    files.update({directory / name: sha for name, sha in settings["assets"].items()})
    files.update(
        {
            executable.parent / name: sha
            for name, sha in settings.get("runtime_libraries", {}).items()
        }
    )
    if any(digest(path) != expected for path, expected in files.items()):
        raise EvaluationError("local GGUF or runtime checksum mismatch")

    common = ["--threads", str(settings["threads"]), "--seed", str(settings["seed"])]
    weights = [str((directory / name).resolve()) for name in settings["assets"]]

    def command(text, wav):
        if candidate == "qwen3-tts-ryan-q8":
            return [
                str(executable),
                "tts",
                weights[0],
                "--device",
                "cpu",
                *common,
                "--voice",
                settings["voice"],
                "--language",
                settings["language"],
                "-o",
                str(wav),
                "--",
                text,
            ]
        return [
            str(executable),
            "-m",
            weights[0],
            "--mmproj",
            weights[1],
            "--device",
            "none",
            "--no-mmproj-offload",
            *common,
            "--temp",
            str(settings["temperature"]),
            "--predict",
            str(settings["frame_limit"]),
            "-p",
            f"({settings['voice_description']}){text}",
            "-o",
            str(wav),
        ]

    return _wav_synthesis(command, settings["revision"])


def configuration(candidate: str) -> dict:
    if candidate in GGUF:
        return {
            **GGUF[candidate],
            "precision": "Q8_0",
            "device": "cpu",
            "threads": 4,
            "seed": 20261124,
            "measurement": "new CLI process per script",
        }
    if candidate == "magpie-nemo-f16":
        return {
            "model": "nvidia/magpie_tts_multilingual_357m",
            "revision": MAGPIE_REVISION,
            "codec": "nvidia/nemo-nano-codec-22khz-1.89kbps-21.5fps",
            "codec_revision": MAGPIE_CODEC_REVISION,
            "runtime": "NeMo-Speech.cpp 0.3.0",
            "voice": "Aria",
            "language": "en-US",
            "seed": 20261124,
            "device": "cpu",
            "precision": "f16",
            "measurement": "new CLI process per script",
        }
    if candidate == KOKORO_MODEL:
        return {
            "model": "Kokoro-82M v1.0",
            "release": "model-files-v1.1",
            "voice": KOKORO_VOICE,
            "runtime": version("kokoro-onnx"),
            "onnxruntime": version("onnxruntime"),
            "assets": KOKORO_FILES,
            "language": "en-us",
            "speed": 1.0,
            "device": "cpu",
        }
    endpoint = {
        "eleven_v4": "REST text-to-dialogue with timestamps",
        "eleven_v4_turbo": "WebSocket text-to-dialogue, sync_alignment=true",
        "eleven_flash_v2_5": "REST text-to-speech with timestamps",
    }
    return {
        "model": candidate,
        "voice": ELEVENLABS_GEORGE,
        "endpoint": endpoint[candidate],
        "language": "en",
        "format": "mp3_44100_128",
        "speed": "provider default",
        "concurrency": 1,
    }


def record_attempts(
    root: Path, candidate: str, scripts: list[dict], generate: Callable[[dict], Sample]
) -> None:
    for row in scripts:
        meta = root / (row["id"] + ".json")
        info = {
            "script": row["id"],
            "status": "attempt_started",
            "input_characters": len(row["text"]),
        }
        try:
            # An interrupted attempt is left for review, with no implicit repeat charge.
            with meta.open("x", encoding="utf-8") as marker:
                json.dump(info, marker)
        except FileExistsError:
            continue
        start = perf_counter()
        try:
            result = generate(row)
        except (NarrationError, EvaluationError) as error:
            info.update(
                status="provider_failure",
                credits=getattr(error, "character_credits", None),
                seconds=perf_counter() - start,
            )
            write_json(meta, info)
            print(f"{candidate}: {row['id']} failed")
            continue
        seconds = perf_counter() - start
        audio = root / (row["id"] + "." + result.format)
        audio.write_bytes(result.audio)
        info.update(
            status="complete",
            seconds=seconds,
            format=result.format,
            audio_sha256=digest(audio),
            timing=result.timing,
            credits=result.credits,
            revision=result.revision,
            first_audio_seconds=result.first_audio_seconds,
        )
        write_json(meta, info)
        print(f"{candidate}: {row['id']} recorded")


def pending_attempts(root: Path, scripts: list[dict]) -> list[dict]:
    return [row for row in scripts if not (root / (row["id"] + ".json")).exists()]


def run_development(
    bank: Path,
    output: Path,
    candidate: str,
    assets: Path | None,
    magpie: Path | None,
    gguf_assets: Path | None = None,
    gguf_executable: Path | None = None,
):
    scripts = read_bank(bank)
    root = output / candidate
    root.mkdir(parents=True, exist_ok=True)
    frozen = {
        "script_bank": BANK_HASH,
        "split": "development",
        "configuration": configuration(candidate),
    }
    state = root / "configuration.json"
    if state.exists() and json.loads(state.read_text(encoding="utf-8")) != frozen:
        raise EvaluationError("existing measurement configuration differs")
    write_json(state, frozen)
    unseen = pending_attempts(root, scripts)
    if not unseen:
        print(f"{candidate}: all first attempts recorded")
        return
    with httpx.Client(timeout=35, trust_env=False) as client:
        if candidate in HOSTED:
            key = local_key()
            # Reserve capacity at the full character count. No usage extension and no automatic retries.
            included_balance(client, key, sum(len(row["text"]) for row in unseen))
            generate = _hosted(client, key, candidate)
        elif candidate == KOKORO_MODEL and assets is not None:
            generate = _kokoro(assets)
        elif candidate == "magpie-nemo-f16" and magpie is not None:
            generate = _magpie(magpie)
        elif candidate in GGUF and gguf_assets is not None and gguf_executable is not None:
            generate = _gguf(candidate, gguf_assets, gguf_executable)
        else:
            raise EvaluationError("local candidate assets required")
        record_attempts(root, candidate, unseen, lambda row: generate(row["text"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=CANDIDATES)
    parser.add_argument("--bank", type=Path, default=Path("eval/tts/scripts.json"))
    parser.add_argument("--output", type=Path, default=OUT_ROOT)
    parser.add_argument("--kokoro-assets", type=Path)
    parser.add_argument("--magpie-executable", type=Path)
    parser.add_argument("--gguf-assets", type=Path)
    parser.add_argument("--gguf-executable", type=Path)
    args = parser.parse_args(argv)
    try:
        run_development(
            args.bank,
            args.output,
            args.candidate,
            args.kokoro_assets,
            args.magpie_executable,
            args.gguf_assets,
            args.gguf_executable,
        )
    except (EvaluationError, OSError) as error:
        parser.exit(1, f"Evaluation could not proceed: {error}\n")


if __name__ == "__main__":
    main()
