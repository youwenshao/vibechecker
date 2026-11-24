"""Soniox's English async API adapter for the RFC 007 comparison."""

from __future__ import annotations

import re
from itertools import groupby
from time import monotonic, sleep
from uuid import UUID

import httpx

from .asr import AsrError, Recognition, Word, json_response
from .audio import AudioChunk

SONIOX_ASYNC_V6 = "stt-async-v6"
SONIOX_ENDPOINT = "https://api.soniox.com/v1"
SONIOX_REVISION = {"model": SONIOX_ASYNC_V6, "endpoint": SONIOX_ENDPOINT}
_PENDING = ("queued", "processing")


def _response_id(response: dict) -> str:
    value = response.get("id")
    if isinstance(value, str):
        try:
            if str(UUID(value)) == value:
                return value
        except ValueError:
            pass
    raise AsrError("provider_response")


def _parts(tokens, duration_ms: int):
    for token in tokens:
        text = token["text"]
        start, end = token.get("start_ms"), token.get("end_ms")
        interval = None
        if (
            type(start) is int
            and type(end) is int
            and 0 <= start < end <= duration_ms + 100
            and len(text.split()) == 1
        ):
            interval = (start, end)
        for part in re.findall(r"\s+|\S+", text):
            yield part, interval


def _words(text: str, tokens: list, duration_ms: int) -> tuple[Word, ...]:
    if any(not isinstance(item, dict) or not isinstance(item.get("text"), str) for item in tokens):
        return ()
    if "".join(token["text"] for token in tokens).strip() != text.strip():
        return ()
    words = []
    for whitespace, group in groupby(_parts(tokens, duration_ms), lambda item: item[0].isspace()):
        if whitespace:
            continue
        pieces = list(group)
        intervals = [span for part, span in pieces if any(c.isalnum() for c in part)]
        if not intervals or None in intervals:
            continue
        starts, ends = zip(*intervals, strict=True)
        if list(starts) == sorted(starts) and list(ends) == sorted(ends):
            words.append(Word("".join(part for part, _ in pieces), starts[0], ends[-1]))
    return tuple(words)


class SonioxAsyncV6:
    supports_glossary = True

    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self.headers = {"Authorization": f"Bearer {key}"}

    def _json(self, method: str, path: str, **kwargs) -> dict:
        return json_response(
            self.client, method, SONIOX_ENDPOINT + path, headers=self.headers, **kwargs
        )

    def _create(self, path: str, **kwargs) -> tuple[str, dict]:
        try:
            document = self._json("POST", path, **kwargs)
            return _response_id(document), document
        except AsrError as error:
            if str(error) in {"provider_response", "provider_timeout", "provider_unavailable"}:
                # The vendor may have accepted the request without returning a usable ID.
                raise AsrError("provider_creation_uncertain") from None
            if str(error) == "provider_rejected":
                raise AsrError("provider_batch_rejected") from None
            raise

    def _wait(self, path: str, job: dict, file_id: str) -> None:
        deadline = monotonic() + 120
        job_id = path.rsplit("/", 1)[1]
        while True:
            if job.get("model") != SONIOX_ASYNC_V6:
                raise AsrError("provider_model_changed")
            if job.get("id") != job_id or job.get("file_id") != file_id:
                raise AsrError("provider_response")
            status = job.get("status")
            if status == "completed":
                return
            if status not in _PENDING:
                raise AsrError("provider_failed")
            sleep(max(0, min(1, deadline - monotonic())))
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise AsrError("provider_timeout")
            job = self._json("GET", path, timeout=min(10, remaining))

    def _delete(self, path: str) -> bool:
        for attempt in range(3):
            try:
                response = self.client.delete(
                    SONIOX_ENDPOINT + path,
                    headers=self.headers,
                    follow_redirects=False,
                    timeout=5,
                )
                status = response.status_code
            except httpx.TransportError:
                status = 503
            if status in (204, 404):
                return True
            if status not in (409, 429) and status < 500:
                return False
            if attempt < 2:
                sleep(1)
        return False

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        file_id, _ = self._create("/files", files={"file": ("chunk.wav", chunk.wav(), "audio/wav")})
        job_path = None
        try:
            payload = {
                "model": SONIOX_ASYNC_V6,
                "file_id": file_id,
                "language_hints": ["en"],
                "language_hints_strict": True,
            }
            if terms:
                payload["context"] = {"terms": list(terms)}
            job_id, job = self._create("/transcriptions", json=payload)
            job_path = f"/transcriptions/{job_id}"
            self._wait(job_path, job, file_id)
            result = self._json("GET", job_path + "/transcript")
            text, tokens = result.get("text"), result.get("tokens")
            if (
                result.get("id") != job_id
                or not isinstance(text, str)
                or not isinstance(tokens, list)
            ):
                raise AsrError("provider_response")
            return Recognition(text, _words(text, tokens, chunk.duration_ms))
        finally:
            try:
                transcript_removed = job_path is None or self._delete(job_path)
            finally:
                file_removed = self._delete(f"/files/{file_id}")
            if not transcript_removed or not file_removed:
                raise AsrError("provider_cleanup_pending") from None
