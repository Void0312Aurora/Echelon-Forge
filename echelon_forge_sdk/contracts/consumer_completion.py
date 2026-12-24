"""Detached selected runtime completion status values, not operation execution.

Only a supported live owner route can establish current completion evidence.
Construction or retention of these values neither grants access nor conveys
durability, authorization, freshness on a later read, or generic admission.
"""
from __future__ import annotations

from dataclasses import dataclass, field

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


def _verified_identity(ref: VerifiedRuntimeIdentityArtifact, kind: str) -> VerifiedRuntimeIdentityArtifact:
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
