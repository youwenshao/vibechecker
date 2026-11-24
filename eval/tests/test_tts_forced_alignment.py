import numpy as np
import pytest
from vibechecker_eval.tts_forced_alignment import (
    Alignment,
    RecognizedWord,
    _best_reading,
    _ctc_path,
    _recover_exact_words,
    _words,
    timed_recognized_words,
)
from vibechecker_media.asr import Recognition, Word
from vibechecker_media.narration import NarrationError


def test_ctc_requires_a_blank_between_repeated_letters():
    emissions = np.array([[-9, 0], [0, -9], [-9, 0]], dtype=np.float32)
    path, states = _ctc_path(emissions, [1, 1], blank=0)
    assert path.tolist() == [1, 2, 3]
    assert states[path].tolist() == [1, 0, 1]
    with pytest.raises(NarrationError, match="caption_alignment_unavailable"):
        _ctc_path(emissions[:2], [1, 1], blank=0)


def test_spoken_variants_retain_display_spans_and_missing_words():
    text = "SQL and SHA-256"
    words = _words(text)
    reading, error = _best_reading(words, "SEQUEL|AND|S|H|A|TWO|FIVE|SIX")
    assert reading == ("SEQUEL", "AND", "S H A", "TWO FIVE SIX")
    assert error == 0
    timeline = Alignment(words, ((10, 200), (230, 300), (320, 460), None))
    assert timeline.span(0, 3) == (10, 200)
    assert timeline.span(8, len(text)) is None
    assert timeline.captions(text) is None


def test_greedy_recovery_requires_a_whole_word_and_respects_neighbors():
    intervals = ((42, 82), None, None, (242, 282))
    recognized = [
        RecognizedWord("FIRST", 42, 82),
        RecognizedWord("MATCH", 102, 162),
        RecognizedWord("LAST", 242, 282),
    ]
    assert _recover_exact_words(
        ("FIRST", "MATCH", "MISSING", "LAST"), recognized, intervals, 300
    ) == (
        (42, 82),
        (102, 162),
        None,
        (242, 282),
    )
    recognized[1] = RecognizedWord("MATCH", 102, 262)
    assert (
        _recover_exact_words(("FIRST", "MATCH", "MISSING", "LAST"), recognized, intervals, 300)
        == intervals
    )


def test_whole_token_recovery_preserves_reported_number_and_initialism_edges():
    recognized = Recognition(
        "Start 64 D N A end",
        (
            Word("Start", 5, 60),
            Word("64", 80, 265),
            Word("D N A", 275, 450),
            Word("end", 480, 520),
        ),
    )
    text = "Start 64 DNA end"
    original = Alignment(_words(text), ((5, 60), None, None, (480, 520)))
    grouped = timed_recognized_words(recognized, preserve_groups=True)
    assert [word.text for word in grouped] == ["START", "SIXTY FOUR", "D N A", "END"]
    assert original.recover(grouped, 540, whole_tokens=True).timings == (
        (5, 60),
        (80, 265),
        (275, 450),
        (480, 520),
    )
    changed = Alignment(_words("Start 65 DNA end"), original.timings)
    assert changed.recover(grouped, 540, whole_tokens=True).timings[1] is None


def test_whole_token_recovery_never_invents_an_edge_inside_a_timed_group():
    recognized = [
        RecognizedWord("START", 10, 80),
        RecognizedWord("SELF ATTENTION", 90, 380),
        RecognizedWord("BANDWIDTH", 390, 510),
    ]
    original = Alignment(_words("Start self attention width"), ((10, 80), None, None, None))
    assert original.recover(recognized, 520, whole_tokens=True).timings == original.timings


def test_exact_word_recovery_can_trim_a_small_overlap_with_verified_neighbors():
    reading = ("FIRST", "WORD", "LAST")
    timings = ((10, 82), None, (242, 282))
    recognized = [
        RecognizedWord("FIRST", 10, 80),
        RecognizedWord("WORD", 70, 250),
        RecognizedWord("LAST", 242, 282),
    ]
    assert (
        _recover_exact_words(reading, recognized, timings, 300, max_boundary_trim_ms=19) == timings
    )
    assert _recover_exact_words(reading, recognized, timings, 300, max_boundary_trim_ms=20) == (
        (10, 82),
        (82, 242),
        (242, 282),
    )
