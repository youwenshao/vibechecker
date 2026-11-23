from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .asr import AsrError, Recognition, Recognizer, recognize_recording
from .audio import AudioError, AudioSource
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


def _recognize(provider, source, glossary, checkpoint, on_chunk) -> Recognition:
    result = recognize_recording(
        provider, source, glossary, checkpoint=checkpoint, on_chunk=on_chunk
    )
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
    source: AudioSource,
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
    progress: Callable[[str, int | None], None],
    checkpoint: Callable[[], None] | None = None,
) -> LectureResult:
    """Process verified audio and encrypt the transcript before returning it to the worker."""
    if not 0 < duration_ms <= 10_800_000:
        raise AudioError("invalid_duration")
    if len(media_key) != 32:
        raise AsrError("media_key_unavailable")
    progress("transcribing", None)
    last_percent = 0

    def on_chunk(end_ms: int) -> None:
        nonlocal last_percent
        percent = min(95, (end_ms * 20 // duration_ms) * 5)
        if percent > last_percent:
            progress("transcribing", percent)
            last_percent = percent

    used_fallback = False
    try:
        result = _recognize(primary, source, glossary, checkpoint, on_chunk)
    except AsrError:
        result = _recognize(fallback, source, glossary, checkpoint, on_chunk)
        used_fallback = True
    try:
        segments = _timeline(result, duration_ms)
        raw = [segment.text for segment in segments]
        usage: list[Usage] = []
        clean: list[str] = []
        progress("cleaning", None)
        for batch in _batches(raw):
            if checkpoint is not None:
                checkpoint()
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
            progress("summarizing", None)
            summary, notes, tokens = llm.summarize(clean)
            transcript.update(summary=summary, notes=notes)
            usage.append(tokens)
        if translate_zh_hk:
            progress("translating", None)
            translated: list[str] = []
            for batch in _batches(clean):
                if checkpoint is not None:
                    checkpoint()
                paragraphs, tokens = llm.translate_zh_hk(batch)
                translated.extend(paragraphs)
                usage.append(tokens)
            transcript["zhHK"] = _paragraphs(segments, translated)
        payload = Transcript.model_validate(transcript).model_dump_json(exclude_none=True).encode()
        progress("saving", None)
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
