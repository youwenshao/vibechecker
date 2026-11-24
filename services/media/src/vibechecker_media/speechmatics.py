"""Speechmatics Enhanced batch recognizer for the RFC 007 evaluation."""

from __future__ import annotations

import json
import re
from time import monotonic, sleep
from uuid import uuid4

import httpx

from .asr import AsrError, Recognition, _timed_word, json_response
from .audio import AudioChunk

ENDPOINT = "https://eu1.asr.api.speechmatics.com/v2"
MODEL = "enhanced"
FORMAT = "json-v2"
SPEECHMATICS_PROFILE = {
    "endpoint": ENDPOINT,
    "operating_point": MODEL,
    "format": FORMAT,
    "model_revision": "unreported",
}


def _job_id(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", value):
        raise AsrError("provider_response")
    return value


def _dict(value: object) -> dict:
    if not isinstance(value, dict):
        raise AsrError("provider_response")
    return value


def _recognition(response: dict, job_id: str, duration_ms: int) -> Recognition:
    version = response.get("format")
    if not isinstance(version, str) or not re.fullmatch(r"2\.\d+", version):
        raise AsrError("provider_response")
    if _dict(response.get("job")).get("id") != job_id:
        raise AsrError("provider_response")
    metadata = _dict(response.get("metadata"))
    config = _dict(metadata.get("transcription_config"))
    model = [config[field] for field in ("model", "operating_point") if field in config]
    if not model or any(item != MODEL for item in model) or config.get("language") != "en":
        raise AsrError("provider_model_changed")
    results = response.get("results")
    if not isinstance(results, list):
        raise AsrError("provider_response")

    parts, words = [], []
    attach_next = False
    for item in results:
        entry = _dict(item)
        alternatives = entry.get("alternatives")
        if not isinstance(alternatives, list) or not alternatives:
            raise AsrError("provider_response")
        content = _dict(alternatives[0]).get("content")
        if not isinstance(content, str) or not content.strip():
            raise AsrError("provider_response")
        content = content.strip()
        kind = entry.get("type")
        direction = entry.get("attaches_to", "previous") if kind == "punctuation" else "none"
        if direction not in ("previous", "next", "both", "none"):
            raise AsrError("provider_response")
        if kind == "word":
            start, end = entry.get("start_time"), entry.get("end_time")
            if (
                type(start) in (float, int)
                and type(end) in (float, int)
                and 0 <= start < end <= (duration_ms + 100) / 1000
            ):
                word = _timed_word(content, start, end)
                if word is not None and word.end_ms > word.start_ms:
                    words.append(word)
        elif kind != "punctuation":
            raise AsrError("provider_response")
        if parts and not attach_next and direction not in ("previous", "both"):
            parts.append(" ")
        parts.append(content)
        attach_next = direction in ("next", "both")
    return Recognition("".join(parts), tuple(words))


class SpeechmaticsEnhanced:
    supports_glossary = True

    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self.headers = {"Authorization": f"Bearer {key}"}

    def _json(self, method: str, path: str, **kwargs) -> dict:
        return json_response(self.client, method, ENDPOINT + path, headers=self.headers, **kwargs)

    def _recover(self, reference: str, filename: str) -> None:
        """Try to remove a job whose create response did not identify it."""
        try:
            result = self._json("GET", "/jobs", params={"limit": 100}, timeout=10)
            jobs = result.get("jobs")
            if not isinstance(jobs, list):
                return
            matches = []
            for item in jobs:
                job = _dict(item)
                if job.get("data_name") != filename:
                    continue
                tracking = _dict(_dict(job.get("config")).get("tracking"))
                if tracking.get("reference") == reference:
                    matches.append(_job_id(job.get("id")))
        except AsrError:
            return
        if len(matches) == 1 and not self._delete(matches[0]):
            raise AsrError("provider_cleanup_pending") from None

    def _create(self, chunk: AudioChunk, terms: tuple[str, ...]) -> str:
        reference = uuid4().hex
        filename = f"chunk-{reference}.wav"
        config = {
            "language": "en",
            "operating_point": MODEL,
            "enable_entities": False,
            "transcript_filtering_config": {"remove_disfluencies": False},
        }
        if terms:
            config["additional_vocab"] = [{"content": term} for term in terms]
        try:
            response = self._json(
                "POST",
                "/jobs",
                data={
                    "config": json.dumps(
                        {
                            "type": "transcription",
                            "transcription_config": config,
                            "tracking": {"reference": reference},
                        }
                    )
                },
                files={"data_file": (filename, chunk.wav(), "audio/wav")},
                timeout=30,
            )
            return _job_id(response.get("id"))
        except AsrError as error:
            if str(error) in {"provider_response", "provider_timeout", "provider_unavailable"}:
                self._recover(reference, filename)
                raise AsrError("provider_creation_uncertain") from None
            if str(error) == "provider_rejected":
                raise AsrError("provider_batch_rejected") from None
            raise

    def _wait(self, job_id: str) -> None:
        deadline = monotonic() + 120
        while (remaining := deadline - monotonic()) > 0:
            response = self._json(
                "GET", f"/jobs/{job_id}", params={"wait": 5}, timeout=min(10, remaining)
            )
            job = _dict(response.get("job"))
            if job.get("id") != job_id:
                raise AsrError("provider_response")
            status = job.get("status")
            if status == "done":
                return
            if status != "running":
                raise AsrError("provider_failed")
            sleep(max(0, min(1, deadline - monotonic())))
        raise AsrError("provider_timeout")

    def _delete(self, job_id: str) -> bool:
        for attempt in range(3):
            try:
                response = self.client.delete(
                    f"{ENDPOINT}/jobs/{job_id}",
                    headers=self.headers,
                    params={"force": "true"},
                    follow_redirects=False,
                    timeout=5,
                )
                status = response.status_code
                if status in {404, 410}:
                    return True
                if status == 200:
                    job = _dict(_dict(response.json()).get("job"))
                    if job.get("id") == job_id and job.get("status") in ("deleted", "expired"):
                        return True
                elif status not in {423, 429} and status < 500:
                    return False
            except (httpx.TransportError, ValueError, AsrError):
                pass
            if attempt < 2:
                sleep(1)
        return False

    def recognize(self, chunk: AudioChunk, terms: tuple[str, ...]) -> Recognition:
        job_id = self._create(chunk, terms)
        try:
            self._wait(job_id)
            response = self._json(
                "GET", f"/jobs/{job_id}/transcript", params={"format": FORMAT}, timeout=10
            )
            return _recognition(response, job_id, chunk.duration_ms)
        finally:
            if not self._delete(job_id):
                raise AsrError("provider_cleanup_pending") from None
