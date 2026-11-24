"""Run the pinned local llama.cpp candidates against a development inventory."""

import argparse
import hashlib
import json
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import httpx
from vibechecker_eval.asr import main as evaluate
from vibechecker_eval.registry import sha256
from vibechecker_media.asr import LlamaCppSpeech

SETTINGS = [
    "--host",
    "127.0.0.1",
    "--port",
    "9797",
    "--no-webui",
    "--log-disable",
    "--n-gpu-layers",
    "0",
    "--no-mmproj-offload",
    "--threads",
    "4",
    "--threads-batch",
    "4",
    "--parallel",
    "1",
    "--ctx-size",
    "4096",
    "--predict",
    "512",
    "--temp",
    "0",
    "--seed",
    "20261124",
]


def verified(path, expected):
    if sha256(path) != expected:
        raise ValueError("asset checksum mismatch")
    return str(path.resolve())


def wait_for_server(server):
    started = monotonic()
    with httpx.Client(timeout=1, trust_env=False) as client:
        while server.poll() is None and monotonic() - started < 90:
            try:
                if client.get("http://127.0.0.1:9797/health").is_success:
                    print(f"Model loaded in {monotonic() - started:.2f} seconds", flush=True)
                    return
            except httpx.RequestError:
                pass
            sleep(0.25)
    raise ValueError("local transcription server did not become ready")


def run(args):
    if args.qwen_system_context and args.candidate != "qwen3-asr-1.7b":
        raise ValueError("system context applies to Qwen3")
    manifest = json.loads(Path("eval/asr/llama-cpp.json").read_bytes())
    runtime, weights = manifest["runtime"], manifest["models"][args.candidate]
    model = verified(args.model_dir / weights["weights"], weights["weights_sha256"])
    projector = verified(args.model_dir / weights["projector"], weights["projector_sha256"])
    archive = verified(args.runtime_archive, runtime["sha256"])
    alias, prompt = LlamaCppSpeech.models[args.candidate]
    config = {
        "runtime": runtime,
        "weights": weights,
        "settings": SETTINGS,
        "alias": alias,
        "prompt": prompt,
        "glossary_suffix": " Keywords: " if prompt is not None else None,
    }
    if args.qwen_system_context:
        config.update(
            request_path="/v1/chat/completions",
            glossary_system_prefix=LlamaCppSpeech.QWEN_GLOSSARY_PREFIX,
            glossary_encoding="JSON list",
            plain_system_message="",
        )
    config_bytes = json.dumps(config, sort_keys=True, indent=2).encode()
    artifact = hashlib.sha256(config_bytes).hexdigest()
    with TemporaryDirectory(prefix="llama-asr-") as temp:
        with tarfile.open(archive, mode="r:gz") as compressed:
            compressed.extractall(temp, filter="data")
        executable = Path(temp) / f"llama-{runtime['release']}" / "llama-server"
        with subprocess.Popen(
            [str(executable), "-m", model, "--mmproj", projector, "--alias", alias, *SETTINGS],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as server:
            try:
                wait_for_server(server)
                result = evaluate(
                    [
                        "infer",
                        "--inventory",
                        str(args.inventory),
                        "--audio-root",
                        str(args.audio_root),
                        "--candidate",
                        args.candidate,
                        "--artifact",
                        artifact,
                        "--domain",
                        "local-llama-cpp",
                        "--output",
                        str(args.output),
                    ]
                    + (["--qwen-system-context"] if args.qwen_system_context else [])
                )
                with (args.output / "configuration.json").open("xb") as configuration:
                    configuration.write(config_bytes)
                return result
            finally:
                if server.poll() is None:
                    server.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=LlamaCppSpeech.models)
    for name in ("model-dir", "runtime-archive", "inventory", "audio-root", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--qwen-system-context", action="store_true")
    try:
        raise SystemExit(run(parser.parse_args()))
    except (OSError, ValueError, tarfile.TarError) as error:
        parser.exit(2, f"Local ASR evaluation failed ({type(error).__name__}).\n")
