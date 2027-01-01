"""Reproducible development pilot runners (development prefixes only; numeric reports only)."""

from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from .attribution import (
    attention_clause_scores,
    attribution_agreement,
    causal_clause_kl,
    integrated_gradients_clause_scores,
    map_clauses_to_tokens,
    segment_clauses,
    self_report_clause_scores,
)
from .cache import ResearchCache
from .directions import (
    DirectionBundle,
    collect_generation_means,
    compute_signature_from_means,
    layerwise_cosine,
    membership_sha256,
    random_orthogonal_directions,
    select_detector_agnostic_layer,
)
from .generate import GenerationConfig, generate_continuation
from .interventions import InterventionPlan
from .models import (
    backend_label,
    directory_manifest,
    load_pins,
    manifest_sha256,
    verify_model_dir,
)
from .reports import SCHEMA_VERSION, validate_report, write_report
from .residual import ResidualModel
from .score import DeepScorer, PairClosedFormScorer, QuickScorer, score_cached_generations
from .study import (
    build_prefix_pool,
    build_study_manifest,
    manifest_digest,
    summarize_rq1_paired_conditions,
    summarize_rq4_latency_and_agreement,
    summarize_signature_stability,
)


def _git_revision() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short=7", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
        if out:
            return out
    except Exception:
        pass
    return os.getenv("VIBECHECKER_CODE_REVISION", "0000000")


def _load_prefixes(cache: ResearchCache, namespace: str, name: str, limit: int) -> list[dict[str, Any]]:
    records = list(cache.iter_records(namespace, name))[:limit]
    if len(records) < limit:
        raise ValueError(f"Requested {limit} prefixes from {namespace}/{name}, found {len(records)}")
    out = []
    for rec in records:
        out.append({**rec, "text": cache.get_text(rec["prefix_sha256"])})
    return out


def _release_mlx() -> None:
    gc.collect()
    try:
        import mlx.core as mx

        mx.clear_cache()
    except Exception:
        pass


def cmd_prepare_dev_prefixes(args: argparse.Namespace) -> int:
    from vibechecker_eval.registry import registry, select
    from vibechecker_eval.research_access import eligible_research_examples

    cache = ResearchCache(args.cache)
    datasets = select(registry(), names=args.datasets)
    stream = eligible_research_examples(datasets, args.eval_cache, labels=(0,))
    items = build_prefix_pool(
        stream,
        bucket="development",
        min_prefix_words=args.min_words,
        max_prefix_words=args.max_words,
        limit=args.limit,
        seed=args.seed,
        salt=args.salt,
        cache=cache,
    )
    rec_path = cache.record_path("pilots", args.name)
    if rec_path.exists():
        rec_path.unlink()
    for item in items:
        cache.append_record(
            "pilots",
            args.name,
            {
                "prefix_sha256": item.prefix_sha256,
                "source_group_sha256": membership_sha256([item.source_group]),
                "dataset": item.dataset,
                "split": item.split,
                "writer": item.writer,
                "word_count": item.word_count,
            },
        )
    print(
        json.dumps(
            {
                "prepared": len(items),
                "name": args.name,
                "membership_sha256": membership_sha256([i.prefix_sha256 for i in items]),
            },
            indent=2,
        )
    )
    return 0


