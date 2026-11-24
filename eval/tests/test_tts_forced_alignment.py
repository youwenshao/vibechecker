import numpy as np
import pytest
from vibechecker_eval.tts_forced_alignment import (
    Alignment,
    RecognizedWord,
    _best_reading,
    _ctc_path,
    _recover_exact_words,
    _words,
)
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
