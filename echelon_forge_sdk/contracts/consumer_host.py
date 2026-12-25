"""Consumer Host access shapes, without host authority.

Only actual owner adapters provide access. These stdlib declarations are not a
host factory, capability registry, session allocator, or operation ledger.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol, TypeVar, runtime_checkable
from uuid import UUID

from .consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode


class ConsumerRefusalReason(str, Enum):
    UNSUPPORTED_CONTRACT = "unsupported_contract"
    UNIMPLEMENTED = "unimplemented"
    LOCAL_ACCESS_CLOSED = "local_access_closed"
    LOCAL_ACCESS_BUSY = "local_access_busy"
    LOCAL_SESSION_EXPIRED = "local_session_expired"
    OWNER_REFUSED = "owner_refused"
    LOCAL_SESSION_CAPACITY_REACHED = "local_session_capacity_reached"
    READ_ATTEMPT_SCOPE_MISMATCH = "read_attempt_scope_mismatch"
    READ_ATTEMPT_CAPACITY_REACHED = "read_attempt_capacity_reached"
    READ_ATTEMPT_JOURNAL_UNAVAILABLE = "read_attempt_journal_unavailable"


def local_refusal_for_legacy_profile(reason: ConsumerRefusalReason) -> ConsumerRefusalReason:
    """Preserve existing v1 wire/journal refusal vocabulary.

    New local lifecycle refusals do not negotiate a new wire or durable
    metadata version. Busy is a generic refusal there; expired
    local access is closed. Neither projection asserts owner effects.
    """
    if reason is ConsumerRefusalReason.LOCAL_ACCESS_BUSY:
        return ConsumerRefusalReason.OWNER_REFUSED
    if reason is ConsumerRefusalReason.LOCAL_SESSION_EXPIRED:
        return ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    return reason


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


@dataclass(frozen=True)
class ConsumerServiceSelection:
    """Exact service compatibility selection, never an access grant or owner identity."""

    family: ConsumerCapabilityFamily
    contract_ref: str
    contract_version: str

    def __post_init__(self) -> None:
        if type(self.family) is not ConsumerCapabilityFamily:
            raise TypeError("family must be ConsumerCapabilityFamily")
        if any(type(value) is not str or not value.strip() for value in (
            self.contract_ref, self.contract_version,
        )):
            raise ValueError("exact contract reference and version are required")

    def matches(
        self, family: ConsumerCapabilityFamily, *, contract_ref: str, contract_version: str,
    ) -> bool:
        return (
            family is self.family
            and type(contract_ref) is str and contract_ref == self.contract_ref
            and type(contract_version) is str and contract_version == self.contract_version
        )


@dataclass(frozen=True)
class LocalOwnerScopeRef:
    """Exact locally assembled scope, not an owner/World identity or entitlement.

    The assembler supplies an independent owner scope label; each assembled
    Host issues a fresh incarnation. Matching labels across Hosts do not
    establish that their owners are identical, current, or interchangeable.
    """

    host_incarnation: UUID
    owner_scope_id: UUID

    def __post_init__(self) -> None:
        if type(self.host_incarnation) is not UUID or type(self.owner_scope_id) is not UUID:
            raise TypeError("local owner scope requires exact UUID identifiers")


@dataclass(frozen=True)
class LocalOwnerServiceSelection:
    """Explicit scope plus exact service selector; never a transferable grant.

    A trusted Host chooses the owner-side binding and verifies the actual
    selected provider. This detached value cannot identify a raw runtime
    owner, establish currentness, or admit access by itself.
    """

    scope: LocalOwnerScopeRef
    selection: ConsumerServiceSelection

    def __post_init__(self) -> None:
        if type(self.scope) is not LocalOwnerScopeRef or type(self.selection) is not ConsumerServiceSelection:
            raise TypeError("local scoped service requires exact scope and service selection")


@dataclass(frozen=True)
class LocalScopedReadAccessRef:
    """Host-issued local attachment identity; not an owner operation or lease.

    Every scoped attachment has a fresh access ID, including a reattachment
    to the same selected scope and service. Detached identity never permits
    access or reuse of a closed session.
    """

    selection: LocalOwnerServiceSelection
    access_id: UUID

    def __post_init__(self) -> None:
        if type(self.selection) is not LocalOwnerServiceSelection or type(self.access_id) is not UUID:
            raise TypeError("local scoped read access requires exact selection and access ID")


class ConsumerService(Protocol):
    """An owner-selected service, not an entitlement inferred from its name."""

    @property
    def family(self) -> ConsumerCapabilityFamily: ...

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode: ...


_ReadingT = TypeVar("_ReadingT", covariant=True)


@runtime_checkable
class SelectedReadService(ConsumerService, Protocol[_ReadingT]):
    """Selected synchronous read-only access; no general host session implied.

    Runtime structural checks are only for client type narrowing after an
    actual selected route, never for admitting authority or a provider.
    """

    @property
    def contract_ref(self) -> str: ...

    @property
    def contract_version(self) -> str: ...

    @property
    def closed(self) -> bool: ...

    def read(self) -> _ReadingT: ...

    def close(self) -> None:
        """Release this adapter's access, not the underlying owner."""
        ...


