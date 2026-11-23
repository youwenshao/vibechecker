import io
from collections import Counter
from hashlib import sha256
from zipfile import ZipFile

import httpx
import pytest

from ops.media import vctk_review


def test_publisher_ranges_are_bounded_and_reused(tmp_path, monkeypatch):
    contents = bytes(range(32))
    monkeypatch.setattr(vctk_review, "ARCHIVE_SIZE", len(contents))
    monkeypatch.setattr(vctk_review, "TAIL_START", 24)
    monkeypatch.setattr(vctk_review, "BLOCK_SIZE", 8)
    monkeypatch.setattr(vctk_review, "TAIL_SHA256", sha256(contents[24:]).hexdigest())
    requested = []

    def publisher(request):
        bounds = request.headers["Range"].removeprefix("bytes=")
        start, end = map(int, bounds.split("-"))
        requested.append(start)
        return httpx.Response(
            206,
            headers={"Content-Range": f"bytes {bounds}/{len(contents)}"},
            content=contents[start : end + 1],
        )

    with (
        httpx.Client(transport=httpx.MockTransport(publisher)) as client,
        vctk_review.PublisherArchive(client, tmp_path / "cached") as source,
    ):
        for _ in range(2):
            source.seek(6)
            assert source.read(21) == contents[6:27]
    assert requested == [24, 0, 8, 16]

    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, content=contents))
        ) as client,
        pytest.raises(ValueError, match="exact requested range"),
    ):
        vctk_review.PublisherArchive(client, tmp_path / "wrong-response")
    assert not list((tmp_path / "wrong-response").iterdir())


def test_sampling_keeps_words_by_speaker_and_excludes_shared_prompts(monkeypatch):
    metadata = (
        b"ID AGE GENDER ACCENTS\n"
        b"p100 30 F Scottish\np101 31 F Scottish\n"
        b"p102 32 M Scottish\np103 17 M Scottish\np104 33 F English\n"
    )
    monkeypatch.setattr(vctk_review, "METADATA_SHA256", sha256(metadata).hexdigest())
    monkeypatch.setattr(vctk_review, "WORDS_PER_SPEAKER", 6)
    monkeypatch.setattr(vctk_review, "COMMON_PROMPT_MIN_SPEAKERS", 3)
    fixture = io.BytesIO()
    with ZipFile(fixture, "w") as archive:
        archive.writestr("speaker-info.txt", metadata)
        for index in range(5):
            speaker = f"p{100 + index}"
            prompts = ["shared prompt here", "repeat twice here"]
            prompts.extend(f"unique words {index} {number}" for number in range(4))
            if index == 2:
                prompts[1] = "other words here"
            for number, prompt in enumerate(prompts):
                utterance = f"{speaker}_{number}"
                archive.writestr(f"txt/{speaker}/{utterance}.txt", prompt)
                archive.writestr(f"wav48_silence_trimmed/{speaker}/{utterance}_mic1.flac", "")
                archive.writestr(f"wav48_silence_trimmed/{speaker}/{utterance}_mic2.flac", "")
    with ZipFile(fixture) as archive:
        selected, groups, paired, shared = vctk_review._sample(archive)
    assert (groups, paired, shared) == (3, 18, 1)
    assert len(selected) == len({prompt.tokens for prompt in selected})
    words = Counter()
    for prompt in selected:
        assert prompt.text != "shared prompt here"
        assert prompt.audio.filename.endswith("_mic1.flac")
        words[prompt.speaker] += len(prompt.tokens)
    assert set(words) == {"p100", "p101", "p102"}
    assert min(words.values()) >= 6
