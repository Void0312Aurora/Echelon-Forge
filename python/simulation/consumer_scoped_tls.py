"""Trusted certificate-principal policy owner for exact selected resource TLS routes.

No listener, dynamic registry, bearer token, general Remote Host or arbitrary
Owner dispatch. Only separately prebound local resource scopes can be granted.
The dedicated EmbeddedReadHost is exclusively accessed through this admission
owner while it is active; unrelated owner activity must still be serialized.
"""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass, field
from math import isfinite
import socket
import ssl
from threading import RLock
from time import monotonic
from uuid import UUID

from echelon_forge_sdk.composition.identity import encode_ascii_finite_json_bytes
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_process import (
    MAX_SCOPED_HANDSHAKE_BYTES, PipeProtocolError, ScopedResourceTLSSelection,
    frame, read_frame, write_frame,
)
from echelon_forge_sdk.contracts.consumer_resources import PresentationResourceReading
from echelon_forge_sdk.contracts.consumer_tls import PinnedTLSPeer, open_verified_tls_server_socket
from python.simulation.consumer_host import EmbeddedReadHost
from python.simulation.consumer_process import _serve_selected


@dataclass(frozen=True)
class ScopedResourceGrant:
    """Trusted assembly policy, not a client-submitted credential."""

    grant_id: UUID
    principal_id: UUID
    peer: PinnedTLSPeer
    route: ScopedResourceTLSSelection
    max_read_attempts: int
    lifetime_seconds: float

    def __post_init__(self):
        if type(self.grant_id) is not UUID or type(self.principal_id) is not UUID:
            raise TypeError("exact grant and principal IDs required")
        if type(self.peer) is not PinnedTLSPeer or type(self.route) is not ScopedResourceTLSSelection:
            raise TypeError("exact verified peer and route required")
        if type(self.max_read_attempts) is not int or not 1 <= self.max_read_attempts <= 1_000_000:
            raise ValueError("finite positive read-attempt budget required")
        if type(self.lifetime_seconds) not in (int, float) or not isfinite(self.lifetime_seconds) or not 0 < self.lifetime_seconds <= 86400:
            raise ValueError("positive grant lifetime of at most one day required")


@dataclass
class _GrantState:
    policy: ScopedResourceGrant
    expires_at: float
    used: int = 0
    revoked: bool = False
    access: _AdmittedResourceRead | None = field(default=None, repr=False)


class _AdmittedResourceRead:
    def __init__(self, authority, state, reader):
        self._authority = authority
        self._state = state
        self._reader = reader

    @property
    def family(self): return self._reader.family

    @property
    def contract_ref(self): return self._reader.contract_ref

    @property
    def contract_version(self): return self._reader.contract_version

    @property
    def deployment_mode(self): return self._reader.deployment_mode

    @property
    def closed(self): return self._reader.closed

    def read(self):
        owner, state = self._authority, self._state
        with owner._lock:
            if not owner._current(state) or state.access is not self or self.closed or state.used >= state.policy.max_read_attempts:
                self.close()
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            state.used += 1  # attempts, including owner refusals; never retry
            result = self._reader.read()
            if not owner._current(state):
                self.close()
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            return result

    def close(self):
        with self._authority._lock:
            if self._state.access is self:
                # Retire the access before potentially fallible owner cleanup.
                self._state.access = None
                self._reader.close()


