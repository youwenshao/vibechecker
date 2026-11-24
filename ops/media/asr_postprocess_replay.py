"""Measure the worker's DeepSeek request sizes without a provider connection."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import httpx
from jinja2.sandbox import SandboxedEnvironment
from tokenizers import Tokenizer
from vibechecker_eval.registry import sha256
from vibechecker_eval.tts_dev import write_json
from vibechecker_media.asr import Recognition, Word
from vibechecker_media.audio import AudioChunk, verify_lecture
from vibechecker_media.deepseek import DeepSeek
from vibechecker_media.envelope import open_media
from vibechecker_media.generated_transcript import Transcript
from vibechecker_media.pipeline import transcribe_lecture
from vibechecker_media.text import normalized_words

TOKENIZER_REVISION = "08c8657f02291e11b6f6b63e0e16014f8e748518"
TOKENIZER_FILES = {
    "tokenizer.json": "c90dfa01249db1be4245780a052ede752e1361c612ac6d08e2bdada7d599476b",
    "chat_template.jinja": "95b7033a693b321ceaefb6f89ad07d1e0cf2b095305711f934a4ac649456739d",
}
AUDIO_SHA = "88b199d0c902362498f9ec614ed9b530dbd186130b1552085e1eaa2a41146c10"
RECOGNITION_SHA = "0f4db8f2406c127c1d57d2e88d95ab18c6f3466ba507b7d3e8045565998a2a58"
STAGES = ("cleaning", "summarizing", "translating")
JOB = "81000000-0000-4000-8000-000000000001"
OWNER = "80000000-0000-4000-8000-000000000001"
KEY = bytes(range(32))


class ArchivedRecognition:
    supports_glossary = False

    def __init__(self, observation: dict):
        self.words = tuple(Word(**item) for item in observation["words"])
        self.position = self.calls = 0
        if " ".join(word.text for word in self.words) != observation["text"]:
            raise ValueError("archived words do not reconstruct the transcript")

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        self.calls += 1
        words = []
        start, end = chunk.start_ms, chunk.start_ms + chunk.duration_ms
        while self.position < len(self.words) and self.words[self.position].start_ms < end:
            word = self.words[self.position]
            if not start <= word.start_ms < word.end_ms <= end:
                raise ValueError("archived word differs from the current chunk timeline")
            words.append(Word(word.text, word.start_ms - start, word.end_ms - start))
            self.position += 1
        return Recognition(" ".join(word.text for word in words), tuple(words))


class RequestReplay:
    def __init__(self, model_dir: Path):
        for name, fingerprint in TOKENIZER_FILES.items():
            if sha256(model_dir / name) != fingerprint:
                raise ValueError("DeepSeek encoding asset checksum differs")
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        environment = SandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
        self.template = environment.from_string(
            (model_dir / "chat_template.jinja").read_text(encoding="utf8")
        )
        self.stage = ""
        self.requests = defaultdict(list)

    def progress(self, stage: str, _percent: int | None) -> None:
        self.stage = stage

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if (
            str(request.url) != "https://api.deepseek.com/chat/completions"
            or request.method != "POST"
            or request.headers.get("Authorization") != "Bearer offline-replay"
            or self.stage not in STAGES
        ):
            raise ValueError("unexpected post-processing request")
        body = json.loads(request.content)
        if (
            body["model"] != "deepseek-flash"
            or body["thinking"] != {"type": "disabled"}
            or body["response_format"] != {"type": "json_object"}
        ):
            raise ValueError("request differs from the measured DeepSeek configuration")
        messages = body["messages"]
        paragraphs = json.loads(messages[-1]["content"])["paragraphs"]
        prompt = self.template.render(
            messages=messages, tools=None, thinking_mode="chat", add_generation_prompt=True
        )
        self.requests[self.stage].append(
            {
                "prompt_tokens": len(self.tokenizer.encode(prompt, add_special_tokens=False).ids),
                "response_token_limit": body["max_tokens"],
                "request_bytes": len(request.content),
                "paragraphs": len(paragraphs),
            }
        )
        if self.stage == "cleaning":
            reply = {"paragraphs": paragraphs}
        elif self.stage == "summarizing":
            reply = {"summary": "Offline pipeline fixture.", "notes": ["Synthetic output."]}
        else:
            reply = {"paragraphs": ["本機測試譯文"] * len(paragraphs)}
        return httpx.Response(
            200,
            json={
                "usage": {
                    "prompt_cache_hit_tokens": 0,
                    "prompt_cache_miss_tokens": 0,
                    "completion_tokens": 0,
                },
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(reply)}}],
            },
        )


def run(args) -> dict:
    if sha256(args.audio) != AUDIO_SHA or sha256(args.observation) != RECOGNITION_SHA:
        raise ValueError("the original two-hour development assets are required")
    observation = json.loads(args.observation.read_bytes())
    recognition = ArchivedRecognition(observation)
    replay = RequestReplay(args.model_dir)
    with (
        args.audio.open("rb") as audio,
        httpx.Client(transport=httpx.MockTransport(replay), trust_env=False) as client,
    ):
        duration_ms = verify_lecture(audio, reserved_seconds=7200, checkpoint=lambda: None)
        result = transcribe_lecture(
            audio,
            job_id=JOB,
            owner_id=OWNER,
            media_key=KEY,
            duration_ms=duration_ms,
            glossary=(),
            primary=recognition,
            fallback=recognition,
            llm=DeepSeek(client, "offline-replay"),
            summary_and_notes=True,
            translate_zh_hk=True,
            progress=replay.progress,
        )
    if (
        duration_ms != 7_200_000
        or result.used_fallback
        or recognition.calls != observation["chunks"]
        or recognition.position != len(recognition.words)
    ):
        raise ValueError("incomplete two-hour replay")
    payload = open_media(result.envelope, KEY, OWNER, JOB, "transcript")
    transcript = Transcript.model_validate_json(payload)
    restored = tuple(
        Word(word.text, word.startMs, word.endMs)
        for segment in transcript.segments
        for word in segment.words
    )
    if restored != recognition.words or len(transcript.zhHK or []) != len(transcript.paragraphs):
        raise ValueError("encrypted transcript differs from the archived timeline")
    return {
        "protocol": "RFC-007",
        "split": "dev",
        "date": datetime.now(UTC).date().isoformat(),
        "measurement": "offline_deepseek_request_replay",
        "provider_calls": 0,
        "audio_seconds": duration_ms // 1000,
        "audio_sha256": AUDIO_SHA,
        "archived_recognition_sha256": RECOGNITION_SHA,
        "recognized_words": len(normalized_words(observation["text"])),
        "decoder_chunks": recognition.calls,
        "transcript_segments": len(transcript.segments),
        "post_processing": {
            "model": "DeepSeek-V4.1-Flash-1017",
            "tokenizer_revision": TOKENIZER_REVISION,
            "assets_sha256": TOKENIZER_FILES,
            "runtime_packages": {name: version(name) for name in ("tokenizers", "jinja2")},
            "stages": dict(replay.requests),
        },
        "encrypted_envelope_bytes": len(
            json.dumps(result.envelope, separators=(",", ":")).encode("utf8")
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("audio", "observation", "model-dir", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    if (
        not args.output.resolve().is_relative_to(Path("eval/data").resolve())
        or args.output.exists()
    ):
        parser.error("choose a new output file under ignored eval/data")
    try:
        write_json(args.output, run(args))
    except (OSError, TypeError, ValueError):
        parser.exit(1, "Could not validate or complete the offline request replay.\n")


if __name__ == "__main__":
    main()
