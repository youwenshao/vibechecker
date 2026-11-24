"""Measure provisional CTC caption alignment without opening held-out audio."""

from __future__ import annotations

import argparse
import json
import wave
from collections import Counter
from functools import partial
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from vibechecker_eval.tts_anchors import anchor_spans
from vibechecker_eval.tts_dev import (
    BANK_HASH,
    OUT_ROOT,
    EvaluationError,
    digest,
    read_bank,
    write_json,
)
from vibechecker_eval.tts_forced_alignment import (
    Wav2Vec2Alignment,
    configuration,
    timed_recognized_words,
)
from vibechecker_eval.tts_holdout import _character_estimates
from vibechecker_eval.tts_metrics import _latency, _normalized_audio, _read_observation
from vibechecker_media.asr import AsrError, ParakeetTdtV2, recognize_recording
from vibechecker_media.narration import NarrationError

CANDIDATES = ("magpie-nemo-f16", "qwen3-tts-ryan-q8", "voxcpm2-q8", "eleven_v4")
ABSENT = "purple giraffes"
PARAKEET_FRAME_MS = 80
PARAKEET_FILES = {
    "config.json": "666903c76b9798caf2c210afd4f6cd60b08a8dbf9800ec8d7a3bc0d2148ac466",
    "decoder_joint-model.int8.onnx": "a449f49acd68979d418651dd2dcb737cc0f1bf0225e009e29ee326354edbf7d3",
    "encoder-model.int8.onnx": "3e0581fda6ab843888b51e56d7ee78b6d5bc3237ec113af1f732d1d5286aa155",
    "nemo128.onnx": "a9fde1486ebfcc08f328d75ad4610c67835fea58c73ba57e3209a6f6cf019e9f",
    "vocab.txt": "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d",
}


def _phrases(script: dict) -> list[str]:
    matches = []
    for variants in script["terms"]:
        try:
            ((start, end),) = anchor_spans(script["text"], [variants[0]])
        except EvaluationError:
            continue
        matches.append((start, end, variants[0]))
    phrases = []
    boundary = 0
    for start, end, phrase in sorted(matches):
        if start >= boundary:
            phrases.append(phrase)
            boundary = end
        if len(phrases) == 4:
            break
    if not phrases:
        raise EvaluationError("development script has no unique timing targets")
    return phrases


def _mismatch_controls(align, recover, text, spans, unrelated) -> tuple[bool, bool]:
    try:
        other = recover(align(unrelated))
        rejects_other = other.captions(unrelated) is None
    except NarrationError:
        rejects_other = True
    start, stop = spans[0]
    substituted = text[:start] + ABSENT + text[stop:]
    try:
        changed = recover(align(substituted))
        rejects_absent = changed.span(start, start + len(ABSENT)) is None
    except NarrationError:
        rejects_absent = True
    return rejects_other, rejects_absent


def _recover_timing(alignment, words, grouped, duration, boundary_trim_ms):
    aligned = alignment.recover(words, duration, max_boundary_trim_ms=boundary_trim_ms)
    return aligned.recover(grouped, duration, whole_tokens=True) if grouped else aligned


def measure_candidate(
    aligner,
    source: Path,
    scripts: list[dict],
    scratch: Path,
    *,
    native: bool,
    greedy_recovery: bool,
    parakeet: ParakeetTdtV2 | None,
    whole_token_recovery: bool = False,
    boundary_trim_ms: int = 0,
):
    counts = Counter()
    failures = Counter()
    timing, deltas_start, deltas_end = [], [], []
    audio_seconds = 0.0
    inventory = []
    for index, script in enumerate(scripts):
        observation, audio = _read_observation(source, script)
        if audio is None:
            raise EvaluationError("development comparison is incomplete")
        inventory.append((script["id"], observation["audio_sha256"]))
        text = script["text"]
        spans = anchor_spans(text, _phrases(script))
        counts["reference_spans"] += len(spans)
        output = scratch / "playback.wav"
        audio_seconds += _normalized_audio(audio, output)
        start = perf_counter()
        logp, duration = aligner.emissions(output)

        forced = partial(
            aligner.align, logp=logp, duration=duration, greedy_recovery=greedy_recovery
        )
        try:
            result = forced(text)
        except NarrationError as error:
            failures[str(error)] += 1
            result = None
        words, grouped = [], []
        if parakeet is not None:
            recognized = recognize_recording(parakeet, output, vad=False)
            words = timed_recognized_words(recognized)
            if whole_token_recovery:
                grouped = timed_recognized_words(recognized, preserve_groups=True)

        recover = partial(
            _recover_timing,
            words=words,
            grouped=grouped,
            duration=duration,
            boundary_trim_ms=boundary_trim_ms,
        )
        if result:
            before = sum(interval is not None for interval in result.timings)
            result = recover(result)
            counts["words_recovered_by_parakeet"] += (
                sum(interval is not None for interval in result.timings) - before
            )
            counts["words_without_timing"] += result.timings.count(None)

        captions = result.captions(text) if result else None
        if captions:
            counts["scripts_with_complete_captions"] += 1
        elif result and None not in result.timings:
            counts["caption_boundary_failures"] += 1
        fitted = [result.span(*span) if result else None for span in spans]
        timing.append(perf_counter() - start)
        counts["valid_spans"] += sum(interval is not None for interval in fitted)
        if native:
            expected = _character_estimates(text, spans, observation["timing"])["estimates"]
            counts["native_spans"] += sum(interval is not None for interval in expected)
            for got, reference in zip(fitted, expected, strict=True):
                if got and reference:
                    deltas_start.append(abs(got[0] - reference[0]))
                    deltas_end.append(abs(got[1] - reference[1]))
        wrong, absent = _mismatch_controls(
            forced, recover, text, spans, scripts[(index + 1) % len(scripts)]["text"]
        )
        counts["other_script_rejected"] += wrong
        counts["substituted_phrase_rejected"] += absent
    return {
        "scripts": len(scripts),
        "scripts_with_complete_captions": counts["scripts_with_complete_captions"],
        "anchor_estimates": counts["valid_spans"],
        "anchor_targets": counts["reference_spans"],
        "other_script_rejected": counts["other_script_rejected"],
        "substituted_phrase_rejected": counts["substituted_phrase_rejected"],
        "alignment_failures": dict(failures),
        "words_without_timing": counts["words_without_timing"],
        "caption_boundary_failures": counts["caption_boundary_failures"],
        "audio_seconds": round(audio_seconds, 3),
        "alignment_wall_seconds": _latency(timing),
        "wall_seconds_per_narrated_minute": 60 * sum(timing) / audio_seconds,
        "input_inventory_sha256": sha256(
            json.dumps(inventory, separators=(",", ":")).encode()
        ).hexdigest(),
        **(
            {"words_recovered_by_parakeet": counts["words_recovered_by_parakeet"]}
            if parakeet
            else {}
        ),
        **(
            {
                "native_anchor_estimates": counts["native_spans"],
                "start_discrepancy_vs_native_ms": _latency(deltas_start),
                "end_discrepancy_vs_native_ms": _latency(deltas_end),
            }
            if native
            else {}
        ),
    }


