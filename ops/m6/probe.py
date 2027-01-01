"""Signed local health probe for launchd, deployment rehearsals and M6 research windows."""

import argparse
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from vibechecker_inference.auth import signed_headers


def probe_health(
    *,
    service_json: Path | None = None,
    wait_seconds: float = 0.0,
    require_heartbeat: bool = False,
    max_heartbeat_age: float = 120.0,
    expected_backend: str = "mlx-metal",
) -> dict:
    config_path = service_json or (Path.home() / "vibechecker/service.json")
    settings = json.loads(config_path.read_text(encoding="utf-8"))
    path = "/v1/health"
    deadline = time.monotonic() + max(0.0, wait_seconds)
    while True:
        headers = signed_headers(settings["INFERENCE_HMAC_SECRET"].encode(), "GET", path, b"")
        try:
            with urllib.request.urlopen(
                urllib.request.Request("http://127.0.0.1:8317" + path, headers=headers), timeout=10
            ) as r:
                health = json.load(r)
            if (
                health.get("engineVersion") != settings["ENGINE_VERSION"]
                or health.get("backend") != expected_backend
            ):
                raise SystemExit("Unexpected engine version or backend")
            age = health.get("heartbeatAgeSeconds")
            if require_heartbeat and (age is None or float(age) > max_heartbeat_age):
                if time.monotonic() >= deadline:
                    raise SystemExit(
                        f"Heartbeat not confirmed fresh (heartbeatAgeSeconds={age!r})"
                    )
                time.sleep(1)
                continue
            return health
        except urllib.error.URLError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wait", action="store_true", help="Retry up to 90s until healthy.")
    parser.add_argument(
        "--require-heartbeat",
        action="store_true",
        help="Also wait until heartbeatAgeSeconds is fresh (<= 120s).",
    )
    parser.add_argument("--max-heartbeat-age", type=float, default=120.0)
    args = parser.parse_args(argv)
    health = probe_health(
        wait_seconds=90.0 if args.wait else 0.0,
        require_heartbeat=args.require_heartbeat,
        max_heartbeat_age=args.max_heartbeat_age,
    )
    print(json.dumps(health))


if __name__ == "__main__":
    main()
