"""CLI entry point for vibechecker-steer (RFC-011)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .cache import DEFAULT_CACHE_ROOT, ResearchCache
from .models import DEFAULT_PINS_PATH, fetch_pair, load_pins, verify_pair_against_deep_v4
from .pairs import read_contrastive_pairs, validate_contrastive_pairs
from .ratings import DEFAULT_DIMENSIONS, import_rating_sheets, krippendorff_alpha, ratings_to_matrix
from .reports import validate_report
from .research_registry import DEFAULT_REGISTRY_PATH, load_research_registry
from .study import build_prefix_pool, build_study_manifest, freeze_manifest


def _cmd_models(args: argparse.Namespace) -> int:
    pins = load_pins(args.pins)
    if args.models_cmd == "list":
        summary = {
            name: {
                "family": p.family,
                "precision": p.precision,
                "base": f"{p.base.repo}@{p.base.revision[:8]}",
                "instruct": f"{p.instruct.repo}@{p.instruct.revision[:8]}",
                "matches_deep_v4_pair": p.matches_deep_v4_pair,
            }
            for name, p in pins.pairs.items()
        }
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0
    if args.models_cmd == "fetch":
        _, _, receipt = fetch_pair(args.pair, args.cache, pins=pins)
        print(json.dumps(receipt, indent=2, sort_keys=True))
        return 0
    if args.models_cmd == "verify-v4":
        res = verify_pair_against_deep_v4(args.base_dir, args.instruct_dir, pins=pins)
        print(json.dumps({"verified": True, "files": {k: len(v) for k, v in res.items()}}))
        return 0
    raise SystemExit(f"Unknown models subcommand: {args.models_cmd}")


def _cmd_report(args: argparse.Namespace) -> int:
    data = json.loads(Path(args.path).read_text(encoding="utf-8"))
    validate_report(data)
    print(json.dumps({"valid": True, "study": data["study"], "backend": data["backend"]}))
    return 0


def _cmd_registry(args: argparse.Namespace) -> int:
    sources = load_research_registry(args.path)
    print(json.dumps({"valid": True, "count": len(sources), "ids": [s.id for s in sources]}))
    return 0


def _cmd_pairs(args: argparse.Namespace) -> int:
    pairs = read_contrastive_pairs(args.path)
    allowed_axes = args.axes.split(",") if args.axes else None
    eval_fps: set[str] = set()
    if args.eval_fingerprints:
        eval_fps = {
            line.strip()
            for line in Path(args.eval_fingerprints).read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
    res = validate_contrastive_pairs(
        pairs,
        allowed_axes=allowed_axes,
        eval_fingerprints=eval_fps,
        min_length_ratio=args.min_length_ratio,
    )
    print(
        json.dumps(
            {
                "valid": res.valid,
                "pair_count": res.pair_count,
                "axes": res.axes,
                "errors": list(res.errors),
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0 if res.valid else 1


def _cmd_ratings(args: argparse.Namespace) -> int:
    dims = tuple(args.dimensions.split(",")) if args.dimensions else DEFAULT_DIMENSIONS
    imported = import_rating_sheets(
        args.sheets, dimensions=dims, min_score=args.min_score, max_score=args.max_score
    )
    out = {}
    for dim, by_rater in imported.items():
        if not by_rater:
            out[dim] = {"raters": 0, "items": 0, "alpha": None}
            continue
        mat, raters, items = ratings_to_matrix(by_rater)
        out[dim] = {
            "raters": len(raters),
            "items": len(items),
            "level": args.level,
            "alpha": round(krippendorff_alpha(mat, level=args.level), 6),
        }
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


def _cmd_freeze(args: argparse.Namespace) -> int:
    from vibechecker_eval.registry import registry, select
    from vibechecker_eval.research_access import eligible_research_examples

    pins = load_pins(args.pins)
    pair = pins.pairs[args.pair]
    selected_ds = select(registry(), names=args.datasets)
    cache = ResearchCache(args.cache)
    stream = eligible_research_examples(selected_ds, args.eval_cache, labels=(0,))
    items = build_prefix_pool(
        stream,
        bucket=args.bucket,
        min_prefix_words=args.min_prefix_words,
        max_prefix_words=args.max_prefix_words,
        limit=args.limit,
        seed=args.seed,
        salt=args.salt,
        cache=cache,
    )
    manifest = build_study_manifest(
        study=args.study,
        bucket=args.bucket,
        prefix_items=items,
        models={
            "base": f"{pair.base.repo}@{pair.base.revision[:8]}",
            "instruct": f"{pair.instruct.repo}@{pair.instruct.revision[:8]}",
        },
        seeds=[args.seed],
        parameters={
            "datasets": list(args.datasets),
            "min_prefix_words": args.min_prefix_words,
            "max_prefix_words": args.max_prefix_words,
            "salt": args.salt,
            "pair": args.pair,
        },
    )
    digest = freeze_manifest(manifest, args.out)
    print(
        json.dumps(
            {
                "frozen": True,
                "path": str(args.out),
                "manifest_sha256": digest,
                "n_prefixes": len(items),
                "bucket": args.bucket,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _cmd_directions(args: argparse.Namespace) -> int:
    from .directions import DirectionBundle, layerwise_cosine

    cache = ResearchCache(args.cache)
    if args.dir_cmd == "inspect":
        bundle = DirectionBundle.load(cache, args.name)
        print(
            json.dumps(
                {
                    "kind": bundle.kind,
                    "layers": list(bundle.layers),
                    "metadata": bundle.metadata,
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if args.dir_cmd == "compare":
        a = DirectionBundle.load(cache, args.first)
        b = DirectionBundle.load(cache, args.second)
        cos = layerwise_cosine(a.vectors, b.vectors)
        print(
            json.dumps(
                {
                    "first": args.first,
                    "second": args.second,
                    "layer_cosines": {f"layer_{k}": round(v, 6) for k, v in sorted(cos.items())},
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    raise SystemExit(f"Unknown directions subcommand: {args.dir_cmd}")


def _cmd_generate(args: argparse.Namespace) -> int:
    from transformers import AutoTokenizer

    from .directions import DirectionBundle
    from .generate import GenerationConfig, generate_continuation
    from .interventions import InterventionPlan
    from .residual import ResidualModel

    cache = ResearchCache(args.cache)
    prefix = cache.get_text(args.prefix_sha256)
    rm = ResidualModel.from_path(args.model_dir, requested=args.backend)
    tok = AutoTokenizer.from_pretrained(args.model_dir)
    plan = None
    if args.ablate_direction and args.layer is not None:
        bundle = DirectionBundle.load(cache, args.ablate_direction)
        plan = InterventionPlan.single_ablation(args.layer, bundle.vectors[args.layer])
    cfg = GenerationConfig(
        seed=args.seed,
        max_new_tokens=args.max_new_tokens,
        min_words=args.min_words,
        temperature=args.temperature,
        top_p=args.top_p,
        template=args.template,
    )
    _, res = generate_continuation(
        rm,
        tok,
        prefix,
        cfg,
        plan=plan,
        cache=cache,
        record_namespace=args.namespace,
        record_name=args.run_name,
        extra_metadata={"condition": args.condition, "layer": args.layer},
    )
    print(
        json.dumps(
            {
                "prefix_sha256": res.prefix_sha256,
                "continuation_sha256": res.continuation_sha256,
                "word_count": res.word_count,
                "token_count": len(res.token_ids),
                "elapsed_seconds": round(res.elapsed_seconds, 4),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _cmd_score(args: argparse.Namespace) -> int:
    from .score import DeepScorer, PairClosedFormScorer, QuickScorer, RobertaScorer, score_cached_generations

    cache = ResearchCache(args.cache)
    records = list(cache.iter_records(args.namespace, args.run_name))
    scorers = []
    for name in args.scorers:
        if name == "quick":
            scorers.append(QuickScorer.from_env())
        elif name == "deep":
            scorers.append(DeepScorer.from_env())
        elif name == "pair":
            scorers.append(PairClosedFormScorer.from_env())
        elif name == "roberta":
            if not args.roberta_dir:
                raise ValueError("--roberta-dir is required when scoring with roberta")
            scorers.append(RobertaScorer.from_dir(args.roberta_dir))
        else:
            raise ValueError(f"Unknown scorer: {name!r}")
    rows = score_cached_generations(
        cache,
        records,
        scorers,
        output_namespace=args.out_namespace,
        output_name=args.out_name,
    )
    print(json.dumps({"scored": len(rows), "scorers": [s.name for s in scorers]}))
    return 0


def _cmd_attribute(args: argparse.Namespace) -> int:
    from transformers import AutoTokenizer

    from .attribution import (
        attention_clause_scores,
        attribution_agreement,
        causal_clause_kl,
        integrated_gradients_clause_scores,
        map_clauses_to_tokens,
        segment_clauses,
    )
    from .residual import ResidualModel

    cache = ResearchCache(args.cache)
    context = cache.get_text(args.context_sha256)
    continuation = cache.get_text(args.continuation_sha256)
    clauses = segment_clauses(context, language=args.language)
    tok = AutoTokenizer.from_pretrained(args.model_dir)
    rm = ResidualModel.from_path(args.model_dir, requested=args.backend)
    ctx_ids, ranges = map_clauses_to_tokens(tok, context, clauses)
    tgt_ids = list(tok.encode(continuation, add_special_tokens=False))[: args.next_k]

    causal, t_causal = causal_clause_kl(rm, ctx_ids, tgt_ids, ranges)
    att, t_att = attention_clause_scores(rm, ctx_ids, tgt_ids, ranges)
    ig, t_ig = integrated_gradients_clause_scores(rm, ctx_ids, tgt_ids, ranges, steps=args.ig_steps)
    out = {
        "n_clauses": len(clauses),
        "next_k": len(tgt_ids),
        "latencies_s": {
            "causal_kl": round(t_causal, 4),
            "attention": round(t_att, 4),
            "integrated_gradients": round(t_ig, 4),
        },
        "agreement": {
            "attention_raw": attribution_agreement(att["attention_raw"], causal),
            "attention_rollout": attribution_agreement(att["attention_rollout"], causal),
            "integrated_gradients": attribution_agreement(ig, causal),
        },
    }
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vibechecker-steer",
        description="Steering, detection and attribution research CLI (RFC-011).",
    )
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE_ROOT)
    parser.add_argument("--pins", type=Path, default=DEFAULT_PINS_PATH)
    sub = parser.add_subparsers(dest="command", required=True)

    # models
    p_models = sub.add_parser("models", help="List, fetch or verify pinned research model copies.")
    m_sub = p_models.add_subparsers(dest="models_cmd", required=True)
    m_sub.add_parser("list", help="List pinned model pairs.")
    p_fetch = m_sub.add_parser("fetch", help="Fetch and verify a pinned model pair.")
    p_fetch.add_argument("pair", help="Pair name from pins.yaml (e.g. qwen25-7b-q4).")
    p_v4 = m_sub.add_parser("verify-v4", help="Verify a 4-bit pair against Deep v4 digests.")
    p_v4.add_argument("base_dir", type=Path)
    p_v4.add_argument("instruct_dir", type=Path)
    p_models.set_defaults(func=_cmd_models)

    # directions
    p_dirs = sub.add_parser("directions", help="Inspect or compare cached residual directions.")
    d_sub = p_dirs.add_subparsers(dest="dir_cmd", required=True)
    d_ins = d_sub.add_parser("inspect", help="Inspect a saved direction manifest.")
    d_ins.add_argument("name")
    d_cmp = d_sub.add_parser("compare", help="Compare per-layer cosines between two direction bundles.")
    d_cmp.add_argument("first")
    d_cmp.add_argument("second")
    p_dirs.set_defaults(func=_cmd_directions)

    # generate
    p_gen = sub.add_parser("generate", help="Generate a seeded continuation into the cache.")
    p_gen.add_argument("--model-dir", type=Path, required=True)
    p_gen.add_argument("--prefix-sha256", required=True)
    p_gen.add_argument("--backend", default=None)
    p_gen.add_argument("--ablate-direction", default=None)
    p_gen.add_argument("--layer", type=int, default=None)
    p_gen.add_argument("--seed", type=int, default=42)
    p_gen.add_argument("--max-new-tokens", type=int, default=512)
    p_gen.add_argument("--min-words", type=int, default=300)
    p_gen.add_argument("--temperature", type=float, default=0.8)
    p_gen.add_argument("--top-p", type=float, default=0.95)
    p_gen.add_argument("--template", choices=("raw", "chat"), default="raw")
    p_gen.add_argument("--condition", default="instruct")
    p_gen.add_argument("--namespace", default="generations")
    p_gen.add_argument("--run-name", default="run")
    p_gen.set_defaults(func=_cmd_generate)

    # score
    p_score = sub.add_parser("score", help="Score cached generations with detectors.")
    p_score.add_argument("--namespace", required=True)
    p_score.add_argument("--run-name", required=True)
    p_score.add_argument("--scorers", nargs="+", required=True)
    p_score.add_argument("--roberta-dir", type=Path, default=None)
    p_score.add_argument("--out-namespace", default="scores")
    p_score.add_argument("--out-name", default="scores")
    p_score.set_defaults(func=_cmd_score)

    # attribute
    p_attr = sub.add_parser("attribute", help="Run RQ4 focus-signal attribution on a cached pair.")
    p_attr.add_argument("--model-dir", type=Path, required=True)
    p_attr.add_argument("--context-sha256", required=True)
    p_attr.add_argument("--continuation-sha256", required=True)
    p_attr.add_argument("--language", choices=("en", "zh"), default="en")
    p_attr.add_argument("--backend", default=None)
    p_attr.add_argument("--next-k", type=int, default=16)
    p_attr.add_argument("--ig-steps", type=int, default=16)
    p_attr.set_defaults(func=_cmd_attribute)

    # freeze
    p_freeze = sub.add_parser("freeze", help="Freeze a canonical-JSON study manifest and digest.")
    p_freeze.add_argument("--study", required=True)
    p_freeze.add_argument("--bucket", choices=("development", "confirmatory"), required=True)
    p_freeze.add_argument("--pair", default="qwen25-7b-q4")
    p_freeze.add_argument("--datasets", nargs="+", default=["asap", "ellipse", "raid"])
    p_freeze.add_argument("--eval-cache", type=Path, default=Path("eval/.cache"))
    p_freeze.add_argument("--limit", type=int, default=125)
    p_freeze.add_argument("--min-prefix-words", type=int, default=60)
    p_freeze.add_argument("--max-prefix-words", type=int, default=100)
    p_freeze.add_argument("--seed", type=int, default=42)
    p_freeze.add_argument("--salt", default="study1-v1")
    p_freeze.add_argument("--out", type=Path, required=True)
    p_freeze.set_defaults(func=_cmd_freeze)

    # report
    p_report = sub.add_parser("report", help="Validate a numeric-only research report.")
    p_report.add_argument("path", type=Path)
    p_report.set_defaults(func=_cmd_report)

    # registry
    p_reg = sub.add_parser("registry", help="Validate the research corpus registry.")
    p_reg.add_argument("path", type=Path, nargs="?", default=DEFAULT_REGISTRY_PATH)
    p_reg.set_defaults(func=_cmd_registry)

    # pairs
    p_pairs = sub.add_parser("pairs", help="Validate a contrastive-pairs CSV or JSONL file.")
    p_pairs.add_argument("path", type=Path)
    p_pairs.add_argument("--axes", default=None, help="Comma-separated allowed axes.")
    p_pairs.add_argument("--eval-fingerprints", type=Path, default=None)
    p_pairs.add_argument("--min-length-ratio", type=float, default=0.5)
    p_pairs.set_defaults(func=_cmd_pairs)

    # ratings
    p_rat = sub.add_parser("ratings", help="Compute Krippendorff's alpha from rating sheets.")
    p_rat.add_argument("sheets", type=Path, nargs="+")
    p_rat.add_argument("--dimensions", default=None)
    p_rat.add_argument("--level", choices=("nominal", "ordinal", "interval"), default="ordinal")
    p_rat.add_argument("--min-score", type=float, default=1.0)
    p_rat.add_argument("--max-score", type=float, default=5.0)
    p_rat.set_defaults(func=_cmd_ratings)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
