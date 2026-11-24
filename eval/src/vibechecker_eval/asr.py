"""Phase 3 corpus freezing, local recognition and release scorecards."""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from hashlib import sha256 as hash_bytes
from html import escape
from pathlib import Path
from time import perf_counter

import httpx
from pydantic import TypeAdapter
from vibechecker_media.asr import (
    AsrError,
    DeepSeekAsr,
    LlamaCppSpeech,
    recognize_recording,
)
from vibechecker_media.asr_runtime import parse_snapshot, read_verified, serving_profile
from vibechecker_media.audio import AudioError
from vibechecker_media.azure_speech import AZURE_CANDIDATE
from vibechecker_media.gemini_transcribe import GEMINI_CANDIDATE

from .asr_consent import (
    ConsentError,
    check_cohort,
    checked_grant,
    grant_for,
    read_grants,
    verify_cohort,
)
from .asr_data import (
    CANDIDATES,
    HOSTED,
    Candidate,
    Digest,
    Prediction,
    Record,
    Recording,
    assign_splits,
    inventory,
    validate_splits,
)
from .asr_metrics import reference_coverage, score
from .asr_operations import Operations
from .asr_runtime import (
    MODELS,
    add_settings_arguments,
    credentials,
    open_recognizer,
    settings_from_args,
)
from .asr_sherpa import CohereTranscribe
from .asr_transcribe_cpp import CanaryQwen
from .registry import sha256

ROOT = Path.cwd()
PRIVATE = ROOT / "eval/data"
BUILT_IN = (
    "whisper-large-v3",
    "parakeet-tdt-0.6b-v2",
    "cohere-transcribe-03-2026",
    "canary-qwen-2.5b",
    "scribe-v3",
    "assemblyai-stt-3.7",
    GEMINI_CANDIDATE,
    "nova-3",
    "soniox-async-v6",
    "speechmatics-enhanced",
    AZURE_CANDIDATE,
    "deepseek-asr",
    *LlamaCppSpeech.models,
)


class Shortlist(Record):
    inventory_sha256: Digest
    artifacts: dict[str, Digest]


def _private(path: Path) -> Path:
    target = path.resolve()
    if not target.is_relative_to(PRIVATE.resolve()):
        raise ValueError("evaluation content must be under ignored eval/data")
    return target


