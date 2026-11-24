"""Opt-in study-video ingress and CPU worker."""

import os

import modal

RENDER_WORKERS = 2

app = modal.App("vibechecker-study-video")
enabled = os.getenv("STUDY_MODAL_ENABLE") == "1"
storage = modal.Secret.from_name("vibechecker-study-storage")
ingress = modal.Secret.from_name("vibechecker-study-inference")
credentials = modal.Secret.from_name("vibechecker-study-render")
release_files = {
    "STUDY_RELEASE_REPORT": "/opt/study/tts-release.json",
    "MEDIA_RELEASE_REPORT": "/opt/study/asr-release.json",
}

base = modal.Image.debian_slim(python_version="3.12").pip_install(
    "httpx==0.28.1", "pydantic==2.14.4", "cryptography==50.0.2", "webrtcvad-wheels==2.0.14.post1"
)
if enabled:
    from vibechecker_media.study_release import read_study_release

    release = read_study_release(
        os.environ["STUDY_RELEASE_REPORT"], os.environ["MEDIA_RELEASE_REPORT"]
    )
    for variable, target in release_files.items():
        base = base.add_local_file(os.environ[variable], target, copy=True)
    base = base.env(release_files)

api_image = base.pip_install("fastapi==0.165.0").add_local_python_source(
    "vibechecker_inference", "vibechecker_media"
)
render_image = (
    base.apt_install(
        "ffmpeg",
        "build-essential",
        "pkg-config",
        "libcairo2-dev",
        "libpango1.0-dev",
        "texlive-latex-base",
        "texlive-latex-extra",
        "dvisvgm",
        "fonts-noto-cjk",
    )
    .pip_install("manim==0.22.1", "c2pa-python==0.39.0", "websockets==17.4")
    .add_local_python_source("vibechecker_media", copy=True)
    .run_commands(
        """python -c 'from pathlib import Path; from vibechecker_media.study_backgrounds import prepare_backgrounds; prepare_backgrounds(Path("/opt/study/backgrounds"))'"""
    )
    .env({"STUDY_BACKGROUND_CATALOG": "/opt/study/backgrounds/catalog.json"})
)
if enabled:
    from pathlib import Path

    from vibechecker_media.kokoro_narration import (
        KOKORO_FILES,
        KOKORO_MODEL,
        KOKORO_RUNTIME,
        verify_kokoro_assets,
    )

    if release.model == KOKORO_MODEL:
        local_assets = Path(os.environ["STUDY_KOKORO_ASSETS"])
        verify_kokoro_assets(local_assets)
        image_assets = "/opt/study/kokoro"
        render_image = render_image.pip_install(
            *(f"{package}=={required}" for package, required in KOKORO_RUNTIME.items())
        )
        for name in KOKORO_FILES:
            render_image = render_image.add_local_file(
                str(local_assets / name), f"{image_assets}/{name}", copy=True
            )
        render_image = render_image.env({"STUDY_KOKORO_ASSETS": image_assets})
dispatch_image = base.add_local_python_source("vibechecker_media")


@app.function(image=api_image, secrets=[storage, ingress], timeout=95, max_containers=1)
@modal.concurrent(max_inputs=8)
@modal.asgi_app()
def study_inference():
    from vibechecker_inference.study import create_study_app

    return create_study_app()


@app.function(
    image=render_image,
    secrets=[storage, credentials],
    cpu=2,
    memory=4096,
    timeout=1200,
    max_containers=RENDER_WORKERS,
)
def render_one():
    from vibechecker_media.study_worker import StudyConfiguration, configured_study_worker

    try:
        with configured_study_worker() as worker:
            return worker.run_one()
    except StudyConfiguration:
        return "configuration_unavailable"


@app.function(
    image=dispatch_image,
    secrets=[storage],
    timeout=45,
    max_containers=1,
    schedule=modal.Period(minutes=1) if enabled else None,
)
def dispatch():
    from vibechecker_media.queue import QueueUnavailable
    from vibechecker_media.study_worker import StudyConfiguration, configured_study_queue

    if "STUDY_RELEASE_REPORT" not in os.environ:
        return "disabled"
    try:
        with configured_study_queue() as queue:
            stats = render_one.get_current_stats()
            capacity = RENDER_WORKERS - stats.num_running_inputs
            if capacity <= stats.backlog:
                return "worker_busy"
            ready = queue.ready_count(capacity)
    except (StudyConfiguration, QueueUnavailable):
        return "queue_unavailable"
    if not ready:
        return "idle"
    # Inputs waiting in Modal have yet to claim their messages in Postgres.
    submissions = ready - stats.backlog
    if submissions <= 0:
        return "worker_busy"
    for _ in range(submissions):
        render_one.spawn()
    return "dispatched"
