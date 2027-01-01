"""Shared launchctl helpers for M6 LaunchAgents and co-resident beat-ad health checks."""

from __future__ import annotations

import os
import plistlib
import re
import subprocess
import time
from pathlib import Path
from typing import Any

INFERENCE_LABEL = "io.vibechecker.inference"
GUARD_LABEL = "io.vibechecker.inference-guard"
DEFAULT_BEAT_AD_JOB = "system/hk.beatad.px-backup"


def gui_domain() -> str:
    return f"gui/{os.getuid()}"


def launch_agents_dir() -> Path:
    return Path.home() / "Library" / "LaunchAgents"


def print_job(target: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["launchctl", "print", target], capture_output=True, text=True, check=False)


def is_loaded(target: str) -> bool:
    return print_job(target).returncode == 0


def beat_ad_health(label: str = DEFAULT_BEAT_AD_JOB) -> dict[str, Any]:
    status = print_job(label)
    runs = re.search(r"^\s*runs = (\d+)$", status.stdout, re.MULTILINE)
    last_exit = re.search(r"^\s*last exit code = (-?\d+)$", status.stdout, re.MULTILINE)
    return {
        "loaded": status.returncode == 0,
        "runs": int(runs[1]) if runs else None,
        "last_exit": int(last_exit[1]) if last_exit else None,
    }


def bootout(target: str, *, ignore_missing: bool = False) -> None:
    result = subprocess.run(["launchctl", "bootout", target], capture_output=True, text=True, check=False)
    if result.returncode != 0 and not ignore_missing:
        raise RuntimeError(f"launchctl bootout {target} failed: {result.stderr.strip()}")


def kickstart(target: str) -> None:
    subprocess.run(["launchctl", "kickstart", "-k", target], check=True)


def write_plist(plist_path: Path, spec: dict[str, Any]) -> None:
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    with plist_path.open("wb") as handle:
        plistlib.dump(spec, handle)


def bootstrap_with_retry(domain: str, plist_path: Path, *, attempts: int = 8, delay: float = 0.5) -> None:
    """Bootstrap a plist, retrying briefly if launchd is still releasing a prior bootout."""
    for attempt in range(attempts):
        result = subprocess.run(
            ["launchctl", "bootstrap", domain, str(plist_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            return
        if attempt == attempts - 1 or result.returncode != 5:
            raise RuntimeError(result.stderr.strip() or f"launchctl bootstrap failed ({result.returncode})")
        time.sleep(delay)
