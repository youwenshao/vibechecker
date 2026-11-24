import base64
import json
import logging
from contextlib import contextmanager
from itertools import pairwise
from types import SimpleNamespace

import httpx
import pytest
from vibechecker_media.kokoro_narration import phoneme_captions
from vibechecker_media.narration import (
    ELEVENLABS_GEORGE,
    ElevenLabsNarration,
    NarrationError,
    character_captions,
)
from websockets.sync import client as websocket


@pytest.mark.parametrize(
    "model,service",
    [
        ("eleven_v4", "text-to-dialogue"),
        ("eleven_flash_v2_5", "text-to-speech/" + ELEVENLABS_GEORGE),
    ],
)
def test_narration_keeps_stock_voice_timing_and_reported_credits(model, service):
    text = "A Fourier transform decomposes a signal. The result shows its frequencies."

    def endpoint(req):
        assert req.url.path == f"/v1/{service}/with-timestamps"
        request = json.loads(req.content)
        assert request["model_id"] == model
        if model == "eleven_v4":
            assert request["inputs"] == [{"text": text, "voice_id": ELEVENLABS_GEORGE}]
        else:
            assert request["text"] == text
        return httpx.Response(
            200,
            headers={"character-cost": "23"},
            json={
                "audio_base64": base64.b64encode(b"mp3 fixture").decode(),
                "alignment": {
                    "characters": list(text),
                    "character_start_times_seconds": [i / 20 for i in range(len(text))],
                    "character_end_times_seconds": [(i + 1) / 20 for i in range(len(text))],
                },
            },
        )

    with httpx.Client(transport=httpx.MockTransport(endpoint)) as client:
        result = ElevenLabsNarration(client, "fixture", model).synthesize(text, locale="en")
    assert result.mp3 == b"mp3 fixture"
    assert result.character_credits == 23
    assert " ".join(cue.text for cue in result.captions) == text
    assert result.captions[0].start_ms == 0
    assert result.captions[0].end_ms <= result.captions[1].start_ms
    assert result.captions[-1].end_ms == 50 * len(text)


def test_missing_alignment_fails_without_leaking_content_and_preserves_credits():
    def endpoint(_req):
        return httpx.Response(
            200,
            headers={"character-cost": "5"},
            json={
                "audio_base64": base64.b64encode(b"private data").decode(),
                "alignment": None,
            },
        )

    with (
        httpx.Client(transport=httpx.MockTransport(endpoint)) as client,
        pytest.raises(NarrationError, match="^caption_timing_unavailable$") as refusal,
    ):
        ElevenLabsNarration(client, "fixture", "eleven_v4").synthesize("Private text", locale="en")
    assert refusal.value.character_credits == 5


@pytest.mark.parametrize(
    "clauses",
    [
        ("對住懸掛嘅彈簧施力，", "如果力度由2牛頓加到4牛頓，", "喺彈性限度之內，伸長量就會加倍。"),
        ("快取好似書枱面嘅筆記。", "CPU會先睇快取，", "搵唔到先去主記憶體攞資料。"),
        ("沿住同一條直線畫多一個點先再比較兩邊距離。",),
    ],
)
def test_cantonese_cues_break_at_clauses_and_keep_punctuation_with_text(clauses):
    text = "".join(clauses)
    timing = {
        "characters": list(text),
        "character_start_times_seconds": [i / 10 for i in range(len(text))],
        "character_end_times_seconds": [(i + 1) / 10 for i in range(len(text))],
    }
    captions = character_captions(text, timing)
    assert tuple(cue.text for cue in captions) == clauses
    assert all(a.end_ms == b.start_ms for a, b in pairwise(captions))
    assert captions[-1].end_ms == 100 * len(text)


