import base64
import json
from itertools import pairwise
from types import SimpleNamespace

import httpx
import pytest
from vibechecker_media.kokoro_narration import phoneme_captions
from vibechecker_media.narration import ELEVENLABS_GEORGE, ElevenLabsNarration, NarrationError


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
