"""Deepgram's frozen English prerecorded recognizer for RFC 007."""

from __future__ import annotations

import logging

import httpx

from .asr import AsrError, Recognition, _timed_word, json_response
from .audio import AudioChunk

_ENDPOINT = httpx.URL("https://api.deepgram.com/v1/listen")
NOVA_3_REVISION = {
    "model": "nova-3-general",
    "version": "2026-11-13.34821",
    "uuid": "24deafc2-0f98-4cbe-96bc-82fa678de7ae",
}


def _hide_request_query(record: logging.LogRecord) -> bool:
    # HTTPX logs the URL after a reply. Deepgram requires keyterms in its query string.
    if isinstance(record.args, tuple):
        record.args = tuple(
            _ENDPOINT
            if isinstance(arg, httpx.URL) and arg.copy_with(query=None) == _ENDPOINT
            else arg
            for arg in record.args
        )
    return True


class Nova3:
    supports_glossary = True

    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self.key = key
        logging.getLogger("httpx").addFilter(_hide_request_query)

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        params = [
            ("model", NOVA_3_REVISION["model"]),
            ("version", NOVA_3_REVISION["version"]),
            ("language", "en"),
            ("filler_words", "true"),
            ("punctuate", "true"),
            ("smart_format", "false"),
            ("mip_opt_out", "true"),
            ("redact_usage", "true"),
            *(("keyterm", term) for term in terms),
        ]
        response = json_response(
            self.client,
            "POST",
            str(_ENDPOINT),
            headers={"Authorization": f"Token {self.key}", "Content-Type": "audio/wav"},
            params=params,
            content=chunk.wav(),
        )
        try:
            metadata = response["metadata"]
            model_id = NOVA_3_REVISION["uuid"]
            models = metadata["models"]
            if not isinstance(models, list) or model_id not in models:
                raise AsrError("provider_model_changed")
            if metadata["model_info"][model_id]["version"] != NOVA_3_REVISION["version"]:
                raise AsrError("provider_model_changed")
        except (KeyError, TypeError):
            raise AsrError("provider_model_changed") from None

        try:
            (channel,) = response["results"]["channels"]
            (alternative,) = channel["alternatives"]
            text, items = alternative["transcript"], alternative["words"]
        except (KeyError, TypeError, ValueError):
            raise AsrError("provider_response") from None
        if not isinstance(text, str) or not isinstance(items, list):
            raise AsrError("provider_response")
        words = []
        for item in items:
            if isinstance(item, dict):
                word = _timed_word(item.get("word"), item.get("start"), item.get("end"))
                if word is not None and 0 <= word.start_ms < word.end_ms:
                    words.append(word)
        return Recognition(text, tuple(words))
