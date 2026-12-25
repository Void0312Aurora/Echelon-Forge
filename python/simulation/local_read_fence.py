"""Explicit, process-local serialization boundary for trusted read assembly.

The actual selected owner can issue one fence to its participating bindings.
It is neither a runtime identity nor a lease, and does not protect callers
which bypass those bindings or provide shared factory/thread-safety.
"""
from __future__ import annotations

from contextlib import contextmanager
from threading import Lock


class LocalReadFenceBusy(RuntimeError):
    """A competing or reentrant caller did not acquire this local fence."""


class LocalReadFence:
    """A nonblocking exclusive entry guard, not a portable capability."""

    def __init__(self) -> None:
        self._lock = Lock()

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