def run(
    bank: Path,
    inputs: Path,
    assets: Path,
    output: Path,
    *,
    greedy_recovery: bool,
    parakeet_assets: Path | None,
    whole_token_recovery: bool = False,
    boundary_trim_ms: int = 0,
) -> None:
    if (whole_token_recovery or boundary_trim_ms) and parakeet_assets is None:
        raise EvaluationError("the recovery variant requires Parakeet")
    scripts = read_bank(bank)
    started = perf_counter()
    aligner = Wav2Vec2Alignment(assets)
    parakeet = None
    if parakeet_assets is not None:
        if version("onnx-asr") != "0.12.0" or any(
            digest(parakeet_assets / name) != expected for name, expected in PARAKEET_FILES.items()
        ):
            raise EvaluationError("Parakeet alignment assets differ")
        parakeet = ParakeetTdtV2(parakeet_assets, intra_threads=2)
    startup = perf_counter() - started
    result = {}
    with TemporaryDirectory() as temp:
        scratch = Path(temp)
        empty = scratch / "silence.wav"
        with wave.open(str(empty), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            wav.writeframes(b"\0" * 64000)
        try:
            aligner.emissions(empty)
        except NarrationError as error:
            silence_rejected = str(error) == "caption_alignment_audio"
        else:
            silence_rejected = False
        for candidate in CANDIDATES:
            source = inputs / candidate
            settings = json.loads((source / "configuration.json").read_bytes())
            if settings["script_bank"] != BANK_HASH or settings["split"] != "development":
                raise EvaluationError("source configuration is outside the development bank")
            result[candidate] = measure_candidate(
                aligner,
                source,
                scripts,
                scratch,
                native=candidate == "eleven_v4",
                greedy_recovery=greedy_recovery,
                parakeet=parakeet,
                whole_token_recovery=whole_token_recovery,
                boundary_trim_ms=boundary_trim_ms,
            )
            print(
                f"{candidate}: measured {result[candidate]['scripts']} development clips",
                flush=True,
            )
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(
        output,
        {
            "protocol": "RFC-008",
            "split": "development",
            "script_bank": BANK_HASH,
            "aligner": configuration(greedy_recovery=greedy_recovery),
            "parakeet_recovery": {
                "model": "Parakeet TDT v2 INT8",
                "assets": PARAKEET_FILES,
                "cpu_threads": 2,
                "onnx-asr": "0.12.0",
                "whole_token_recovery": whole_token_recovery,
                "max_boundary_trim_ms": boundary_trim_ms,
            }
            if parakeet
            else None,
            "cold_start_seconds": startup,
            "silence_rejected": silence_rejected,
            "candidates": result,
            "human_timing_labels": 0,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--bank", type=Path, default=Path("eval/tts/scripts.json"))
    parser.add_argument("--input", type=Path, default=OUT_ROOT)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--no-greedy-recovery", action="store_true")
    parser.add_argument("--parakeet-assets", type=Path)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--whole-token-recovery", action="store_true")
    variants.add_argument("--parakeet-boundary-trim", action="store_true")
    args = parser.parse_args()
    try:
        run(
            args.bank,
            args.input,
            args.assets,
            args.output,
            greedy_recovery=not args.no_greedy_recovery,
            parakeet_assets=args.parakeet_assets,
            whole_token_recovery=args.whole_token_recovery,
            boundary_trim_ms=PARAKEET_FRAME_MS if args.parakeet_boundary_trim else 0,
        )
    except (EvaluationError, NarrationError, AsrError, KeyError, TypeError, ValueError, OSError):
        parser.exit(1, "Could not measure the development caption alignment.\n")


if __name__ == "__main__":
    main()
