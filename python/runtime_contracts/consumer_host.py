"""Proposed common Consumer Host access shapes, without host authority.

Only actual owner adapters provide access. These stdlib declarations are not a
host factory, capability registry, session allocator, or operation ledger.
"""
from __future__ import annotations

from enum import Enum
from typing import Protocol, TypeVar

from .consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode


class ConsumerRefusalReason(str, Enum):
    UNSUPPORTED_CONTRACT = "unsupported_contract"
    UNIMPLEMENTED = "unimplemented"
    LOCAL_ACCESS_CLOSED = "local_access_closed"
    OWNER_REFUSED = "owner_refused"


class ConsumerRefusal(RuntimeError):
    """A bounded access refusal, not an authoritative execution outcome.

    A diagnostic is local to the trusted adapter; remote visibility and safe
    error disclosure need distinct owner/security admission.
    """

    def __init__(self, reason: ConsumerRefusalReason, diagnostic: str = "") -> None:
        if not isinstance(reason, ConsumerRefusalReason):
            raise TypeError("reason must be ConsumerRefusalReason")
        self.reason = reason
        self.diagnostic = diagnostic
        super().__init__(f"{reason.value}:{diagnostic}" if diagnostic else reason.value)


class ConsumerService(Protocol):
    """An owner-selected service, not an entitlement inferred from its name."""

    @property
    def family(self) -> ConsumerCapabilityFamily: ...

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode: ...


_ReadingT = TypeVar("_ReadingT", covariant=True)


class SelectedReadService(ConsumerService, Protocol[_ReadingT]):
    """Selected synchronous read-only access; no general host session implied."""

    @property
    def contract_ref(self) -> str: ...

    @property
    def contract_version(self) -> str: ...

    def read(self) -> _ReadingT: ...

    def close(self) -> None:
        """Release this adapter's access, not the underlying owner."""
        ...


class ConsumerSession(Protocol):
    """Held session design: owner scope, authorization and teardown not implemented.

    Family and exact contract identify a requested service, but only the host
    may admit actual access after validating live scope, visibility and rights.
    Neither capability metadata nor detached values may confer that admission.
    """

    def service(
        self, family: ConsumerCapabilityFamily, *, contract_ref: str, contract_version: str
    ) -> ConsumerService: ...

    def close(self) -> None:
        """Release admitted session access, not necessarily the host/world."""
        ...


_SelectionT = TypeVar("_SelectionT", contravariant=True)


class ConsumerHost(Protocol[_SelectionT]):
    """Held host design; no concrete allocator, registry or session token.

    Selection is an owner-defined and independently reviewed ingress shape,
    not a generic map or detached identity accepted as authority.
    """

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode: ...

    def attach(self, selection: _SelectionT) -> ConsumerSession: ...

    def close(self) -> None:
        """Owner-admitted host lifecycle termination; separate from session close."""
        ...


class OperationAdmission(str, Enum):
    """Proposed authority evidence states, never derived from client timeouts."""

    REFUSED = "refused"
    ADMITTED = "admitted"
    UNKNOWN = "unknown"


class OperationProgress(str, Enum):
    """Proposed observation states, independent of actual commit facts."""

    PENDING = "pending"
    TERMINAL = "terminal"
    STATUS_UNAVAILABLE = "status_unavailable"
    UNKNOWN = "unknown"


_AdmissionRefT = TypeVar("_AdmissionRefT", covariant=True)
_OutcomeT = TypeVar("_OutcomeT", covariant=True)


class ConsumerOperationStatus(Protocol[_AdmissionRefT, _OutcomeT]):
    """Held status view; reference/outcome types remain owner-defined.

    ADMITTED requires actual owner request identity. TERMINAL requires the
    applicable authoritative outcome, not an observation fragment, exception,
    client timeout or cancellation acknowledgement. Commit/partial/recovery
    facts remain in owner-specific outcomes (e.g. BatchOperationOutcome).
    No concrete status values are issued by this module.
    """

    @property
    def admission(self) -> OperationAdmission: ...

    @property
    def progress(self) -> OperationProgress: ...

    @property
    def request_ref(self) -> _AdmissionRefT | None: ...

    @property
    def terminal_outcome(self) -> _OutcomeT | None: ...


_CorrelationT = TypeVar("_CorrelationT", contravariant=True)
_RequestT = TypeVar("_RequestT")


class ConsumerOperationAccess(Protocol[_CorrelationT, _RequestT, _OutcomeT]):
    """Held recovery/cancellation boundary, no persistence or retry guarantee.

    Caller correlation and owner-issued admission references are different
    concepts. Correlation alone is not a dedup key, authoritative result or
    authorization. Lookup after ambiguity must not re-execute; cancellation
    is a request, with actual progress/effects adjudicated by the owner.
    """

    def status(self, correlation: _CorrelationT) -> ConsumerOperationStatus[_RequestT, _OutcomeT]: ...

    def request_cancellation(self, request_ref: _RequestT) -> ConsumerOperationStatus[_RequestT, _OutcomeT]: ...
