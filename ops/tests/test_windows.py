"""Tests for ops/windows.py core and M6 / RTX window adapters."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ops.m6.research_window import build_guard_plist_spec
from ops.rtx.gpu_window import ALLOWED_CONTAINER, RTXGPUAdapter, build_systemd_guard_command
from ops.windows import WindowLockError, WindowRestoreError, acquire_host_lock, run_window


class FakeAdapter:
    name = "fake-host"

    def __init__(self, *, fail_restore: bool = False):
        self.calls: list[str] = []
        self.fail_restore = fail_restore
        self.guard_armed = False

    def preflight(self):
        self.calls.append("preflight")
        return {"ok": True}

    def arm_guard(self, max_duration_seconds: int):
        self.calls.append(f"arm_guard:{max_duration_seconds}")
        self.guard_armed = True
        return "guard-token"

    def suspend(self):
        self.calls.append("suspend")
        return {"suspended": True}

    def restore(self):
        self.calls.append("restore")
        if self.fail_restore:
            raise RuntimeError("boom on restore")
        return {"restored": True}

    def disarm_guard(self, guard_handle):
        self.calls.append(f"disarm_guard:{guard_handle}")
        self.guard_armed = False

    def postflight(self):
        self.calls.append("postflight")
        return {"ok": True}


def test_window_normal_lifecycle_and_log_format(tmp_path):
    adapter = FakeAdapter()
    log = tmp_path / "windows.jsonl"
    outcome = run_window(
        adapter,
        [sys.executable, "-c", "print('hello')"],
        lock_path=tmp_path / "host.lock",
        log_path=log,
        max_duration_seconds=30,
    )
    assert outcome.returncode == 0
    assert outcome.timed_out is False
    assert outcome.restored is True
    assert adapter.calls == [
        "preflight",
        "arm_guard:30",
        "suspend",
        "restore",
        "disarm_guard:guard-token",
        "postflight",
    ]
    assert adapter.guard_armed is False
    lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [e["event"] for e in lines] == [
        "preflight_start",
        "preflight_ok",
        "guard_armed",
        "suspended",
        "job_finished",
        "restored",
        "guard_disarmed",
        "postflight_ok",
    ]


def test_window_restores_on_job_crash(tmp_path):
    adapter = FakeAdapter()
    outcome = run_window(
        adapter,
        [sys.executable, "-c", "import sys; sys.exit(7)"],
        lock_path=tmp_path / "host.lock",
        log_path=tmp_path / "windows.jsonl",
        max_duration_seconds=30,
    )
    assert outcome.returncode == 7
    assert outcome.restored is True
    assert "restore" in adapter.calls
    assert "disarm_guard:guard-token" in adapter.calls


def test_window_enforces_timeout_and_restores(tmp_path):
    adapter = FakeAdapter()
    outcome = run_window(
        adapter,
        [sys.executable, "-c", "import time; time.sleep(30)"],
        lock_path=tmp_path / "host.lock",
        log_path=tmp_path / "windows.jsonl",
        max_duration_seconds=1,
    )
    assert outcome.timed_out is True
    assert outcome.returncode == 124
    assert outcome.restored is True
    assert "restore" in adapter.calls
    assert "disarm_guard:guard-token" in adapter.calls


def test_window_failed_restore_keeps_guard_armed(tmp_path):
    adapter = FakeAdapter(fail_restore=True)
    with pytest.raises(WindowRestoreError, match="dead-man guard left armed"):
        run_window(
            adapter,
            [sys.executable, "-c", "pass"],
            lock_path=tmp_path / "host.lock",
            log_path=tmp_path / "windows.jsonl",
            max_duration_seconds=30,
        )
    assert adapter.guard_armed is True
    assert "disarm_guard:guard-token" not in adapter.calls


def test_window_lock_prevents_concurrent_runs(tmp_path):
    lock_path = tmp_path / "host.lock"
    with acquire_host_lock(lock_path):
        with pytest.raises(WindowLockError):
            run_window(
                FakeAdapter(),
                [sys.executable, "-c", "pass"],
                lock_path=lock_path,
                log_path=tmp_path / "windows.jsonl",
            )


def test_m6_and_rtx_dead_man_guards_and_rtx_container_rule(tmp_path):
    plist = build_guard_plist_spec(
        domain="gui/501",
        inference_plist=Path("/Users/test/Library/LaunchAgents/io.vibechecker.inference.plist"),
        delay_seconds=14460,
    )
    assert plist["StartInterval"] == 14460
    assert plist["RunAtLoad"] is False
    assert "launchctl bootstrap gui/501" in plist["ProgramArguments"][2]
    assert "io.vibechecker.inference-guard" in plist["ProgramArguments"][2]

    # RTX rejects any container other than beat-ad-beta-backup-1
    with pytest.raises(ValueError, match=ALLOWED_CONTAINER):
        RTXGPUAdapter(container="some-other-container")
    with pytest.raises(ValueError, match=ALLOWED_CONTAINER):
        build_systemd_guard_command("unit", 120, container="some-other-container")

    # Simulate RTX pause/unpause sequence and verify exact Phase 1.1 backup_events format
    state = {"running": True, "paused": False}
    seen_cmds: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        seen_cmds.append(list(cmd))
        if cmd[:2] == ["docker", "inspect"]:
            out = f"{str(state['running']).lower()} {str(state['paused']).lower()}\n"
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
        if cmd[:2] == ["docker", "pause"]:
            assert cmd[2] == ALLOWED_CONTAINER
            state["paused"] = True
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd[:2] == ["docker", "unpause"]:
            assert cmd[2] == ALLOWED_CONTAINER
            state["paused"] = False
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    adapter = RTXGPUAdapter(runner=fake_run, use_systemd_guard=True)
    outcome = run_window(
        adapter,
        [sys.executable, "-c", "pass"],
        lock_path=tmp_path / "rtx.lock",
        log_path=tmp_path / "rtx.jsonl",
        max_duration_seconds=60,
    )
    assert outcome.returncode == 0
    assert state == {"running": True, "paused": False}
    assert len(adapter.backup_events) == 3
    assert adapter.backup_events[0].endswith(" before true false")
    assert adapter.backup_events[1].endswith(" paused true true")
    assert adapter.backup_events[2].endswith(" restored true false")
    assert any(cmd[0] == "systemd-run" and ALLOWED_CONTAINER in cmd for cmd in seen_cmds)
    assert any(cmd[:3] == ["systemctl", "--user", "stop"] for cmd in seen_cmds)
