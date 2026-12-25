"""Exclusive local Host access to explicitly prebound read services.

This adapter owns only local access lifetimes. The trusted assembly selects
actual owners/factories before any consumer attaches. It is not an engine Host,
provider registry, authorization boundary, authority lease or parallel execution.
The same Host refuses conflicting calls. Actual owners can issue fences shared
by expressly participating bindings and optionally bound their active attachments;
unrelated access remains externally serialized.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from math import isfinite
from time import monotonic
from types import MappingProxyType
from typing import TYPE_CHECKING, Callable, Generic, Iterable, Mapping, TypeVar, overload
from uuid import UUID, uuid4

from echelon_forge_sdk.contracts.consumer_capabilities import (
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
)
from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerRefusal,
    ConsumerRefusalReason,
    ConsumerServiceSelection,
    LocalOwnerScopeRef,
    LocalOwnerServiceSelection,
    LocalScopedReadAccessRef,
    SelectedReadService,
    SelectedReadSession,
)
from echelon_forge_sdk.contracts.consumer_operations import (
    LocalReadAttemptRef,
    LocalReadAttemptState,
    LocalReadAttemptStatus,
    validate_read_attempt_label,
)
from python.simulation.local_read_fence import LocalReadFence, LocalReadFenceBusy, LocalReadFenceCapacityReached

if TYPE_CHECKING:
    from python.simulation.consumer_read_journal import LocalReadAttemptJournal


_ReadingT = TypeVar("_ReadingT")


@contextmanager
def _enter_read_fences(fences: Iterable[LocalReadFence], diagnostic: str):
    """All-or-none entry into exact guards before owner work or local mutation."""
    with ExitStack() as acquired:
        # Multiple bindings/sessions can share the exact same guard. There
        # is no UUID, selector or runtime-identity lookup or fallback.
        for fence in dict.fromkeys(fences):
            try:
                acquired.enter_context(fence.enter())
            except LocalReadFenceBusy as error:
                # Catch only acquisition failure, not exceptions raised by
                # an actual provider while the shared guards are held.
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_BUSY, diagnostic) from error
        yield


def _owner_fences(fences: Iterable[LocalReadFence]):
    return _enter_read_fences(fences, "concurrent or reentrant selected owner access")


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
        with self._session._operation():
            return self._session._read()

    def close(self) -> None:
        # One selected service per session. Releasing it closes this local
        # session as well; no hidden re-opening from a retained session.
        self._session.close()

    def _discard_attempts(self) -> None:
        """Default routes have no retained read attempts."""


class _RetainedSessionReadAccess(_SessionReadAccess[_ReadingT]):
    """Explicitly opted-in local read-attempt history in one selected session."""

    def __init__(
        self, session: _EmbeddedReadSession[_ReadingT], capacity: int, journal: LocalReadAttemptJournal | None,
    ) -> None:
        super().__init__(session)
        self._scope = session._access_id
        self._capacity = capacity
        self._journal = journal
        self._journal_id = journal.journal_id if journal is not None else None
        self._attempts: dict[str, LocalReadAttemptStatus[_ReadingT]] = {}

    def _require_open(self) -> None:
        if self.closed:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        if self._journal is not None:
            self._journal._require_db()

    def _advance(
        self, previous: LocalReadAttemptStatus[_ReadingT], current: LocalReadAttemptStatus[_ReadingT],
    ) -> None:
        if self._journal is not None:
            self._journal._advance(previous, current)
        self._attempts[current.reference.idempotency_key] = current

    def prepare_read(
        self, idempotency_key: str, *, correlation: str,
    ) -> LocalReadAttemptStatus[_ReadingT]:
        with self._session._operation():
            return self._prepare_read(idempotency_key, correlation=correlation)

    def _prepare_read(
        self, idempotency_key: str, *, correlation: str,
    ) -> LocalReadAttemptStatus[_ReadingT]:
        self._require_open()
        reference = LocalReadAttemptRef(self._scope, self._session._selection, idempotency_key, self._journal_id)
        validate_read_attempt_label(correlation)
        retained = self._attempts.get(idempotency_key)
        if retained is not None:
            # The selected owner read has no request payload. Correlation is a
            # label only; the original reference/status (and first label) wins.
            return retained
        if len(self._attempts) >= self._capacity:
            # Never evict an old key then allow accidental re-execution.
            raise ConsumerRefusal(ConsumerRefusalReason.READ_ATTEMPT_CAPACITY_REACHED)
        prepared = LocalReadAttemptStatus(reference, LocalReadAttemptState.PREPARED, correlation)
        if self._journal is not None:
            self._journal._reserve(prepared)
        self._attempts[idempotency_key] = prepared
        return prepared

    def read_status(self, reference: LocalReadAttemptRef) -> LocalReadAttemptStatus[_ReadingT]:
        with self._session._operation():
            return self._read_status(reference)

    def _read_status(self, reference: LocalReadAttemptRef) -> LocalReadAttemptStatus[_ReadingT]:
        self._require_open()
        if (
            type(reference) is not LocalReadAttemptRef
            or reference.session_scope != self._scope
            or reference.selection != self._session._selection
            or reference.journal_id != self._journal_id
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH)
        retained = self._attempts.get(reference.idempotency_key)
        if retained is None:
            return LocalReadAttemptStatus(reference, LocalReadAttemptState.NOT_RETAINED, None)
        return retained

    def execute_read(self, reference: LocalReadAttemptRef) -> LocalReadAttemptStatus[_ReadingT]:
        with self._session._operation():
            return self._execute_read(reference)

    def _execute_read(self, reference: LocalReadAttemptRef) -> LocalReadAttemptStatus[_ReadingT]:
        prepared = self._read_status(reference)
        if prepared.state is not LocalReadAttemptState.PREPARED:
            # Neither status recovery nor a duplicate, unknown, cancelled or
            # indeterminate submission can invoke the owner.
            return prepared
        key = reference.idempotency_key
        invoking = replace(prepared, state=LocalReadAttemptState.INVOKING)
        self._advance(prepared, invoking)
        try:
            try:
                reading = self._session._read()
            except ConsumerRefusal as refusal:
                final = replace(
                    prepared, state=LocalReadAttemptState.READ_REFUSED,
                    refusal_reason=refusal.reason, refusal_diagnostic=refusal.diagnostic,
                )
            else:
                final = replace(prepared, state=LocalReadAttemptState.READ_RETURNED, reading=reading)
            # Local close discards retention even if a malformed/reentrant
            # provider tries to return after the route was revoked.
            self._require_open()
            self._advance(invoking, final)
            return final
        except BaseException as failure:
            # Unexpected exceptions propagate. Never recreate PREPARED, even
            # when a journal write fails after callback entry. The journal is
            # faulted on ambiguous writes; an old INVOKING marker is recovered
            # as INDETERMINATE, never as permission to retry.
            if not self.closed and self._attempts[key].state is LocalReadAttemptState.INVOKING:
                indeterminate = replace(prepared, state=LocalReadAttemptState.INDETERMINATE)
                self._attempts[key] = indeterminate
                if self._journal is not None:
                    try:
                        self._journal._advance(invoking, indeterminate)
                    except BaseException as recording_failure:
                        raise failure from recording_failure
            raise

    def cancel_read(self, reference: LocalReadAttemptRef) -> LocalReadAttemptStatus[_ReadingT]:
        with self._session._operation():
            return self._cancel_read(reference)

    def _cancel_read(self, reference: LocalReadAttemptRef) -> LocalReadAttemptStatus[_ReadingT]:
        prepared = self._read_status(reference)
        if prepared.state is not LocalReadAttemptState.PREPARED:
            return prepared
        cancelled = replace(prepared, state=LocalReadAttemptState.CANCELLED_BEFORE_READ)
        self._advance(prepared, cancelled)
        return cancelled

    def _discard_attempts(self) -> None:
        self._attempts.clear()
        self._journal = None


class _EmbeddedReadSession(Generic[_ReadingT]):
    """A single selected, synchronous local read, owned by its assembled Host."""

    def __init__(
        self,
        selection: ConsumerServiceSelection | LocalOwnerServiceSelection,
        provider: SelectedReadService[_ReadingT],
        host: EmbeddedReadHost[_ReadingT],
        retained_read_limit: int,
        attempt_journal: LocalReadAttemptJournal | None,
        deadline: float | None,
        owner_read_fences: tuple[LocalReadFence, ...],
    ) -> None:
        self._owner_read_fences = owner_read_fences
        self._owner_attachments = ExitStack()
        self._host: EmbeddedReadHost[_ReadingT] | None = host
        self._deadline = deadline
        self._retirement_reason = ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
        self._access_id = uuid4()
        self._scoped_access = (
            LocalScopedReadAccessRef(selection, self._access_id)
            if type(selection) is LocalOwnerServiceSelection else None
        )
        self._selection = selection.selection if type(selection) is LocalOwnerServiceSelection else selection
        self._provider: SelectedReadService[_ReadingT] | None = provider
        self._route: _SessionReadAccess[_ReadingT] | None = (
            _RetainedSessionReadAccess(self, retained_read_limit, attempt_journal)
            if retained_read_limit else _SessionReadAccess(self)
        )

    @property
    def closed(self) -> bool:
        return self._provider is None

    @property
    def scoped_access(self) -> LocalScopedReadAccessRef | None:
        return self._scoped_access

    def _expired(self, now: float) -> bool:
        return self._deadline is not None and now >= self._deadline

    def _require_current(self) -> None:
        if self.closed:
            raise ConsumerRefusal(self._retirement_reason)
        if self._expired(monotonic()):
            failure = ConsumerRefusal(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED)
            try:
                self._close(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED)
            except BaseException as cleanup_failure:
                raise failure from cleanup_failure
            raise failure

    @contextmanager
    def _operation(self):
        # Public session/route operations share the same Host-local fence.
        # Never hold it for a consumer's external work with detached values.
        host = self._host
        if host is None:
            raise ConsumerRefusal(self._retirement_reason)
        with host._fence(), _owner_fences(self._owner_read_fences):
            self._require_current()
            try:
                yield
            except BaseException as failure:
                # Even after a late owner failure the route expires. Preserve
                # the primary actual error, not a synthesized owner outcome.
                if not self.closed and self._expired(monotonic()):
                    try:
                        self._close(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED)
                    except BaseException as cleanup_failure:
                        raise failure from cleanup_failure
                raise
            else:
                # Reject a late successful result/status as local expiry, but
                # do not undo a real owner invocation or durable journal fact.
                self._require_current()

    def service(
        self, family: ConsumerCapabilityFamily, *, contract_ref: str, contract_version: str,
    ) -> SelectedReadService[_ReadingT]:
        with self._operation():
            if not self._selection.matches(
                family, contract_ref=contract_ref, contract_version=contract_version,
            ):
                raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
            return self._route

    def _read(self) -> _ReadingT:
        # A tracked-attempt journal transition may consume time before actual
        # owner entry. Reject entry if already expired, without dropping the
        # tracked attempt until its real no-read refusal is recorded.
        if self._provider is None:
            raise ConsumerRefusal(self._retirement_reason)
        if self._expired(monotonic()):
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED)
        # Actual owner guard is repeated by the provider for each read. The
        # successful attach preflight does not imply retained currentness.
        return self._provider.read()

    def close(self) -> None:
        """Release the local route; refuse overlap with actual owner work."""
        host = self._host
        if host is not None:
            with host._fence(), _owner_fences(self._owner_read_fences):
                self._close()

    def _close(self, reason: ConsumerRefusalReason = ConsumerRefusalReason.LOCAL_ACCESS_CLOSED) -> None:
        """Revoke under the Host fence before fallible provider cleanup."""
        provider, host = self._provider, self._host
        if provider is None:
            return
        self._retirement_reason = reason
        self._provider = None
        self._host = None
        self._owner_read_fences = ()
        route, self._route = self._route, None
        try:
            if route is not None:
                route._discard_attempts()
            provider.close()
        finally:
            try:
                self._owner_attachments.close()
            finally:
                if host is not None:
                    host._release(self)


_BindingReadingT = TypeVar("_BindingReadingT", covariant=True)


@dataclass(frozen=True)
class EmbeddedReadBinding(Generic[_BindingReadingT]):
    """Trusted assembly of an exact selector and fresh owner-reader factory.

    This is local assembly data, not a consumer-selectable owner reference,
    dynamic provider registration, declaration of support or authority grant.
    """

    selection: ConsumerServiceSelection
    open_service: Callable[[], SelectedReadService[_BindingReadingT]]
    # Trusted assembly opts in only if owner readouts are detached immutable
    # values; no live borrows or credentials may enter retained status.
    retained_read_limit: int = 0
    # No implicit journal creation or owner/session reopening. Trusted assembly
    # explicitly supplies a selected history namespace, independent of reader lifetime.
    attempt_journal: LocalReadAttemptJournal | None = None
    # Assembly-provided scope grouping for independently preselected owners.
    # Neither this label nor the Host-issued scoped selector is owner authority.
    owner_scope_id: UUID | None = None
    # Optional attachment-local deadline, not a credential, remote grant,
    # persistent lease or configurable consumer authority reservation.
    session_lifetime_seconds: float | None = None
    # Optional guards issued by the exact selected owners. An equal scope
    # UUID/selector never implies that bindings share one guard. All relevant
    # actual owners must participate explicitly; no external-call safety.
    # If an exact guard is capacity-bounded, every participating attachment
    # retains one slot from that owner until the actual local route retires.
    owner_read_fences: tuple[LocalReadFence, ...] = ()

    def __post_init__(self) -> None:
        if type(self.selection) is not ConsumerServiceSelection or not callable(self.open_service):
            raise TypeError("embedded read Host requires trusted owner factory and exact selection")
        if self.owner_scope_id is not None and type(self.owner_scope_id) is not UUID:
            raise TypeError("embedded owner scope requires an exact UUID")
        if type(self.retained_read_limit) is not int or self.retained_read_limit < 0:
            raise ValueError("embedded read retention requires a finite nonnegative attempt count")
        lifetime = self.session_lifetime_seconds
        if lifetime is not None and (
            type(lifetime) not in (int, float) or not 0 < lifetime <= 86400 or not isfinite(lifetime)
        ):
            raise ValueError("positive local session lifetime of at most one day required")
        fences = self.owner_read_fences
        if type(fences) is not tuple or any(type(fence) is not LocalReadFence for fence in fences):
            raise TypeError("embedded owner guards require exact local read fence tuple")
        if len(set(fences)) != len(fences):
            raise ValueError("duplicate embedded owner read fence")
        if self.attempt_journal is not None:
            # The optional host journal uses SQLite; preserve ordinary
            # embedded reads on Python builds without that stdlib extension.
            from python.simulation.consumer_read_journal import LocalReadAttemptJournal

            if (type(self.attempt_journal) is not LocalReadAttemptJournal
                or self.attempt_journal.selection != self.selection
                or not self.retained_read_limit):
                raise ValueError("read journal requires exact opted-in selected binding")


@dataclass(frozen=True)
class LocalReadHostLimits:
    """Trusted assembly capacity, not a consumer claim or an owner lifetime."""

    max_active_sessions: int
    max_active_sessions_per_scope: int | None = None

    def __post_init__(self) -> None:
        if type(self.max_active_sessions) is not int or self.max_active_sessions <= 0:
            raise ValueError("positive Host active-session limit required")
        per_scope = self.max_active_sessions_per_scope
        if per_scope is not None and (
            type(per_scope) is not int or not 0 < per_scope <= self.max_active_sessions
        ):
            raise ValueError("positive per-scope active-session limit within Host limit required")


class EmbeddedReadHost(Generic[_ReadingT]):
    """Exact local routing to explicitly prebound actual owner contracts.

    Trusted assembly supplies a nonempty set of unique route selectors and
    factories, not consumer-supplied routing or a dynamic registry. A scoped
    binding uses an independent assembler label and fresh Host incarnation;
    it never participates in legacy contract-only lookup. Each factory must
    produce an independently closeable fresh reader of its fixed owner and
    contract, without giving the Host ownership of the underlying runtime.
    Each attached session still routes to precisely one selected service.
    A Host-local nonblocking fence refuses overlapping/reentrant access.
    An exact shared owner-issued guard refuses overlap across participating
    Hosts. Unrelated owner/factory activity and nonparticipating routes
    still require external serialization. Opt-in owner-local attachment
    capacity is shared across participating Hosts, not merely per Host or
    selector. No shared-owner parallelism, lease or authority implied.
    """

    @overload
    def __init__(
        self, selection: ConsumerServiceSelection, open_service: Callable[[], SelectedReadService[_ReadingT]],
        *, limits: LocalReadHostLimits | None = None,
    ) -> None: ...

    @overload
    def __init__(self, *, bindings: Iterable[EmbeddedReadBinding[_ReadingT]],
                 limits: LocalReadHostLimits | None = None) -> None: ...

    def __init__(
        self,
        selection: ConsumerServiceSelection | None = None,
        open_service: Callable[[], SelectedReadService[_ReadingT]] | None = None,
        *,
        bindings: Iterable[EmbeddedReadBinding[_ReadingT]] | None = None,
        limits: LocalReadHostLimits | None = None,
    ) -> None:
        if limits is not None and type(limits) is not LocalReadHostLimits:
            raise TypeError("exact trusted local Host limits required")
        self._limits = limits
        self._operation_fence = LocalReadFence()
        # Keep the existing single-binding constructor as shorthand. Both
        # construction paths enter the same exact, immutable routing map.
        if bindings is None:
            if type(selection) is not ConsumerServiceSelection or not callable(open_service):
                raise TypeError("embedded read Host requires trusted owner factory and exact selection")
            bindings = (EmbeddedReadBinding(selection, open_service),)
        elif selection is not None or open_service is not None:
            raise TypeError("provide one embedded read Host assembly form")

        self._incarnation = uuid4()
        routes: dict[ConsumerServiceSelection | LocalOwnerServiceSelection, EmbeddedReadBinding[_ReadingT]] = {}
        scoped_contracts: set[ConsumerServiceSelection] = set()
        journal_scopes: dict[UUID, UUID | None] = {}
        for binding in bindings:
            if type(binding) is not EmbeddedReadBinding:
                raise TypeError("embedded read Host requires explicit owner bindings")
            key: ConsumerServiceSelection | LocalOwnerServiceSelection = binding.selection
            if binding.owner_scope_id is not None:
                if binding.selection in routes:
                    raise ValueError("cannot mix unscoped and scoped routes for one service contract")
                key = LocalOwnerServiceSelection(
                    LocalOwnerScopeRef(self._incarnation, binding.owner_scope_id), binding.selection,
                )
                scoped_contracts.add(binding.selection)
            elif binding.selection in scoped_contracts:
                raise ValueError("cannot mix unscoped and scoped routes for one service contract")
            if key in routes:
                raise ValueError("duplicate embedded read service selection")
            # A metadata journal is not a scope admission mechanism. Within
            # this assembly its explicitly selected namespace must not serve
            # distinct owner scopes. Cross-Host reuse remains the trusted
            # assembler's independent history selection responsibility.
            if binding.attempt_journal is not None:
                journal_id = binding.attempt_journal.journal_id
                if journal_id in journal_scopes and journal_scopes[journal_id] != binding.owner_scope_id:
                    raise ValueError("read journal cannot span distinct embedded owner scopes")
                journal_scopes[journal_id] = binding.owner_scope_id
            routes[key] = binding
        if not routes:
            raise ValueError("embedded read Host requires at least one owner binding")
        # A copied route inventory can only be reduced by trusted revocation;
        # no dynamic additions or rebinding of old labels are permitted.
        self._routes: Mapping[
            ConsumerServiceSelection | LocalOwnerServiceSelection, EmbeddedReadBinding[_ReadingT]
        ] | None = MappingProxyType(routes)
        self._revoked_scopes: set[LocalOwnerScopeRef] = set()
        # Insertion-ordered active local sessions only; close removes its item.
        self._sessions: dict[_EmbeddedReadSession[_ReadingT], None] = {}

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def closed(self) -> bool:
        return self._routes is None

    def _fence(self):
        # Refuse rather than queue or claim concurrent execution.
        return _enter_read_fences(
            (self._operation_fence,), "concurrent or reentrant local Host access",
        )

    @staticmethod
    def _session_fences(sessions: Iterable[_EmbeddedReadSession[_ReadingT]]):
        return (fence for session in sessions for fence in session._owner_read_fences)

    def available_selections(self) -> tuple[ConsumerServiceSelection, ...]:
        """Exact trusted local route metadata, not owner discovery or admission."""
        # Immutable point-in-time metadata is not an owner access.
        routes = self._routes
        if routes is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        return tuple(key for key in routes if type(key) is ConsumerServiceSelection)

    def available_scoped_selections(self) -> tuple[LocalOwnerServiceSelection, ...]:
        """Exact active locally assembled scopes; no inference of access or liveness."""
        # Immutable point-in-time metadata is not an owner access.
        routes = self._routes
        if routes is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        return tuple(key for key in routes if type(key) is LocalOwnerServiceSelection)

    def attach(
        self, selection: ConsumerServiceSelection | LocalOwnerServiceSelection,
    ) -> SelectedReadSession[_ReadingT]:
        with self._fence():
            routes = self._routes
            if routes is None:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            if type(selection) not in (ConsumerServiceSelection, LocalOwnerServiceSelection):
                raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
            if type(selection) is LocalOwnerServiceSelection and selection.scope in self._revoked_scopes:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            binding = routes.get(selection)
            if binding is None:
                raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
            # Expired attachments cannot exhaust active capacity indefinitely.
            # Reap only for an actual exact selected route, not a discovery or
            # malformed request. Cleanup failures remain explicit.
            now = monotonic()
            expired = tuple(session for session in self._sessions if session._expired(now))
            # All relevant guards are acquired before reaping any expired
            # session or entering the selected factory. A busy refusal
            # therefore does not partly retire an otherwise unrelated route.
            with _owner_fences((*binding.owner_read_fences, *self._session_fences(expired))):
                self._close_sessions(expired, reason=ConsumerRefusalReason.LOCAL_SESSION_EXPIRED)
                self._require_capacity(selection)
                return self._open_selected(selection, binding)

    def _require_capacity(self, selection: ConsumerServiceSelection | LocalOwnerServiceSelection) -> None:
        limits = self._limits
        if limits is None:
            return
        if len(self._sessions) >= limits.max_active_sessions:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED)
        per_scope = limits.max_active_sessions_per_scope
        if per_scope is not None and type(selection) is LocalOwnerServiceSelection:
            # Group all exact service contracts in the same trusted scope,
            # not equal selectors across independent owner scopes.
            current = sum(
                session.scoped_access is not None and session.scoped_access.selection.scope == selection.scope
                for session in self._sessions
            )
            if current >= per_scope:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED)

    def _open_selected(
        self, selection: ConsumerServiceSelection | LocalOwnerServiceSelection,
        binding: EmbeddedReadBinding[_ReadingT],
    ) -> SelectedReadSession[_ReadingT]:
        # Every applicable guard is already acquired. Reserve all exact
        # owner slots before entering any user factory, and unwind a partial
        # reservation without creating a reader if another owner is full.
        with ExitStack() as attachments:
            for fence in binding.owner_read_fences:
                try:
                    if fence._reserve_attachment():
                        attachments.callback(fence._release_attachment)
                except LocalReadFenceCapacityReached as error:
                    raise ConsumerRefusal(
                        ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED, str(error),
                    ) from error
            session = self._open_admitted(selection, binding)
            session._owner_attachments = attachments.pop_all()
            return session

    def _open_admitted(
        self, selection: ConsumerServiceSelection | LocalOwnerServiceSelection,
        binding: EmbeddedReadBinding[_ReadingT],
    ) -> _EmbeddedReadSession[_ReadingT]:
        # The caller's key selects the assembly route; session metadata and
        # actual provider checks use that prebound contract, never an offer
        # or an identity supplied by the consumer.
        expected = binding.selection
        deadline = (
            None if binding.session_lifetime_seconds is None
            else monotonic() + binding.session_lifetime_seconds
        )
        if binding.attempt_journal is not None:
            binding.attempt_journal._require_db()
        if deadline is not None and monotonic() >= deadline:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED)
        provider = binding.open_service()
        if any(session._provider is provider for session in self._sessions):
            # Do not close a duplicate returned by broken owner assembly:
            # it is already the active provider of another session.
            raise RuntimeError("embedded read owner factory reused an active reader")
        try:
            if (
                not isinstance(provider, SelectedReadService)
                or provider.closed is not False
                or provider.deployment_mode is not ConsumerDeploymentMode.EMBEDDED
                or not expected.matches(
                    provider.family, contract_ref=provider.contract_ref,
                    contract_version=provider.contract_version,
                )
            ):
                raise RuntimeError("embedded read owner factory returned an incompatible reader")
            # This actual synchronous owner read verifies the selected source
            # and optional completion at attach time. No value is exposed by
            # attach, and it creates no request/result ID, lease or permission.
            if deadline is not None and monotonic() >= deadline:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED)
            provider.read()
            if provider.closed or self._routes is None or self._routes.get(selection) is not binding:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            admitted_selection = (
                LocalOwnerServiceSelection(LocalOwnerScopeRef(self._incarnation, binding.owner_scope_id), expected)
                if binding.owner_scope_id is not None else expected
            )
            if deadline is not None and monotonic() >= deadline:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED)
            session = _EmbeddedReadSession(
                admitted_selection,
                provider, self, binding.retained_read_limit, binding.attempt_journal, deadline,
                binding.owner_read_fences,
            )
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

    def revoke_scope(self, scope: LocalOwnerScopeRef) -> None:
        """Trusted assembly revocation of a single exact owner scope, not a World.

        Remove all scope routes before fallible cleanup and revoke attached
        local sessions, retaining no ability to rebind that label. Unrelated
        scoped and legacy sessions remain untouched.
        """
        with self._fence():
            routes = self._routes
            if routes is None:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            if type(scope) is not LocalOwnerScopeRef or scope.host_incarnation != self._incarnation:
                raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
            if scope in self._revoked_scopes:
                return
            selected = tuple(
                key for key in routes if type(key) is LocalOwnerServiceSelection and key.scope == scope
            )
            if not selected:
                raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
            sessions = tuple(
                session for session in self._sessions
                if session.scoped_access is not None and session.scoped_access.selection.scope == scope
            )
            with _owner_fences(self._session_fences(sessions)):
                self._revoked_scopes.add(scope)
                excluded = set(selected)
                self._routes = MappingProxyType(
                    {key: binding for key, binding in routes.items() if key not in excluded}
                )
                self._close_sessions(sessions)

    @staticmethod
    def _close_sessions(
        sessions: Iterable[_EmbeddedReadSession[_ReadingT]], *,
        reason: ConsumerRefusalReason = ConsumerRefusalReason.LOCAL_ACCESS_CLOSED,
    ) -> None:
        # ExitStack drains all callbacks and propagates a cleanup failure
        # with its exception context. Register in reverse to close in attach
        # order. The local route revokes before each fallible provider close.
        with ExitStack() as cleanup:
            for session in reversed(tuple(sessions)):
                cleanup.callback(session._close, reason)

    def close(self) -> None:
        """Close all local routes, never implicitly shut down an owner runtime."""
        with self._fence():
            if self.closed:
                return
            sessions = tuple(self._sessions)
            with _owner_fences(self._session_fences(sessions)):
                self._routes = None
                self._revoked_scopes.clear()
                self._close_sessions(sessions)
