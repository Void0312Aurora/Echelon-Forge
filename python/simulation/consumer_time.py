"""Actual selected ordinary-room time access and one-step Native control.

All operations on the selected Native owner remain externally serialized.
Only the admitted request can enter its existing effect boundary. There is
no private scheduler, inferred elapsed clock, or unscoped operation routing.
"""

from __future__ import annotations

import ef_py

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_completion import (
    ROOM_STEP_STATUS_SERVICE,
    RetainedRoomStepStatus,
    RoomStepRecordState,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection
from echelon_forge_sdk.contracts.consumer_publication import ROOM_TEMPERATURE_PUBLICATION_SERVICE
from echelon_forge_sdk.contracts.consumer_time import (
    ROOM_STEP_CONTROL_SERVICE,
    ROOM_TIME_FACTS_SERVICE,
    ROOM_TIME_FACTS_V2_SERVICE,
    SelectedRoomFixedStepGrant,
    SelectedTimeFacts,
    TimeControlRefusal,
    TimeControlRefusalCode,
)
from python.simulation.consumer_completion import RoomStepStatusService
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
from python.simulation.consumer_publication import RoomTemperatureLatestPublicationAccess
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner


def _require_room_time_selection(contract_ref: str, contract_version: str) -> ConsumerServiceSelection:
    for selection in (ROOM_TIME_FACTS_SERVICE, ROOM_TIME_FACTS_V2_SERVICE):
        if selection.matches(
            ConsumerCapabilityFamily.DYNAMICS_TIME, contract_ref=contract_ref, contract_version=contract_version,
        ):
            return selection
    raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)


class RoomTimeFactsService:
    """Read actual cadence, World elapsed clock and selected publication.

    V1 retains the prior clock-only response; V2 additionally reads the
    optional committed-step position from the same exact Native source.
    No Native snapshot-transfer or AgentObservation fallback.
    """

    def __init__(
        self, owner: RoomTemperatureObservationOwner, *, contract_ref: str, contract_version: str,
    ) -> None:
        self._selection = _require_room_time_selection(contract_ref, contract_version)
        self._latest = RoomTemperatureLatestPublicationAccess(
            owner, contract_ref=ROOM_TEMPERATURE_PUBLICATION_SERVICE.contract_ref,
            contract_version=ROOM_TEMPERATURE_PUBLICATION_SERVICE.contract_version,
        )
        self._owner: RoomTemperatureObservationOwner | None = owner

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return self._selection.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return self._selection.contract_ref

    @property
    def contract_version(self) -> str:
        return self._selection.contract_version

    @property
    def closed(self) -> bool:
        return self._owner is None

    def read(self) -> SelectedTimeFacts:
        owner = self._owner
        if owner is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        # Reuse actual exact source/lifetime/publication guard. All access to
        # Native is serialized, so this cadence query is of the same World.
        published = self._latest.read_latest()
        configured = owner.runtime.world_time_step(owner.expected_room.world.world_slot)
        cursor = published.position.cursor
        try:
            elapsed = owner.runtime.selected_room_elapsed_simulation_time_seconds(
                owner.expected_room, cursor.publication_index,
            )
            # V1 is immutable in meaning. Only the separately negotiated v2
            # asks the real committed-step owner. A retired lineage is None,
            # and no elapsed/cadence inference supplies a count.
            committed_step = None
            if self._selection == ROOM_TIME_FACTS_V2_SERVICE:
                committed_step = owner.runtime.selected_room_committed_world_step_index(
                    owner.expected_room, cursor.publication_index,
                )
        except ValueError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        return SelectedTimeFacts(
            self._selection, cursor, configured,
            published.source_publication_interval_seconds, simulation_time_seconds=elapsed,
            world_step_index=committed_step,
        )

    def close(self) -> None:
        self._owner = None
        self._latest.close()


