"""Caller-serialized live status read of one actual selected native completion.

The legacy owner admits public request/result identities together at
successful publication; explicit pre-effect admission has its own bounded
status record. These adapters never admit, submit, retry, cancel, release
owner status, supply durable history, or correlate arbitrary operations.
"""
from __future__ import annotations

import ef_py

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_completion import (
    ROOM_COMPLETION_STATUS_SERVICE, PublishedRoomCompletion, SelectedRoomCompletionStatus,
    SelectedRuntimeCompletion, ROOM_STEP_STATUS_SERVICE, RetainedRoomStepStatus,
    RoomStepNotExecuted, RoomStepRecordState, SelectedRuntimeStep,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE, SCHEMA_VERSION, RuntimeIdentityArtifactSelection, VerifiedRuntimeIdentityArtifact,
    read_verified_runtime_identity,
)
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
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

    return EmbeddedReadHost(bindings=(EmbeddedReadBinding(
        selection, open_reader, owner_read_fences=(owner.embedded_read_fence,),
    ),))



class RoomStepStatusService:
    """One exact retained Native admission record; strictly read-only access.

    Trusted assembly selects the actual issuing facade, source and request.
    No SDK consumer call admits, advances, cancels or releases the owner slot.
    """

    def __init__(
        self, runtime: ef_py.RuntimeFacade, source: ef_py.RuntimeEntityRef,
        request: ef_py.RuntimeRequestRef, *, contract_ref: str, contract_version: str,
    ) -> None:
        if (type(runtime) is not ef_py.RuntimeFacade
                or type(source) is not ef_py.RuntimeEntityRef or type(request) is not ef_py.RuntimeRequestRef):
            raise TypeError("step status requires the actual owner and selected Native identities")
        if not ROOM_STEP_STATUS_SERVICE.matches(
            self.family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        record = runtime.selected_room_step_status(request)
        if record is None or record.source != source or record.request != request:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "exact retained room step unavailable")
        self._source = source
        self._request = request
        self._selected = SelectedRuntimeStep(
            _identity("runtime_entity_ref", project_native_entity_ref(source)),
            _identity("runtime_request_ref", project_native_request_ref(request)),
            record.before_publication_index,
        )
        self._runtime: ef_py.RuntimeFacade | None = runtime

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return ROOM_STEP_STATUS_SERVICE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return ROOM_STEP_STATUS_SERVICE.contract_ref

    @property
    def contract_version(self) -> str:
        return ROOM_STEP_STATUS_SERVICE.contract_version

    @property
    def closed(self) -> bool:
        return self._runtime is None

    def read(self) -> RetainedRoomStepStatus:
        runtime = self._runtime
        if runtime is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        record = runtime.selected_room_step_status(self._request)
        if record is None:
            return RetainedRoomStepStatus(self._selected, RoomStepRecordState.NOT_RETAINED)
        if (type(record) is not ef_py.RuntimeSelectedRoomStepStatus
                or record.source != self._source or record.request != self._request
                or record.before_publication_index != self._selected.before_publication_index):
            raise RuntimeError("Native retained room step changed exact binding")
        state = ef_py.RuntimeSelectedRoomStepState
        if record.state == state.Admitted:
            if record.result is not None or record.publication_index is not None:
                raise RuntimeError("Native pending room step has incompatible result fields")
            return RetainedRoomStepStatus(self._selected, RoomStepRecordState.ADMITTED)
        if record.result is None or record.result.request != self._request:
            raise RuntimeError("Native ended room step lacks exact terminal identity")
        result_ref = _identity("runtime_result_ref", project_native_result_ref(record.result))
        if record.state == state.Published:
            if record.publication_index is None:
                raise RuntimeError("Native published room step lacks exact publication")
            completed = SelectedRuntimeCompletion(
                self._selected.entity_ref, self._selected.request_ref, result_ref,
            )
            return RetainedRoomStepStatus(
                self._selected, RoomStepRecordState.PUBLISHED,
                PublishedRoomCompletion(completed, record.publication_index), result_ref,
            )
        if record.publication_index is not None:
            raise RuntimeError("Native unpublished room step has incompatible publication index")
        if record.state == state.NotExecuted:
            return RetainedRoomStepStatus(
                self._selected, RoomStepRecordState.NOT_EXECUTED, RoomStepNotExecuted(self._selected), result_ref,
            )
        if record.state == state.OutcomeUnavailable:
            return RetainedRoomStepStatus(
                self._selected, RoomStepRecordState.OUTCOME_UNAVAILABLE, terminal_result_ref=result_ref,
            )
        raise RuntimeError("unsupported Native retained room step state")

    def close(self) -> None:
        self._runtime = None


def create_room_step_status_host(
    runtime: ef_py.RuntimeFacade, source: ef_py.RuntimeEntityRef, request: ef_py.RuntimeRequestRef,
) -> EmbeddedReadHost[RetainedRoomStepStatus]:
    """Trusted owner assembly; the Host never acquires native effect authority."""
    selection = ROOM_STEP_STATUS_SERVICE

    def open_reader() -> RoomStepStatusService:
        return RoomStepStatusService(
            runtime, source, request, contract_ref=selection.contract_ref, contract_version=selection.contract_version,
        )

    return EmbeddedReadHost(selection, open_reader)
