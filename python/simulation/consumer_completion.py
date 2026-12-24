"""Caller-serialized live status read of one actual selected native completion.

The owner admits public request/result identities together at successful
publication. This adapter never admits before effects, submits, retries,
cancels, supplies durable history, or correlates arbitrary operations.
"""
from __future__ import annotations

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_completion import (
    ROOM_COMPLETION_STATUS_SERVICE, PublishedRoomCompletion, SelectedRoomCompletionStatus,
    SelectedRuntimeCompletion,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE, SCHEMA_VERSION, RuntimeIdentityArtifactSelection, VerifiedRuntimeIdentityArtifact,
    read_verified_runtime_identity,
)
from python.simulation.consumer_host import EmbeddedReadHost
from python.simulation.native_identity_projection import (
    project_native_entity_ref, project_native_request_ref, project_native_result_ref,
)
from python.simulation.room_temperature_observation import (
    RoomObservationRefusal, RoomTemperatureObservationOwner,
)


def _identity(kind: str, projection: tuple[bytes, str]) -> VerifiedRuntimeIdentityArtifact:
    payload, digest = projection
    return read_verified_runtime_identity(
        payload, selection=RuntimeIdentityArtifactSelection(
            kind, SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, digest),
        ),
    )


class RoomCompletionStatusService:
    """A held local read route for a prebound, owner-issued exact completion."""

    def __init__(
        self, owner: RoomTemperatureObservationOwner, *, contract_ref: str, contract_version: str,
    ) -> None:
        if type(owner) is not RoomTemperatureObservationOwner:
            raise TypeError("completion status requires the actual selected observation owner")
        if not ROOM_COMPLETION_STATUS_SERVICE.matches(
            self.family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if owner.expected_result is None:
            raise ConsumerRefusal(
                ConsumerRefusalReason.UNSUPPORTED_CONTRACT, "completion status requires exact result selection",
            )
        # Preflight the real result+source binding (not just detached bytes).
        # Refuse an old selection before a new local status route is assembled.
        try:
            owner.read_selected()
        except RoomObservationRefusal as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        self._selected = SelectedRuntimeCompletion(
            _identity("runtime_entity_ref", project_native_entity_ref(owner.expected_room)),
            _identity("runtime_request_ref", project_native_request_ref(owner.expected_result.request)),
            _identity("runtime_result_ref", project_native_result_ref(owner.expected_result)),
        )
        self._owner: RoomTemperatureObservationOwner | None = owner

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return ROOM_COMPLETION_STATUS_SERVICE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return ROOM_COMPLETION_STATUS_SERVICE.contract_ref

    @property
    def contract_version(self) -> str:
        return ROOM_COMPLETION_STATUS_SERVICE.contract_version

    @property
    def closed(self) -> bool:
        return self._owner is None

    def read(self) -> SelectedRoomCompletionStatus:
        owner = self._owner
        if owner is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        try:
            # This existing owner read checks the exact selected native room
            # AND result publication. A live room alone is insufficient.
            projection = owner.read_selected()
        except RoomObservationRefusal:
            # Once a held exact-result route loses current evidence, the owner
            # has no maintained historical status API. Do not infer refusal,
            # rollback or non-execution. Unexpected errors still propagate.
            return SelectedRoomCompletionStatus(self._selected)
        return SelectedRoomCompletionStatus(
            self._selected, PublishedRoomCompletion(self._selected, projection.source_facts["publication_index"]),
        )

    def close(self) -> None:
        self._owner = None


def create_room_completion_status_host(
    owner: RoomTemperatureObservationOwner,
) -> EmbeddedReadHost[SelectedRoomCompletionStatus]:
    """Trusted assembly of a Host bound to a single selected native result."""
    if type(owner) is not RoomTemperatureObservationOwner:
        raise TypeError("completion status Host requires the actual selected observation owner")
    selection = ROOM_COMPLETION_STATUS_SERVICE

    def open_reader() -> RoomCompletionStatusService:
        return RoomCompletionStatusService(
            owner, contract_ref=selection.contract_ref, contract_version=selection.contract_version,
        )

    return EmbeddedReadHost(selection, open_reader)
