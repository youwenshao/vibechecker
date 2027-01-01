"""Shared research/GPU host window controller: host lock, duration guard, restore and JSONL logs."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

DEFAULT_MAX_DURATION_SECONDS = 4 * 3600


class WindowLockError(RuntimeError):
    """Raised when another window or Phase 1.2 job already holds the host lock."""


class WindowRestoreError(RuntimeError):
    """Raised when restoring the suspended host service/container fails."""


class WindowAdapter(Protocol):
    name: str

    def preflight(self) -> dict[str, Any]: ...

    def arm_guard(self, max_duration_seconds: int) -> Any: ...

    def suspend(self) -> dict[str, Any]: ...

    def restore(self) -> dict[str, Any]: ...

    def disarm_guard(self, guard_handle: Any) -> None: ...

    def postflight(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class WindowOutcome:
    returncode: int
    timed_out: bool
    duration_seconds: float
    restored: bool
    events: tuple[dict[str, Any], ...]


def iso_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@contextmanager
def acquire_host_lock(lock_path: Path):
    """Acquire a non-blocking exclusive host lock (flock on POSIX, msvcrt on Windows)."""
    path = Path(lock_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            if path.stat().st_size == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise WindowLockError(f"Host window lock already held: {path}") from exc
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise WindowLockError(f"Host window lock already held: {path}") from exc
        yield handle
    finally:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        handle.close()


def _append_log(log_path: Path, event: dict[str, Any]) -> None:
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, sort_keys=True) + "\n")


def _run_subprocess_guarded(
    command: Sequence[str],
    *,
    max_duration_seconds: float,
) -> tuple[int, bool]:
    proc = subprocess.Popen(list(command))
    timed_out = False
    signalled = False

    def _on_signal(signum, _frame):
        nonlocal signalled
        signalled = True
        if proc.poll() is None:
            proc.terminate()

    prev_int = signal.getsignal(signal.SIGINT)
    prev_term = signal.getsignal(signal.SIGTERM) if hasattr(signal, "SIGTERM") else None
    try:
        signal.signal(signal.SIGINT, _on_signal)
        if prev_term is not None:
            signal.signal(signal.SIGTERM, _on_signal)
        try:
            rc = proc.wait(timeout=max_duration_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
            rc = 124
        if signalled and rc == 0:
            rc = 130
        return int(rc), timed_out
    finally:
        signal.signal(signal.SIGINT, prev_int)
        if prev_term is not None:
            signal.signal(signal.SIGTERM, prev_term)


def run_window(
    adapter: WindowAdapter,
    job: Sequence[str] | Callable[[], int],
    *,
    lock_path: Path,
    log_path: Path,
    max_duration_seconds: int = DEFAULT_MAX_DURATION_SECONDS,
) -> WindowOutcome:
    """Execute ``job`` inside a locked, duration-guarded host window with guaranteed restore.

    Logs timestamps, event names, numeric fields and exit codes only — never raw text.
    """
    if max_duration_seconds <= 0:
        raise ValueError("max_duration_seconds must be positive")

    events: list[dict[str, Any]] = []

    def _emit(event_type: str, **fields: Any) -> None:
        rec = {"ts": iso_now(), "adapter": adapter.name, "event": event_type, **fields}
        events.append(rec)
        _append_log(log_path, rec)

    with acquire_host_lock(lock_path):
        started = time.monotonic()
        _emit("preflight_start", max_duration_seconds=int(max_duration_seconds))
        pre = adapter.preflight()
        _emit("preflight_ok", details=pre)

        guard_handle = adapter.arm_guard(max_duration_seconds)
        _emit("guard_armed")

        suspended = False
        restored = False
        returncode = 1
        timed_out = False
        restore_error: Exception | None = None

        try:
            sus = adapter.suspend()
            suspended = True
            _emit("suspended", details=sus)

            if callable(job):
                try:
                    returncode = int(job())
                except BaseException as exc:
                    _emit("job_exception", error_type=type(exc).__name__)
                    returncode = 1
                    raise
            else:
                returncode, timed_out = _run_subprocess_guarded(
                    job, max_duration_seconds=float(max_duration_seconds)
                )
                if timed_out:
                    _emit("job_timeout", returncode=returncode)
                else:
                    _emit("job_finished", returncode=returncode)
        finally:
            if suspended:
                try:
                    rest = adapter.restore()
                    restored = True
                    _emit("restored", details=rest)
                except Exception as exc:
                    restore_error = exc
                    _emit("restore_failed", error_type=type(exc).__name__)
            if restored or not suspended:
                # Only disarm the dead-man guard once the host service is confirmed back up.
                try:
                    adapter.disarm_guard(guard_handle)
                    _emit("guard_disarmed")
                except Exception as exc:
                    _emit("guard_disarm_failed", error_type=type(exc).__name__)

        if restore_error is not None:
            raise WindowRestoreError(
                f"Failed to restore {adapter.name}; dead-man guard left armed"
            ) from restore_error

        post = adapter.postflight()
        elapsed = round(time.monotonic() - started, 3)
        _emit("postflight_ok", details=post, duration_seconds=elapsed, returncode=returncode)

        return WindowOutcome(
            returncode=returncode,
            timed_out=timed_out,
            duration_seconds=elapsed,
            restored=restored,
            events=tuple(events),
        )
