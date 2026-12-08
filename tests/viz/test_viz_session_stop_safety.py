"""Thread-safety contract for VizSession stop/reload under the threading
async model: stop is a signal the worker honors; the worker owns cleanup."""

from __future__ import annotations

import time
from argparse import Namespace
from types import SimpleNamespace

from examples.viz.runtime.viz_session import VizSession


def _make_session() -> VizSession:
    socketio = SimpleNamespace(
        emit=lambda *args, **kwargs: None,
        sleep=time.sleep,
        start_background_task=lambda fn, *a, **k: None,
    )
    args = Namespace(scenario="", model=None, train_config=None, fixed_action=None)
    return VizSession(args, socketio)


def test_stop_before_start_is_not_lost() -> None:
    # A stop arriving before the worker starts must persist: the run loop no
    # longer resets the stop flag at startup, so the worker exits promptly.
    session = _make_session()
    session.stop()
    assert session.stop_requested is True


def test_stop_leaves_env_cleanup_to_worker() -> None:
    # stop() must not close/clear the env from the request thread while the
    # worker may be mid-step; the worker's finally block owns cleanup.
    session = _make_session()
    sentinel = object()
    session.env = sentinel
    session.stop()
    assert session.env is sentinel


def test_worker_finally_releases_resources() -> None:
    # run_loop releases resources in its finally block even when the inner
    # loop raises immediately.
    session = _make_session()

    released = []
    session._release_runtime_resources = lambda: released.append(True)  # type: ignore[method-assign]

    def _boom() -> None:
        raise RuntimeError("startup failure")

    session._run_loop_inner = _boom  # type: ignore[method-assign]
    session.run_loop()
    assert released == [True]
    assert session.ready is False


def test_status_payload_reflects_stop_event() -> None:
    session = _make_session()
    assert session.status_payload()["stopped"] is False
    session.stop()
    assert session.status_payload()["stopped"] is True


def test_startup_honors_stop_checkpoints() -> None:
    # Startup (env build, model load) is slow; a pending stop must make the
    # worker return at the next checkpoint instead of finishing startup.
    session = _make_session()
    session.stop()
    session.run_loop()  # returns via the first checkpoint, well before env build
    assert session.env is None
    assert session.ready is False


def test_lingering_workers_block_replacement_even_without_session_ref() -> None:
    # stop_current() clears self.session while its worker may still drain;
    # the next load must gate on lingering tasks, not on the session ref.
    import time as _time
    from types import SimpleNamespace

    from examples.viz.app.session_manager import SessionManager

    socketio = SimpleNamespace(
        emit=lambda *a, **k: None,
        sleep=_time.sleep,
        start_background_task=lambda fn, *a, **k: None,
    )
    manager = SessionManager(socketio, default_args=None)
    lingering = SimpleNamespace(is_alive=lambda: True)
    manager._tasks = [lingering]
    manager.session = None  # as stop_current leaves it on timeout
    # Skip the real 15s drain wait; the lingering task stays alive anyway.
    manager._drain_tasks = lambda **kwargs: None  # type: ignore[method-assign]

    import pytest as _pytest

    with _pytest.raises(RuntimeError, match="has not terminated"):
        manager._load_session_locked("scenarios/does_not_matter.json")
