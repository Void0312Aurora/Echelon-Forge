"""Caller-serialized local Host access to one explicitly prebound read service.

This adapter owns only local access lifetimes. The trusted assembly selects an
actual owner/factory before any consumer attaches. It is not an engine Host,
provider registry, authorization boundary, lease or concurrent access guard.
"""
from __future__ import annotations

from contextlib import ExitStack
from typing import Callable, Generic, TypeVar

from python.runtime_contracts.consumer_capabilities import (
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
)
from python.runtime_contracts.consumer_host import (
    ConsumerRefusal,
    ConsumerRefusalReason,
    ConsumerServiceSelection,
    SelectedReadService,
    SelectedReadSession,
)


_ReadingT = TypeVar("_ReadingT")


class _SessionReadAccess(Generic[_ReadingT]):
    """Revocable local route; never exposes the actual provider object."""

    def __init__(self, session: _EmbeddedReadSession[_ReadingT]) -> None:
        self._session = session

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return self._session._selection.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return self._session._selection.contract_ref

    @property
    def contract_version(self) -> str:
        return self._session._selection.contract_version

    @property
    def closed(self) -> bool:
        return self._session.closed

    def read(self) -> _ReadingT:
        return self._session._read()

    def close(self) -> None:
        # One selected service per session. Releasing it closes this local
        # session as well; no hidden re-opening from a retained session.
        self._session.close()


class _EmbeddedReadSession(Generic[_ReadingT]):
    """A single selected, synchronous local read, owned by its assembled Host."""

    def __init__(
        self,
        selection: ConsumerServiceSelection,
        provider: SelectedReadService[_ReadingT],
        release: Callable[[_EmbeddedReadSession[_ReadingT]], None],
    ) -> None:
        self._selection = selection
        self._provider: SelectedReadService[_ReadingT] | None = provider
        self._release: Callable[[_EmbeddedReadSession[_ReadingT]], None] | None = release
        self._route: _SessionReadAccess[_ReadingT] | None = _SessionReadAccess(self)

    @property
    def closed(self) -> bool:
        return self._provider is None

    def service(
        self, family: ConsumerCapabilityFamily, *, contract_ref: str, contract_version: str,
    ) -> SelectedReadService[_ReadingT]:
        route = self._route
        if route is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        if not self._selection.matches(
            family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        return route

    def _read(self) -> _ReadingT:
        if self._provider is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        # Actual owner guard is repeated by the provider for each read. The
        # successful attach preflight does not imply retained currentness.
        return self._provider.read()

    def close(self) -> None:
        """Revoke the local route first, then release just this provider adapter."""
        provider, release = self._provider, self._release
        if provider is None:
            return
        self._provider = None
        self._release = None
        self._route = None
        try:
            provider.close()
        finally:
            if release is not None:
                release(self)


class EmbeddedReadHost(Generic[_ReadingT]):
    """One actual owner-prebound contract, not a general host/session allocator.

    `open_service` is trusted assembly, not consumer-supplied routing. It must
    produce a fresh independently closeable selected reader of that exact
    owner, without giving the Host ownership of the underlying World/runtime.
    All calls, including actual owner operations and close, must be externally
    serialized and non-reentrant. No multi-thread safety or authority implied.
    """

    def __init__(
        self, selection: ConsumerServiceSelection, open_service: Callable[[], SelectedReadService[_ReadingT]],
    ) -> None:
        if type(selection) is not ConsumerServiceSelection or not callable(open_service):
            raise TypeError("embedded read Host requires trusted owner factory and exact selection")
        self._selection = selection
        self._open_service: Callable[[], SelectedReadService[_ReadingT]] | None = open_service
        # Insertion-ordered active local sessions only; close removes its item.
        self._sessions: dict[_EmbeddedReadSession[_ReadingT], None] = {}

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def closed(self) -> bool:
        return self._open_service is None

    def attach(self, selection: ConsumerServiceSelection) -> SelectedReadSession[_ReadingT]:
        factory = self._open_service
        if factory is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        if type(selection) is not ConsumerServiceSelection or selection != self._selection:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        provider = factory()
        if any(session._provider is provider for session in self._sessions):
            # Do not close a duplicate returned by broken owner assembly:
            # it is already the active provider of another session.
            raise RuntimeError("embedded read owner factory reused an active reader")
        try:
            if (
                not isinstance(provider, SelectedReadService)
                or provider.closed is not False
                or provider.deployment_mode is not ConsumerDeploymentMode.EMBEDDED
                or not self._selection.matches(
                    provider.family, contract_ref=provider.contract_ref,
                    contract_version=provider.contract_version,
                )
            ):
                raise RuntimeError("embedded read owner factory returned an incompatible reader")
            # This actual synchronous owner read verifies the selected source
            # and optional completion at attach time. No value is exposed by
            # attach, and it creates no request/result ID, lease or permission.
            provider.read()
            if provider.closed or self.closed:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            session = _EmbeddedReadSession(self._selection, provider, self._release)
            self._sessions[session] = None
        except BaseException as failure:
            # Preserve owner refusal or unexpected primary failure, including
            # cleanup failure if the trusted adapter violates its contract.
            try:
                provider.close()
            except BaseException as cleanup_failure:
                raise failure from cleanup_failure
            raise
        return session

    def _release(self, session: _EmbeddedReadSession[_ReadingT]) -> None:
        self._sessions.pop(session, None)

    def close(self) -> None:
        """Close all local routes, never implicitly shut down an owner runtime."""
        if self.closed:
            return
        self._open_service = None
        # ExitStack drains all callbacks and propagates a cleanup failure
        # with its exception context. Register in reverse to close in attach
        # order. The local route revokes before each fallible provider close.
        with ExitStack() as cleanup:
            for session in reversed(tuple(self._sessions)):
                cleanup.callback(session.close)
