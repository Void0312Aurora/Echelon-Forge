"""Connected client lifetimes and the trusted in-process transport adapter.

The embedded adapter connects only to an explicitly supplied Host access
endpoint. Optional selection discovery reports only that endpoint's exact
prebound routes. It performs no host search, owner construction, authorization,
wire encoding or operation management. Remote transport remains held; the offline
client is separate and never falls back to either mode.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from threading import Lock
from typing import Generic, Protocol, TypeVar

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerHostAccess,
    ConsumerHostSelectionAccess,
    ConsumerRefusal,
    ConsumerRefusalReason,
    ConsumerServiceSelection,
    ConsumerSession,
    LocalOwnerScopeSelectionAccess,
    LocalOwnerServiceSelection,
)


_AttachT = TypeVar("_AttachT", contravariant=True)
_EndpointT = TypeVar("_EndpointT", contravariant=True)


class ConsumerConnection(Protocol[_AttachT]):
    """Client connection lifetime, separate from the admitted host session."""

    @property
    def host(self) -> ConsumerHostAccess[_AttachT]: ...

    def close(self) -> None:
        """Release a connection, not implicitly destroy the host/world."""
        ...


class ConsumerTransport(Protocol[_EndpointT, _AttachT]):
    """Connected transport contract; connection is never an access grant."""

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode: ...

    def connect(self, endpoint: _EndpointT) -> ConsumerConnection[_AttachT]: ...


_EmbeddedAttachT = TypeVar("_EmbeddedAttachT")


class _ConnectionHostAccess(Generic[_EmbeddedAttachT]):
    """Connection-scoped attach access, not the owner-side Host lifecycle."""

    def __init__(self, endpoint: ConsumerHostAccess[_EmbeddedAttachT]) -> None:
        self._endpoint: ConsumerHostAccess[_EmbeddedAttachT] | None = endpoint
        self._sessions: list[ConsumerSession] = []
        self._operation_lock = Lock()

    @contextmanager
    def _fence(self):
        if not self._operation_lock.acquire(blocking=False):
            raise ConsumerRefusal(
                ConsumerRefusalReason.LOCAL_ACCESS_BUSY, "concurrent or reentrant local connection access",
            )
        try:
            yield
        finally:
            self._operation_lock.release()

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    def attach(self, selection: _EmbeddedAttachT) -> ConsumerSession:
        with self._fence():
            if self._endpoint is None:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            # The actual Host owns the scope checks, admission and access lifetime.
            # The connection tracks only the sessions it successfully attached.
            self._sessions = [session for session in self._sessions if not session.closed]
            session = self._endpoint.attach(selection)
            self._sessions.append(session)
            return session

    def available_selections(self) -> tuple[ConsumerServiceSelection, ...]:
        with self._fence():
            if self._endpoint is None:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            if not isinstance(self._endpoint, ConsumerHostSelectionAccess):
                raise ConsumerRefusal(ConsumerRefusalReason.UNIMPLEMENTED, "endpoint selection discovery")
            offers = self._endpoint.available_selections()
            if (type(offers) is not tuple
                or any(type(offer) is not ConsumerServiceSelection for offer in offers)
                or len(set(offers)) != len(offers)
            ):
                raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, "invalid selection offers")
            return offers

    def available_scoped_selections(self) -> tuple[LocalOwnerServiceSelection, ...]:
        with self._fence():
            if self._endpoint is None:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            if not isinstance(self._endpoint, LocalOwnerScopeSelectionAccess):
                raise ConsumerRefusal(ConsumerRefusalReason.UNIMPLEMENTED, "endpoint scoped selection discovery")
            offers = self._endpoint.available_scoped_selections()
            if (type(offers) is not tuple
                or any(type(offer) is not LocalOwnerServiceSelection for offer in offers)
                or len(set(offers)) != len(offers)
                or len({offer.scope.host_incarnation for offer in offers}) > 1
            ):
                raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, "invalid scoped selection offers")
            return offers

    def _release(self) -> None:
        with self._fence():
            # Invalidate saved attach access before fallible teardown. A
            # conflicting Host call is not a completed close, so keep its
            # outstanding sessions for explicit subsequent close retry.
            self._endpoint = None
            sessions, self._sessions = self._sessions, []
            with ExitStack() as cleanup:
                for session in sessions:
                    cleanup.callback(self._close_session, session)

    def _close_session(self, session: ConsumerSession) -> None:
        try:
            session.close()
        except ConsumerRefusal as error:
            if error.reason is ConsumerRefusalReason.LOCAL_ACCESS_BUSY:
                self._sessions.append(session)
            raise


class EmbeddedConsumerConnection(Generic[_EmbeddedAttachT]):
    """A local connection owning only the sessions opened through its access.

    The trusted assembly/caller must serialize unrelated owner access.
    Conflicting connection operations are refused, not queued. Closing the
    connection requests close of attached local sessions; the
    maintained Host revokes its local routes before fallible cleanup. This
    client cannot force revocation in a nonconforming external endpoint and
    reports cleanup errors. If the Host is busy, attach access is revoked
    and unfinished session closes are retained for explicit close retry;
    the failed close does not promise revocation of those sessions.
    It cannot stop the provider Host or destroy,
    reset or advance any World. Holding the connection is not principal
    authentication or lease admission.
    """

    def __init__(self, endpoint: ConsumerHostAccess[_EmbeddedAttachT]) -> None:
        if endpoint.deployment_mode is not ConsumerDeploymentMode.EMBEDDED:
            raise ConsumerRefusal(
                ConsumerRefusalReason.UNSUPPORTED_CONTRACT, "embedded endpoint required",
            )
        self._access = _ConnectionHostAccess(endpoint)

    @property
    def host(self) -> ConsumerHostAccess[_EmbeddedAttachT]:
        """Connection-scoped access, excluding host termination."""
        return self._access

    def available_selections(self) -> tuple[ConsumerServiceSelection, ...]:
        """Exact prebound local selections, never proof of admission or liveness."""
        return self._access.available_selections()

    def available_scoped_selections(self) -> tuple[LocalOwnerServiceSelection, ...]:
        """Exact scoped route metadata, never proof of authority or currentness."""
        return self._access.available_scoped_selections()

    def close(self) -> None:
        """Release this connection's sessions and prevent further attachment."""
        self._access._release()


class EmbeddedConsumerTransport(Generic[_EmbeddedAttachT]):
    """Direct in-process client bridge; no host search or remote fallback."""

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    def connect(
        self, endpoint: ConsumerHostAccess[_EmbeddedAttachT],
    ) -> EmbeddedConsumerConnection[_EmbeddedAttachT]:
        return EmbeddedConsumerConnection(endpoint)
