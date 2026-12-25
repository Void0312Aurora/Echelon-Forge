"""Selected native World / admitted neutral text-record state transfer and history.

This is a concrete integration owner, not a generic Policy state codec. The
record has no decision output. The existing native guarded fork owns World
state; the resource-bound record owner owns one explicit text value and its
World attachment. Neither owner confers authorization or a concurrent lease.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4
from weakref import ReferenceType, ref

import ef_py

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_agency import (
    ActionContractDescription,
    AgencyMemberAdmissionEvidence,
    AgencyMemberSource,
    ObservationContractDescription,
    ObservationFieldDescription,
)
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_checkpoint import NeutralRecordCheckpointMetadata
from echelon_forge_sdk.contracts.consumer_host import LocalOwnerServiceSelection
from echelon_forge_sdk.contracts.consumer_record_journal import (
    MAX_RECORD_REVISION,
    NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE,
    NEUTRAL_RECORD_JOURNAL_SERVICE,
    NeutralRecordCommit,
    NeutralRecordJournalPage,
    NeutralRecordJournalSnapshot,
    RecordCommitKind,
    RecordJournalCursor,
    RecordJournalSource,
    RecordJournalRefusal,
    project_record_journal_page,
    retain_record_commits,
    valid_record_byte_limit,
)
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import (
    NeutralRecordCheckpointTextState,
    read_checkpoint_text_state_bytes,
)
from echelon_forge_sdk.contracts.consumer_record_history import RecordDeliveryCheckpoint, RecordHistoryRetirement
from python.simulation.neutral_record_history import _RecordHistoryWriter
from python.simulation.native_identity_projection import project_native_world_ref
from python.tasking_contracts.common.decision_runtime import (
    DecisionRuntimeAgent,
    DecisionRuntimeMemberRef,
    DecisionRuntimeMemberReferenceError,
    DecisionRuntimeRoster,
)
from python.tasking_contracts.policy import (
    AgentBinding,
    FieldSpec,
    PolicyDescriptor,
    PolicyRuntimeBinding,
    validate_policy_admission,
)
from python.tasking_contracts.policy_checkpoint_resource import RAW_FILE_PROFILE


# This loadable resource selects the one state schema. Dynamic record contents
# are NOT part of the resource and are not recreated by loading these bytes.
NEUTRAL_TEXT_RECORD_CONTRACT_REF = "echelon_forge.neutral_text_record"
NEUTRAL_TEXT_RECORD_CONTRACT_VERSION = "1"
NEUTRAL_TEXT_RECORD_ARTIFACT = (
    f"{NEUTRAL_TEXT_RECORD_CONTRACT_REF}.v{NEUTRAL_TEXT_RECORD_CONTRACT_VERSION}\n".encode("ascii")
)
_NEUTRAL_ARTIFACT_PIN = ContentPin(RAW_FILE_PROFILE, raw_sha256(NEUTRAL_TEXT_RECORD_ARTIFACT))


class NeutralRecordTransferError(RuntimeError):
    """The selected record owner boundary refused the operation."""

    def __init__(self, code: str, diagnostic: str = "") -> None:
        self.code = code
        self.diagnostic = diagnostic
        super().__init__(f"{code}:{diagnostic}" if diagnostic else code)


@dataclass(frozen=True, eq=False)
class NativeRecordWorldSelection:
    """Independent caller selection of an actual owned World and its state."""

    owner: ef_py.RuntimeFacade | ef_py.RuntimeFacadeNativeBranch
    world_index: int | None
    world_ref: ef_py.RuntimeWorldRef
    expectation: ef_py.RuntimeNativeSnapshotExpectation


@dataclass(frozen=True, eq=False)
class NeutralTextRecordValue:
    text: str
    world_ref: ef_py.RuntimeWorldRef
    _world_expectation: ef_py.RuntimeNativeSnapshotExpectation
    # Historical source (detached value only), not current destination scope.
    copied_from: ef_py.RuntimeWorldRef | None = None


@dataclass(frozen=True, eq=False)
class NeutralRecordExpectation:
    """Point-in-time expectation of the concrete record owner, never a lease."""

    value: NeutralTextRecordValue | None
    _owner: ReferenceType[NeutralTextRecordOwner]
    _revision: object

    def __reduce_ex__(self, protocol: int) -> Any:
        raise TypeError("neutral_record.expectation_not_transferable")


@dataclass(frozen=True, eq=False)
class _RecordPublicationState:
    """One indivisible caller-serialized owner-state publication.

    The opaque revision expectation, actual record value, generation,
    monotonically indexed commit and bounded history publish together.
    No consumer observes a separate journal append or synthetic event.
    """

    generation: UUID
    revision_token: object
    revision: int
    value: NeutralTextRecordValue | None
    commits: tuple[NeutralRecordCommit, ...]
    max_retained_bytes: int | None = None


class NeutralTextRecordOwner:
    """A concrete resource-loadable local text record, with no decisions.

    The admitted Policy binding may reset/close it, but only an independently
    selected actual record endpoint and current World may write its contents.
    Reset clears the value, even for an identical reset context. An existing
    record is not implicitly moved, reloaded, or restored with the resource.
    """

    def __init__(self, artifact: bytes) -> None:
        if type(artifact) is not bytes or artifact != NEUTRAL_TEXT_RECORD_ARTIFACT:
            raise NeutralRecordTransferError("neutral_record.artifact_unsupported")
        self._closed = False
        self._current: _RecordPublicationState | None = None
        self._history: _RecordHistoryWriter | None = None
        self._history_member: DecisionRuntimeMemberRef | None = None
        self._history_faulted = False

    def reset(self, *, context: Any) -> None:
        if self._closed:
            raise NeutralRecordTransferError("neutral_record.closed")
        if self._history_faulted:
            raise NeutralRecordTransferError("neutral_record.durable_history_faulted")
        replacement = _RecordPublicationState(uuid4(), object(), 0, None, ())
        had_history = self._history is not None
        try:
            self._retire_history(RecordHistoryRetirement.RESET)
            self._current = replacement
        except BaseException:
            if had_history:
                self._quarantine_history()
            raise

    def decide(self, *, observation: Any, context: Any, dt: float) -> Any:
        raise NeutralRecordTransferError("neutral_record.decision_unsupported")

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._retire_history(RecordHistoryRetirement.CLOSED)
        finally:
            self._current = None

    def _quarantine_history(self) -> None:
        self._history_faulted = True
        self._current = None
        writer, self._history = self._history, None
        self._history_member = None
        if writer is not None:
            writer.close()

    def _retire_history(self, reason: RecordHistoryRetirement) -> None:
        writer = self._history
        if writer is None:
            return
        current = self._current
        try:
            if current is None or current.generation != writer.source.generation:
                raise NeutralRecordTransferError("neutral_record.durable_history_source_changed")
            writer.retire(current.revision, current.commits, reason)
            writer.close()
            self._history = None
            self._history_member = None
        except BaseException:
            self._quarantine_history()
            raise

    def _publish(self, state: _RecordPublicationState, endpoint: NeutralRecordEndpoint) -> None:
        if self._history_faulted:
            raise NeutralRecordTransferError("neutral_record.durable_history_faulted")
        writer = self._history
        current = self._current
        if writer is not None:
            if writer.source != _record_journal_source(endpoint, state) or self._history_member is None:
                raise NeutralRecordTransferError("neutral_record.durable_history_source_mismatch")
            # Revalidate the original opaque roster/member expectation too;
            # detached labels, matching pins and generation alone are not
            # a member admission. Recaptured equivalent member refs work.
            _, _, selected_owner = _resolve_record_member(
                endpoint.roster, self._history_member, endpoint.descriptor_pin, endpoint.artifact_pin,
            )
            if selected_owner is not self:
                raise NeutralRecordTransferError("neutral_record.durable_history_source_mismatch")
            try:
                if current is None or current.generation != writer.source.generation or state.generation != current.generation:
                    raise NeutralRecordTransferError("neutral_record.durable_history_source_changed")
                writer.append(current.revision, current.commits, state.commits[-1])
                self._current = state
            except BaseException:
                # The SQLite commit may already exist despite lost acknowledgment.
                # Never restore the old revision, retry or reset this owner.
                self._quarantine_history()
                raise
        else:
            self._current = state

    def capture(self) -> NeutralRecordExpectation:
        if self._current is None:
            raise NeutralRecordTransferError("neutral_record.not_live")
        return NeutralRecordExpectation(self._current.value, ref(self), self._current.revision_token)

    def is_current(self, expected: NeutralRecordExpectation) -> bool:
        return (
            type(expected) is NeutralRecordExpectation
            and isinstance(expected._owner, ReferenceType)
            and expected._owner() is self
            and self._current is not None
            and self._current.revision_token is expected._revision
            and self._current.value is expected.value
        )

    def __reduce_ex__(self, protocol: int) -> Any:
        raise TypeError("neutral_record.owner_not_transferable")


@dataclass(frozen=True, eq=False)
class NeutralRecordEndpoint:
    """Independently selected, live roster member/resource/record expectation."""

    roster: DecisionRuntimeRoster
    member: DecisionRuntimeMemberRef
    descriptor_pin: ContentPin
    artifact_pin: ContentPin
    expected: NeutralRecordExpectation


@dataclass(frozen=True)
class NeutralTextRecordReading:
    """Inert point-in-time value, not an expectation or owner handle.

    World identifiers and resource pins are detached value facts. The text is
    explicitly recorded caller data, not physical World truth.
    """

    text: str
    world_ref: ef_py.RuntimeWorldRef
    copied_from: ef_py.RuntimeWorldRef | None
    descriptor_pin: ContentPin
    artifact_pin: ContentPin


@dataclass(frozen=True, eq=False)
class NeutralRecordTransferResult:
    branch: ef_py.RuntimeFacadeNativeBranch
    record: NeutralRecordExpectation


@dataclass(frozen=True)
class _RecordResource:
    descriptor_pin: ContentPin
    artifact_pin: ContentPin
    policy: PolicyDescriptor
    owner_grant: AgentBinding


@dataclass(frozen=True, eq=False)
class _RecordCheckpointState:
    world: NativeRecordWorldSelection
    resource: _RecordResource
    text: str
    source_ref: ef_py.RuntimeWorldRef


class NeutralRecordCheckpoint:
    """An opaque local owner of private native branch and inert record history.

    The independently restored native branch, not the original live owner or
    a detached digest, backs this history. Closing it retires its private
    state. The checkpoint cannot be loaded as an artifact or serialized.
    """

    __slots__ = ("_state",)
    _state: _RecordCheckpointState | None

    def __init__(self) -> None:
        raise TypeError("neutral_record.checkpoint_owner_issued")

    @classmethod
    def _issue(cls, state: _RecordCheckpointState) -> NeutralRecordCheckpoint:
        checkpoint = object.__new__(cls)
        checkpoint._state = state
        return checkpoint

    def valid(self) -> bool:
        state = self._state
        if state is None:
            return False
        try:
            _check_world(state.world)
        except NeutralRecordTransferError:
            return False
        return True

    def close(self) -> None:
        self._state = None

    def __reduce_ex__(self, protocol: int) -> Any:
        raise TypeError("neutral_record.checkpoint_not_transferable")


def _resolve_record_member(
    roster: DecisionRuntimeRoster, member: DecisionRuntimeMemberRef,
    descriptor_pin: ContentPin, artifact_pin: ContentPin,
) -> tuple[DecisionRuntimeAgent, PolicyRuntimeBinding, NeutralTextRecordOwner]:
    """Resolve the exact actual admitted member/resource, without a revision refresh.

    Selected mutation and fixed read paths additionally require the original
    record expectation. Only the explicit progressing journal checks its
    independently bound owner generation instead of that record revision.
    """
    if (
        type(roster) is not DecisionRuntimeRoster
        or type(member) is not DecisionRuntimeMemberRef
        or type(descriptor_pin) is not ContentPin
        or type(artifact_pin) is not ContentPin
        or artifact_pin != _NEUTRAL_ARTIFACT_PIN
    ):
        raise NeutralRecordTransferError("neutral_record.endpoint_unsupported")
    try:
        agent = roster.agent(
            member,
            expected_checkpoint_descriptor_pin=descriptor_pin,
            expected_checkpoint_artifact_pin=artifact_pin,
        )
    except DecisionRuntimeMemberReferenceError as exc:
        raise NeutralRecordTransferError("neutral_record.member_rejected", exc.code) from exc
    binding = agent.model
    if (
        type(agent) is not DecisionRuntimeAgent
        or type(binding) is not PolicyRuntimeBinding
        or binding.policy.stateful is not True
        or type(binding.model) is not NeutralTextRecordOwner
    ):
        raise NeutralRecordTransferError("neutral_record.owner_unsupported")
    return agent, binding, binding.model


def _resolve_endpoint(
    endpoint: NeutralRecordEndpoint,
) -> tuple[DecisionRuntimeAgent, PolicyRuntimeBinding, NeutralTextRecordOwner]:
    if type(endpoint) is not NeutralRecordEndpoint:
        raise NeutralRecordTransferError("neutral_record.endpoint_unsupported")
    agent, binding, record = _resolve_record_member(
        endpoint.roster, endpoint.member, endpoint.descriptor_pin, endpoint.artifact_pin,
    )
    if not record.is_current(endpoint.expected):
        raise NeutralRecordTransferError("neutral_record.record_stale")
    return agent, binding, record


def _describe_observation_field(field: FieldSpec) -> ObservationFieldDescription:
    return ObservationFieldDescription(
        field.name, field.schema, field.shape, field.unit, field.source_layer, field.frame,
    )


class SelectedNeutralRecordMember:
    """Trusted initial exact endpoint selection for progressing member views.

    Reuse the actual roster/resource and record-generation boundary across
    journal and scoped Agency evidence. Legitimate record writes retain the
    generation; replacement, retirement or reset never refresh the selection.
    No initial record value or Native expectation is retained by this view.
    """

    def __init__(self, endpoint: NeutralRecordEndpoint) -> None:
        _, _, owner = _resolve_endpoint(endpoint)
        current = owner._current
        if current is None:
            raise NeutralRecordTransferError("neutral_record.not_live")
        self._roster = endpoint.roster
        self._member = endpoint.member
        self._owner = owner
        self._generation = current.generation
        self._descriptor_pin = endpoint.descriptor_pin
        self._artifact_pin = endpoint.artifact_pin

    @property
    def generation(self) -> UUID:
        return self._generation

    def _current(
        self, generation_error: str,
    ) -> tuple[DecisionRuntimeAgent, PolicyRuntimeBinding, _RecordPublicationState]:
        agent, binding, owner = _resolve_record_member(
            self._roster, self._member, self._descriptor_pin, self._artifact_pin,
        )
        state = owner._current
        if owner is not self._owner or state is None or state.generation != self._generation:
            raise NeutralRecordTransferError(generation_error)
        return agent, binding, state

    def describe_admission(self, scope: LocalOwnerServiceSelection) -> AgencyMemberAdmissionEvidence:
        """Project actual existing member admission, never issue a new admission."""
        agent, binding, _ = self._current("neutral_record.member_generation_not_current")
        # Roster.agent's live-member gate has validated the actual assignment
        # and Policy admission through the existing binding owner. The
        # independently selected consumed resource pins were also checked.
        policy, admission = binding.policy, binding.admission
        checkpoint = admission.checkpoint
        if checkpoint is None:
            raise NeutralRecordTransferError("neutral_record.member_resource_unavailable")
        observation, action = policy.observation, policy.action
        source = AgencyMemberSource(
            scope, self._generation, self._member.agent_id, self._member.reset_index,
            self._descriptor_pin, self._artifact_pin,
        )
        return AgencyMemberAdmissionEvidence(
            source=source,
            policy_id=policy.policy_id,
            policy_version=policy.version,
            role_id=agent.spec.role_id,
            domain=agent.spec.domain,
            admission_schema_version=admission.schema_version,
            checkpoint_ref=checkpoint.checkpoint_ref,
            checkpoint_owner_ref=checkpoint.owner_ref,
            stateful=policy.stateful,
            scheduler_status=agent.status,
            scheduler_decision_period_s=agent.spec.decision_period_s,
            observation=ObservationContractDescription(
                observation.view_ref, observation.major, observation.minor,
                tuple(_describe_observation_field(field) for field in observation.required),
                tuple(_describe_observation_field(field) for field in observation.optional),
                observation.requires_owner_input,
                admission.observation_view_ref, admission.observation_view_schema_version,
            ),
            action=ActionContractDescription(
                action.interface_ref, action.major, action.minor, action.dimension,
                action.authority_scope, action.timing,
            ),
        )


class SelectedNeutralRecordJournal:
    """Owner-side selection of one actual record reset generation.

    Independent exact member/resource expectations are checked at selection
    and for every read. Unlike the fixed record path this explicitly allows
    progressing revisions but never rebinding to another owner/generation.
    """

    def __init__(self, endpoint: NeutralRecordEndpoint) -> None:
        self._selected = SelectedNeutralRecordMember(endpoint)
        self._delivery_lease: tuple[_RecordHistoryWriter, UUID, object] | None = None
        self._source = _record_journal_source(
            endpoint, self._selected._current("neutral_record.journal_generation_not_current")[2],
        )

    @property
    def source(self) -> RecordJournalSource:
        return self._source

    def _current(self) -> _RecordPublicationState:
        state = self._selected._current("neutral_record.journal_generation_not_current")[2]
        if state.max_retained_bytes != self._source.max_retained_bytes:
            # An explicitly selected v2 byte-bounded history never silently
            # changes an already selected v1 reader's retention guarantee.
            raise NeutralRecordTransferError("neutral_record.journal_retention_profile_changed")
        return state

    def require_current(self) -> None:
        """Check the selected actual owner lifetime without sampling or delivery."""
        self._current()

    def _delivery_history(self) -> tuple[_RecordPublicationState, _RecordHistoryWriter]:
        state = self._current()
        owner = self._selected._owner
        writer = owner._history
        if (writer is None or writer.source != self._source or self._source.max_retained_bytes is None
                or owner._history_member is None):
            raise NeutralRecordTransferError("neutral_record.durable_delivery_history_unavailable")
        # Current reader/member and original actual writer membership are
        # independently resolved; detached matching source labels are not admission.
        _, _, original_owner = _resolve_record_member(
            self._selected._roster, owner._history_member, self._source.descriptor_pin, self._source.artifact_pin,
        )
        if original_owner is not owner:
            raise NeutralRecordTransferError("neutral_record.durable_history_source_mismatch")
        return state, writer

    def _open_delivery_checkpoint(self, checkpoint: RecordDeliveryCheckpoint, *, resume: bool) -> None:
        state, writer = self._delivery_history()
        subscription = checkpoint.selection.subscription_id
        if self._delivery_lease is not None:
            raise NeutralRecordTransferError("neutral_record.delivery_access_already_acquired")
        lease = writer.claim_delivery_access(subscription, resume=resume)
        try:
            if resume:
                # Verify the independently selected acknowledgment against
                # the real owner's existing durable row; do not register
                # or update a checkpoint during live reattachment.
                writer.require_delivery_checkpoint(state.revision, state.commits, checkpoint)
            else:
                writer.register_delivery_checkpoint(state.revision, state.commits, checkpoint)
        except BaseException:
            writer.release_delivery_access(subscription, lease)
            raise
        self._delivery_lease = writer, subscription, lease

    def _bound_delivery_history(
        self, checkpoint: RecordDeliveryCheckpoint,
    ) -> tuple[_RecordPublicationState, _RecordHistoryWriter]:
        state, writer = self._delivery_history()
        bound = self._delivery_lease
        if (bound is None or bound[0] is not writer
                or bound[1] != checkpoint.selection.subscription_id):
            raise NeutralRecordTransferError("neutral_record.delivery_access_not_current")
        writer.require_delivery_access(bound[1], bound[2])
        return state, writer

    def _require_delivery_checkpoint(self, checkpoint: RecordDeliveryCheckpoint) -> None:
        state, writer = self._bound_delivery_history(checkpoint)
        writer.require_delivery_checkpoint(state.revision, state.commits, checkpoint)

    def _acknowledge_delivery_checkpoint(
        self, previous: RecordDeliveryCheckpoint, next_checkpoint: RecordDeliveryCheckpoint,
    ) -> None:
        state, writer = self._bound_delivery_history(previous)
        writer.acknowledge_delivery_checkpoint(state.revision, state.commits, previous, next_checkpoint)

    def _release_delivery_access(self) -> None:
        bound, self._delivery_lease = self._delivery_lease, None
        if bound is not None:
            # Exact release intentionally does not require the previous
            # owner to be live. It cannot release any successor access.
            writer, subscription, lease = bound
            writer.release_delivery_access(subscription, lease)

    def snapshot(self) -> NeutralRecordJournalSnapshot:
        state = self._current()
        # One immutable owner-state publication: no separate calls for the
        # current value and cursor, regardless of earlier eviction.
        return NeutralRecordJournalSnapshot(
            RecordJournalCursor(self._source, state.revision),
            state.commits[-1] if state.commits else None,
        )

    def read_events(
        self, *, after: RecordJournalCursor, limit: int, max_bytes: int | None = None,
    ) -> NeutralRecordJournalPage:
        state = self._current()
        return project_record_journal_page(
            RecordJournalCursor(self._source, state.revision), state.commits,
            after=after, limit=limit, max_bytes=max_bytes,
        )


def _record_journal_source(endpoint: NeutralRecordEndpoint, state: _RecordPublicationState) -> RecordJournalSource:
    return RecordJournalSource(
        NEUTRAL_RECORD_JOURNAL_SERVICE if state.max_retained_bytes is None else NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE,
        state.generation, endpoint.member.agent_id,
        endpoint.member.reset_index, endpoint.descriptor_pin, endpoint.artifact_pin,
        state.max_retained_bytes,
    )


def enable_neutral_record_durable_history(
    endpoint: NeutralRecordEndpoint, path: Path, *, max_retained_bytes: int | None = None,
) -> RecordJournalSource:
    """Trusted exclusive selection of a fresh actual owner generation.

    There is no history writer handle, historical reattachment or replay. An
    unsuccessful reservation leaves the owner unchanged; once a new file is
    reserved, any initialization failure permanently quarantines this owner.
    Explicit v2 byte retention selects a new profile for the same still-empty
    generation, invalidating prior v1 progressing journal access.
    """
    _, _, owner = _resolve_endpoint(endpoint)
    state = owner._current
    if state is None or state.revision != 0 or state.value is not None or owner._history is not None:
        raise NeutralRecordTransferError("neutral_record.durable_history_requires_empty_generation")
    if max_retained_bytes is not None and not valid_record_byte_limit(max_retained_bytes):
        raise NeutralRecordTransferError("neutral_record.durable_history_byte_limit_invalid")
    replacement = replace(state, max_retained_bytes=max_retained_bytes)
    source = _record_journal_source(endpoint, replacement)
    path = Path(path).absolute()
    reserved = path.open("xb")
    try:
        reserved.close()
        owner._history = _RecordHistoryWriter(path, source)
        owner._history_member = endpoint.member
        _resolve_endpoint(endpoint)
        owner._current = replacement
    except BaseException:
        owner._quarantine_history()
        raise
    return source


def _resource(endpoint: NeutralRecordEndpoint, binding: PolicyRuntimeBinding) -> _RecordResource:
    # Compatibility values only: retain no live admission receipt or original
    # binding. Every destination must independently resolve its actual owner.
    return _RecordResource(
        endpoint.descriptor_pin, endpoint.artifact_pin, binding.policy,
        validate_policy_admission(binding.policy, binding.admission),
    )


def _check_world(
    world: NativeRecordWorldSelection,
    attachment: NeutralTextRecordValue | None = None,
) -> None:
    if (
        type(world) is not NativeRecordWorldSelection
        or type(world.world_ref) is not ef_py.RuntimeWorldRef
        or type(world.expectation) is not ef_py.RuntimeNativeSnapshotExpectation
    ):
        raise NeutralRecordTransferError("neutral_record.world_selection_invalid")
    native = world.owner
    if type(native) is ef_py.RuntimeFacade:
        if (
            type(world.world_index) is not int
            or not 0 <= world.world_index < native.world_count()
        ):
            raise NeutralRecordTransferError("neutral_record.world_index_invalid")
        # The slot is a detached value; the issuer still has to confirm this
        # exact expected ref. Avoid acquiring a new ref on a failed owner.
        if world.world_ref.world_slot != world.world_index:
            raise NeutralRecordTransferError("neutral_record.world_ref_not_current")

        def check(expected):
            return native.validate_native_snapshot_expectation(world.world_index, expected)
    elif type(native) is ef_py.RuntimeFacadeNativeBranch and world.world_index is None:
        check = native.validate_snapshot_expectation
    else:
        raise NeutralRecordTransferError("neutral_record.world_owner_unsupported")

    # The public value must identify the selected owner/slot, not just *any*
    # current World on the same facade. Native state currentness is separate.
    if not native.runtime_world_ref_is_current(world.world_ref):
        raise NeutralRecordTransferError("neutral_record.world_ref_not_current")
    result = check(world.expectation)
    if not result.current():
        raise NeutralRecordTransferError("neutral_record.world_state_not_current", result.diagnostic)
    if attachment is not None:
        if attachment.world_ref != world.world_ref:
            raise NeutralRecordTransferError("neutral_record.world_attachment_mismatch")
        result = check(attachment._world_expectation)
        if not result.current():
            raise NeutralRecordTransferError(
                "neutral_record.world_attachment_stale", result.diagnostic,
            )


def read_world_record(
    world: NativeRecordWorldSelection,
    endpoint: NeutralRecordEndpoint,
) -> NeutralTextRecordReading:
    """Read one selected actual current record on its selected World state.

    Reuse the existing admitted resource/member and record revision checks,
    including the actual native World and attachment checks. The fixed
    selection is never refreshed. All owner access must be caller-serialized,
    as for the existing local record boundary. No live expectation, owner
    callback, model, roster, branch or transfer capability is returned.
    """
    _resolve_endpoint(endpoint)
    value = endpoint.expected.value
    if value is None:
        raise NeutralRecordTransferError("neutral_record.source_empty")
    _check_world(world, value)
    return NeutralTextRecordReading(
        value.text, value.world_ref, value.copied_from, endpoint.descriptor_pin, endpoint.artifact_pin,
    )


def _prepare_record(
    owner: NeutralTextRecordOwner,
    value: NeutralTextRecordValue,
    kind: RecordCommitKind,
) -> tuple[_RecordPublicationState, NeutralRecordExpectation]:
    # Prepare evidence with the values that the actual owner is about to
    # commit. Neither preparation nor a failed mutation appends an event.
    current = owner._current
    if current is None:
        raise NeutralRecordTransferError("neutral_record.not_live")
    if current.revision == MAX_RECORD_REVISION:
        raise NeutralRecordTransferError("neutral_record.revision_exhausted")
    revision = current.revision + 1
    world_identity, _ = project_native_world_ref(value.world_ref)
    copied_from = None
    if value.copied_from is not None:
        copied_from, _ = project_native_world_ref(value.copied_from)
    commit = NeutralRecordCommit(revision, kind, value.text, world_identity, copied_from)
    revision_token = object()
    try:
        retained = retain_record_commits((*current.commits, commit), max_retained_bytes=current.max_retained_bytes)
    except RecordJournalRefusal as error:
        # Deterministic quota refusal before storage or memory mutation:
        # no uncertain outcome, no revision or eviction, no quarantine.
        raise NeutralRecordTransferError("neutral_record.record_byte_quota_exceeded") from error
    state = _RecordPublicationState(
        current.generation, revision_token, revision, value, retained, current.max_retained_bytes,
    )
    return state, NeutralRecordExpectation(value, ref(owner), revision_token)


def record_world_text(
    endpoint: NeutralRecordEndpoint,
    world: NativeRecordWorldSelection,
    text: str,
) -> NeutralRecordExpectation:
    """Write one plain text value at an actual current World/record boundary."""

    if type(text) is not str:
        raise NeutralRecordTransferError("neutral_record.text_invalid")
    _, _, owner = _resolve_endpoint(endpoint)
    _check_world(world)
    state, expected = _prepare_record(
        owner, NeutralTextRecordValue(text, world.world_ref, world.expectation), RecordCommitKind.WRITE,
    )
    # Recheck the selected actual member immediately before owner publication.
    _resolve_endpoint(endpoint)
    owner._publish(state, endpoint)
    return expected


def _fork(world: NativeRecordWorldSelection, digest: str, horizon: int) -> Any:
    native = world.owner
    if type(native) is ef_py.RuntimeFacade:
        return native.fork_native_branch_if_current(
            world.world_index, world.expectation, digest, horizon,
        )
    return native.fork_native_branch_if_current(world.expectation, digest, horizon)


def _child_selection(
    child: ef_py.RuntimeFacadeNativeBranch | None, source: NativeRecordWorldSelection,
) -> NativeRecordWorldSelection:
    if child is None or not child.valid():
        raise NeutralRecordTransferError("neutral_record.native_child_unavailable")
    child_ref = child.runtime_world_ref()
    if child_ref == source.world_ref:
        raise NeutralRecordTransferError("neutral_record.native_child_not_distinct")
    selection = NativeRecordWorldSelection(child, None, child_ref, child.snapshot_expectation())
    _check_world(selection)
    return selection


def transfer_world_record(
    world: NativeRecordWorldSelection,
    source: NeutralRecordEndpoint,
    destination: NeutralRecordEndpoint,
    *,
    intervention_digest: str,
    horizon: int,
) -> NeutralRecordTransferResult:
    """Copy an actual current World + attached record to fresh distinct owners.

    The receiver already exists and has an admitted compatible resource; no
    model loader or scheduler step runs. Keep the native child private until
    the record is prepared and all currentness checks pass. Under this
    synchronous, non-reentrant boundary, refusal leaves the destination record
    empty; there is no general joint transaction, rollback or concurrent lease.
    """

    if (
        type(intervention_digest) is not str or type(horizon) is not int
        or horizon <= 0 or horizon >= 2**64
    ):
        raise NeutralRecordTransferError("neutral_record.fork_request_invalid")
    source_agent, source_binding, source_owner = _resolve_endpoint(source)
    destination_agent, destination_binding, destination_owner = _resolve_endpoint(destination)
    if (
        source_agent is destination_agent or source_binding is destination_binding
        or source_owner is destination_owner
    ):
        raise NeutralRecordTransferError("neutral_record.destination_not_distinct")
    if _resource(source, source_binding) != _resource(destination, destination_binding):
        raise NeutralRecordTransferError("neutral_record.destination_incompatible")
    source_value = source.expected.value
    if source_value is None:
        raise NeutralRecordTransferError("neutral_record.source_empty")
    if destination.expected.value is not None:
        raise NeutralRecordTransferError("neutral_record.destination_not_empty")
    _check_world(world, source_value)

    fork = _fork(world, intervention_digest, horizon)
    if fork.status != ef_py.RuntimeNativeBranchForkStatus.Forked:
        raise NeutralRecordTransferError("neutral_record.native_fork_refused", fork.diagnostic)
    child = _child_selection(fork.take_branch(), world)
    # The existing native fork verified the complete supported canonical
    # payload; the new record receives a *child* attachment, not the parent's
    # live expectation. Keep only historical parent identity as provenance.
    state, expected = _prepare_record(
        destination_owner,
        NeutralTextRecordValue(
            source_value.text, child.world_ref, child.expectation, source_value.world_ref,
        ),
        RecordCommitKind.TRANSFER,
    )
    result = NeutralRecordTransferResult(child.owner, expected)
    # Do not expose the child or replace an independently updated receiver.
    _check_world(world, source_value)
    _resolve_endpoint(source)
    _resolve_endpoint(destination)
    destination_owner._publish(state, destination)
    return result


def capture_world_record_checkpoint(
    world: NativeRecordWorldSelection, source: NeutralRecordEndpoint,
) -> NeutralRecordCheckpoint:
    """Capture current branch/record history, backed by its private native clone.

    Only the maintained native branch checkpoint operation is selected: it
    preserves that branch's existing continuation state rather than choosing
    a new intervention/horizon. The captured record value and compatibility
    facts are retained, not the original member epoch or live owner authority.
    """
    _, binding, _ = _resolve_endpoint(source)
    value = source.expected.value
    if value is None:
        raise NeutralRecordTransferError("neutral_record.source_empty")
    _check_world(world, value)
    if type(world.owner) is not ef_py.RuntimeFacadeNativeBranch:
        raise NeutralRecordTransferError("neutral_record.checkpoint_source_not_branch")
    resource = _resource(source, binding)
    # The native checkpoint clones the already admitted canonical state and
    # continuation locally. Never retain the source branch as history.
    private_world = _child_selection(world.owner.checkpoint(), world)
    _check_world(world, value)
    _resolve_endpoint(source)
    return NeutralRecordCheckpoint._issue(
        _RecordCheckpointState(private_world, resource, value.text, world.world_ref),
    )


def _current_checkpoint(checkpoint: NeutralRecordCheckpoint) -> _RecordCheckpointState:
    if type(checkpoint) is not NeutralRecordCheckpoint:
        raise NeutralRecordTransferError("neutral_record.checkpoint_owner_unsupported")
    state = checkpoint._state
    if state is None:
        raise NeutralRecordTransferError("neutral_record.checkpoint_retired")
    _check_world(state.world)
    return state


def describe_world_record_checkpoint(checkpoint: NeutralRecordCheckpoint) -> NeutralRecordCheckpointMetadata:
    """Inspect detached metadata of the current private captured clone only.

    The existing checkpoint owner checks the exact branch expectation before
    reading its facts. No clone is made; no record text, live expectation,
    native owner, payload, or destination authority is returned. Caller
    serialization is the same as at the capture and restoration boundary.
    """
    captured = _current_checkpoint(checkpoint)
    facts = captured.world.expectation.facts
    source_identity, _ = project_native_world_ref(captured.source_ref)
    captured_identity, _ = project_native_world_ref(captured.world.world_ref)
    return NeutralRecordCheckpointMetadata(
        historical_source_world=source_identity,
        captured_state_world=captured_identity,
        step=facts.step,
        state_digest=facts.state_digest,
        event_cursor=facts.event_cursor,
        rng_digest=facts.rng_digest,
        terminated=facts.terminated,
        episode_seed=facts.episode_seed,
        descriptor_pin=captured.resource.descriptor_pin,
        artifact_pin=captured.resource.artifact_pin,
    )


def describe_world_record_checkpoint_text_state(
    checkpoint: NeutralRecordCheckpoint,
) -> NeutralRecordCheckpointTextState:
    """Trusted owner selects explicit inert record text, never native state.

    The actual captured private branch and record history must still be
    current. Keep this explicit data-bearing export separate from the
    metadata-only Consumer read, with identical caller serialization.
    """
    captured = _current_checkpoint(checkpoint)
    return NeutralRecordCheckpointTextState(
        describe_world_record_checkpoint(checkpoint), captured.text,
    )


def import_world_record_checkpoint_text_state(
    data: bytes,
    world: NativeRecordWorldSelection,
    destination: NeutralRecordEndpoint,
    *,
    selection: PinnedByteSelection,
) -> NeutralRecordExpectation:
    """Import only selected recorded text into an actual empty admitted owner.

    The caller independently selects the entire artifact and the actual
    destination World, member, admission/resource and record revision. Native
    snapshot facts must match the captured facts, without implying complete
    native-state or continuation equivalence. No World is created, restored
    or advanced. No source grant, Policy or old attachment is imported.
    """
    artifact = read_checkpoint_text_state_bytes(data, selection=selection)
    state = artifact.state
    _, binding, _ = _resolve_endpoint(destination)
    resource = _resource(destination, binding)
    if (
        resource.descriptor_pin != state.metadata.descriptor_pin
        or resource.artifact_pin != state.metadata.artifact_pin
    ):
        raise NeutralRecordTransferError("neutral_record.destination_incompatible")
    if destination.expected.value is not None:
        raise NeutralRecordTransferError("neutral_record.destination_not_empty")
    _check_world(world)
    facts = world.expectation.facts
    if (
        facts.step, facts.state_digest, facts.event_cursor, facts.rng_digest,
        facts.terminated, facts.episode_seed,
    ) != (
        state.metadata.step, state.metadata.state_digest, state.metadata.event_cursor,
        state.metadata.rng_digest, state.metadata.terminated, state.metadata.episode_seed,
    ):
        raise NeutralRecordTransferError("neutral_record.destination_snapshot_facts_mismatch")
    # Reuse actual record publication and current owner/World checks. This is
    # text import, not the native World+record transfer path, so do not create
    # a copied_from native World ref or resurrect any prior owner's identity.
    return record_world_text(destination, world, state.text)


def restore_world_record_checkpoint(
    checkpoint: NeutralRecordCheckpoint, destination: NeutralRecordEndpoint,
) -> NeutralRecordTransferResult:
    """Restore captured native/record history into independently selected owners.

    This supported restoration uses only the checkpoint's private, live
    branch and immutable record, so the original owner may have changed or
    retired. The fresh empty receiver supplies its own current member and
    compatible admission/resource selection; no model reload or scheduler
    continuation occurs. The checkpoint and its private native state remain
    unchanged and can produce further distinct restored owners until close.
    """
    captured = _current_checkpoint(checkpoint)
    _, binding, owner = _resolve_endpoint(destination)
    if _resource(destination, binding) != captured.resource:
        raise NeutralRecordTransferError("neutral_record.destination_incompatible")
    if destination.expected.value is not None:
        raise NeutralRecordTransferError("neutral_record.destination_not_empty")
    child = _child_selection(captured.world.owner.checkpoint(), captured.world)
    # Retain just historical source identity; issue new owner state facts and
    # a revision for the restored record, never resurrect the source epoch.
    state, expected = _prepare_record(
        owner, NeutralTextRecordValue(
            captured.text, child.world_ref, child.expectation, captured.source_ref,
        ),
        RecordCommitKind.RESTORE,
    )
    result = NeutralRecordTransferResult(child.owner, expected)
    if _current_checkpoint(checkpoint) is not captured:
        raise NeutralRecordTransferError("neutral_record.checkpoint_stale")
    _resolve_endpoint(destination)
    owner._publish(state, destination)
    return result


__all__ = [
    "NEUTRAL_TEXT_RECORD_ARTIFACT",
    "NativeRecordWorldSelection",
    "NeutralRecordEndpoint",
    "NeutralRecordExpectation",
    "NeutralRecordCheckpoint",
    "NeutralRecordTransferError",
    "NeutralRecordTransferResult",
    "NeutralTextRecordOwner",
    "NeutralTextRecordValue",
    "SelectedNeutralRecordJournal",
    "SelectedNeutralRecordMember",
    "capture_world_record_checkpoint",
    "describe_world_record_checkpoint",
    "describe_world_record_checkpoint_text_state",
    "enable_neutral_record_durable_history",
    "import_world_record_checkpoint_text_state",
    "record_world_text",
    "restore_world_record_checkpoint",
    "transfer_world_record",
]
