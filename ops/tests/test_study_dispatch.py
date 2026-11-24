import sys
from contextlib import nullcontext
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from vibechecker_media import study_worker


@pytest.fixture
def study_app(monkeypatch):
    pytest.importorskip("modal.types")
    monkeypatch.delenv("STUDY_MODAL_ENABLE", raising=False)
    monkeypatch.delenv("STUDY_RELEASE_REPORT", raising=False)
    entrypoint = Path(__file__).resolve().parents[2] / "modal" / "study.py"
    spec = spec_from_file_location("study_dispatch_test_app", entrypoint)
    app = module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, app)
    spec.loader.exec_module(app)
    return app


def test_dispatch_is_disabled_without_a_release_report(study_app, monkeypatch):
    queue = Mock(side_effect=AssertionError("disabled dispatch opened the queue"))
    monkeypatch.setattr(study_worker, "configured_study_queue", queue)
    assert study_app.dispatch.local() == "disabled"
    queue.assert_not_called()


@pytest.mark.parametrize(
    "visible,running,backlog,limit,starts,status",
    [
        (0, 0, 0, 2, 0, "idle"),
        (1, 0, 0, 2, 1, "dispatched"),
        (8, 0, 0, 2, 2, "dispatched"),
        (8, 1, 0, 1, 1, "dispatched"),
        (8, 2, 0, None, 0, "worker_busy"),
        (8, 1, 1, None, 0, "worker_busy"),
        (1, 0, 1, 2, 0, "worker_busy"),
        (8, 0, 1, 2, 1, "dispatched"),
    ],
)
def test_dispatch_counts_free_slots_and_waiting_inputs(
    study_app, monkeypatch, visible, running, backlog, limit, starts, status
):
    queue = Mock()
    queue.ready_count.side_effect = lambda maximum: min(visible, maximum)
    render = Mock()
    render.get_current_stats.return_value = SimpleNamespace(
        num_running_inputs=running, backlog=backlog
    )
    monkeypatch.setenv("STUDY_RELEASE_REPORT", "fixture")
    monkeypatch.setattr(study_worker, "configured_study_queue", lambda: nullcontext(queue))
    monkeypatch.setattr(study_app, "render_one", render)

    assert study_app.dispatch.local() == status
    assert render.spawn.call_count == starts
    if limit is None:
        queue.ready_count.assert_not_called()
    else:
        queue.ready_count.assert_called_once_with(limit)
