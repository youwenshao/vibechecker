"""Run the opt-in M6 queue worker using its own private configuration."""

import json
import os
import signal
import stat
from datetime import datetime
from pathlib import Path
from threading import Event
from time import monotonic
from zoneinfo import ZoneInfo

import httpx
from vibechecker_inference.auth import MEDIA_HEADROOM_PATH, signed_headers
from vibechecker_media.worker import WorkerConfiguration, configured_worker


def private_settings(path: Path) -> dict:
    if path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise ValueError
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    stopping = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopping.set())
    home = Path.home() / "vibechecker"
    try:
        inference = private_settings(home / "service.json")
        worker_settings = private_settings(home / "media-service.json")
        secret = inference["INFERENCE_HMAC_SECRET"].encode()
        start = int(worker_settings["MEDIA_OFFPEAK_START_HOUR"])
        end = int(worker_settings["MEDIA_OFFPEAK_END_HOUR"])
        zone = ZoneInfo(worker_settings["MEDIA_OFFPEAK_TIMEZONE"])
        if not 0 <= start < 24 or not 0 <= end < 24 or start == end:
            raise ValueError
        os.environ.update(worker_settings)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise SystemExit("Media worker configuration unavailable") from None

    with httpx.Client(base_url="http://127.0.0.1:8317", timeout=1, trust_env=False) as inference:
        checked_at, room = float("-inf"), False

        def permitted(*, refresh=False):
            nonlocal checked_at, room
            hour = datetime.now(zone).hour
            if stopping.is_set() or (hour - start) % 24 >= (end - start) % 24:
                return False
            if refresh or monotonic() - checked_at >= 0.25:
                headers = signed_headers(secret, "GET", MEDIA_HEADROOM_PATH, b"")
                try:
                    room = inference.get(MEDIA_HEADROOM_PATH, headers=headers).status_code == 204
                except httpx.HTTPError:
                    room = False
                checked_at = monotonic()
            return room

        try:
            with configured_worker(
                "hosted", permitted, submit_permitted=lambda: permitted(refresh=True)
            ) as worker:
                while not stopping.is_set():
                    result = worker.run_one()
                    if result != "finished":
                        stopping.wait(5)
        except WorkerConfiguration:
            raise SystemExit("Media worker configuration unavailable") from None


if __name__ == "__main__":
    main()
