import json
from hashlib import sha256
from types import SimpleNamespace

import pytest


@pytest.fixture
def asr_release_report(tmp_path, monkeypatch):
    from vibechecker_media import asr_runtime

    def report(*, version, primary="scribe-v3", fallback="assemblyai-stt-3.7", seconds=1800):
        snapshots = {}
        for name in (primary, fallback):
            weights = None
            options = {}
            if name == "whisper-large-v3":
                options = {"device": "cuda", "precision": "int8_float16"}
                weights = tmp_path / "weights"
                weights.mkdir(exist_ok=True)
                for file in asr_runtime._FILES[name]:
                    (weights / file).write_bytes(file.encode())
            elif name in {"scribe-v3", "nova-3"}:
                options = {"zero_retention": True}
            with monkeypatch.context() as patch:
                patch.setattr(asr_runtime, "version", lambda _package: "1.0.0")
                patch.setattr(
                    asr_runtime.subprocess,
                    "run",
                    lambda *_, **__: SimpleNamespace(stdout="ffmpeg version test\n"),
                )
                snapshot = asr_runtime.capture(
                    asr_runtime.Settings(candidate=name, **options), weights
                )
            snapshots[name] = json.dumps(snapshot)
        return {
            "protocol": "RFC-007",
            "release_ready": True,
            "version": version,
            "primary": primary,
            "fallback": fallback,
            "monthly_audio_seconds": seconds,
            "candidates": {
                name: {
                    "passed": True,
                    "domain": name,
                    "artifact": sha256(snapshot.encode()).hexdigest(),
                    "runtime_verified": True,
                }
                for name, snapshot in snapshots.items()
            },
            "serving_configurations": snapshots,
        }

    return report
