"""Scoring adapters over engine Quick/Deep/closed-forms and eval RoBERTa (numeric outputs only)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from .cache import ResearchCache


class TextScorer(Protocol):
    name: str

    def score(self, text: str) -> dict[str, Any]: ...


@dataclass
class QuickScorer:
    engine: Any
    name: str = "quick"

    @classmethod
    def from_env(cls) -> QuickScorer:
        from vibechecker_engine import QuickEngine

        return cls(QuickEngine.from_env())

    def score(self, text: str) -> dict[str, Any]:
        from vibechecker_engine import Refusal

        try:
            res = self.engine.analyze(text)
        except Refusal as exc:
            return {"refused": True, "refusal_code": str(exc.code)}
        return {
            "refused": False,
            "index": int(res["index"]),
            "band": str(res["band"]),
            "interval_low": int(res["interval"]["low"]),
            "interval_high": int(res["interval"]["high"]),
            "word_count": int(res["wordCount"]),
            "signals": {str(s["id"]): float(s["value"]) for s in res.get("signals", [])},
        }


@dataclass
class DeepScorer:
    engine: Any
    name: str = "deep"

    @classmethod
    def from_env(cls) -> DeepScorer:
        from vibechecker_engine.deep import DeepEngine

        return cls(DeepEngine.from_env())

    def score(self, text: str) -> dict[str, Any]:
        from vibechecker_engine import Refusal

        try:
            res = self.engine.analyze(text)
        except Refusal as exc:
            return {"refused": True, "refusal_code": str(exc.code)}
        sentences = res.get("sentences") or []
        sent_scores = [float(s["score"]) for s in sentences if "score" in s]
        return {
            "refused": False,
            "index": int(res["index"]),
            "band": str(res["band"]),
            "interval_low": int(res["interval"]["low"]),
            "interval_high": int(res["interval"]["high"]),
            "word_count": int(res["wordCount"]),
            "signals": {str(s["id"]): float(s["value"]) for s in res.get("signals", [])},
            "sentence_count": len(sent_scores),
            "sentence_score_mean": float(np.mean(sent_scores)) if sent_scores else 0.0,
            "sentence_score_max": float(np.max(sent_scores)) if sent_scores else 0.0,
        }


@dataclass
class PairClosedFormScorer:
    """Computes Binoculars, Fast-DetectGPT and paired-model mechanism stats over engine PairExtractor."""

    extractor: Any
    max_tokens: int = 512
    name: str = "pair_closed_forms"

    @classmethod
    def from_env(cls, *, max_tokens: int = 512) -> PairClosedFormScorer:
        from vibechecker_engine.deep import PairExtractor

        return cls(PairExtractor.from_env(), max_tokens=max_tokens)

    def score(self, text: str) -> dict[str, Any]:
        from vibechecker_engine.backends.pair import binoculars, fast_detect_gpt

        ids = self.extractor.tokenizer.encode(text, add_special_tokens=False)[: self.max_tokens]
        if len(ids) < 2:
            return {"refused": True, "refusal_code": "too_short"}
        caches = self.extractor.backend.caches()
        stats = self.extractor.backend.pair_stats(ids, 0, len(ids), caches, self.extractor.pad_id)
        return {
            "refused": False,
            "token_count": len(ids),
            "fast_detect_gpt": float(fast_detect_gpt(stats)),
            "binoculars": float(binoculars(stats)),
            "mean_logp_performer": float(stats.logp_a.mean(dtype=np.float64)),
            "mean_logp_observer": float(stats.logp_b.mean(dtype=np.float64)),
            "mean_cross_entropy": float(stats.cross.mean(dtype=np.float64)),
            "mean_logp_gap": float((stats.logp_a - stats.logp_b).mean(dtype=np.float64)),
        }


@dataclass
class RobertaScorer:
    baseline: Any
    name: str = "roberta_large"

    @classmethod
    def from_dir(cls, model_dir: Path) -> RobertaScorer:
        from vibechecker_eval.roberta import RobertaBaseline

        return cls(RobertaBaseline(Path(model_dir)))

    def score(self, text: str) -> dict[str, Any]:
        prob = float(self.baseline.score(text))
        return {"refused": False, "ai_probability": prob}


def score_cached_generations(
    cache: ResearchCache,
    records: Iterable[dict[str, Any]],
    scorers: Iterable[TextScorer],
    *,
    output_namespace: str | None = None,
    output_name: str | None = None,
) -> list[dict[str, Any]]:
    """Score cached continuations referenced by ``continuation_sha256`` and return numeric rows."""
    scorer_list = list(scorers)
    rows: list[dict[str, Any]] = []
    for rec in records:
        digest = str(rec["continuation_sha256"])
        text = cache.get_text(digest)
        scores = {scorer.name: scorer.score(text) for scorer in scorer_list}
        row = {
            "prefix_sha256": rec.get("prefix_sha256"),
            "continuation_sha256": digest,
            "condition": rec.get("condition"),
            "layer": rec.get("layer"),
            "seed": rec.get("seed"),
            "scores": scores,
        }
        rows.append(row)
        if output_namespace and output_name:
            cache.append_record(output_namespace, output_name, row)
    return rows
