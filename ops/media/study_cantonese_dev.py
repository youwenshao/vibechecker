"""Capture a bounded Cantonese fixture and replay it through the study worker."""

import argparse
import base64
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx
from vibechecker_eval.tts_dev import (
    EvaluationError,
    Sample,
    digest,
    included_balance,
    local_key,
    pending_attempts,
    record_attempts,
    write_json,
)
from vibechecker_eval.tts_metrics import _read_observation
from vibechecker_media.generated_storyboard import Storyboard
from vibechecker_media.narration import ELEVENLABS_GEORGE, ElevenLabsNarration

MODEL = "eleven_v4"
LOCALE = "zh-HK"
STORYBOARD_SHA256 = "6c407a17aa78372e4f7734915306fd47aa6520e8e7aa3c450ebc38119e4e93f1"
CONFIGURATION = {
    "protocol": "RFC-008",
    "split": "development",
    "storyboard_sha256": STORYBOARD_SHA256,
    "locale": LOCALE,
    "model": MODEL,
    "voice_id": ELEVENLABS_GEORGE,
}


def _fixture(path: Path) -> tuple[Storyboard, list[dict]]:
    source = path.read_bytes()
    if sha256(source).hexdigest() != STORYBOARD_SHA256:
        raise EvaluationError("expected the fixed Cantonese development storyboard")
    storyboard = Storyboard.model_validate_json(source, strict=True)
    scripts = [
        {"id": f"scene-{index}", "text": scene.narration}
        for index, scene in enumerate(storyboard.scenes, start=1)
    ]
    return storyboard, scripts


def capture(workspace: Path, scripts: list[dict]) -> int:
    workspace.mkdir(parents=True, exist_ok=True)
    configuration = workspace / "configuration.json"
    try:
        with configuration.open("x", encoding="utf8") as marker:
            json.dump(CONFIGURATION, marker)
    except FileExistsError:
        if json.loads(configuration.read_bytes()) != CONFIGURATION:
            raise EvaluationError("capture configuration differs from the fixture") from None
    remaining = pending_attempts(workspace, scripts)
    if remaining:
        with httpx.Client(timeout=35, trust_env=False) as client:
            key = local_key()
            included_balance(client, key, sum(len(row["text"]) for row in remaining))
            adapter = ElevenLabsNarration(client, key, MODEL)

            def generate(row):
                speech = adapter.request_speech(row["text"], locale=LOCALE)
                return Sample(
                    speech.mp3, "mp3", speech.alignment, speech.character_credits, speech.revision
                )

            record_attempts(workspace, MODEL, remaining, generate)
    return int(any(_read_observation(workspace, row)[1] is None for row in scripts))


class DialogueReplay:
    def __init__(self, workspace: Path, scripts: list[dict]):
        self.scripts = scripts
        self.observations = []
        self.results = []
        for script in scripts:
            receipt, audio = _read_observation(workspace, script)
            if audio is None or receipt["format"] != "mp3":
                raise EvaluationError("Cantonese capture is incomplete")
            self.observations.append((receipt, audio.read_bytes()))

    def reply(self, request: httpx.Request) -> httpx.Response:
        index = len(self.results)
        receipt, audio = self.observations[index]
        text = self.scripts[index]["text"]
        if (
            request.method != "POST"
            or request.url.host != "api.elevenlabs.io"
            or request.url.path != "/v1/text-to-dialogue/with-timestamps"
            or request.url.params.get("output_format") != "mp3_44100_128"
            or json.loads(request.content)
            != {
                "model_id": MODEL,
                "language_code": "yue",
                "inputs": [{"voice_id": ELEVENLABS_GEORGE, "text": text}],
            }
        ):
            raise EvaluationError("worker request differs from the frozen Cantonese capture")
        headers = {}
        if receipt["credits"] is not None:
            headers["character-cost"] = str(receipt["credits"])
        return httpx.Response(
            200,
            headers=headers,
            json={"audio_base64": base64.b64encode(audio).decode(), "alignment": receipt["timing"]},
        )

    def synthesize(self, text: str, *, locale: str):
        index = len(self.results)
        receipt, _ = self.observations[index]
        with httpx.Client(transport=httpx.MockTransport(self.reply), trust_env=False) as client:
            speech = ElevenLabsNarration(client, "offline-replay", MODEL).synthesize(
                text, locale=locale
            )
        covered = "".join("".join(cue.text.split()) for cue in speech.captions)
        if covered != "".join(text.split()):
            raise EvaluationError("renderable captions differ from the Cantonese script")
        self.results.append(
            {
                "input_characters": len(text),
                "coverage_characters": len(covered),
                "caption_cues": len(speech.captions),
                "final_caption_ms": speech.captions[-1].end_ms,
                "credits": speech.character_credits,
                "synthesis_seconds": receipt["seconds"],
                "audio_sha256": receipt["audio_sha256"],
            }
        )
        return speech


