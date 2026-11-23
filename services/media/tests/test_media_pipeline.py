from pathlib import Path

import pytest
from vibechecker_media import asr
from vibechecker_media.asr import AsrError, Recognition, Word
from vibechecker_media.audio import AudioChunk
from vibechecker_media.deepseek import Usage
from vibechecker_media.envelope import open_media, seal_media
from vibechecker_media.generated_transcript import Transcript
from vibechecker_media.pipeline import transcribe_lecture


def test_pipeline_falls_back_and_preserves_timing_through_translation(monkeypatch):
    class FailingProvider:
        supports_glossary = True

        def recognize(self, _chunk, _terms):
            raise AsrError("provider_timeout")

    class WorkingProvider:
        supports_glossary = True

        def recognize(self, _chunk, terms):
            assert terms == ("vector",)
            return Recognition("A vector", (Word("A", 0, 120), Word("vector", 120, 500)))

    class FakeLlm:
        def cleanup(self, texts):
            assert texts == ["A vector"]
            return ["A vector."], Usage(output=1)

        def summarize(self, texts):
            assert texts == ["A vector."]
            return "Vectors", ["Review vector notation"], Usage(output=2)

        def translate_zh_hk(self, texts):
            assert texts == ["A vector."]
            return ["一個向量。"], Usage(output=3)

    monkeypatch.setattr(
        asr,
        "audio_chunks",
        lambda _path, **_: iter([AudioChunk(2000, b"\0" * 32_000)]),
    )
    stages = []
    owner = "9a044998-b6ae-4461-a0f8-e6f7f1075ef4"
    job = "8c4ccc00-1a2c-47ee-b031-6bc6f4849f52"
    key = bytes(range(32))
    result = transcribe_lecture(
        Path("fixture"),
        job_id=job,
        owner_id=owner,
        media_key=key,
        duration_ms=3000,
        glossary=("vector",),
        primary=FailingProvider(),
        fallback=WorkingProvider(),
        llm=FakeLlm(),
        summary_and_notes=True,
        translate_zh_hk=True,
        progress=lambda name, percent: stages.append((name, percent)),
    )
    assert result.used_fallback
    transcript = Transcript.model_validate_json(
        open_media(result.envelope, key, owner, job, "transcript")
    )
    assert transcript.segments[0].words[1].startMs == 2120
    assert transcript.zhHK[0].startMs == 2000
    assert transcript.zhHK[0].text == "一個向量。"
    assert [usage.output for usage in result.usage] == [1, 2, 3]
    assert stages == [
        ("transcribing", None),
        ("transcribing", 95),
        ("cleaning", None),
        ("summarizing", None),
        ("translating", None),
        ("saving", None),
    ]


def test_envelope_binds_owner_job_and_purpose():
    key = bytes(range(32))
    envelope = seal_media(b"private text", key, "alice", "lecture", "transcript")
    assert len(envelope["wrapped"]) == 80
    assert open_media(envelope, key, "alice", "lecture", "transcript") == b"private text"
    for owner, job, purpose in (
        ("bob", "lecture", "transcript"),
        ("alice", "other-lecture", "transcript"),
        ("alice", "lecture", "transcription-request"),
    ):
        with pytest.raises(ValueError, match="^invalid media envelope$"):
            open_media(envelope, key, owner, job, purpose)
