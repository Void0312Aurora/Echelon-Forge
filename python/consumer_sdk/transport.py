"""Proposed connected-client boundary; no transport implementation is supplied.

Endpoint and attach selectors remain owner-reviewed types. These structural
interfaces deliberately define neither serialized payloads nor a concrete
transport, credential, session token or operation result. The offline client
is not a connection and never falls back to one.
"""

from __future__ import annotations

from typing import Protocol, TypeVar

from python.runtime_contracts.consumer_capabilities import ConsumerDeploymentMode
from python.runtime_contracts.consumer_host import ConsumerHost


_AttachT = TypeVar("_AttachT", contravariant=True)
_EndpointT = TypeVar("_EndpointT", contravariant=True)


class ConsumerConnection(Protocol[_AttachT]):
    """Client connection lifetime, separate from the admitted host session."""

    @property
    def host(self) -> ConsumerHost[_AttachT]: ...

    def close(self) -> None:
        """Release a connection, not implicitly destroy the host/world."""
        ...


class ConsumerTransport(Protocol[_EndpointT, _AttachT]):
    """Held connected transport shape; connection is never an access grant."""

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode: ...

    def connect(self, endpoint: _EndpointT) -> ConsumerConnection[_AttachT]: ...
