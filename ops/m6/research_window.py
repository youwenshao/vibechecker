"""M6 research window controller: stops inference, arms a LaunchAgent guard, runs job, restores."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

# Support running directly as `python ops/m6/research_window.py` from repo root
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ops.m6 import launchd  # noqa: E402
from ops.m6.probe import probe_health  # noqa: E402
from ops.windows import DEFAULT_MAX_DURATION_SECONDS, run_window  # noqa: E402


def build_guard_plist_spec(
    *,
    domain: str,
    inference_plist: Path,
    guard_label: str = launchd.GUARD_LABEL,
    delay_seconds: int = DEFAULT_MAX_DURATION_SECONDS + 60,
    stderr_path: Path | None = None,
) -> dict[str, Any]:
    """Build a dead-man LaunchAgent that re-bootstraps inference if the controller dies."""
    guard_target = f"{domain}/{guard_label}"
    restore_cmd = (
        f"launchctl bootstrap {domain} '{inference_plist}' || true; "
        f"launchctl bootout {guard_target} || true"
    )
    spec: dict[str, Any] = {
        "Label": guard_label,
        "ProgramArguments": ["/bin/sh", "-c", restore_cmd],
        "StartInterval": max(60, int(delay_seconds)),
        "RunAtLoad": False,
        "KeepAlive": False,
    }
    if stderr_path is not None:
        spec["StandardErrorPath"] = str(stderr_path)
    return spec


class M6ResearchAdapter:
    name = "m6-metal-window"

    def __init__(
        self,
        *,
        beat_ad_job: str = launchd.DEFAULT_BEAT_AD_JOB,
        inference_label: str = launchd.INFERENCE_LABEL,
        guard_label: str = launchd.GUARD_LABEL,
        require_heartbeat: bool = True,
        probe_wait_seconds: float = 90.0,
    ) -> None:
        self.beat_ad_job = beat_ad_job
        self.inference_label = inference_label
        self.guard_label = guard_label
        self.require_heartbeat = require_heartbeat
        self.probe_wait_seconds = probe_wait_seconds
        self.domain = launchd.gui_domain()
        self.agents_dir = launchd.launch_agents_dir()
        self.inference_plist = self.agents_dir / f"{self.inference_label}.plist"
        self.guard_plist = self.agents_dir / f"{self.guard_label}.plist"

    def preflight(self) -> dict[str, Any]:
        if not self.inference_plist.is_file():
            raise RuntimeError(f"Inference plist not found: {self.inference_plist}")
        health = launchd.beat_ad_health(self.beat_ad_job)
        if not health["loaded"] or health["last_exit"] not in (None, 0):
            raise RuntimeError(f"Co-resident beat-ad job unhealthy before window: {health}")
        return {"beat_ad": health, "inference_loaded": launchd.is_loaded(f"{self.domain}/{self.inference_label}")}

    def arm_guard(self, max_duration_seconds: int) -> Path:
        guard_target = f"{self.domain}/{self.guard_label}"
        launchd.bootout(guard_target, ignore_missing=True)
        spec = build_guard_plist_spec(
            domain=self.domain,
            inference_plist=self.inference_plist,
            guard_label=self.guard_label,
            delay_seconds=max_duration_seconds + 60,
            stderr_path=Path.home() / "vibechecker" / "window-guard.stderr",
        )
        launchd.write_plist(self.guard_plist, spec)
        launchd.bootstrap_with_retry(self.domain, self.guard_plist)
        return self.guard_plist

    def suspend(self) -> dict[str, Any]:
        target = f"{self.domain}/{self.inference_label}"
        was_loaded = launchd.is_loaded(target)
        if was_loaded:
            launchd.bootout(target)
        return {"inference_stopped": True, "was_loaded": was_loaded}

    def restore(self) -> dict[str, Any]:
        target = f"{self.domain}/{self.inference_label}"
        if not launchd.is_loaded(target):
            launchd.bootstrap_with_retry(self.domain, self.inference_plist)
        health = probe_health(
            wait_seconds=self.probe_wait_seconds,
            require_heartbeat=self.require_heartbeat,
        )
        return {
            "engineVersion": health["engineVersion"],
            "backend": health["backend"],
            "heartbeatAgeSeconds": health.get("heartbeatAgeSeconds"),
        }

    def disarm_guard(self, guard_handle: Any) -> None:
        launchd.bootout(f"{self.domain}/{self.guard_label}", ignore_missing=True)
        if isinstance(guard_handle, Path) and guard_handle.exists():
            guard_handle.unlink()

    def postflight(self) -> dict[str, Any]:
        health = launchd.beat_ad_health(self.beat_ad_job)
        if not health["loaded"] or health["last_exit"] not in (None, 0):
            raise RuntimeError(f"Co-resident beat-ad job unhealthy after window: {health}")
        return {"beat_ad": health}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-hours", type=float, default=4.0, help="Guard deadline in hours (default 4).")
    parser.add_argument("--beat-ad-job", default=launchd.DEFAULT_BEAT_AD_JOB)
    parser.add_argument("--skip-heartbeat-check", action="store_true")
    parser.add_argument(
        "--lock-path",
        type=Path,
        default=Path.home() / "vibechecker" / "research-window.lock",
    )
    parser.add_argument(
        "--log-path",
        type=Path,
        default=Path.home() / "vibechecker" / "research-windows.jsonl",
    )
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    cmd = list(args.command)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        parser.error("Provide a command to run inside the window after --")

    adapter = M6ResearchAdapter(
        beat_ad_job=args.beat_ad_job,
        require_heartbeat=not args.skip_heartbeat_check,
    )
    outcome = run_window(
        adapter,
        cmd,
        lock_path=args.lock_path,
        log_path=args.log_path,
        max_duration_seconds=int(args.max_hours * 3600),
    )
    return outcome.returncode


if __name__ == "__main__":
    sys.exit(main())
