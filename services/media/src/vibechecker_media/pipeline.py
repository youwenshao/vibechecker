from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .asr import AsrError, Recognition, Recognizer, recognize_recording
from .audio import AudioError
from .deepseek import DeepSeek, Usage
from .envelope import Envelope, seal_media
from .generated_transcript import Paragraph, Segment, Transcript, Word


@dataclass(frozen=True, repr=False)
class LectureResult:
    envelope: Envelope
    usage: tuple[Usage, ...]
    used_fallback: bool


def _batches(paragraphs: list[str]) -> Iterable[list[str]]:
    batch, characters = [], 0
    for paragraph in paragraphs:
        if batch and characters + len(paragraph) > 25_000:
            yield batch
            batch, characters = [], 0
        batch.append(paragraph)
        characters += len(paragraph)
    if batch:
        yield batch


def _recognize(provider, source, glossary) -> Recognition:
    result = recognize_recording(provider, source, glossary)
    if not result.segments:
        raise AsrError("speech_unrecognized")
    if not result.words:
        raise AsrError("timing_unavailable")
    return result


def _timeline(result: Recognition, duration_ms: int) -> list[Segment]:
    segments = []
    for segment in result.segments:
        end = min(segment.end_ms, duration_ms)
        if not 0 <= segment.start_ms < end or segment.end_ms - end > 100:
            raise AudioError("invalid_duration")
        segments.append(
            Segment(
                text=segment.text,
                startMs=segment.start_ms,
                endMs=end,
                words=[
                    Word(text=word.text, startMs=word.start_ms, endMs=min(word.end_ms, end))
                    for word in segment.words
                    if word.start_ms < end
                ],
            )
        )
    return segments


def transcribe_lecture(
    source: Path,
    *,
    job_id: str,
    owner_id: str,
    media_key: bytes,
    duration_ms: int,
    glossary: tuple[str, ...],
    primary: Recognizer,
    fallback: Recognizer,
    llm: DeepSeek,
    summary_and_notes: bool,
    translate_zh_hk: bool,
    progress: Callable[[str], None],
) -> LectureResult:
    """Process verified audio and encrypt the transcript before returning it to the worker."""
    if not 0 < duration_ms <= 10_800_000:
        raise AudioError("invalid_duration")
    if len(media_key) != 32:
        raise AsrError("media_key_unavailable")
    progress("transcribing")
    used_fallback = False
    try:
        result = _recognize(primary, source, glossary)
    except AsrError:
        result = _recognize(fallback, source, glossary)
        used_fallback = True
    try:
        segments = _timeline(result, duration_ms)
        raw = [segment.text for segment in segments]
        usage: list[Usage] = []
        clean: list[str] = []
        progress("cleaning")
        for batch in _batches(raw):
            prepared, tokens = llm.cleanup(batch)
            clean.extend(prepared)
            usage.append(tokens)
        transcript = {
            "jobId": job_id,
            "language": "en",
            "durationMs": duration_ms,
            "segments": segments,
            "paragraphs": _paragraphs(segments, clean),
        }
        if summary_and_notes:
            progress("summarizing")
            summary, notes, tokens = llm.summarize(clean)
            transcript.update(summary=summary, notes=notes)
            usage.append(tokens)
        if translate_zh_hk:
            progress("translating")
            translated: list[str] = []
            for batch in _batches(clean):
                paragraphs, tokens = llm.translate_zh_hk(batch)
                translated.extend(paragraphs)
                usage.append(tokens)
            transcript["zhHK"] = _paragraphs(segments, translated)
        payload = Transcript.model_validate(transcript).model_dump_json(exclude_none=True).encode()
        progress("saving")
        return LectureResult(
            seal_media(payload, media_key, owner_id, job_id, "transcript"),
            tuple(usage),
            used_fallback,
        )
    except ValueError:
        raise AsrError("invalid_transcript") from None


def _paragraphs(segments: list[Segment], texts: list[str]) -> list[dict]:
    return [
        Paragraph(text=text, startMs=segment.startMs, endMs=segment.endMs).model_dump()
        for segment, text in zip(segments, texts, strict=True)
    ]