def replay(args, storyboard: Storyboard, scripts: list[dict]) -> int:
    from study_render_bench import JOB, OWNER, STAGES, TEST_KEY, LocalQueue, _check_video
    from vibechecker_media.envelope import seal_media
    from vibechecker_media.study_backgrounds import load_backgrounds, prepare_backgrounds
    from vibechecker_media.study_credentials import study_video_signer
    from vibechecker_media.study_release import StudyRelease
    from vibechecker_media.study_worker import Claim, StudyWorker

    output = args.workspace / "development.mp4"
    report = args.workspace / "replay.json"
    if output.exists() or report.exists():
        raise EvaluationError("keep prior replay outputs and use a fresh workspace")
    if json.loads((args.workspace / "configuration.json").read_bytes()) != CONFIGURATION:
        raise EvaluationError("capture configuration differs from the fixture")
    trust_anchors = args.test_anchor.read_text(encoding="utf8")
    signer = study_video_signer(
        key_pem=args.test_key.read_bytes(),
        cert_chain_pem=args.test_cert.read_text(encoding="utf8"),
        trust_anchors_pem=trust_anchors,
    )
    release = StudyRelease("tts-cantonese-dev", MODEL, (LOCALE,), 1, 1)
    data = json.dumps(
        {
            "ownerId": OWNER,
            "jobId": JOB,
            "storyboard": storyboard.model_dump(mode="json"),
            "narrationProvider": release.provider,
        },
        ensure_ascii=False,
    ).encode()
    claim = Claim(
        message_id=1,
        attempt=1,
        owner_id=OWNER,
        job_id=JOB,
        release_version=release.version,
        envelope=seal_media(data, TEST_KEY, OWNER, JOB, "study-render"),
    )
    queue = LocalQueue(claim, output)
    narrator = DialogueReplay(args.workspace, scripts)
    with TemporaryDirectory(prefix="cantonese-backgrounds-") as directory:
        backgrounds = load_backgrounds(prepare_backgrounds(Path(directory)))
        worker = StudyWorker(queue, release, TEST_KEY, narrator, backgrounds, signer)
        started = perf_counter()
        status = worker.run_one()
        elapsed = perf_counter() - started
    result = {
        **CONFIGURATION,
        "worker_status": status,
        "worker_seconds": elapsed,
        "stages": list(queue.stage_times),
        "scenes": narrator.results,
    }
    if status != "finished":
        result["error"] = queue.result.get("error")
        write_json(report, result)
        return 1
    if tuple(queue.stage_times) != STAGES or len(narrator.results) != len(scripts):
        raise EvaluationError("Cantonese replay missed a worker stage or a scene")
    _check_video(output, trust_anchors)
    result.update(
        output_ms=queue.result["duration"],
        output_bytes=output.stat().st_size,
        output_sha256=digest(output),
        local_test_anchor_validated=True,
    )
    write_json(report, result)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--storyboard", type=Path, required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("capture")
    worker = commands.add_parser("replay")
    for argument in ("test-key", "test-cert", "test-anchor"):
        worker.add_argument(f"--{argument}", type=Path, required=True)
    args = parser.parse_args()
    try:
        if not args.workspace.resolve().is_relative_to(Path("eval/data").resolve()):
            raise EvaluationError("use an ignored eval/data workspace")
        storyboard, scripts = _fixture(args.storyboard)
        if args.action == "capture":
            return capture(args.workspace, scripts)
        return replay(args, storyboard, scripts)
    except (EvaluationError, OSError, KeyError, TypeError, ValueError):
        parser.exit(2, "Could not complete the Cantonese development check.\n")


if __name__ == "__main__":
    raise SystemExit(main())
