import asyncio
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Event
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient
from vibechecker_inference.app import create_app
from vibechecker_inference.scheduler import Scheduler

from ops.m6 import media_worker


def test_m6_refreshes_signed_headroom_before_provider_submission(monkeypatch):
    key = "local-headroom-fixture-32-byte-key"
    settings = {
        "MEDIA_OFFPEAK_START_HOUR": "0",
        "MEDIA_OFFPEAK_END_HOUR": "8",
        "MEDIA_OFFPEAK_TIMEZONE": "UTC",
    }
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(
        media_worker,
        "private_settings",
        lambda path: {"INFERENCE_HMAC_SECRET": key} if path.name == "service.json" else settings,
    )
    monkeypatch.setattr(media_worker.signal, "signal", lambda *_: None)
    monkeypatch.setattr(media_worker, "monotonic", lambda: 1.0)
    monkeypatch.setattr(media_worker, "ZoneInfo", lambda _: UTC)
    monkeypatch.setattr(
        media_worker,
        "datetime",
        SimpleNamespace(now=lambda zone: datetime(2026, 11, 24, 7, tzinfo=zone)),
    )
    stopped = Event()
    monkeypatch.setattr(media_worker, "Event", lambda: stopped)
    scheduler = Scheduler(memory_ok=lambda: True)
    app = create_app(
        engine_factory=lambda: SimpleNamespace(backend="fixture"),
        deep_factory=lambda _: None,
        secret=key.encode(),
        version="fixture",
        scheduler=scheduler,
        heartbeat_url="",
        media_store=object(),
    )

    @contextmanager
    def worker(profile, permitted, *, submit_permitted):
        assert profile == "hosted"

        def run_one():
            assert permitted()
            active = asyncio.run(scheduler.reserve("deep"))
            try:
                assert permitted()
                assert not submit_permitted()
                assert not permitted()
            finally:
                active.release()
            assert submit_permitted()
            stopped.set()
            return "finished"

        yield SimpleNamespace(run_one=run_one)

    monkeypatch.setattr(media_worker, "configured_worker", worker)
    with TestClient(app) as client:

        @contextmanager
        def loopback(**kwargs):
            assert kwargs["base_url"] == "http://127.0.0.1:8317"
            yield client

        monkeypatch.setattr(httpx, "Client", loopback)
        media_worker.main()
    assert stopped.is_set()
