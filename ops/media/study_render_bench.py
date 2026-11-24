"""Measure the CPU study worker with checksummed narration and local storage."""

from __future__ import annotations

import argparse
import json
import resource
import subprocess
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from time import perf_counter, time_ns

from vibechecker_eval.tts_dev import EvaluationError, read_bank, write_json
from vibechecker_eval.tts_holdout import _read_shortlist
from vibechecker_eval.tts_metrics import _read_observation
from vibechecker_eval.tts_release_report import configuration_digest
from vibechecker_eval.tts_roundtrip import read_comparison
from vibechecker_media.envelope import seal_media
from vibechecker_media.narration import TimedSpeech
from vibechecker_media.study_backgrounds import load_backgrounds, prepare_backgrounds
from vibechecker_media.study_credentials import study_video_signer, verify_study_video
from vibechecker_media.study_release import StudyRelease
from vibechecker_media.study_video import Caption
from vibechecker_media.study_worker import Claim, StudyWorker

SHORT = (("eigensystem", {"type": "text", "text": "Eigenvectors"}),)
STANDARD = (
    (
        "riemann-sum",
        {
            "type": "functionPlot",
            "xLabel": "x",
            "yLabel": "f(x)",
            "xExtent": 4,
            "yExtent": 4,
            "family": "quadratic",
            "scale": 1,
            "shift": 0,
            "offset": 0,
        },
    ),
    ("bayes-rule", {"type": "equation", "expression": "P(A) = 0.4"}),
    (
        "complexity",
        {
            "type": "barChart",
            "bars": [{"label": "Linear", "value": 2}, {"label": "Quadratic", "value": 4}],
            "yLabel": "Time",
        },
    ),
)
LONG = (
    ("dispersion", {"type": "axes", "xLabel": "x", "yLabel": "y", "xExtent": 4, "yExtent": 4}),
    ("character-encoding", {"type": "labelledBox", "label": "UTF-8", "body": "Variable width"}),
    ("deadlock", {"type": "arrow", "source": "A", "destination": "B", "label": "Waits"}),
    (
        "diffraction",
        {"type": "numberLine", "origin": 0, "step": 1, "ticks": 5, "label": "Distance"},
    ),
    (
        "half-life",
        {"type": "highlight", "before": "The", "term": "half-life", "after": "is fixed."},
    ),
    ("elastic-modulus", {"type": "equation", "expression": "σ = E × ε"}),
)
WORKLOAD = (("short", 6, SHORT), ("standard", 10, STANDARD), ("long", 14, LONG))
OWNER = "50000000-0000-4000-8000-000000000001"
JOB = "51000000-0000-4000-8000-000000000001"
TEST_KEY = b"b" * 32
STAGES = ("narrating", "animating", "composing", "signing", "saving")


class NarrationReplay:
    def __init__(self, tracks: dict[str, TimedSpeech]):
        self.tracks = tracks

    def synthesize(self, text: str, *, locale: str) -> TimedSpeech:
        if locale != "en":
            raise EvaluationError("the replay bank is English")
        return self.tracks[text]


class LocalQueue:
    def __init__(self, claim: Claim, output: Path):
        self._claim = claim
        self.output = output
        self.stage_times: dict[str, float] = {}
        self.result: dict = {}

    def claim(self) -> Claim:
        return self._claim

    def checkpoint(
        self, claim: Claim, stage: str | None = None, percent: int | None = None
    ) -> bool:
        if stage:
            self.stage_times.setdefault(stage, perf_counter())
        return claim == self._claim

    def upload(self, claim: Claim, path: Path) -> None:
        if claim.object_key != f"{OWNER}/{JOB}/1.mp4":
            raise EvaluationError("render used an unexpected attempt key")
        copyfile(path, self.output)

    def finish(self, claim: Claim, **result) -> bool:
        self.result = result
        return claim == self._claim