def create_room_time_facts_host(
    owner: RoomTemperatureObservationOwner, *,
    contract_version: str = ROOM_TIME_FACTS_SERVICE.contract_version,
) -> EmbeddedReadHost[SelectedTimeFacts]:
    """Trusted assembly of one exact non-controlling time read route."""
    if type(owner) is not RoomTemperatureObservationOwner:
        raise TypeError("time facts require the actual selected room owner")
    selection = _require_room_time_selection(ROOM_TIME_FACTS_SERVICE.contract_ref, contract_version)

    def open_reader() -> RoomTimeFactsService:
        return RoomTimeFactsService(
            owner, contract_ref=selection.contract_ref,
            contract_version=selection.contract_version,
        )

    return EmbeddedReadHost(bindings=(EmbeddedReadBinding(
        selection, open_reader, owner_read_fences=(owner.embedded_read_fence,),
    ),))


def _retire_and_release_native(runtime: ef_py.RuntimeFacade, request: ef_py.RuntimeRequestRef) -> None:
    """Exact owner cleanup when selected access projection fails.

    Never release a later unrelated slot. This is non-effect cleanup, not
    execution recovery, an outcome reconstruction, or permission to retry.
    """
    record = runtime.selected_room_step_status(request)
    if record is not None:
        if record.state == ef_py.RuntimeSelectedRoomStepState.Admitted:
            runtime.cancel_admitted_room_step_before_execution(request)
        runtime.release_selected_room_step_status(request)


class RoomFixedStepControlAccess:
    """One held exact Native step reservation; created by trusted acquisition.

    Native owns the mutually exclusive one-slot admission, currentness and
    result. A control holder may execute/cancel only its already bound request.
    There is no consumer-selected Native owner, arbitrary step count or retry.
    """

    def __init__(self) -> None:
        raise TypeError("fixed-step control requires actual owner acquisition")

    @classmethod
    def _issue(
        cls, runtime: ef_py.RuntimeFacade, request: ef_py.RuntimeRequestRef,
        reader: RoomTimeFactsService, status: RoomStepStatusService, grant: SelectedRoomFixedStepGrant,
    ) -> RoomFixedStepControlAccess:
        access = object.__new__(cls)
        access._runtime = runtime
        access._request = request
        access._reader = reader
        access._status = status
        access._grant = grant
        return access

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return ROOM_STEP_CONTROL_SERVICE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return ROOM_STEP_CONTROL_SERVICE.contract_ref

    @property
    def contract_version(self) -> str:
        return ROOM_STEP_CONTROL_SERVICE.contract_version

    @property
    def grant(self) -> SelectedRoomFixedStepGrant:
        """Detached original selection; available as metadata after close."""
        return self._grant

    @property
    def closed(self) -> bool:
        return self._runtime is None

    def _require_open(self) -> ef_py.RuntimeFacade:
        if self._runtime is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        return self._runtime

    def read_status(self) -> RetainedRoomStepStatus:
        self._require_open()
        return self._status.read()

    def execute(self) -> RetainedRoomStepStatus:
        runtime = self._require_open()
        status = self.read_status()
        if status.state is not RoomStepRecordState.ADMITTED:
            # Never re-execute a terminal, retired or unavailable request.
            return status
        try:
            current = self._reader.read()
        except BaseException as failure:
            # A failed pre-effect read cannot authorize blind execution.
            try:
                self.cancel_before_execution()
            except BaseException as cleanup_failure:
                # Preserve the original refusal/implementation failure. Do
                # not claim that cancellation or owner cleanup succeeded.
                raise failure from cleanup_failure
            raise
        if current != self._grant.before:
            self.cancel_before_execution()
            raise TimeControlRefusal(TimeControlRefusalCode.TIME_EXPECTATION_CHANGED)
        # This actual Native owner checks the pre-effect boundary once more.
        # A native exception propagates; status remains the owner's retained
        # observation. No automatic retry, outcome inference or rollback.
        runtime.execute_admitted_room_step(self._request)
        return self.read_status()

    def cancel_before_execution(self) -> RetainedRoomStepStatus:
        runtime = self._require_open()
        status = self.read_status()
        if status.state is RoomStepRecordState.ADMITTED:
            runtime.cancel_admitted_room_step_before_execution(self._request)
            return self.read_status()
        return status

    def release(self) -> RetainedRoomStepStatus:
        """Revoke this grant, returning detached final Native status.

        If not yet executed, first cancel the exact request. The prebound
        Native slot may already have been released by the trusted owner;
        never touch a subsequent request. Fail closed locally on exceptions,
        without claiming owner release succeeded.
        """
        runtime = self._require_open()
        try:
            status = self.cancel_before_execution()
            if status.state is not RoomStepRecordState.NOT_RETAINED:
                runtime.release_selected_room_step_status(self._request)
            return status
        except BaseException as failure:
            # A failed passive status projection must not unnecessarily
            # strand the actual slot. Attempt only exact non-effect cleanup;
            # the caller still receives the original error, not a receipt.
            try:
                _retire_and_release_native(runtime, self._request)
            except BaseException as cleanup_failure:
                raise failure from cleanup_failure
            raise
        finally:
            self._runtime = None
            self._status.close()
            self._reader.close()

    def close(self) -> None:
        """Idempotent release if final detached status is not needed."""
        if not self.closed:
            self.release()