def _write_new(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(content)


def _consent_path(path: Path | None) -> Path:
    if path is None:
        raise ConsentError("prospective lectures require the current private consent register")
    return _private(path)


def _shortlist(path: Path | None, manifest: Path) -> dict[str, str]:
    if path is None:
        return {}
    selection = Shortlist.model_validate_json(path.read_bytes())
    if (
        not selection.artifacts
        or selection.inventory_sha256 != sha256(manifest)
        or selection.artifacts.keys() - set(CANDIDATES)
    ):
        raise ValueError("shortlist does not match the frozen inventory and protocol")
    return selection.artifacts


def _serving_configurations(paths: list[Path], shortlist: dict[str, str]) -> dict[str, str]:
    configurations = {}
    for path in paths:
        payload = _private(path).read_bytes()
        settings, _ = parse_snapshot(payload)
        name = settings.candidate
        if shortlist.get(name) != hash_bytes(payload).hexdigest() or name in configurations:
            raise ValueError("serving configuration differs from the locked shortlist")
        if serving_profile(settings) is None:
            raise ValueError("serving configuration has no production worker profile")
        configurations[name] = payload.decode("utf8")
    return configurations


def _inputs(directory):
    config_path = directory / "candidate.json"
    prediction_path = directory / "predictions.jsonl"
    config = Candidate.model_validate_json(config_path.read_bytes())
    if config.predictions_file != sha256(prediction_path):
        raise ValueError("prediction file checksum mismatch")
    predictions = {}
    with prediction_path.open(encoding="utf8") as source:
        for line in source:
            prediction = Prediction.model_validate_json(line)
            key = (prediction.id, prediction.arm)
            if key in predictions:
                raise ValueError("duplicate prediction")
            predictions[key] = prediction
    return config, predictions


def _recognizer(args, client, settings):
    if args.parakeet_threads is not None and (
        args.candidate != "parakeet-tdt-0.6b-v2" or args.parakeet_threads < 1
    ):
        raise AsrError("unsupported_model_configuration")
    if settings is not None:
        return open_recognizer(settings, args.model_dir, client)
    if args.candidate == "deepseek-asr":
        return DeepSeekAsr(client, credentials("DEEPSEEK_API_KEY"))
    if args.candidate in LlamaCppSpeech.models:
        if args.device != "cpu" or args.precision != "int8" or args.model_dir is not None:
            raise AsrError("unsupported_model_configuration")
        return LlamaCppSpeech(client, args.candidate, qwen_system_context=args.qwen_system_context)
    if args.model_dir is None:
        raise AsrError("missing_local_model")
    if args.candidate == "cohere-transcribe-03-2026":
        if args.device != "cpu" or args.precision != "int8":
            raise AsrError("unsupported_model_configuration")
        return CohereTranscribe(args.model_dir, args.artifact)
    if args.candidate == "canary-qwen-2.5b":
        if args.device != "cpu" or args.precision != "int8":
            raise AsrError("unsupported_model_configuration")
        return CanaryQwen(args.model_dir, args.artifact)
    raise AsrError("unsupported_model_configuration")


def _infer(args):
    if args.qwen_system_context and (args.candidate != "qwen3-asr-1.7b" or args.split != "dev"):
        raise AsrError("qwen_system_context_development_only")
    output = _private(args.output)
    manifest = _private(args.inventory)
    rows = inventory(manifest)
    validate_splits(rows)
    manifest_hash = sha256(manifest)
    artifact = TypeAdapter(Digest).validate_python(args.artifact)
    if (
        args.candidate
        in {"nova-3", "soniox-async-v6", "speechmatics-enhanced", AZURE_CANDIDATE, GEMINI_CANDIDATE}
        and args.runtime_config is None
    ):
        raise ValueError("this provider requires the frozen runtime configuration")
    if args.candidate == AZURE_CANDIDATE and args.split != "dev":
        raise AsrError("unverified_azure_model_release")
    if args.candidate == GEMINI_CANDIDATE and args.split != "dev":
        raise AsrError("gemini_development_only")
    settings = settings_from_args(args) if args.candidate in MODELS else None
    if (
        args.runtime_config is not None
        and read_verified(args.runtime_config, artifact, args.model_dir) != settings
    ):
        raise ValueError("ASR arguments differ from the frozen runtime configuration")
    if args.split != "dev" and _shortlist(args.shortlist, manifest).get(args.candidate) != artifact:
        raise ValueError("candidate is outside the locked shortlist")
    selected = [row for row in rows if row.split == args.split]
    if not selected:
        raise ValueError("the chosen split has no recordings")
    consent_path = None
    if args.split == "prospective":
        consent_path = _consent_path(args.lecture_consent)
        verify_cohort(selected, consent_path)
    if args.candidate in HOSTED and any(
        args.candidate not in row.allowed_hosted for row in selected
    ):
        raise ValueError("one or more recordings are missing consent for this processor")
    completed = set()
    for previous in args.retry_from:
        config, previous_predictions = _inputs(_private(previous))
        if (config.id, config.artifact, config.domain, config.inventory_sha256) != (
            args.candidate,
            artifact,
            args.domain,
            manifest_hash,
        ):
            raise ValueError("prior run configuration does not match")
        completed.update(previous_predictions)
    checked = [(row, row.checked_audio(args.audio_root)) for row in selected]
    predictions_path = output / "predictions.jsonl"
    with httpx.Client(timeout=120, trust_env=False) as client:
        provider = _recognizer(args, client, settings)
        output.mkdir(parents=True, exist_ok=False)
        failed = _run_predictions(
            provider, checked, completed, predictions_path, consent_path=consent_path
        )
    if consent_path is not None:
        verify_cohort(selected, consent_path)
    config = Candidate(
        id=args.candidate,
        artifact=artifact,
        domain=args.domain,
        glossary=provider.supports_glossary,
        predictions_file=sha256(predictions_path),
        inventory_sha256=manifest_hash,
        runtime_verified=args.runtime_config is not None,
    )
    _write_new(output / "candidate.json", config.model_dump_json(indent=2) + "\n")
    return int(bool(failed))


def _run_predictions(provider, checked, completed, predictions_path, *, consent_path=None):
    failed = 0
    with predictions_path.open("x", encoding="utf8", newline="\n") as predictions:
        for row, path in checked:
            checkpoint = None
            if consent_path is not None:

                def checkpoint(row=row):
                    checked_grant(row, read_grants(consent_path))

            arms = [("plain", ())]
            if row.terms and provider.supports_glossary:
                arms.append(("glossary", row.terms))
            for arm, terms in arms:
                if (row.id, arm) in completed:
                    continue
                start = perf_counter()
                try:
                    result = recognize_recording(
                        provider, path, terms, vad=row.kind != "silence", checkpoint=checkpoint
                    )
                except (AsrError, AudioError) as error:
                    print(f"{row.id} {arm} {error}", file=sys.stderr)
                    failed += 1
                    if str(error) in {
                        "provider_auth",
                        "provider_model_changed",
                        "provider_batch_rejected",
                        "provider_creation_uncertain",
                        "provider_cleanup_pending",
                    }:
                        break
                    continue
                prediction = Prediction.model_validate(
                    {
                        "id": row.id,
                        "arm": arm,
                        "text": result.text,
                        "seconds": perf_counter() - start,
                        "words": [
                            {"text": word.text, "start_ms": word.start_ms, "end_ms": word.end_ms}
                            for word in result.words
                            if word.start_ms < word.end_ms
                        ],
                    }
                )
                predictions.write(prediction.model_dump_json() + "\n")
                predictions.flush()
            else:
                continue
            break
    return failed


def _markdown(report):
    lines = ["# ASR v0 · Lecture transcription", ""]
    if report["release_ready"]:
        lines += [
            f"Primary **{report['primary']}**. Fallback **{report['fallback']}**.",
            f"Monthly allowance per member is **{report['monthly_audio_seconds']:,} audio seconds**.",
            "",
        ]
    else:
        lines += [
            (
                "Release gate pending. RFC 007 requires a passing pair in independent failure domains "
                "with frozen serving configurations and measured budget and capacity for that pair."
            ),
            "",
        ]
    if "prospective_acquired_on" in report:
        lines += [f"Prospective cohort acquired on {report['prospective_acquired_on']}.", ""]
    coverage = report.get("inventory_coverage")
    if coverage is not None:
        quiet = coverage["silence"]
        lectures = coverage["prospective"]
        missing = [
            name.replace("_", " ") for name, enough in coverage["sufficient"].items() if not enough
        ]
        lines += [
            "## Frozen inventory coverage",
            "",
            (
                f"Held-out silence covers **{quiet['seconds'] / 60:.2f} minutes** across "
                f"**{quiet['groups']}** linked groups."
            ),
            (
                f"The prospective split contains **{lectures['recordings']}** lectures across "
                f"**{lectures['groups_with_reference_words']}** linked groups with reference words."
            ),
            f"Held-out glossary references contain **{coverage['glossary_reference_occurrences']}** occurrences.",
            "",
            "| Held-out accent | Linked groups | Reference words |",
            "|---|---:|---:|",
        ]
        for accent, values in coverage["accent_slices"].items():
            lines.append(f"| {accent} | {values['groups']} | {values['reference_words']} |")
        if missing:
            lines += ["", f"Coverage remains insufficient for {', '.join(missing)}."]
        lines += [
            "",
            "The JSON includes long-form reference coverage and processor permission counts.",
            "",
        ]
    lines += ["## Candidate results", ""]
    lines += [
        "| Candidate | Dev WER | Worst held-out slice WER | Prospective WER | Gates |",
        "|---|---:|---:|---:|---|",
    ]

    def percent(rate):
        return f"{rate:.2%}" if rate is not None else "—"

    for name, result in report["candidates"].items():
        if result is None:
            lines.append(f"| {name} | — | — | — | Pending measurement |")
            continue
        evidence = [
            percent(result["dev_wer"]["rate"]),
            percent(result["worst_slice_wer"]),
            percent(result["prospective_wer"]["rate"]),
        ]
        missing = [gate.replace("_", " ") for gate, passed in result["gates"].items() if not passed]
        lines.append(
            f"| {name} | " + " | ".join(evidence + [", ".join(missing) or "Passed"]) + " |"
        )
    operations = report.get("operational_evidence", {})
    trials = {
        name: evidence["two_hour_trial"]
        for name, evidence in sorted(operations.get("candidates", {}).items())
        if evidence["two_hour_trial"] is not None
    }
    if trials:
        lines += [
            "",
            "## Two-hour serving trials",
            "",
            "| Candidate | Date | Hardware | Concurrent jobs | Start | Wall time |",
            "|---|---|---|---:|---|---:|",
        ]
        for name, trial in trials.items():
            hardware = escape(" ".join(trial["hardware"].split())).replace("|", "\\|")
            start = "Cold" if trial["cold_start"] else "Warm"
            lines.append(
                f"| {name} | {trial['measured_on']} | {hardware} | {trial['concurrency']} | "
                f"{start} | {trial['wall_seconds']:.3f} s |"
            )
    developed = {
        name: result
        for name, result in report["candidates"].items()
        if result is not None and result["dev_wer"]["recordings"]
    }
    if developed:
        lines += [
            "",
            "## Development WER by accent",
            "",
            "| Candidate | Chinese | Indian | Scottish | Southern US | General American |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for name, result in developed.items():
            rates = [percent(slice_["rate"]) for slice_ in result["dev_accent_wer"].values()]
            lines.append(f"| {name} | " + " | ".join(rates) + " |")
    glossary_runs = {
        name: result["dev_glossary"]
        for name, result in developed.items()
        if "dev_glossary" in result and result["dev_glossary"]["glossary"]["wer"]["recordings"]
    }
    if glossary_runs:
        lines += [
            "",
            "## Development glossary",
            "",
            "| Candidate | Clips off / on | Recall off / on | Extra matches off / on | WER off / on |",
            "|---|---:|---:|---:|---:|",
        ]
        for name, runs in glossary_runs.items():
            plain, biased = runs["plain"], runs["glossary"]
            lines.append(
                f"| {name} | {plain['wer']['recordings']} / {biased['wer']['recordings']} | "
                f"{percent(plain['recall'])} / {percent(biased['recall'])} | "
                f"{plain['extra_matches']} / {biased['extra_matches']} | "
                f"{percent(plain['wer']['rate'])} / {percent(biased['wer']['rate'])} |"
            )
    lines += [
        "",
        (
            "The JSON report includes observation counts and gate outcomes. Confidence intervals "
            "require at least two independent groups in a comparison."
        ),
        "",
    ]
    return "\n".join(lines)


def _report(args):
    from .runner import write_report

    models = dict.fromkeys(CANDIDATES)
    rows, frozen_hash = [], None
    configurations = {}
    operations = operations_digest = None
    coverage = None
    prospective, consent_path = [], None
    if args.inventory is not None:
        manifest = _private(args.inventory)
        rows = inventory(manifest)
        frozen_hash = sha256(manifest)
        groups = validate_splits(rows)
        prospective = [row for row in rows if row.split == "prospective"]
        if prospective:
            consent_path = _consent_path(args.lecture_consent)
            verify_cohort(prospective, consent_path)
        coverage = reference_coverage(rows, groups)
        ids = {row.id: row for row in rows}
        shortlist = _shortlist(args.shortlist, manifest)
        configurations = _serving_configurations(args.runtime_config, shortlist)
        if args.operations is not None:
            payload = _private(args.operations).read_bytes()
            operations = Operations.model_validate_json(payload)
            operations.check_binding(frozen_hash, shortlist, rows)
            operations_digest = hash_bytes(payload).hexdigest()
        inputs = defaultdict(list)
        for path in args.predictions:
            candidate, predictions = _inputs(_private(path))
            if candidate.inventory_sha256 is not None and candidate.inventory_sha256 != frozen_hash:
                raise ValueError("candidate evidence is from a different inventory")
            if candidate.inventory_sha256 is None and any(
                recording in ids and ids[recording].split != "dev" for recording, _ in predictions
            ):
                raise ValueError("held-out predictions must identify their frozen inventory")
            inputs[candidate.id].append((candidate, predictions))
        for name, parts in inputs.items():
            candidate = parts[0][0]
            predictions, digests = {}, []
            for config, part in parts:
                if (config.artifact, config.domain, config.glossary) != (
                    candidate.artifact,
                    candidate.domain,
                    candidate.glossary,
                ) or part.keys() & predictions.keys():
                    raise ValueError("inconsistent or duplicate candidate evidence")
                for field in ("cost_per_hour", "serving_runtime_seconds"):
                    supplied, existing = getattr(config, field), getattr(candidate, field)
                    if supplied is not None and existing is not None and supplied != existing:
                        raise ValueError("conflicting candidate evidence")
                    if supplied is not None:
                        setattr(candidate, field, supplied)
                candidate.cost_reviewed |= config.cost_reviewed
                candidate.runtime_verified &= config.runtime_verified
                predictions.update(part)
                digests.append(config.predictions_file)
            for recording, arm in predictions:
                row = ids.get(recording)
                if row is None or (arm == "glossary" and (not row.terms or not candidate.glossary)):
                    raise ValueError("unexpected recording or arm in candidate output")
                if row.split != "dev" and shortlist.get(candidate.id) != candidate.artifact:
                    raise ValueError("held-out prediction outside the locked shortlist")
                if candidate.id in HOSTED and candidate.id not in row.allowed_hosted:
                    raise ValueError("hosted result for a recording without processor consent")
            if len(digests) > 1:
                candidate.predictions_file = hash_bytes(
                    "".join(sorted(digests)).encode()
                ).hexdigest()
            measured = operations.candidates.get(name) if operations else None
            trial = measured.two_hour_trial if measured is not None else None
            candidate.serving_runtime_seconds = trial.wall_seconds if trial is not None else None
            if measured is not None:
                if measured.artifact != candidate.artifact:
                    raise ValueError("workload evidence differs from the scored runtime")
                candidate.cost_per_hour = measured.workload.cost_per_hour()
                candidate.cost_reviewed = operations.retention_reviewed
            elif operations:
                candidate.cost_reviewed = False
            models[name] = score(candidate, rows, predictions, groups)
    elif args.predictions or args.operations or args.runtime_config or args.lecture_consent:
        raise ValueError("release evidence requires a frozen inventory")
    eligible = sorted(
        (
            name
            for name, stats in models.items()
            if stats is not None
            and stats["passed"]
            and stats["runtime_verified"]
            and name in configurations
        ),
        key=lambda name: (
            models[name]["worst_slice_wer"],
            models[name]["prospective_wer"]["rate"],
            models[name]["cost_per_audio_hour"],
            name,
        ),
    )
    primary = eligible[0] if eligible else None
    fallback = next(
        (name for name in eligible[1:] if models[name]["domain"] != models[primary]["domain"]), None
    )
    limits = operations.limits(primary, fallback) if operations and primary and fallback else None
    report = {
        "version": "asr-v0",
        "protocol": "RFC-007",
        "inventory_sha256": frozen_hash,
        "recordings": dict(Counter(row.split for row in rows)),
        "candidates": models,
        "primary": primary if limits else None,
        "fallback": fallback if limits else None,
        "release_ready": limits is not None,
    }
    if consent_path is not None:
        report["prospective_acquired_on"] = verify_cohort(prospective, consent_path).isoformat()
    if coverage is not None:
        report["inventory_coverage"] = coverage
    if primary and fallback:
        report["ranked_pair"] = {"primary": primary, "fallback": fallback}
    if operations:
        report["operational_evidence_sha256"] = operations_digest
        report["operational_evidence"] = operations.model_dump(mode="json")
    if limits:
        report.update(limits)
        report["serving_configurations"] = {
            name: configurations[name] for name in (primary, fallback)
        }
    write_report(report, args.reports, markdown=_markdown(report))
    return int(args.enforce and not report["release_ready"])


def _freeze(args):
    exposures = tuple(row for path in args.dev_exposure for row in inventory(_private(path)))
    rows = assign_splits(inventory(_private(args.input)), development_exposures=exposures)
    prospective = [row for row in rows if row.split == "prospective"]
    if prospective:
        check_cohort(prospective)
        grants = read_grants(_consent_path(args.lecture_consent))
        rows = [
            row.model_copy(update={"consent_sha256": grant_for(row, grants).verified_digest(row)})
            if row.split == "prospective"
            else row
            for row in rows
        ]
    output = _private(args.output)
    exclude = {
        index: {"consent_sha256"} for index, row in enumerate(rows) if not row.consent_sha256
    }
    document = TypeAdapter(list[Recording]).dump_json(rows, indent=2, exclude=exclude).decode()
    _write_new(output, document + "\n")
    print(f"Frozen inventory SHA-256 {sha256(output)}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    freeze = actions.add_parser("freeze")
    freeze.add_argument("input", type=Path)
    freeze.add_argument("output", type=Path)
    freeze.add_argument(
        "--dev-exposure",
        type=Path,
        action="append",
        default=[],
        help="prior development-only inventory, repeat for multiple inventories",
    )
    run = actions.add_parser("infer")
    run.add_argument("--inventory", required=True, type=Path)
    run.add_argument("--audio-root", required=True, type=Path)
    run.add_argument("--output", required=True, type=Path)
    run.add_argument("--candidate", choices=BUILT_IN, required=True)
    run.add_argument("--artifact", required=True)
    run.add_argument("--domain", required=True)
    run.add_argument("--split", choices=("dev", "test", "prospective"), default="dev")
    run.add_argument("--shortlist", type=Path)
    run.add_argument("--retry-from", type=Path, nargs="*", default=[])
    run.add_argument("--runtime-config", type=Path)
    run.add_argument("--qwen-system-context", action="store_true")
    add_settings_arguments(run)
    report = actions.add_parser("report")
    report.add_argument("--inventory", type=Path)
    report.add_argument("--predictions", type=Path, nargs="*", default=[])
    report.add_argument("--shortlist", type=Path)
    report.add_argument("--operations", type=Path)
    report.add_argument("--runtime-config", type=Path, nargs="+", default=[])
    report.add_argument("--reports", type=Path, default=Path("eval/reports/asr-v0"))
    report.add_argument("--enforce", action="store_true")
    for command in (freeze, run, report):
        command.add_argument(
            "--lecture-consent", type=Path, help="current private consent register"
        )
    args = parser.parse_args(argv)
    try:
        return {"freeze": _freeze, "infer": _infer, "report": _report}[args.action](args)
    except (AsrError, AudioError) as error:
        parser.exit(2, f"ASR evaluation failed ({error}).\n")
    except ConsentError as error:
        parser.exit(2, f"ASR evaluation could not verify consent ({error}).\n")
    except (OSError, ValueError):
        # Parse, filesystem and validation errors can embed private fields or paths.
        parser.exit(2, "ASR evaluation could not validate its files or configuration.\n")


if __name__ == "__main__":
    raise SystemExit(main())
