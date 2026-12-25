"""Explicit, process-local serialization boundary for trusted read assembly.

The actual selected owner can issue one fence to its participating bindings.
The owner may also bound active participating local attachments. It is
not a runtime identity or a lease, and does not protect callers
which bypass those bindings or provide shared factory/thread-safety.
"""
from __future__ import annotations

from contextlib import contextmanager
from threading import Lock


class LocalReadFenceBusy(RuntimeError):
    """A competing or reentrant caller did not acquire this local fence."""


class LocalReadFenceCapacityReached(RuntimeError):
    """No further local attachment can be retained against this owner guard."""


class LocalReadFence:
    """A nonblocking entry guard and optional owner-local admission bound."""

    def __init__(self, *, active_session_limit: int | None = None) -> None:
        if active_session_limit is not None and (
            type(active_session_limit) is not int or active_session_limit <= 0
        ):
            raise ValueError("positive selected owner active-session limit required")
        self._lock = Lock()
        self._active_session_limit = active_session_limit
        self._active_sessions = 0

    def _reserve_attachment(self) -> bool:
        """Host-only slot; reserved and released under this same exact guard."""
        limit = self._active_session_limit
        if limit is None:
            return False
        if self._active_sessions >= limit:
            raise LocalReadFenceCapacityReached("selected owner active-session capacity reached")
        self._active_sessions += 1
        return True

    def _release_attachment(self) -> None:
        # Explicit retirement only. A generator context held over the
        # attachment lifetime could finalize outside this guard on GC.
        self._active_sessions -= 1

    @contextmanager
    def enter(self):
        if not self._lock.acquire(blocking=False):
            raise LocalReadFenceBusy("local read fence busy")
        try:
            yield
        finally:
            self._lock.release()

    def __reduce_ex__(self, protocol: int):
        # A copied guard could alias the same lock behind a different object,
        # breaking identity-based multi-binding acquisition and teardown.
        raise TypeError("local read fence is not transferable")