class ScopedResourceTLSAuthority:
    """One trusted immutable set of route grants, revoked by exact grant ID.

    The monotonic lease begins at assembly. Read budget is cumulative across
    reattachments; at most one active connection per grant. Host calls and
    revocation are serialized, not cancellable or real-time. Once an accepted
    read returns to transport, its detached bytes cannot be revoked in flight.
    """

    def __init__(self, host: EmbeddedReadHost[PresentationResourceReading], *, grants: tuple[ScopedResourceGrant, ...]):
        if type(host) is not EmbeddedReadHost or host.closed:
            raise ValueError("active dedicated actual EmbeddedReadHost required")
        if type(grants) is not tuple or not 1 <= len(grants) <= 1024:
            raise ValueError("explicit bounded grant set required")
        self._host = host
        self._lock = RLock()
        self._closed = False
        self._states: dict[UUID, _GrantState] = {}
        self._routes: dict[tuple[PinnedTLSPeer, bytes], _GrantState] = {}
        principal_by_peer: dict[PinnedTLSPeer, UUID] = {}
        peer_by_principal: dict[UUID, PinnedTLSPeer] = {}
        selected = host.available_scoped_selections()
        now = monotonic()
        for grant in grants:
            if type(grant) is not ScopedResourceGrant or grant.route.scope not in selected:
                raise ValueError("grant requires existing exact local owner scope")
            if grant.grant_id in self._states:
                raise ValueError("duplicate grant ID")
            if (principal_by_peer.setdefault(grant.peer, grant.principal_id) != grant.principal_id
                    or peer_by_principal.setdefault(grant.principal_id, grant.peer) != grant.peer):
                raise ValueError("ambiguous certificate-principal mapping")
            key = (grant.peer, encode_ascii_finite_json_bytes(grant.route.to_payload()))
            if key in self._routes:
                raise ValueError("duplicate exact peer route")
            state = _GrantState(grant, now + grant.lifetime_seconds)
            self._states[grant.grant_id] = state
            self._routes[key] = state

    def _current(self, state):
        return not self._closed and not state.revoked and monotonic() < state.expires_at

    def _admit(self, peer: PinnedTLSPeer, body: dict):
        with self._lock:
            state = self._routes.get((peer, encode_ascii_finite_json_bytes(body)))
            if state is None or not self._current(state) or state.access is not None or state.used >= state.policy.max_read_attempts:
                raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED)
            route = state.policy.route
            try:
                session = self._host.attach(route.scope)
                try:
                    service = session.service(route.offer.service.family,
                                              contract_ref=route.offer.service.contract_ref,
                                              contract_version=route.offer.service.contract_version)
                except BaseException:
                    session.close()
                    raise
            except ConsumerRefusal:
                raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED) from None
            access = _AdmittedResourceRead(self, state, service)
            state.access = access
            # Do not admit a factory taking longer than the remaining lease.
            if not self._current(state):
                access.close()
                raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED)
            return route, access

    def revoke(self, grant_id: UUID) -> None:
        """Permanently revoke this grant; no implicit replacement or refill."""
        if type(grant_id) is not UUID:
            raise TypeError("exact grant ID required")
        with self._lock:
            state = self._states[grant_id]
            state.revoked = True
            if state.access is not None:
                state.access.close()

    def close(self) -> None:
        """Revoke all grants and close only their selected readers, not Host."""
        with self._lock, ExitStack() as cleanup:
            self._closed = True
            for state in self._states.values():
                if state.access is not None:
                    cleanup.callback(state.access.close)

    def serve(self, sock: socket.socket, *, context: ssl.SSLContext) -> None:
        """Accept one explicit scope selection from a verified peer.

        All invalid/missing/revoked grant requests receive the same initial
        refusal, without disclosure of configured principals or route inventory.
        """
        wrapped, peer = open_verified_tls_server_socket(sock, context)
        with wrapped, wrapped.makefile("rb") as incoming, wrapped.makefile("wb") as outgoing:
            request = read_frame(incoming, MAX_SCOPED_HANDSHAKE_BYTES)
            if request["sequence"] != 0 or request["kind"] != "select_scoped":
                raise PipeProtocolError("scoped exact initial selection required")
            try:
                route, access = self._admit(peer, request["body"])
            except ConsumerRefusal:
                # This fixed refusal fits the minimum supported frame budget.
                write_frame(outgoing, frame(0, "refused", {"reason": ConsumerRefusalReason.OWNER_REFUSED.value}), 512)
                return
            try:
                _serve_selected(incoming, outgoing, route.offer, route.resource,
                                access, route.to_payload(), terminal_closed_refusal=True)
            finally:
                access.close()