def _replay_tracks(workspace: Path, bank: Path) -> tuple[dict, dict[str, dict]]:
    identity, clips = read_comparison(workspace, bank, "held_out")
    observations = json.loads((workspace / "review" / "observations.json").read_bytes())
    expected = {
        (item["candidate"], item["script"]): item["raw_sha256"] for item in observations["samples"]
    }
    tracks = {clip.candidate: {} for clip in clips}
    for clip in clips:
        folder = workspace / "measurements" / clip.candidate
        receipt, source = _read_observation(folder, clip.script)
        if source is None or receipt["audio_sha256"] != expected[clip.candidate, clip.script["id"]]:
            raise EvaluationError("source audio differs from the locked comparison")
        captions = tuple(Caption(**cue) for cue in (clip.alignment or {}).get("captions", []))
        if not captions or receipt["timing"] != clip.alignment:
            raise EvaluationError("source caption evidence differs from the locked comparison")
        tracks[clip.candidate][clip.script["text"]] = TimedSpeech(
            source.read_bytes(), captions, None, receipt["format"]
        )
    return identity, tracks


def _cpu_seconds() -> float:
    usage = (
        resource.getrusage(target) for target in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
    )
    return sum(item.ru_utime + item.ru_stime for item in usage)


def _check_video(path: Path, trust_anchors: str) -> None:
    metadata = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_name,width,height",
                "-of",
                "json",
                str(path),
            ],
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
    )
    video = {"codec_name": "h264", "width": 1080, "height": 1920}
    if video not in metadata["streams"] or {"codec_name": "aac"} not in metadata["streams"]:
        raise EvaluationError("render did not match the expected video and audio formats")
    verify_study_video(path, trust_anchors_pem=trust_anchors)


def _measure(
    model: str,
    storyboard: dict,
    replay: NarrationReplay,
    backgrounds,
    signer,
    trust_anchors: str,
    *,
    expected_error: str | None = None,
) -> dict:
    request = json.dumps({"ownerId": OWNER, "jobId": JOB, "storyboard": storyboard}).encode()
    claim = Claim(
        message_id=1,
        attempt=1,
        job_id=JOB,
        owner_id=OWNER,
        release_version="tts-bench",
        envelope=seal_media(request, TEST_KEY, OWNER, JOB, "study-render"),
    )
    with TemporaryDirectory(prefix="study-bench-") as temporary:
        output = Path(temporary) / "upload.mp4"
        queue = LocalQueue(claim, output)
        release = StudyRelease("tts-bench", model, ("en",), 1, 1)
        worker = StudyWorker(queue, release, TEST_KEY, replay, backgrounds, signer)
        started = perf_counter()
        start_unix_ms = time_ns() // 1_000_000
        cpu_before = _cpu_seconds()
        status = worker.run_one()
        cpu = _cpu_seconds() - cpu_before
        finished = perf_counter()
        finish_unix_ms = time_ns() // 1_000_000
        stages = list(queue.stage_times.items())
        edges = [when for _, when in stages] + [finished]
        row = {
            "status": status,
            "wall_seconds": round(finished - started, 3),
            "start_unix_ms": start_unix_ms,
            "finish_unix_ms": finish_unix_ms,
            "cpu_seconds": round(cpu, 3),
            "stage_wall_seconds": {
                name: round(edges[index + 1] - start, 3)
                for index, (name, start) in enumerate(stages)
            },
            "output_ms": queue.result.get("duration"),
            "output_bytes": output.stat().st_size if output.is_file() else 0,
        }
        if expected_error is None:
            if status != "finished" or tuple(queue.stage_times) != STAGES:
                raise EvaluationError("worker did not complete the expected replay")
            _check_video(output, trust_anchors)
        elif (
            status != "failed"
            or queue.result.get("error") != expected_error
            or "saving" in queue.stage_times
            or output.exists()
        ):
            raise EvaluationError("worker did not stop before saving an invalid render")
        else:
            row["error"] = expected_error
        return row