def cmd_pilot_digests(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    pins = load_pins()
    pair = pins.pairs[args.pair]
    base_manifest = verify_model_dir(args.base_dir, pair.base)
    inst_manifest = verify_model_dir(args.instruct_dir, pair.instruct)
    label = backend_label(pair.precision, args.device)
    models_meta = {
        "base_repo": f"{pair.base.repo}@{pair.base.revision[:8]}",
        "instruct_repo": f"{pair.instruct.repo}@{pair.instruct.revision[:8]}",
        "base_manifest_sha256": manifest_sha256(base_manifest),
        "instruct_manifest_sha256": manifest_sha256(inst_manifest),
    }
    report = validate_report(
        {
            "schema_version": SCHEMA_VERSION,
            "study": f"pilot-digests-{args.pair}",
            "backend": label,
            "code_revision": _git_revision(),
            "manifest_sha256": manifest_sha256(models_meta),
            "models": models_meta,
            "seeds": [42],
            "duration_seconds": round(time.perf_counter() - t0, 4),
            "metrics": {
                "pair": args.pair,
                "precision": pair.precision,
                "matches_deep_v4_pair": pair.matches_deep_v4_pair,
                "base_file_count": len(base_manifest),
                "instruct_file_count": len(inst_manifest),
                "base_manifest_sha256": manifest_sha256(base_manifest),
                "instruct_manifest_sha256": manifest_sha256(inst_manifest),
            },
        }
    )
    digest = write_report(report, args.out)
    print(json.dumps({"report": str(args.out), "report_sha256": digest, "backend": label}))
    return 0


def cmd_pilot_residual_parity(args: argparse.Namespace) -> int:
    import mlx.core as mx
    from transformers import AutoTokenizer

    t0 = time.perf_counter()
    cache = ResearchCache(args.cache)
    prefixes = _load_prefixes(cache, "pilots", args.prefix_set, args.n_prefixes)
    tok = AutoTokenizer.from_pretrained(args.model_dir)
    rm = ResidualModel.from_path(args.model_dir, requested=args.device)
    label = backend_label(args.precision, rm.name)

    loop_max_diffs: list[float] = []
    loop_mean_diffs: list[float] = []
    attn_max_diffs: list[float] = []
    attn_sum_errors: list[float] = []
    probe_logits_last: list[np.ndarray] = []
    probe_mid_residuals: list[np.ndarray] = []
    mid_layer = rm.num_layers // 2

    with mx.stream(rm.device):
        for item in prefixes:
            ids = tok.encode(item["text"], add_special_tokens=False)[: args.max_tokens]
            arr = mx.array([ids], dtype=mx.int32)
            plain = rm.model(arr).astype(mx.float32)
            loop_out = rm.forward(arr, capture_layers=(mid_layer,))
            attn_out = rm.forward(arr, capture_attention=(mid_layer,))
            mx.eval(plain, loop_out.logits, loop_out.residuals[mid_layer], attn_out.logits, attn_out.attentions[mid_layer])

            plain_np = np.array(plain[0], dtype=np.float32)
            loop_np = np.array(loop_out.logits[0].astype(mx.float32), dtype=np.float32)
            attn_np = np.array(attn_out.logits[0].astype(mx.float32), dtype=np.float32)
            probs_np = np.array(attn_out.attentions[mid_layer][0].astype(mx.float32), dtype=np.float32)

            diff_loop = np.abs(loop_np - plain_np)
            diff_attn = np.abs(attn_np - plain_np)
            loop_max_diffs.append(float(diff_loop.max()))
            loop_mean_diffs.append(float(diff_loop.mean()))
            attn_max_diffs.append(float(diff_attn.max()))
            attn_sum_errors.append(float(np.abs(probs_np.sum(axis=-1) - 1.0).max()))
            probe_logits_last.append(loop_np[-1])
            probe_mid_residuals.append(np.array(loop_out.residuals[mid_layer][0, -1].astype(mx.float32)))

    if args.save_probes:
        args.save_probes.parent.mkdir(parents=True, exist_ok=True)
        np.savez(
            args.save_probes,
            logits=np.stack(probe_logits_last, axis=0),
            mid_residuals=np.stack(probe_mid_residuals, axis=0),
        )

    cross_metrics: dict[str, Any] = {}
    if args.compare_probes and args.compare_probes.is_file():
        with np.load(args.compare_probes) as ref:
            ref_logits = np.array(ref["logits"], dtype=np.float32)
            ref_resid = np.array(ref["mid_residuals"], dtype=np.float32)
        cur_logits = np.stack(probe_logits_last, axis=0)
        cur_resid = np.stack(probe_mid_residuals, axis=0)
        top1_agree = float(np.mean(np.argmax(cur_logits, axis=-1) == np.argmax(ref_logits, axis=-1)))
        cos_resid = [
            float(
                np.dot(a, b) / max(float(np.linalg.norm(a) * np.linalg.norm(b)), 1e-12)
            )
            for a, b in zip(cur_resid, ref_resid, strict=True)
        ]
        cross_metrics = {
            "cross_backend_logit_max_diff": round(float(np.abs(cur_logits - ref_logits).max()), 6),
            "cross_backend_logit_mean_diff": round(float(np.abs(cur_logits - ref_logits).mean()), 6),
            "cross_backend_top1_agreement": round(top1_agree, 6),
            "cross_backend_mid_residual_cosine_min": round(float(np.min(cos_resid)), 6),
            "cross_backend_mid_residual_cosine_mean": round(float(np.mean(cos_resid)), 6),
        }

    m_hash = manifest_sha256(directory_manifest(args.model_dir))
    p_hash = membership_sha256([p["prefix_sha256"] for p in prefixes])
    report = validate_report(
        {
            "schema_version": SCHEMA_VERSION,
            "study": "pilot-residual-parity",
            "backend": label,
            "code_revision": _git_revision(),
            "manifest_sha256": p_hash,
            "models": {"model_manifest_sha256": m_hash},
            "seeds": [42],
            "duration_seconds": round(time.perf_counter() - t0, 4),
            "metrics": {
                "n_prefixes": len(prefixes),
                "max_tokens": args.max_tokens,
                "mid_layer": mid_layer,
                "loop_vs_plain_max_abs_diff": round(float(max(loop_max_diffs)), 7),
                "loop_vs_plain_mean_abs_diff": round(float(np.mean(loop_mean_diffs)), 7),
                "attn_adapter_vs_plain_max_abs_diff": round(float(max(attn_max_diffs)), 7),
                "attn_row_sum_max_error": round(float(max(attn_sum_errors)), 7),
                **cross_metrics,
            },
        }
    )
    digest = write_report(report, args.out)
    print(json.dumps({"report": str(args.out), "report_sha256": digest, "metrics": report["metrics"]}, indent=2))
    return 0


def cmd_pilot_signature_stability(args: argparse.Namespace) -> int:
    from transformers import AutoTokenizer

    t0 = time.perf_counter()
    cache = ResearchCache(args.cache)
    prefixes_records = _load_prefixes(cache, "pilots", args.prefix_set, args.large_n)
    prefix_texts = [p["text"] for p in prefixes_records]
    gen_cfg = GenerationConfig(
        seed=args.seed,
        max_new_tokens=args.max_new_tokens,
        min_tokens=min(16, args.max_new_tokens),
        min_words=0,
        temperature=0.8,
        top_p=0.95,
        template="raw",
        stop_on_eos=True,
    )

    tok = AutoTokenizer.from_pretrained(args.base_dir)
    base_manifest_hash = manifest_sha256(directory_manifest(args.base_dir))
    inst_manifest_hash = manifest_sha256(directory_manifest(args.instruct_dir))

    # Load one model at a time so bf16 fits comfortably inside 32 GiB VRAM / 18 GiB Metal cap
    base_rm = ResidualModel.from_path(args.base_dir, requested=args.device)
    label = backend_label(args.precision, base_rm.name)
    base_means_large, _ = collect_generation_means(base_rm, tok, prefix_texts, gen_cfg, cache=cache)
    del base_rm
    _release_mlx()

    inst_rm = ResidualModel.from_path(args.instruct_dir, requested=args.device)
    inst_means_large, _ = collect_generation_means(inst_rm, tok, prefix_texts, gen_cfg, cache=cache)
    del inst_rm
    _release_mlx()

    base_means_small = {k: v[: args.small_n] for k, v in base_means_large.items()}
    inst_means_small = {k: v[: args.small_n] for k, v in inst_means_large.items()}

    dirs_large, seps_large = compute_signature_from_means(base_means_large, inst_means_large)
    dirs_small, _ = compute_signature_from_means(base_means_small, inst_means_small)
    best_layer = select_detector_agnostic_layer(seps_large)

    p_hash = membership_sha256([p["prefix_sha256"] for p in prefixes_records])
    bundle_meta = {
        "backend": label,
        "precision": args.precision,
        "n_examples": args.large_n,
        "small_n": args.small_n,
        "detector_agnostic_layer": best_layer,
        "membership_sha256": p_hash,
        "base_manifest_sha256": base_manifest_hash,
        "instruct_manifest_sha256": inst_manifest_hash,
        "seed": args.seed,
        "max_new_tokens": args.max_new_tokens,
    }
    DirectionBundle("alignment_signature", tuple(sorted(dirs_large)), dirs_large, bundle_meta).save(
        cache, args.save_name
    )
    DirectionBundle("alignment_signature", tuple(sorted(dirs_small)), dirs_small, {**bundle_meta, "n_examples": args.small_n}).save(
        cache, f"{args.save_name}-n{args.small_n}"
    )

    manifest = {
        "study": f"pilot-signature-stability-{label}",
        "bucket": "development",
        "models": {
            "base_manifest_sha256": base_manifest_hash,
            "instruct_manifest_sha256": inst_manifest_hash,
        },
        "seeds": [args.seed],
        "prefix_membership_sha256": p_hash,
    }
    report = summarize_signature_stability(
        base_means_small=base_means_small,
        instruct_means_small=inst_means_small,
        base_means_large=base_means_large,
        instruct_means_large=inst_means_large,
        backend=label,
        code_revision=_git_revision(),
        manifest=manifest,
        duration_seconds=time.perf_counter() - t0,
        small_n=args.small_n,
        large_n=args.large_n,
    )
    if args.compare_direction:
        other = DirectionBundle.load(cache, args.compare_direction)
        cross = layerwise_cosine(dirs_large, other.vectors)
        report["metrics"]["cross_direction_name"] = args.compare_direction
        report["metrics"]["cross_mean_cosine"] = round(float(np.mean(list(cross.values()))), 6)
        report["metrics"]["cross_min_cosine"] = round(float(np.min(list(cross.values()))), 6)
        report["metrics"]["cross_layer_cosines"] = {
            f"layer_{k}": round(float(v), 6) for k, v in sorted(cross.items())
        }
        validate_report(report)

    digest = write_report(report, args.out)
    print(
        json.dumps(
            {
                "report": str(args.out),
                "report_sha256": digest,
                "best_layer": best_layer,
                "mean_cosine": report["metrics"]["mean_cosine"],
                "min_cosine": report["metrics"]["min_cosine"],
            },
            indent=2,
        )
    )
    return 0


def cmd_pilot_ablation(args: argparse.Namespace) -> int:
    from transformers import AutoTokenizer

    t0 = time.perf_counter()
    cache = ResearchCache(args.cache)
    prefixes_records = _load_prefixes(cache, "pilots", args.prefix_set, args.n_prompts)
    sig_bundle = DirectionBundle.load(cache, args.direction_name)
    layer = (
        args.layer
        if args.layer is not None
        else int(sig_bundle.metadata["detector_agnostic_layer"])
    )
    sig_vec = sig_bundle.vectors[layer]
    rand_controls = random_orthogonal_directions(sig_vec, count=args.n_random, seed=args.seed)

    tok = AutoTokenizer.from_pretrained(args.instruct_dir)
    base_manifest_hash = manifest_sha256(directory_manifest(args.base_dir))
    inst_manifest_hash = manifest_sha256(directory_manifest(args.instruct_dir))

    gen_records: dict[str, list[dict[str, Any]]] = {
        "instruct": [],
        "ablate_agnostic": [],
        "base": [],
    }
    for r_idx in range(args.n_random):
        gen_records[f"random_{r_idx}"] = []

    throughput: dict[str, dict[str, float]] = {}

    def _run_condition(
        rm: ResidualModel,
        cond: str,
        plan: InterventionPlan | None,
        subset: list[dict[str, Any]] | None = None,
    ) -> None:
        items = prefixes_records if subset is None else subset
        total_toks = 0
        total_sec = 0.0
        for idx, item in enumerate(items):
            cfg = GenerationConfig(
                seed=args.seed + idx,
                max_new_tokens=args.max_new_tokens,
                min_tokens=16,
                min_words=args.min_words,
                temperature=0.8,
                top_p=0.95,
                template="raw",
                stop_on_eos=True,
            )
            _, res = generate_continuation(
                rm,
                tok,
                item["text"],
                cfg,
                plan=plan,
                cache=cache,
                record_namespace="pilots_ablation",
                record_name=f"{args.run_tag}_{cond}",
                extra_metadata={"condition": cond, "layer": layer if plan else None},
            )
            total_toks += len(res.token_ids)
            total_sec += res.elapsed_seconds
            gen_records[cond].append(
                {
                    "prefix_sha256": res.prefix_sha256,
                    "continuation_sha256": res.continuation_sha256,
                    "condition": cond,
                    "layer": layer if plan else None,
                    "seed": cfg.seed,
                    "word_count": res.word_count,
                    "token_count": len(res.token_ids),
                }
            )
        throughput[cond] = {
            "total_tokens": total_toks,
            "total_seconds": round(total_sec, 4),
            "tokens_per_second": round(total_toks / max(total_sec, 1e-6), 2),
        }

    # 1. Instruct conditions (instruct, ablate_agnostic, and 5 random controls on selection subset)
    select_n = args.n_prompts if args.random_select_n <= 0 else min(args.random_select_n, args.n_prompts)
    inst_rm = ResidualModel.from_path(args.instruct_dir, requested=args.device)
    label = backend_label(args.precision, inst_rm.name)
    _run_condition(inst_rm, "instruct", None)
    _run_condition(inst_rm, "ablate_agnostic", InterventionPlan.single_ablation(layer, sig_vec))
    for r_idx, r_vec in enumerate(rand_controls):
        _run_condition(
            inst_rm,
            f"random_{r_idx}",
            InterventionPlan.single_ablation(layer, r_vec),
            subset=prefixes_records[:select_n],
        )
    del inst_rm
    _release_mlx()

    # 2. Pick strongest random control on the selection subset, then complete remaining prompts if needed
    def _build_scorers() -> list[Any]:
        if args.score_with_engine:
            from vibechecker_engine.deep import DeepEngine

            q = QuickScorer.from_env()
            d = DeepScorer(DeepEngine.from_env(quick_extractor=q.engine.extractor))
            p = PairClosedFormScorer(d.engine.extractor.pair)
            return [q, d, p]
        return [PairClosedFormScorer.from_env()]

    scorers = _build_scorers()

    def _control_strength_rows(rows: list[dict[str, Any]]) -> float:
        if rows and "deep" in rows[0]:
            return float(np.mean([r["deep"].get("index", 100.0) for r in rows]))
        return -float(np.mean([r["pair_closed_forms"].get("binoculars", 0.0) for r in rows]))

    random_scored_sub: dict[str, list[dict[str, Any]]] = {}
    for r_idx in range(args.n_random):
        cname = f"random_{r_idx}"
        rows = score_cached_generations(cache, gen_records[cname], scorers)
        random_scored_sub[cname] = [r["scores"] for r in rows]

    random_names = [f"random_{i}" for i in range(args.n_random)]
    best_random_name = min(random_names, key=lambda c: _control_strength_rows(random_scored_sub[c]))
    best_r_idx = int(best_random_name.split("_")[1])

    if select_n < args.n_prompts:
        del scorers
        _release_mlx()
        inst_rm = ResidualModel.from_path(args.instruct_dir, requested=args.device)
        best_plan = InterventionPlan.single_ablation(layer, rand_controls[best_r_idx])
        extra_recs: list[dict[str, Any]] = []
        t_toks = throughput[best_random_name]["total_tokens"]
        t_sec = throughput[best_random_name]["total_seconds"]
        for idx, item in enumerate(prefixes_records[select_n:], start=select_n):
            cfg = GenerationConfig(
                seed=args.seed + idx,
                max_new_tokens=args.max_new_tokens,
                min_tokens=16,
                min_words=args.min_words,
                temperature=0.8,
                top_p=0.95,
                template="raw",
                stop_on_eos=True,
            )
            _, res = generate_continuation(
                inst_rm,
                tok,
                item["text"],
                cfg,
                plan=best_plan,
                cache=cache,
                record_namespace="pilots_ablation",
                record_name=f"{args.run_tag}_{best_random_name}",
                extra_metadata={"condition": best_random_name, "layer": layer},
            )
            t_toks += len(res.token_ids)
            t_sec += res.elapsed_seconds
            extra_recs.append(
                {
                    "prefix_sha256": res.prefix_sha256,
                    "continuation_sha256": res.continuation_sha256,
                    "condition": best_random_name,
                    "layer": layer,
                    "seed": cfg.seed,
                    "word_count": res.word_count,
                    "token_count": len(res.token_ids),
                }
            )
        del inst_rm
        _release_mlx()
        gen_records[best_random_name].extend(extra_recs)
        throughput[best_random_name] = {
            "total_tokens": t_toks,
            "total_seconds": round(t_sec, 4),
            "tokens_per_second": round(t_toks / max(t_sec, 1e-6), 2),
        }
    else:
        del scorers
        _release_mlx()

    # 3. Base condition
    base_rm = ResidualModel.from_path(args.base_dir, requested=args.device)
    _run_condition(base_rm, "base", None)
    del base_rm
    _release_mlx()

    # 4. Score instruct, ablate_agnostic, best_random and base
    scorers = _build_scorers()
    scored: dict[str, list[dict[str, Any]]] = {}
    for cond in ("instruct", "ablate_agnostic", best_random_name, "base"):
        rows = score_cached_generations(
            cache,
            gen_records[cond],
            scorers,
            output_namespace="pilots_ablation_scores",
            output_name=f"{args.run_tag}_{cond}",
        )
        scored[cond] = [r["scores"] for r in rows]

    final_conditions = {
        "instruct": scored["instruct"],
        "ablate_agnostic": scored["ablate_agnostic"],
        "random_control_best": scored[best_random_name],
        "base": scored["base"],
    }
    groups = [p["source_group_sha256"] for p in prefixes_records]
    manifest = {
        "study": f"pilot-ablation-effect-{args.run_tag}",
        "bucket": "development",
        "models": {
            "base_manifest_sha256": base_manifest_hash,
            "instruct_manifest_sha256": inst_manifest_hash,
        },
        "seeds": [args.seed],
        "prefix_membership_sha256": membership_sha256([p["prefix_sha256"] for p in prefixes_records]),
    }
    report = summarize_rq1_paired_conditions(
        condition_scores=final_conditions,
        groups=groups,
        backend=label,
        code_revision=_git_revision(),
        manifest=manifest,
        duration_seconds=time.perf_counter() - t0,
    )

    # Add Quick summaries, mechanism stats (mean_logp_gap) and throughput
    quick_summary = {}
    mechanism_summary = {}
    for cond, rows in final_conditions.items():
        if rows and "quick" in rows[0]:
            q_idx = [r["quick"]["index"] for r in rows if not r["quick"].get("refused", True)]
            q_high = sum(1 for r in rows if (not r["quick"].get("refused", True)) and r["quick"].get("band") == "high")
            quick_summary[cond] = {
                "quick_high_count": q_high,
                "quick_high_rate": round(q_high / len(rows), 6),
                "quick_index_mean": round(float(np.mean(q_idx)), 4) if q_idx else None,
            }
        gaps = [
            r["pair_closed_forms"]["mean_logp_gap"]
            for r in rows
            if "pair_closed_forms" in r and not r["pair_closed_forms"].get("refused", True)
        ]
        ce = [
            r["pair_closed_forms"]["mean_cross_entropy"]
            for r in rows
            if "pair_closed_forms" in r and not r["pair_closed_forms"].get("refused", True)
        ]
        mechanism_summary[cond] = {
            "mean_logp_gap": round(float(np.mean(gaps)), 6) if gaps else None,
            "mean_cross_entropy": round(float(np.mean(ce)), 6) if ce else None,
        }

    report["metrics"]["ablation_layer"] = layer
    report["metrics"]["best_random_control"] = best_random_name
    report["metrics"]["quick"] = quick_summary
    report["metrics"]["mechanism"] = mechanism_summary
    report["metrics"]["throughput"] = {
        k: throughput[k] for k in ("instruct", "ablate_agnostic", best_random_name, "base")
    }
    validate_report(report)
    digest = write_report(report, args.out)
    print(json.dumps({"report": str(args.out), "report_sha256": digest, "metrics": report["metrics"]}, indent=2))
    return 0


def cmd_pilot_rq4_latency(args: argparse.Namespace) -> int:
    from transformers import AutoTokenizer

    t0 = time.perf_counter()
    cache = ResearchCache(args.cache)
    prefixes_records = _load_prefixes(cache, "pilots", args.prefix_set, args.n_prefixes)
    tok = AutoTokenizer.from_pretrained(args.model_dir)
    rm = ResidualModel.from_path(args.model_dir, requested=args.device)
    label = backend_label(args.precision, rm.name)

    latencies: dict[str, list[float]] = {
        "causal_kl": [],
        "attention_raw": [],
        "attention_rollout": [],
        "integrated_gradients": [],
        "self_report": [],
    }
    agreements: dict[str, list[dict[str, float]]] = {
        "attention_raw": [],
        "attention_rollout": [],
        "integrated_gradients": [],
        "self_report": [],
    }
    clause_counts: list[int] = []

    def _ask_self_report(prompt: str) -> str:
        cfg = GenerationConfig(
            seed=args.seed,
            max_new_tokens=160,
            min_words=0,
            temperature=0.0,
            top_p=1.0,
            template="chat",
            stop_on_eos=True,
        )
        reply, _ = generate_continuation(rm, tok, prompt, cfg)
        return reply

    for idx, item in enumerate(prefixes_records):
        context = item["text"]
        clauses = segment_clauses(context, language="en")
        if len(clauses) < 2:
            continue
        clause_counts.append(len(clauses))
        ctx_ids, ranges = map_clauses_to_tokens(tok, context, clauses)
        cont_cfg = GenerationConfig(
            seed=args.seed + idx,
            max_new_tokens=args.next_k + 4,
            min_words=0,
            temperature=0.0,
            top_p=1.0,
            template="raw",
            stop_on_eos=True,
        )
        cont_text, cont_res = generate_continuation(rm, tok, context, cont_cfg)
        tgt_ids = list(cont_res.token_ids[: args.next_k])
        if len(tgt_ids) < 2:
            continue

        causal, t_causal = causal_clause_kl(rm, ctx_ids, tgt_ids, ranges)
        att, t_att = attention_clause_scores(rm, ctx_ids, tgt_ids, ranges)
        ig, t_ig = integrated_gradients_clause_scores(rm, ctx_ids, tgt_ids, ranges, steps=args.ig_steps)
        sr, t_sr = self_report_clause_scores(_ask_self_report, clauses, cont_text)

        latencies["causal_kl"].append(t_causal)
        latencies["attention_raw"].append(t_att)
        latencies["attention_rollout"].append(t_att)
        latencies["integrated_gradients"].append(t_ig)
        latencies["self_report"].append(t_sr)

        agreements["attention_raw"].append(attribution_agreement(att["attention_raw"], causal))
        agreements["attention_rollout"].append(attribution_agreement(att["attention_rollout"], causal))
        agreements["integrated_gradients"].append(attribution_agreement(ig, causal))
        agreements["self_report"].append(attribution_agreement(sr, causal))

    m_hash = manifest_sha256(directory_manifest(args.model_dir))
    manifest = {
        "study": "pilot-rq4-latency",
        "bucket": "development",
        "models": {"model_manifest_sha256": m_hash},
        "seeds": [args.seed],
        "prefix_membership_sha256": membership_sha256([p["prefix_sha256"] for p in prefixes_records]),
    }
    report = summarize_rq4_latency_and_agreement(
        per_signal_latencies=latencies,
        per_signal_agreements=agreements,
        backend=label,
        code_revision=_git_revision(),
        manifest=manifest,
        duration_seconds=time.perf_counter() - t0,
    )
    report["metrics"]["mean_clauses_per_prefix"] = round(float(np.mean(clause_counts)), 2) if clause_counts else 0.0
    report["metrics"]["next_k"] = args.next_k
    report["metrics"]["ig_steps"] = args.ig_steps
    validate_report(report)
    digest = write_report(report, args.out)
    print(json.dumps({"report": str(args.out), "report_sha256": digest, "metrics": report["metrics"]}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("research/steer/.cache"))
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare-dev-prefixes")
    p_prep.add_argument("--eval-cache", type=Path, default=Path("eval/.cache"))
    p_prep.add_argument("--datasets", nargs="+", default=["asap", "ellipse", "raid", "liang", "binoculars-cnn", "padben"])
    p_prep.add_argument("--name", default="dev_prefixes_100")
    p_prep.add_argument("--limit", type=int, default=100)
    p_prep.add_argument("--min-words", type=int, default=60)
    p_prep.add_argument("--max-words", type=int, default=100)
    p_prep.add_argument("--seed", type=int, default=42)
    p_prep.add_argument("--salt", default="study1-v1")
    p_prep.set_defaults(func=cmd_prepare_dev_prefixes)

    p_dig = sub.add_parser("digests")
    p_dig.add_argument("--pair", required=True)
    p_dig.add_argument("--base-dir", type=Path, required=True)
    p_dig.add_argument("--instruct-dir", type=Path, required=True)
    p_dig.add_argument("--device", default=None)
    p_dig.add_argument("--out", type=Path, required=True)
    p_dig.set_defaults(func=cmd_pilot_digests)

    p_par = sub.add_parser("residual-parity")
    p_par.add_argument("--model-dir", type=Path, required=True)
    p_par.add_argument("--precision", choices=("q4", "bf16"), required=True)
    p_par.add_argument("--device", default=None)
    p_par.add_argument("--prefix-set", default="dev_prefixes_100")
    p_par.add_argument("--n-prefixes", type=int, default=8)
    p_par.add_argument("--max-tokens", type=int, default=64)
    p_par.add_argument("--save-probes", type=Path, default=None)
    p_par.add_argument("--compare-probes", type=Path, default=None)
    p_par.add_argument("--out", type=Path, required=True)
    p_par.set_defaults(func=cmd_pilot_residual_parity)

    p_sig = sub.add_parser("signature-stability")
    p_sig.add_argument("--base-dir", type=Path, required=True)
    p_sig.add_argument("--instruct-dir", type=Path, required=True)
    p_sig.add_argument("--precision", choices=("q4", "bf16"), required=True)
    p_sig.add_argument("--device", default=None)
    p_sig.add_argument("--prefix-set", default="dev_prefixes_100")
    p_sig.add_argument("--small-n", type=int, default=25)
    p_sig.add_argument("--large-n", type=int, default=100)
    p_sig.add_argument("--max-new-tokens", type=int, default=96)
    p_sig.add_argument("--seed", type=int, default=42)
    p_sig.add_argument("--save-name", required=True)
    p_sig.add_argument("--compare-direction", default=None)
    p_sig.add_argument("--out", type=Path, required=True)
    p_sig.set_defaults(func=cmd_pilot_signature_stability)

    p_abl = sub.add_parser("ablation")
    p_abl.add_argument("--base-dir", type=Path, required=True)
    p_abl.add_argument("--instruct-dir", type=Path, required=True)
    p_abl.add_argument("--precision", choices=("q4", "bf16"), required=True)
    p_abl.add_argument("--device", default=None)
    p_abl.add_argument("--direction-name", required=True)
    p_abl.add_argument("--layer", type=int, default=None)
    p_abl.add_argument("--prefix-set", default="dev_prefixes_100")
    p_abl.add_argument("--n-prompts", type=int, default=50)
    p_abl.add_argument("--n-random", type=int, default=5)
    p_abl.add_argument("--random-select-n", type=int, default=10)
    p_abl.add_argument("--min-words", type=int, default=300)
    p_abl.add_argument("--max-new-tokens", type=int, default=512)
    p_abl.add_argument("--seed", type=int, default=100)
    p_abl.add_argument("--run-tag", default="q4")
    p_abl.add_argument("--score-with-engine", action="store_true")
    p_abl.add_argument("--out", type=Path, required=True)
    p_abl.set_defaults(func=cmd_pilot_ablation)

    p_rq4 = sub.add_parser("rq4-latency")
    p_rq4.add_argument("--model-dir", type=Path, required=True)
    p_rq4.add_argument("--precision", choices=("q4", "bf16"), required=True)
    p_rq4.add_argument("--device", default=None)
    p_rq4.add_argument("--prefix-set", default="dev_prefixes_100")
    p_rq4.add_argument("--n-prefixes", type=int, default=12)
    p_rq4.add_argument("--next-k", type=int, default=16)
    p_rq4.add_argument("--ig-steps", type=int, default=16)
    p_rq4.add_argument("--seed", type=int, default=42)
    p_rq4.add_argument("--out", type=Path, required=True)
    p_rq4.set_defaults(func=cmd_pilot_rq4_latency)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
