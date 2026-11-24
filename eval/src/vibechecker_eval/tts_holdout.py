"""Freeze a narration comparison and prepare held-out listening and caption reviews."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import secrets
import shutil
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
from vibechecker_media.kokoro_narration import (
    KOKORO_FILES,
    KOKORO_MODEL,
    KOKORO_RUNTIME,
    KOKORO_VOICE,
    KokoroNarration,
)
from vibechecker_media.narration import (
    NarrationError,
    character_captions,
    character_timeline,
    turbo_alignment,
)

from .tts_anchors import ANCHOR_HASH, COLUMNS, anchor_spans, read_anchors
from .tts_dev import (
    BANK_HASH,
    CANDIDATES,
    GGUF,
    HOSTED,
    MAGPIE_CODEC_REVISION,
    MAGPIE_REVISION,
    EvaluationError,
    Sample,
    _gguf,
    _hosted,
    _magpie,
    configuration,
    digest,
    included_balance,
    local_key,
    pending_attempts,
    read_bank,
    record_attempts,
    write_json,
)
from .tts_metrics import (
    _normalized_audio,
    _read_observation,
    write_listening_deck,
)

PRIVATE = Path("eval/data")
EXPERIMENT = {
    "protocol": "RFC-008",
    "split": "held_out",
    "script_bank": BANK_HASH,
    "anchors_sha256": ANCHOR_HASH,
}


class Shortlist(NamedTuple):
    sha256: str
    candidates: dict[str, dict]

    def configuration(self, candidate: str) -> dict:
        return {
            **EXPERIMENT,
            "shortlist_sha256": self.sha256,
            "configuration": self.candidates[candidate],
        }


def comparison_digest(shortlist_sha256: str, samples: list[dict]) -> str:
    binding = {"shortlist_sha256": shortlist_sha256, "samples": samples}
    encoded = json.dumps(binding, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(encoded).hexdigest()


def _magpie_paths(model_dir: Path) -> tuple[Path, Path, Path]:
    model = model_dir / "nvidia" / "magpie_tts_multilingual_357m" / MAGPIE_REVISION
    codec = model_dir / "nvidia" / "nemo-nano-codec-22khz-1.89kbps-21.5fps" / MAGPIE_CODEC_REVISION
    return (
        model / "magpie_tts_multilingual_357m.v2607.f16.gguf",
        codec / "nemo_nano_codec_22khz_1.89kbps_21.5fps.decoder.f16.gguf",
        model / "tokenizer",
    )


def _magpie_assets(model_dir: Path) -> dict[str, str]:
    model, codec, tokenizer = _magpie_paths(model_dir)
    tokenizer_files = sorted(path for path in tokenizer.rglob("*") if path.is_file())
    if not tokenizer_files:
        raise EvaluationError("Magpie tokenizer files are missing")
    files = (model, codec, *tokenizer_files)
    return {file.relative_to(model_dir).as_posix(): digest(file) for file in files}


def _candidate_configuration(
    candidate: str, magpie: Path | None, magpie_model_dir: Path | None
) -> dict:
    if candidate == KOKORO_MODEL:
        return {
            "model": "Kokoro-82M v1.0",
            "release": "model-files-v1.1",
            "voice": KOKORO_VOICE,
            "runtime": KOKORO_RUNTIME,
            "assets": KOKORO_FILES,
            "language": "en-us",
            "speed": 1.0,
            "device": "cpu",
            "threads": 2,
            "captions": "native phoneme boundaries",
        }
    settings = configuration(candidate)
    if candidate == "magpie-nemo-f16":
        if magpie is None or magpie_model_dir is None:
            raise EvaluationError("the Magpie executable and model directory are required")
        model_index = magpie.resolve().parent.parent / "share/nemo-speech/model-index.json"
        settings.update(
            executable_sha256=digest(magpie),
            model_index_sha256=digest(model_index),
            assets=_magpie_assets(magpie_model_dir),
        )
    return settings


def freeze(
    bank: Path,
    anchors: Path,
    root: Path,
    candidates: list[str],
    magpie: Path | None = None,
    magpie_model_dir: Path | None = None,
) -> str:
    read_anchors(bank, anchors)
    if len(set(candidates)) != len(candidates) or len(candidates) < 2:
        raise EvaluationError("freeze at least two distinct narration configurations")
    selected = {
        candidate: _candidate_configuration(candidate, magpie, magpie_model_dir)
        for candidate in sorted(candidates)
    }
    root.mkdir(parents=True, exist_ok=True)
    lock = root / "shortlist.json"
    with lock.open("x", encoding="utf-8", newline="\n") as destination:
        document = {
            **EXPERIMENT,
            "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "candidates": selected,
        }
        json.dump(document, destination, indent=2, allow_nan=False)
        destination.write("\n")
    return digest(lock)


def _read_shortlist(root: Path) -> Shortlist:
    payload = (root / "shortlist.json").read_bytes()
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise EvaluationError("shortlist is malformed")
    candidates = data.get("candidates")
    if (
        any(data.get(key) != expected for key, expected in EXPERIMENT.items())
        or not isinstance(candidates, dict)
        or not candidates.keys() <= set(CANDIDATES)
        or len(candidates) < 2
        or not all(isinstance(value, dict) for value in candidates.values())
    ):
        raise EvaluationError("shortlist does not match the frozen narration experiment")
    return Shortlist(sha256(payload).hexdigest(), candidates)


def _character_estimates(text: str, spans: tuple[tuple[int, int], ...], timing) -> dict:
    mode = "characters"
    try:
        alignment = turbo_alignment(timing) if isinstance(timing, list) else timing
        starts, ends = character_timeline(text, alignment)
        captions = character_captions(text, alignment)
    except (KeyError, TypeError, ValueError, NarrationError):
        return {"mode": mode, "estimates": [None] * len(spans), "captions": []}
    return {
        "mode": mode,
        "estimates": [
            (round(starts[start] * 1000), round(ends[end - 1] * 1000)) for start, end in spans
        ],
        "captions": [asdict(cue) for cue in captions],
    }


def synthesize(bank: Path, anchors: Path, root: Path, args) -> None:
    selected = _read_shortlist(root)
    candidate = args.candidate
    if selected.candidates.get(candidate) != _candidate_configuration(
        candidate, args.magpie_executable, args.magpie_model_dir
    ):
        raise EvaluationError("driver configuration does not match the frozen shortlist")
    scripts = read_bank(bank, "held_out")
    phrases = read_anchors(bank, anchors)
    output = root / "measurements" / candidate
    expected = selected.configuration(candidate)
    output.mkdir(parents=True, exist_ok=True)
    state = output / "configuration.json"
    try:
        with state.open("x", encoding="utf-8") as file:
            json.dump(expected, file, indent=2, allow_nan=False)
    except FileExistsError:
        if json.loads(state.read_bytes()) != expected:
            raise EvaluationError("recorded samples are from another configuration")
    pending = pending_attempts(output, scripts)
    if not pending:
        return
    with httpx.Client(timeout=35, trust_env=False) as client:
        if candidate == KOKORO_MODEL and args.kokoro_assets is not None:
            adapter = KokoroNarration(args.kokoro_assets)

            def generate(row):
                spans = anchor_spans(row["text"], phrases[row["id"]])
                speech = adapter.synthesize(row["text"], locale="en", spans=spans)
                evidence = {
                    "mode": "phonemes",
                    "captions": [asdict(cue) for cue in speech.captions],
                    "estimates": speech.span_timings,
                }
                return Sample(speech.audio, speech.format, evidence, revision="model-files-v1.1")

        elif candidate in HOSTED:
            key = local_key()
            included_balance(client, key, sum(len(row["text"]) for row in pending))
            request = _hosted(client, key, candidate)

            def generate(row):
                sample = request(row["text"])
                spans = anchor_spans(row["text"], phrases[row["id"]])
                sample.timing = _character_estimates(row["text"], spans, sample.timing)
                return sample

        else:
            if candidate == "magpie-nemo-f16":
                executable = args.magpie_executable.resolve()
                index = executable.parent.parent / "share/nemo-speech/model-index.json"
                env = {k: v for k, v in os.environ.items() if not k.startswith("NEMO_SPEECH_")}
                env["NEMO_SPEECH_MODEL_INDEX"] = str(index)
                request = _magpie(executable, assets=_magpie_paths(args.magpie_model_dir), env=env)
            elif candidate in GGUF and args.gguf_assets and args.gguf_executable:
                request = _gguf(candidate, args.gguf_assets, args.gguf_executable)
            else:
                raise EvaluationError("local candidate assets required")

            def generate(row):
                return request(row["text"])

        record_attempts(output, candidate, pending, generate)


def _normalize_comparison(
    root: Path, stage: Path, scripts: list[dict], shortlist: Shortlist
) -> tuple[dict[tuple[str, str], Path], dict]:
    playback = stage / "playback"
    playback.mkdir()
    tracks, observations = {}, {}
    for candidate in shortlist.candidates:
        directory = root / "measurements" / candidate
        state = json.loads((directory / "configuration.json").read_bytes())
        if state != shortlist.configuration(candidate):
            raise EvaluationError("samples do not match the frozen configuration")
        model_playback = playback / candidate
        model_playback.mkdir()
        for row in scripts:
            script = row["id"]
            observation, raw = _read_observation(directory, row)
            if raw is None:
                raise EvaluationError("held-out listening requires all locked samples")
            target = model_playback / (script + ".wav")
            seconds = _normalized_audio(raw, target)
            tracks[script, candidate] = target
            observations[script, candidate] = {
                "raw_sha256": observation["audio_sha256"],
                "playback_sha256": digest(target),
                "revision": observation["revision"],
                "duration_ms": round(seconds * 1000),
                "request_seconds": observation["seconds"],
                "first_audio_seconds": observation["first_audio_seconds"],
                "credits": observation["credits"],
                "alignment": observation["timing"],
            }
    return tracks, observations


def _write_caption_review(
    directory: Path, tracks: dict, observations: dict, anchors: dict, experiment: dict
) -> None:
    annotator = directory / "annotator"
    annotator.mkdir(parents=True)
    clips, prompts = {}, {}
    with (directory / "estimates.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        for (script, candidate), track in tracks.items():
            observation = observations[script, candidate]
            opaque = secrets.token_hex(12)
            shutil.copyfile(track, annotator / (opaque + ".wav"))
            prompts[opaque] = anchors[script]
            alignment = observation["alignment"]
            clip = {
                "candidate": candidate,
                "script": script,
                "duration_ms": observation["duration_ms"],
                "audio_sha256": observation["playback_sha256"],
                "timing_mode": alignment["mode"] if alignment else "none",
            }
            clips[opaque] = clip
            if alignment:
                for phrase, interval in zip(anchors[script], alignment["estimates"], strict=True):
                    if interval is not None:
                        writer.writerow([opaque, phrase, *interval])
    write_json(annotator / "prompts.json", prompts)
    write_json(directory / "clip-map.json", {**experiment, "clips": clips})
    _write_caption_form(annotator, prompts, clips)


def _write_caption_form(annotator: Path, prompts: dict, clips: dict) -> None:
    template = Path(__file__).with_name("tts_caption_review.html").read_text(encoding="utf-8")
    rows = [
        {"clip": clip, "duration_ms": clips[clip]["duration_ms"], "anchors": prompts[clip]}
        for clip in sorted(prompts)
    ]
    payload = json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
    with (annotator / "review.html").open("x", encoding="utf-8") as stream:
        stream.write(template.replace("__CLIPS__", payload))


def prepare_caption_form(bank: Path, anchors: Path, root: Path) -> int:
    from .tts_roundtrip import read_comparison

    identity, samples = read_comparison(root, bank, "held_out")
    phrases = read_anchors(bank, anchors)
    directory = root / "review" / "captions"
    map_path = directory / "clip-map.json"
    if digest(map_path) != identity["review_inputs"]["caption_map_sha256"]:
        raise EvaluationError("caption map differs from the locked comparison")
    document = json.loads(map_path.read_bytes())
    if not isinstance(document, dict) or any(
        document.get(key) != value for key, value in identity.items() if key != "review_inputs"
    ):
        raise EvaluationError("caption map identity differs from the locked comparison")
    clips = document["clips"]
    expected = {(sample.candidate, sample.script["id"]): sample for sample in samples}
    if (
        not isinstance(clips, dict)
        or len(clips) != len(expected)
        or {(row["candidate"], row["script"]) for row in clips.values()} != set(expected)
    ):
        raise EvaluationError("caption map does not cover the frozen comparison")
    annotator = (directory / "annotator").resolve(strict=True)
    if not annotator.is_relative_to(directory.resolve()):
        raise EvaluationError("annotator files must be in the caption review directory")
    prompts = json.loads((annotator / "prompts.json").read_bytes())
    if not isinstance(prompts, dict) or prompts.keys() != clips.keys():
        raise EvaluationError("caption prompts and clip IDs differ")
    for clip, row in clips.items():
        if re.fullmatch(r"[a-f0-9]{24}", clip) is None:
            raise EvaluationError("invalid opaque clip ID")
        sample = expected[row["candidate"], row["script"]]
        audio = (annotator / (clip + ".wav")).resolve(strict=True)
        if (
            not audio.is_relative_to(annotator)
            or prompts[clip] != phrases[row["script"]]
            or sample.duration_ms != row["duration_ms"]
            or digest(audio) != row["audio_sha256"]
            or digest(sample.audio) != row["audio_sha256"]
        ):
            raise EvaluationError("annotator files differ from the locked playback or prompts")
    _write_caption_form(annotator, prompts, clips)
    return len(clips)


def prepare_listening_packets(bank: Path, root: Path) -> int:
    from .tts_roundtrip import read_comparison

    identity, samples = read_comparison(root, bank, "held_out")
    directory = root / "review" / "listening"
    map_path = directory / "private-map.json"
    payload = map_path.read_bytes()
    if sha256(payload).hexdigest() != identity["review_inputs"]["listening_map_sha256"]:
        raise EvaluationError("listening map differs from the locked comparison")
    document = json.loads(payload)
    for key in ("split", "script_bank", "shortlist_sha256", "comparison_sha256"):
        if document[key] != identity[key]:
            raise EvaluationError("listening map identity differs from the locked comparison")
    forms = defaultdict(dict)
    for task, row in document["tasks"].items():
        if (
            not re.fullmatch(r"[a-f0-9]{24}", task)
            or type(row["form"]) is not int
            or row["form"] < 1
        ):
            raise EvaluationError("invalid listening task or form")
        forms[row["form"]][task] = row

    playback = (directory / "listener").resolve(strict=True)
    master_digests = {
        (sample.script["id"], sample.candidate): digest(sample.audio) for sample in samples
    }
    template = Path(__file__).with_name("tts_listening.html").read_text(encoding="utf-8")
    output = root / "listener-packets"
    if not playback.is_relative_to(directory.resolve()) or not forms or output.exists():
        raise EvaluationError("listening packets need an intact deck and a fresh destination")
    with TemporaryDirectory(dir=root) as temporary:
        stage = Path(temporary) / "packets"
        stage.mkdir()
        for form, tasks in sorted(forms.items()):
            filename = f"form-{form}.html"
            page = (playback / filename).read_text(encoding="utf-8")
            match = re.search(
                r'<script id="data" type="application/json">(.*?)</script>', page, re.DOTALL
            )
            if match is None:
                raise EvaluationError("listening form is missing its task inventory")
            rows = json.loads(match[1])
            if (
                not isinstance(rows, list)
                or len(rows) != len(tasks)
                or {row["task"] for row in rows} != tasks.keys()
            ):
                raise EvaluationError("listening form differs from its assigned tasks")
            audio = {}
            for row in rows:
                expected = tasks[row["task"]]
                if row.keys() != {"task", "a", "b"}:
                    raise EvaluationError("unexpected fields in blind form")
                for side in ("a", "b"):
                    name = row[side]
                    if not re.fullmatch(r"[a-f0-9]{24}\.wav", name) or name in audio:
                        raise EvaluationError("invalid opaque listening asset name")
                    path = (playback / name).resolve(strict=True)
                    if (
                        not path.is_relative_to(playback)
                        or digest(path) != master_digests[expected["script"], expected[side]]
                    ):
                        raise EvaluationError("listening audio differs from the assigned clip")
                    audio[name] = path
            with ZipFile(stage / f"form-{form}.zip", "x", compression=ZIP_DEFLATED) as packet:
                packet.writestr(filename, template.replace("__TASKS__", json.dumps(rows)))
                for name, path in audio.items():
                    packet.write(path, arcname=name)
        stage.rename(output)
    return len(forms)


def prepare(bank: Path, anchors: Path, root: Path) -> None:
    shortlist = _read_shortlist(root)
    scripts = read_bank(bank, "held_out")
    phrases = read_anchors(bank, anchors)
    output = root / "review"
    if output.exists():
        raise EvaluationError("review has already been prepared")
    with TemporaryDirectory(dir=root) as scratch:
        stage = Path(scratch) / "review"
        stage.mkdir()
        tracks, observations = _normalize_comparison(root, stage, scripts, shortlist)
        samples = [
            {"script": script, "candidate": candidate, **item}
            for (script, candidate), item in sorted(observations.items())
        ]
        experiment = {
            **EXPERIMENT,
            "shortlist_sha256": shortlist.sha256,
            "comparison_sha256": comparison_digest(shortlist.sha256, samples),
        }
        write_listening_deck(
            scripts, list(shortlist.candidates), tracks, stage / "listening", experiment
        )
        _write_caption_review(stage / "captions", tracks, observations, phrases, experiment)
        review_inputs = {
            "listening_map_sha256": digest(stage / "listening" / "private-map.json"),
            "caption_map_sha256": digest(stage / "captions" / "clip-map.json"),
            "caption_estimates_sha256": digest(stage / "captions" / "estimates.csv"),
        }
        write_json(
            stage / "observations.json",
            {**experiment, "review_inputs": review_inputs, "samples": samples},
        )
        stage.rename(output)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", type=Path, default=Path("eval/tts/scripts.json"))
    parser.add_argument("--anchors", type=Path, default=Path("eval/tts/held-out-anchors.json"))
    parser.add_argument("--workspace", required=True, type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    locking = actions.add_parser("freeze")
    locking.add_argument("--candidates", nargs="+", required=True, choices=CANDIDATES)
    generation = actions.add_parser("synthesize")
    generation.add_argument("candidate", choices=CANDIDATES)
    for command in (locking, generation):
        command.add_argument("--magpie-executable", type=Path)
        command.add_argument("--magpie-model-dir", type=Path)
    for flag in ("kokoro-assets", "gguf-assets", "gguf-executable"):
        generation.add_argument("--" + flag, type=Path)
    actions.add_parser("prepare")
    actions.add_parser("prepare-caption-form")
    actions.add_parser("prepare-listener-packets")
    args = parser.parse_args(argv)
    root = args.workspace.resolve()
    if not root.is_relative_to(PRIVATE.resolve()) or root == PRIVATE.resolve():
        parser.error("held-out material belongs in a workspace under ignored eval/data")
    try:
        if args.action == "freeze":
            fingerprint = freeze(
                args.bank,
                args.anchors,
                root,
                args.candidates,
                args.magpie_executable,
                args.magpie_model_dir,
            )
            print(f"Frozen narration shortlist SHA-256 {fingerprint}")
        elif args.action == "synthesize":
            synthesize(args.bank, args.anchors, root, args)
        elif args.action == "prepare-caption-form":
            clips = prepare_caption_form(args.bank, args.anchors, root)
            print(f"Prepared offline caption review for {clips} clips")
        elif args.action == "prepare-listener-packets":
            forms = prepare_listening_packets(args.bank, root)
            print(f"Prepared {forms} offline listening packets")
        else:
            prepare(args.bank, args.anchors, root)
    except (EvaluationError, NarrationError, KeyError, TypeError, ValueError, OSError):
        parser.exit(1, "Could not process the frozen narration experiment.\n")


if __name__ == "__main__":
    main()
