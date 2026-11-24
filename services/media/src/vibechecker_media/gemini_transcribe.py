"""Gemini 3.5 Transcribe through stateless recorded-audio interactions."""

from __future__ import annotations

import re
from base64 import b64encode

import httpx

from .asr import AsrError, Recognition, Word, _timed_word, json_response
from .audio import AudioChunk

GEMINI_CANDIDATE = "gemini-3.5-transcribe"
_API_VERSION = "v1beta"
GEMINI_PROFILE = {
    "api_version": _API_VERSION,
    "model": GEMINI_CANDIDATE,
    "reported_model_release": "unreported",
    "storage": "inline-stateless",
    "plain_mode": "verbatim-word-timestamps",
    "glossary_mode": "verbatim-custom-vocabulary",
}
_ENDPOINT = f"https://generativelanguage.googleapis.com/{_API_VERSION}/interactions"


def _offset(value: object) -> float | None:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,9})?s", value):
        return float(value[:-1])
    return None


def _recognition(response: dict) -> Recognition:
    steps = response.get("steps")
    model = response.get("model", GEMINI_CANDIDATE)
    if (
        response.get("status") != "completed"
        or model not in (GEMINI_CANDIDATE, f"models/{GEMINI_CANDIDATE}")
        or not isinstance(steps, list)
    ):
        raise AsrError("provider_response")

    texts: list[str] = []
    words: list[Word] = []
    for step in steps:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        content = step.get("content")
        if not isinstance(content, list):
            raise AsrError("provider_response")
        for part in content:
            if not isinstance(part, dict) or part.get("type") != "text":
                continue
            text = part.get("text")
            annotations = part.get("annotations", [])
            if not isinstance(text, str) or not isinstance(annotations, list):
                raise AsrError("provider_response")
            texts.append(text)
            for entry in annotations:
                if not isinstance(entry, dict) or entry.get("type") != "word_info":
                    continue
                word = _timed_word(
                    entry.get("text"),
                    _offset(entry.get("start_offset")),
                    _offset(entry.get("end_offset")),
                )
                if word is not None and 0 <= word.start_ms < word.end_ms:
                    words.append(word)
    text = " ".join(texts).strip()
    if not texts or (not text and words):
        raise AsrError("provider_response")
    return Recognition(text, tuple(words))


class GeminiTranscribe:
    supports_glossary = True

    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self.headers = {"x-goog-api-key": key}

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        mode = {"type": "verbatim"}
        config = {"language_codes": ["en-US", "en-GB", "en-IN"], "mode": mode}
        if terms:
            config["custom_vocabulary"] = list(terms)
        else:
            mode["timestamp_granularities"] = ["word"]
        response = json_response(
            self.client,
            "POST",
            _ENDPOINT,
            headers=self.headers,
            json={
                "model": GEMINI_CANDIDATE,
                "store": False,
                "input": [
                    {
                        "type": "audio",
                        "mime_type": "audio/wav",
                        "data": b64encode(chunk.wav()).decode("ascii"),
                    }
                ],
                "generation_config": {"transcription_config": config},
            },
            timeout=120,
        )
        return _recognition(response)
