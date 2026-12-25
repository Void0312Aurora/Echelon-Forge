"""Caller-serialized local Host access to explicitly prebound read services.

This adapter owns only local access lifetimes. The trusted assembly selects
actual owners/factories before any consumer attaches. It is not an engine Host,
provider registry, authorization boundary, lease or concurrent access guard.
"""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass, replace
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
if TYPE_CHECKING:
    from python.simulation.consumer_read_journal import LocalReadAttemptJournal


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
        prepared = self.read_status(reference)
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
        prepared = self.read_status(reference)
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
        release: Callable[[_EmbeddedReadSession[_ReadingT]], None],
        retained_read_limit: int,
        attempt_journal: LocalReadAttemptJournal | None,
    ) -> None:
        self._access_id = uuid4()
        self._scoped_access = (
            LocalScopedReadAccessRef(selection, self._access_id)
            if type(selection) is LocalOwnerServiceSelection else None
        )
        self._selection = selection.selection if type(selection) is LocalOwnerServiceSelection else selection
        self._provider: SelectedReadService[_ReadingT] | None = provider
        self._release: Callable[[_EmbeddedReadSession[_ReadingT]], None] | None = release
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
        route, self._route = self._route, None
        if route is not None:
            route._discard_attempts()
        try:
            provider.close()
        finally:
            if release is not None:
                release(self)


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

    def __post_init__(self) -> None:
        if type(self.selection) is not ConsumerServiceSelection or not callable(self.open_service):
            raise TypeError("embedded read Host requires trusted owner factory and exact selection")
        if self.owner_scope_id is not None and type(self.owner_scope_id) is not UUID:
            raise TypeError("embedded owner scope requires an exact UUID")
        if type(self.retained_read_limit) is not int or self.retained_read_limit < 0:
            raise ValueError("embedded read retention requires a finite nonnegative attempt count")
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
    All calls, including actual owner operations and close, must be externally
    serialized and non-reentrant. No multi-thread safety or authority implied.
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
        self._admission_in_progress = False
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

    def available_selections(self) -> tuple[ConsumerServiceSelection, ...]:
        """Exact trusted local route metadata, not owner discovery or admission."""
        routes = self._routes
        if routes is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        return tuple(key for key in routes if type(key) is ConsumerServiceSelection)

    def available_scoped_selections(self) -> tuple[LocalOwnerServiceSelection, ...]:
        """Exact active locally assembled scopes; no inference of access or liveness."""
        routes = self._routes
        if routes is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        return tuple(key for key in routes if type(key) is LocalOwnerServiceSelection)

    def attach(
        self, selection: ConsumerServiceSelection | LocalOwnerServiceSelection,
    ) -> SelectedReadSession[_ReadingT]:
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
        # No capacity bypass via a factory/preflight recursively starting a
        # second attachment before the first is recorded. Neither old nor new
        # paths promise reentrant or concurrent Host access.
        if self._admission_in_progress:
            raise RuntimeError("reentrant local Host admission is unsupported")
        self._require_capacity(selection)
        self._admission_in_progress = True
        try:
            return self._open_selected(selection, binding)
        finally:
            self._admission_in_progress = False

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
        # The caller's key selects the assembly route; session metadata and
        # actual provider checks use that prebound contract, never an offer
        # or an identity supplied by the consumer.
        expected = binding.selection
        if binding.attempt_journal is not None:
            binding.attempt_journal._require_db()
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
            provider.read()
            if provider.closed or self._routes is None or self._routes.get(selection) is not binding:
                raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
            admitted_selection = (
                LocalOwnerServiceSelection(LocalOwnerScopeRef(self._incarnation, binding.owner_scope_id), expected)
                if binding.owner_scope_id is not None else expected
            )
            session = _EmbeddedReadSession(
                admitted_selection,
                provider, self._release, binding.retained_read_limit, binding.attempt_journal,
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
        self._revoked_scopes.add(scope)
        excluded = set(selected)
        self._routes = MappingProxyType({key: binding for key, binding in routes.items() if key not in excluded})
        self._close_sessions(
            session for session in self._sessions
            if session.scoped_access is not None and session.scoped_access.selection.scope == scope
        )

    @staticmethod
    def _close_sessions(sessions: Iterable[_EmbeddedReadSession[_ReadingT]]) -> None:
        # ExitStack drains all callbacks and propagates a cleanup failure
        # with its exception context. Register in reverse to close in attach
        # order. The local route revokes before each fallible provider close.
        with ExitStack() as cleanup:
            for session in reversed(tuple(sessions)):
                cleanup.callback(session.close)

    def close(self) -> None:
        """Close all local routes, never implicitly shut down an owner runtime."""
        if self.closed:
            return
        self._routes = None
        self._revoked_scopes.clear()
        self._close_sessions(self._sessions)