@pytest.fixture
def turbo_stream(monkeypatch):
    def fixture(messages):
        frames = iter(messages)
        sent = []

        class Connection:
            response = SimpleNamespace(headers={"x-model-version": "fixture-revision"})

            def send(self, frame):
                sent.append(json.loads(frame))

            def recv(self, *, timeout):
                assert 0 < timeout <= 40
                try:
                    return json.dumps(next(frames))
                except StopIteration:
                    raise TimeoutError("provider diagnostics with private narration") from None

        @contextmanager
        def connect(url, *, additional_headers, logger, proxy, **_limits):
            assert url == (
                "wss://api.elevenlabs.io/v1/text-to-dialogue/stream-input"
                "?model_id=eleven_v4_turbo&output_format=mp3_44100_128&sync_alignment=true"
            )
            assert additional_headers == {"xi-api-key": "fixture"}
            assert proxy is None
            assert not logger.isEnabledFor(logging.DEBUG)
            yield Connection()

        monkeypatch.setattr(websocket, "connect", connect)
        return sent

    return fixture


def test_turbo_synthesizes_the_frozen_stock_voice_and_offsets_native_timing(turbo_stream):
    parts = ["Motion ", "is relative."]
    text = "".join(parts)
    messages = [
        {
            "audio": base64.b64encode(piece).decode(),
            "alignment": {
                "chars": list(part),
                "char_start_times_ms": [50 * i for i in range(len(part))],
                "char_durations_ms": [50] * len(part),
            },
        }
        for piece, part in zip([b"audio-", b"fixture"], parts, strict=True)
    ]
    sent = turbo_stream([*messages, {"is_final": True}])
    with httpx.Client() as client:
        adapter = ElevenLabsNarration(client, "fixture", "eleven_v4_turbo")
        speech = adapter.synthesize(text, locale="en")
        with pytest.raises(NarrationError, match="^language_unavailable$"):
            adapter.synthesize(text, locale="zh-HK")
    assert sent == [
        {"voices": [ELEVENLABS_GEORGE]},
        {"inputs": [{"text": text, "voice_id": ELEVENLABS_GEORGE}]},
        {"close_socket": True},
    ]
    assert speech.mp3 == b"audio-fixture"
    assert speech.character_credits is None
    assert [(cue.start_ms, cue.end_ms, cue.text) for cue in speech.captions] == [
        (0, 50 * len(text), text)
    ]


@pytest.mark.parametrize(
    "messages,reason",
    [
        ([{"audio": "YWJj", "is_final": True}], "caption_timing_unavailable"),
        (
            [{"audio": "YWJj", "alignment": {"chars": ["a"]}, "is_final": True}],
            "caption_timing_unavailable",
        ),
        ([{"audio": "YWJj"}], "narration_provider_unavailable"),
        ([{"error": "private provider diagnostics"}], "narration_provider_unavailable"),
    ],
)
def test_turbo_rejects_incomplete_streams_and_unusable_alignments(turbo_stream, messages, reason):
    sent = turbo_stream(messages)
    with httpx.Client() as client, pytest.raises(NarrationError, match=f"^{reason}$"):
        ElevenLabsNarration(client, "fixture", "eleven_v4_turbo").synthesize(
            "Private text", locale="en"
        )
    assert len(sent) == 3


def timings(phones):
    return [
        SimpleNamespace(phoneme=phone, start=i / 20, end=(i + 1) / 20)
        for i, phone in enumerate(phones)
    ]


def test_native_phonemes_bound_readable_captions_and_keep_decimal_tokens():
    text = "We set the residual threshold to 2.75 before the solver finishes. Then we compare it."
    frames = timings(text.lower())
    cues = phoneme_captions(text, str.lower, frames, len(frames) / 20)
    assert " ".join(cue.text for cue in cues) == text
    assert any("2.75" in cue.text for cue in cues)
    assert cues[0].start_ms == 0
    assert all(first.end_ms <= second.start_ms for first, second in pairwise(cues))
    assert cues[-1].end_ms == round(frames[-2].end * 1000)


def test_native_phonemes_reject_disagreeing_caption_edges():
    text = "This sentence has a well-defined opening. The comparison follows."
    frames = timings("abcd")

    def phonemize(value):
        if value == text:
            return "abcd"
        return "abc" if value.startswith("This") else "cd"

    with pytest.raises(NarrationError, match="^caption_timing_unavailable$"):
        phoneme_captions(text, phonemize, frames, len(frames) / 20)
