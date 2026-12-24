"""Selected durable Native operation recovery values.

These records distinguish durable owner admission and a durable intent to
enter execution from a durable actual owner terminal adjudication. No local
read-attempt metadata, live status, operation retry, owner reconstruction or
authority follows from reading this history.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from uuid import UUID

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_completion import (
    RetainedRoomStepStatus, RoomStepRecordState, SelectedRuntimeStep, _verified_identity,
)
from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerServiceSelection, OperationAdmission, OperationProgress,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import VerifiedRuntimeIdentityArtifact


ROOM_STEP_RECOVERY_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.SESSION_LIFECYCLE,
    "ef.runtime.ordinary_room_temperature.durable_step_recovery",
    "1",
)
MAX_ROOM_STEP_RECORDS = 4096


class RoomStepJournalError(RuntimeError):
    """Exact journal/selection unavailable; never an operation outcome."""


class RoomStepJournalCapacityError(RoomStepJournalError):
    """No new durable admission can be reserved; history is not evicted."""


@dataclass(frozen=True)
class RoomStepJournalSelection:
    """Trusted independently selected namespace, exact owner source and bound."""

    journal_id: UUID
    source: VerifiedRuntimeIdentityArtifact = field(repr=False)
    capacity: int

    def __post_init__(self) -> None:
        if type(self.journal_id) is not UUID or self.journal_id.int == 0:
            raise ValueError("nonzero independent journal UUID required")
        if type(self.capacity) is not int or not 0 < self.capacity <= MAX_ROOM_STEP_RECORDS:
            raise ValueError("invalid room step journal capacity")
        object.__setattr__(self, "source", _verified_identity(self.source, "runtime_entity_ref"))


@dataclass(frozen=True)
class DurableRoomStepRef:
    """Exact independently selected record; not a live owner access grant."""

    journal: RoomStepJournalSelection
    selected: SelectedRuntimeStep

    def __post_init__(self) -> None:
        if (type(self.journal) is not RoomStepJournalSelection or type(self.selected) is not SelectedRuntimeStep
                or self.journal.source != self.selected.entity_ref):
            raise ValueError("durable room step source differs from journal selection")


class DurableRoomStepPhase(str, Enum):
    ADMISSION_DURABLE = "admission_durable"
    EXECUTION_INTENT_DURABLE = "execution_intent_durable"
    TERMINAL_DURABLE = "terminal_durable"
    NOT_RETAINED = "not_retained"


@dataclass(frozen=True)
class DurableRoomStepRecovery:
    """Point-in-time durable history, not the live pending/effect state."""

    reference: DurableRoomStepRef
    phase: DurableRoomStepPhase
    execution_intent_recorded: bool | None
    terminal_status: RetainedRoomStepStatus | None = None

    def __post_init__(self) -> None:
        if type(self.reference) is not DurableRoomStepRef or type(self.phase) is not DurableRoomStepPhase:
            raise TypeError("exact durable room step reference and phase required")
        if self.phase is DurableRoomStepPhase.NOT_RETAINED:
            if self.execution_intent_recorded is not None or self.terminal_status is not None:
                raise ValueError("unretained record has no owner evidence")
            return
        if type(self.execution_intent_recorded) is not bool:
            raise TypeError("exact durable execution intent fact required")
        if self.phase is DurableRoomStepPhase.TERMINAL_DURABLE:
            status = self.terminal_status
            if (type(status) is not RetainedRoomStepStatus or status.selected != self.reference.selected
                    or status.state not in (RoomStepRecordState.PUBLISHED, RoomStepRecordState.NOT_EXECUTED,
                                            RoomStepRecordState.OUTCOME_UNAVAILABLE)):
                raise ValueError("durable terminal requires exact actual terminal owner status")
            if not self.execution_intent_recorded and status.state is not RoomStepRecordState.NOT_EXECUTED:
                raise ValueError("terminal effect evidence requires durable execution intent")
        elif (self.terminal_status is not None
              or self.execution_intent_recorded != (self.phase is DurableRoomStepPhase.EXECUTION_INTENT_DURABLE)):
            raise ValueError("durable nonterminal phase and intent disagree")

    @property
    def admission(self) -> OperationAdmission:
        return OperationAdmission.UNKNOWN if self.phase is DurableRoomStepPhase.NOT_RETAINED else OperationAdmission.ADMITTED

    @property
    def progress(self) -> OperationProgress:
        # A persisted admission/intent without terminal evidence is not a
        # live pending claim. Fresh readers never infer an actual effect.
        return self.terminal_status.progress if self.terminal_status is not None else OperationProgress.STATUS_UNAVAILABLE

    @property
    def request_ref(self) -> VerifiedRuntimeIdentityArtifact | None:
        return self.reference.selected.request_ref if self.admission is OperationAdmission.ADMITTED else None

    @property
    def terminal_result_ref(self) -> VerifiedRuntimeIdentityArtifact | None:
        return self.terminal_status.terminal_result_ref if self.terminal_status is not None else None

    @property
    def terminal_outcome(self):
        return self.terminal_status.terminal_outcome if self.terminal_status is not None else None