def run(args) -> dict:
    batch_started = perf_counter()
    start_unix_ms = time_ns() // 1_000_000
    identity, tracks = _replay_tracks(args.workspace, args.bank)
    shortlist = _read_shortlist(args.workspace)
    scripts = {row["id"]: row["text"] for row in read_bank(args.bank, "held_out")}
    trust_anchors = args.test_anchor.read_text(encoding="utf-8")
    signing_material = {
        "key_pem": args.test_key.read_bytes(),
        "cert_chain_pem": args.test_cert.read_text(encoding="utf-8"),
    }
    signer = study_video_signer(**signing_material, trust_anchors_pem=trust_anchors)
    untrusted_signer = study_video_signer(**signing_material)
    with TemporaryDirectory(prefix="study-bench-backgrounds-") as background_dir:
        backgrounds = load_backgrounds(prepare_backgrounds(Path(background_dir)))
        attempts = []
        order = WORKLOAD[args.workload_rotation :] + WORKLOAD[: args.workload_rotation]
        for index, (name, seconds, profile) in enumerate(order):
            storyboard = {
                "version": 1,
                "locale": "en",
                "aspect": "9:16",
                "title": "Study render benchmark",
                "scenes": [
                    {"seconds": seconds, "narration": scripts[script], "visual": visual}
                    for script, visual in profile
                ],
            }
            names = sorted(tracks)
            for model in names[index:] + names[:index]:
                row = _measure(
                    model,
                    storyboard,
                    NarrationReplay(tracks[model]),
                    backgrounds,
                    signer,
                    trust_anchors,
                )
                attempts.append({"model": model, "workload": name, **row})
                print(f"{name} {model}: {row['wall_seconds']} seconds", flush=True)
            if name == "short":
                untrusted = _measure(
                    "kokoro-onnx-int8",
                    storyboard,
                    NarrationReplay(tracks["kokoro-onnx-int8"]),
                    backgrounds,
                    untrusted_signer,
                    trust_anchors,
                    expected_error="signing_failed",
                )
                print(
                    f"untrusted credential control: {untrusted['wall_seconds']} seconds", flush=True
                )
            if name == "standard":
                model = "kokoro-onnx-int8"
                incomplete = tracks[model].copy()
                last = storyboard["scenes"][-1]["narration"]
                complete = incomplete[last]
                incomplete[last] = TimedSpeech(complete.audio, (), None, complete.format)
                failure = _measure(
                    model,
                    storyboard,
                    NarrationReplay(incomplete),
                    backgrounds,
                    signer,
                    trust_anchors,
                    expected_error="caption_timing_unavailable",
                )
                print(f"missing-caption control: {failure['wall_seconds']} seconds", flush=True)
    cgroup = Path("/sys/fs/cgroup")
    cpu_stats = dict(line.split() for line in (cgroup / "cpu.stat").read_text().splitlines())
    memory_limit = (cgroup / "memory.max").read_text().strip()
    memory_peak = cgroup / "memory.peak"
    memory_peak_bytes = int(memory_peak.read_text()) if memory_peak.exists() else None
    return {
        "protocol": "RFC-008",
        "measurement": "local_render_replay",
        "date": datetime.now(UTC).date().isoformat(),
        "shortlist_sha256": identity["shortlist_sha256"],
        "comparison_sha256": identity["comparison_sha256"],
        "concurrency": 1,
        "batch_wall_seconds": round(perf_counter() - batch_started, 3),
        "start_unix_ms": start_unix_ms,
        "finish_unix_ms": time_ns() // 1_000_000,
        "workload_order": [name for name, _, _ in order],
        "container_cpu_limit": (cgroup / "cpu.max").read_text().strip(),
        "container_memory_limit_bytes": None if memory_limit == "max" else int(memory_limit),
        "container_peak_memory_bytes": memory_peak_bytes,
        "container_cpu_time_usec": int(cpu_stats["usage_usec"]),
        "container_cpu_throttled_usec": int(cpu_stats["throttled_usec"]),
        "versions": {
            "manim": version("manim"),
            "c2pa-python": version("c2pa-python"),
            "ffmpeg": subprocess.check_output(
                ["ffmpeg", "-version"], text=True, timeout=10
            ).splitlines()[0],
        },
        "configuration_sha256": {
            name: configuration_digest(settings) for name, settings in shortlist.candidates.items()
        },
        "workloads": {
            name: {"scenes": len(profile), "planned_seconds": seconds * len(profile)}
            for name, seconds, profile in WORKLOAD
        },
        "attempts": attempts,
        "missing_caption_control": failure,
        "untrusted_credential_control": untrusted,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--bank", type=Path, required=True)
    parser.add_argument("--test-key", type=Path, required=True)
    parser.add_argument("--test-cert", type=Path, required=True)
    parser.add_argument("--test-anchor", type=Path, required=True)
    parser.add_argument("--workload-rotation", type=int, choices=range(len(WORKLOAD)), default=0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("use a new output path for each batch")
    try:
        report = run(args)
        write_json(args.output, report)
    except (EvaluationError, OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        parser.exit(1, "Could not measure or verify the local study render batch.\n")


if __name__ == "__main__":
    main()
