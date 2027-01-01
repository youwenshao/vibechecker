"""RTX 5090 GPU window controller: pauses only beat-ad-beta-backup-1 with a systemd dead-man timer."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ops.windows import DEFAULT_MAX_DURATION_SECONDS, iso_now, run_window  # noqa: E402

ALLOWED_CONTAINER = "beat-ad-beta-backup-1"


def build_systemd_guard_command(unit_name: str, delay_seconds: int, container: str = ALLOWED_CONTAINER) -> list[str]:
    if container != ALLOWED_CONTAINER:
        raise ValueError(f"RTX GPU windows may pause only {ALLOWED_CONTAINER!r}, got {container!r}")
    return [
        "systemd-run",
        "--user",
        f"--unit={unit_name}",
        f"--on-active={max(60, int(delay_seconds))}s",
        "docker",
        "unpause",
        container,
    ]


class RTXGPUAdapter:
    name = "rtx-gpu-window"

    def __init__(
        self,
        *,
        container: str = ALLOWED_CONTAINER,
        runner=subprocess.run,
        use_systemd_guard: bool = True,
    ) -> None:
        if container != ALLOWED_CONTAINER:
            raise ValueError(
                f"RTX GPU windows may pause only {ALLOWED_CONTAINER!r}; refusing {container!r}"
            )
        self.container = container
        self.runner = runner
        self.use_systemd_guard = use_systemd_guard
        self.backup_events: list[str] = []

    def _inspect(self) -> tuple[bool, bool]:
        res = self.runner(
            ["docker", "inspect", "-f", "{{.State.Running}} {{.State.Paused}}", self.container],
            capture_output=True,
            text=True,
            check=True,
        )
        parts = res.stdout.strip().split()
        if len(parts) != 2:
            raise RuntimeError(f"Unexpected docker inspect output: {res.stdout!r}")
        return parts[0].lower() == "true", parts[1].lower() == "true"

    def _record_event(self, phase: str, running: bool, paused: bool) -> str:
        line = f"{iso_now()} {phase} {str(running).lower()} {str(paused).lower()}"
        self.backup_events.append(line)
        return line

    def preflight(self) -> dict[str, Any]:
        running, paused = self._inspect()
        event = self._record_event("before", running, paused)
        if not running or paused:
            raise RuntimeError(
                f"Expected {self.container} running and unpaused before GPU window; got {event}"
            )
        return {"container": self.container, "running": running, "paused": paused, "event": event}

    def arm_guard(self, max_duration_seconds: int) -> str | None:
        if not self.use_systemd_guard:
            return None
        unit = f"vibechecker-unpause-{uuid.uuid4().hex[:8]}"
        cmd = build_systemd_guard_command(unit, max_duration_seconds + 60, self.container)
        res = self.runner(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"Failed to arm systemd-run dead-man timer: {res.stderr.strip()}")
        return unit

    def suspend(self) -> dict[str, Any]:
        self.runner(["docker", "pause", self.container], capture_output=True, text=True, check=True)
        running, paused = self._inspect()
        event = self._record_event("paused", running, paused)
        if not (running and paused):
            raise RuntimeError(f"Container {self.container} did not enter paused state: {event}")
        return {"container": self.container, "running": running, "paused": paused, "event": event}

    def restore(self) -> dict[str, Any]:
        self.runner(["docker", "unpause", self.container], capture_output=True, text=True, check=True)
        running, paused = self._inspect()
        event = self._record_event("restored", running, paused)
        if not running or paused:
            raise RuntimeError(
                f"Container {self.container} failed running/unpaused verification: {event}"
            )
        return {"container": self.container, "running": running, "paused": paused, "event": event}

    def disarm_guard(self, guard_handle: Any) -> None:
        if not guard_handle:
            return
        self.runner(
            ["systemctl", "--user", "stop", f"{guard_handle}.timer"],
            capture_output=True,
            text=True,
            check=False,
        )

    def postflight(self) -> dict[str, Any]:
        running, paused = self._inspect()
        if not running or paused:
            raise RuntimeError(
                f"Postflight failed: {self.container} running={running}, paused={paused}"
            )
        return {"container": self.container, "running": running, "paused": paused}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-hours", type=float, default=4.0, help="Guard deadline in hours (default 4).")
    parser.add_argument("--no-systemd-guard", action="store_true")
    parser.add_argument("--events-out", type=Path, default=None, help="Optional JSON receipt of backup_events.")
    parser.add_argument(
        "--lock-path",
        type=Path,
        default=Path.home() / ".vibechecker" / "rtx-gpu-window.lock",
    )
    parser.add_argument(
        "--log-path",
        type=Path,
        default=Path.home() / ".vibechecker" / "rtx-gpu-windows.jsonl",
    )
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    cmd = list(args.command)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        parser.error("Provide a command to run inside the GPU window after --")

    adapter = RTXGPUAdapter(use_systemd_guard=not args.no_systemd_guard)
    outcome = run_window(
        adapter,
        cmd,
        lock_path=args.lock_path,
        log_path=args.log_path,
        max_duration_seconds=int(args.max_hours * 3600),
    )
    if args.events_out is not None:
        args.events_out.parent.mkdir(parents=True, exist_ok=True)
        args.events_out.write_text(
            json.dumps(
                {
                    "backup_container": ALLOWED_CONTAINER,
                    "backup_events": adapter.backup_events,
                    "returncode": outcome.returncode,
                    "duration_seconds": outcome.duration_seconds,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return outcome.returncode


if __name__ == "__main__":
    sys.exit(main())
