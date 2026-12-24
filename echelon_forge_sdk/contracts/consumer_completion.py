"""Detached selected runtime completion status values, not operation execution.

Only a supported live owner route can establish current completion evidence.
Construction or retention of these values neither grants access nor conveys
durability, authorization, freshness on a later read, or generic admission.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerServiceSelection, OperationAdmission, OperationProgress,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    RuntimeIdentityArtifactSelection, VerifiedRuntimeIdentityArtifact, read_verified_runtime_identity,
)


ROOM_COMPLETION_STATUS_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.SESSION_LIFECYCLE,
    "ef.runtime.ordinary_room_temperature.selected_completion_status",
    "1",
)


def _verified_identity(ref: VerifiedRuntimeIdentityArtifact | None, kind: str) -> VerifiedRuntimeIdentityArtifact:
    if (type(ref) is not VerifiedRuntimeIdentityArtifact
            or type(ref.selection) is not RuntimeIdentityArtifactSelection or ref.selection.kind != kind):
        raise TypeError(f"expected detached {kind} artifact")
    # Validate exact bytes and recover immutable decoded values from those
    # bytes rather than trusting a caller-supplied decoded mapping.
    return read_verified_runtime_identity(ref.data, selection=ref.selection)


@dataclass(frozen=True)
class SelectedRuntimeCompletion:
    """Independent passive source and result target for a selected operation.

    These identity values are not proof that the selection was admitted or
    the result was ever issued. A live route has its own trusted selection.
    """

    entity_ref: VerifiedRuntimeIdentityArtifact = field(repr=False)
    request_ref: VerifiedRuntimeIdentityArtifact = field(repr=False)
    result_ref: VerifiedRuntimeIdentityArtifact = field(repr=False)

    def __post_init__(self) -> None:
        entity = _verified_identity(self.entity_ref, "runtime_entity_ref")
        request = _verified_identity(self.request_ref, "runtime_request_ref")
        result = _verified_identity(self.result_ref, "runtime_result_ref")
        if (entity.value["world"] != request.value["episode"]["world"]
                or result.value["request"] != request.value):
            raise ValueError("completion identity linkage mismatch")
        object.__setattr__(self, "entity_ref", entity)
        object.__setattr__(self, "request_ref", request)
        object.__setattr__(self, "result_ref", result)


@dataclass(frozen=True)
class PublishedRoomCompletion:
    """The selected successful owner publication, observed synchronously.

    Scope is the Native single selected ordinary-room completion contract,
    not a promise about arbitrary runtime effects or a batch outcome.
    """

    selected: SelectedRuntimeCompletion
    publication_index: int

    def __post_init__(self) -> None:
        if type(self.selected) is not SelectedRuntimeCompletion:
            raise TypeError("expected exact selected runtime completion")
        if type(self.publication_index) is not int or not 0 <= self.publication_index < (1 << 64):
            raise ValueError("publication index must be uint64")


@dataclass(frozen=True)
class SelectedRoomCompletionStatus:
    """Point-in-time owner evidence or explicit lack of current status.

    The exact selected result is never replaced with the owner's latest other
    result. Loss of current evidence is not a negative historical verdict:
    previous returned values remain detached historical observations.
    """

    selected: SelectedRuntimeCompletion
    terminal_outcome: PublishedRoomCompletion | None = None

    def __post_init__(self) -> None:
        if type(self.selected) is not SelectedRuntimeCompletion:
            raise TypeError("expected exact selected runtime completion")
        if self.terminal_outcome is not None and (
            type(self.terminal_outcome) is not PublishedRoomCompletion
            or self.terminal_outcome.selected != self.selected
        ):
            raise ValueError("completion outcome does not match exact selection")

    @property
    def admission(self) -> OperationAdmission:
        return OperationAdmission.ADMITTED if self.terminal_outcome is not None else OperationAdmission.UNKNOWN

    @property
    def progress(self) -> OperationProgress:
        return (
            OperationProgress.TERMINAL
            if self.terminal_outcome is not None else OperationProgress.STATUS_UNAVAILABLE
        )

    @property
    def request_ref(self) -> VerifiedRuntimeIdentityArtifact | None:
        return self.selected.request_ref if self.terminal_outcome is not None else None


ROOM_STEP_STATUS_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.SESSION_LIFECYCLE,
    "ef.runtime.ordinary_room_temperature.admitted_step_status",
    "1",
)


@dataclass(frozen=True)
class SelectedRuntimeStep:
    """Passive exact pre-effect reservation target and Native publication position."""

    entity_ref: VerifiedRuntimeIdentityArtifact = field(repr=False)
    request_ref: VerifiedRuntimeIdentityArtifact = field(repr=False)
    before_publication_index: int

    def __post_init__(self) -> None:
        entity = _verified_identity(self.entity_ref, "runtime_entity_ref")
        request = _verified_identity(self.request_ref, "runtime_request_ref")
        if entity.value["world"] != request.value["episode"]["world"]:
            raise ValueError("step identity linkage mismatch")
        if type(self.before_publication_index) is not int or not 0 <= self.before_publication_index < (1 << 64) - 1:
            raise ValueError("pre-effect publication index cannot exhaust uint64")
        object.__setattr__(self, "entity_ref", entity)
        object.__setattr__(self, "request_ref", request)


class RoomStepRecordState(str, Enum):
    ADMITTED = "admitted"
    PUBLISHED = "published"
    NOT_EXECUTED = "not_executed"
    OUTCOME_UNAVAILABLE = "outcome_unavailable"
    NOT_RETAINED = "not_retained"


@dataclass(frozen=True)
class RoomStepNotExecuted:
    """Exact admitted request never reached its execution boundary.

    This does not claim no unrelated owner mutation or world effect occurred.
    """

    selected: SelectedRuntimeStep

    def __post_init__(self) -> None:
        if type(self.selected) is not SelectedRuntimeStep:
            raise TypeError("expected exact selected runtime step")


@dataclass(frozen=True)
class RetainedRoomStepStatus:
    """Detached status of the bounded Native owner admission record.

    Only the actual prebound owner creates authoritative observations. Value
    construction, previous records, and identity digests confer no access.
    """

    selected: SelectedRuntimeStep
    state: RoomStepRecordState
    terminal_outcome: PublishedRoomCompletion | RoomStepNotExecuted | None = None
    # Owner-issued one terminal identity. Even an unavailable effect outcome
    # can have its completed owner adjudication identity without a live result.
    terminal_result_ref: VerifiedRuntimeIdentityArtifact | None = None

    def __post_init__(self) -> None:
        if type(self.selected) is not SelectedRuntimeStep or type(self.state) is not RoomStepRecordState:
            raise TypeError("expected exact selected runtime step and record state")
        if self.state in (RoomStepRecordState.ADMITTED, RoomStepRecordState.NOT_RETAINED):
            if self.terminal_result_ref is not None:
                raise ValueError("nonterminal or unretained state cannot have a retained result identity")
        else:
            result = _verified_identity(self.terminal_result_ref, "runtime_result_ref")
            if result.value["request"] != self.selected.request_ref.value:
                raise ValueError("terminal result identity does not match selected request")
            object.__setattr__(self, "terminal_result_ref", result)
        if self.state is RoomStepRecordState.PUBLISHED:
            outcome = self.terminal_outcome
            if (type(outcome) is not PublishedRoomCompletion
                    or outcome.selected.entity_ref != self.selected.entity_ref
                    or outcome.selected.request_ref != self.selected.request_ref
                    or outcome.selected.result_ref != self.terminal_result_ref
                    or outcome.publication_index != self.selected.before_publication_index + 1):
                raise ValueError("published result does not match exact pre-effect selection")
        elif self.state is RoomStepRecordState.NOT_EXECUTED:
            if type(self.terminal_outcome) is not RoomStepNotExecuted or self.terminal_outcome.selected != self.selected:
                raise ValueError("not-executed outcome does not match exact pre-effect selection")
        elif self.terminal_outcome is not None:
            raise ValueError("step state has no authoritative terminal outcome")

    @property
    def admission(self) -> OperationAdmission:
        return OperationAdmission.UNKNOWN if self.state is RoomStepRecordState.NOT_RETAINED else OperationAdmission.ADMITTED

    @property
    def progress(self) -> OperationProgress:
        if self.state is RoomStepRecordState.ADMITTED:
            return OperationProgress.PENDING
        if self.state in (RoomStepRecordState.PUBLISHED, RoomStepRecordState.NOT_EXECUTED):
            return OperationProgress.TERMINAL
        return OperationProgress.STATUS_UNAVAILABLE

    @property
    def request_ref(self) -> VerifiedRuntimeIdentityArtifact | None:
        return self.selected.request_ref if self.admission is OperationAdmission.ADMITTED else None
