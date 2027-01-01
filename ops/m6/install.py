"""Run under youwenshao after installing the shared engine and inference packages."""

import argparse
import json
import os
import plistlib
import secrets
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ops.m6 import launchd  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--version", required=True, help="Exact matching web ENGINE_VERSION")
args = parser.parse_args()
home = Path.home() / "vibechecker"
home.mkdir(exist_ok=True, mode=0o700)
config = home / "service.json"
if not config.exists():
    with os.fdopen(os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(
            {"INFERENCE_HMAC_SECRET": secrets.token_urlsafe(48), "ENGINE_VERSION": args.version}, f
        )
elif json.loads(config.read_text()).get("ENGINE_VERSION") != args.version:
    raise SystemExit("Update ENGINE_VERSION in service.json to match the installed model first.")

label = launchd.INFERENCE_LABEL
domain = launchd.gui_domain()
directory = launchd.launch_agents_dir()
directory.mkdir(parents=True, exist_ok=True)
plist = directory / (label + ".plist")
spec = {
    "Label": label,
    "ProgramArguments": [
        sys.executable,
        str(Path(__file__).with_name("start.py").resolve()),
    ],
    "WorkingDirectory": str(home),
    "RunAtLoad": True,
    "KeepAlive": True,
    "StandardErrorPath": str(home / "inference.stderr"),
    "ThrottleInterval": 30,
}
target = domain + "/" + label
if launchd.is_loaded(target):
    if plist.exists() and plistlib.loads(plist.read_bytes()) == spec:
        launchd.kickstart(target)
        raise SystemExit(0)
    launchd.bootout(target)
launchd.write_plist(plist, spec)
try:
    launchd.bootstrap_with_retry(domain, plist)
except RuntimeError as exc:
    raise SystemExit(str(exc)) from exc