def acquire_room_fixed_step_control(
    owner: RoomTemperatureObservationOwner,
    episode: ef_py.RuntimeEpisodeRef,
    *,
    expected: SelectedTimeFacts,
    contract_ref: str,
    contract_version: str,
) -> RoomFixedStepControlAccess:
    """Trusted owner acquisition of ONE actual exact fixed-step reservation.

    The caller independently selects the live room-only owner and its actual
    Native episode. Passive time facts are only a precondition, not a grant.
    Native's retained admission slot arbitrates across independent assemblies.
    """
    if not ROOM_STEP_CONTROL_SERVICE.matches(
        ConsumerCapabilityFamily.DYNAMICS_TIME, contract_ref=contract_ref, contract_version=contract_version,
    ):
        raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
    if type(owner) is not RoomTemperatureObservationOwner or type(episode) is not ef_py.RuntimeEpisodeRef:
        raise TypeError("fixed-step control requires actual selected room owner and Native episode")
    if type(expected) is not SelectedTimeFacts:
        raise TimeControlRefusal(TimeControlRefusalCode.INVALID_EXPECTATION)
    reader = RoomTimeFactsService(
        owner, contract_ref=ROOM_TIME_FACTS_SERVICE.contract_ref,
        contract_version=ROOM_TIME_FACTS_SERVICE.contract_version,
    )
    status: RoomStepStatusService | None = None
    runtime = owner.runtime
    request: ef_py.RuntimeRequestRef | None = None
    try:
        actual = reader.read()
        if expected.selection != actual.selection or expected.publication_cursor.source != actual.publication_cursor.source:
            raise TimeControlRefusal(TimeControlRefusalCode.WRONG_TIME_SCOPE)
        if expected != actual:
            raise TimeControlRefusal(TimeControlRefusalCode.TIME_EXPECTATION_CHANGED)
        try:
            request = runtime.admit_selected_room_step(episode, owner.expected_room)
        except ValueError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        status = RoomStepStatusService(
            runtime, owner.expected_room, request, contract_ref=ROOM_STEP_STATUS_SERVICE.contract_ref,
            contract_version=ROOM_STEP_STATUS_SERVICE.contract_version,
        )
        admitted = status.read()
        if admitted.state is not RoomStepRecordState.ADMITTED:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "selected control reservation is not pending")
        grant = SelectedRoomFixedStepGrant(ROOM_STEP_CONTROL_SERVICE, actual, admitted.selected)
        return RoomFixedStepControlAccess._issue(runtime, request, reader, status, grant)
    except BaseException as failure:
        # Acquisition did not return a holder. No effect authorization has
        # escaped; retire the exact actual reservation if one was acquired.
        # Owner cleanup errors remain observable, never fall back to executing.
        try:
            if request is not None:
                _retire_and_release_native(runtime, request)
        except BaseException as cleanup_failure:
            raise failure from cleanup_failure
        finally:
            if status is not None:
                status.close()
            reader.close()
        raise
