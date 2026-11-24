from types import SimpleNamespace

import pytest
from vibechecker_eval.asr_data import Prediction
from vibechecker_eval.registry import sha256

from ops.media.asr_mlx_dev import _timing, _verify_weights


def test_mlx_timing_counts_text_matches_and_reports_bounds():
    row = SimpleNamespace(id="example", seconds=1.0)
    result = Prediction(
        id=row.id,
        text="Alpha beta.",
        seconds=1.0,
        words=(
            {"text": "Alpha", "start_ms": 100, "end_ms": 150},
            {"text": "gamma", "start_ms": 200, "end_ms": 1050},
        ),
    )
    assert _timing([row], {(row.id, "plain"): result}) == {
        "plain": {
            "hypothesis_words": 2,
            "timed_words": 1,
            "timed_fraction": 0.5,
            "bounded_intervals": False,
            "monotonic_starts": True,
        }
    }


def test_mlx_assets_verify_nested_inputs_and_reject_unpinned_tokenizers(tmp_path):
    config = tmp_path / "llm_backbone" / "config.json"
    config.parent.mkdir()
    config.write_text("{}", encoding="utf8")
    cache = tmp_path / ".cache"
    cache.mkdir()
    (cache / "download.json").write_text("{}", encoding="utf8")
    digest = {"llm_backbone/config.json": sha256(config)}
    _verify_weights(tmp_path, digest)
    (tmp_path / "tokenizer.model").write_bytes(b"unregistered")
    with pytest.raises(ValueError, match="pinned checkpoint"):
        _verify_weights(tmp_path, digest)