class ConsumerSession(Protocol):
    """Local or owner-admitted session access; authorization is not a type property.

    Family and exact contract identify a requested service. A trusted embedded
    adapter may expose a preselected owner scope; a wider host must separately
    admit live scope, visibility and rights. Neither capability metadata nor
    detached values confer authority.
    """

    @property
    def closed(self) -> bool: ...

    def service(
        self, family: ConsumerCapabilityFamily, *, contract_ref: str, contract_version: str
    ) -> ConsumerService: ...

    def close(self) -> None:
        """Release admitted session access, not necessarily the host/world."""
        ...


class SelectedReadSession(ConsumerSession, Protocol[_ReadingT]):
    """Scoped one-service session, narrowing read type without exposing a provider."""

    def service(
        self, family: ConsumerCapabilityFamily, *, contract_ref: str, contract_version: str
    ) -> SelectedReadService[_ReadingT]: ...


@runtime_checkable
class LocalScopedReadSessionAccess(Protocol):
    """Optional local attachment metadata, never a proof of live access."""

    @property
    def scoped_access(self) -> LocalScopedReadAccessRef | None:
        """Original scoped identity, retained as metadata after local close."""
        ...


_SelectionT = TypeVar("_SelectionT", contravariant=True)


class ConsumerHostAccess(Protocol[_SelectionT]):
    """Consumer-visible attach boundary, deliberately excludes host termination.

    Selection is an owner-defined and independently reviewed ingress shape,
    not a generic map or detached identity accepted as authority.
    """

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode: ...

    def attach(self, selection: _SelectionT) -> ConsumerSession: ...


@runtime_checkable
class ConsumerHostSelectionAccess(Protocol):
    """Optional exact selector inventory of a locally assembled Host.

    This narrow structural access exposes prebound route metadata only. It
    does not discover actual owners, establish currentness, or grant attach
    authorization. A Host without the extension has no inferred inventory.
    """

    def available_selections(self) -> tuple[ConsumerServiceSelection, ...]: ...


@runtime_checkable
class LocalOwnerScopeSelectionAccess(Protocol):
    """Optional prebound scoped route inventory; no inferred default owner."""

    def available_scoped_selections(self) -> tuple[LocalOwnerServiceSelection, ...]: ...


class ConsumerHost(ConsumerHostAccess[_SelectionT], Protocol[_SelectionT]):
    """Trusted host assembly/termination boundary, separate from consumer access."""

    @property
    def closed(self) -> bool: ...

    def close(self) -> None:
        """Close this host access boundary; owner lifecycle is separately admitted."""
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
