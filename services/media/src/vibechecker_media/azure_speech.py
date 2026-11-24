"""Azure enhanced fast transcription for RFC 007 development trials."""

from __future__ import annotations

import json
import re

import httpx

from .asr import AsrError, Recognition, Word, _wav, json_response
from .audio import AudioChunk

AZURE_CANDIDATE = "azure-llm-speech-202609"
AZURE_REGION = r"[a-z][a-z0-9]{1,31}"
_API_VERSION = "2025-10-15"
_PATH = "/speechtotext/transcriptions:transcribe"
AZURE_PROFILE = {
    "api_version": _API_VERSION,
    "mode": "enhanced",
    "expected_model_release": "2026-09",
    "reported_model_release": "unreported",
}


def _word(item: object, duration_ms: int) -> Word | None:
    if not isinstance(item, dict):
        return None
    text = item.get("text")
    start = item.get("offsetMilliseconds")
    duration = item.get("durationMilliseconds")
    if (
        isinstance(text, str)
        and text.strip()
        and type(start) is int
        and type(duration) is int
        and 0 <= start < start + duration <= duration_ms + 100
    ):
        return Word(text.strip(), start, start + duration)
    return None


def _recognition(response: dict, duration_ms: int) -> Recognition:
    combined = response.get("combinedPhrases")
    phrases = response.get("phrases")
    if not isinstance(combined, list) or not isinstance(phrases, list):
        raise AsrError("provider_response")
    if not combined and not phrases:
        return Recognition("", ())
    if len(combined) != 1 or not isinstance(combined[0], dict):
        raise AsrError("provider_response")
    text = combined[0].get("text")
    if not isinstance(text, str) or combined[0].get("channel", 0) != 0:
        raise AsrError("provider_response")

    words = []
    for phrase in phrases:
        if not isinstance(phrase, dict) or phrase.get("channel", 0) != 0:
            raise AsrError("provider_response")
        items = phrase.get("words", [])
        if not isinstance(items, list):
            raise AsrError("provider_response")
        words.extend(word for item in items if (word := _word(item, duration_ms)) is not None)
    if not text.strip() and words:
        raise AsrError("provider_response")
    return Recognition(text.strip(), tuple(words))


class AzureLlmSpeech:
    supports_glossary = True

    def __init__(self, client: httpx.Client, key: str, region: str):
        if not re.fullmatch(AZURE_REGION, region):
            raise AsrError("invalid_azure_region")
        self.client = client
        self.endpoint = f"https://{region}.api.cognitive.microsoft.com{_PATH}"
        self.headers = {"Ocp-Apim-Subscription-Key": key}

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        definition = {
            "locales": ["en-US"],
            "enhancedMode": {"enabled": True, "task": "transcribe"},
            "profanityFilterMode": "None",
        }
        if terms:
            definition["phraseList"] = {"phrases": list(terms)}
        response = json_response(
            self.client,
            "POST",
            self.endpoint,
            params={"api-version": _API_VERSION},
            headers=self.headers,
            data={"definition": json.dumps(definition)},
            files={"audio": _wav(chunk)},
            timeout=120,
        )
        return _recognition(response, chunk.duration_ms)
