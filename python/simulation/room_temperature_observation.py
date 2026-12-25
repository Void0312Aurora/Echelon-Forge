"""Selected ordinary-room World owner to the existing admitted Policy input.

This view is explicitly source-layer world_truth, not a general agent view or
an authorization service. The owner selects an already issued public room
reference and supplies the existing AgentBinding; neither a numeric value nor
a detached identity can substitute for the live readout.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

import ef_py

from python.simulation.local_read_fence import LocalReadFence
from python.tasking_contracts.policy import (
    ActionContract,
    AgentBinding,
    FieldSpec,
    ObservationContract,
    OwnerObservationProjection,
    PolicyAdmission,
    PolicyCheckpoint,
    PolicyDescriptor,
    admit_policy,
)


@dataclass(frozen=True)
class _RoomObservationView:
    view_id: str = "runtime.ordinary_room_temperature"
    schema_version: str = "1.0"


_VIEW = _RoomObservationView()
_FIELD = FieldSpec(
    "temperature_kelvin", "float64", unit="kelvin", source_layer="world_truth"
)
ROOM_TEMPERATURE_OBSERVATION = ObservationContract(
    _VIEW.view_id, 1, 0, required=(_FIELD,), requires_owner_input=True
)
# An inert record consumer returns no executable output. This adapter defines
# no endpoint for state mutation or action dispatch.
ROOM_TEMPERATURE_RECORD_OUTPUT = ActionContract(
    "runtime.ordinary_room_temperature_record", 1, 0, 0, "ordinary_room_record"
)


class RoomObservationRefusal(ValueError):
    """The selected World owner refused a room source or publication."""


@dataclass(frozen=True)
class RoomTemperatureObservationOwner:
    """Select one actual room of one actual native facade for this live view.

    Caller supplies an independently selected owner-issued RuntimeEntityRef.
    The retained facade is the live query owner; all operations remain externally
    serialized by its caller. Reset/replacement requires a newly selected
    reference and a new admission, not reinterpretation of the old local ref.
    """

    runtime: ef_py.RuntimeFacade
    expected_room: ef_py.RuntimeEntityRef
    # Optional, independently selected completion scope. A room identity can
    # remain live while a specific result/publication becomes stale.
    expected_result: ef_py.RuntimeResultRef | None = None
    # One exact local fence for Host bindings assembled against this actual
    # selected owner instance; not a Native RuntimeFacade-wide reservation.
    # Independent selected-owner wrappers and direct Native calls still
    # need caller serialization.
    # Optional owner-wide limit for participating embedded Host attachments.
    # Each independently selected owner instance—not a Native identity or
    # caller-supplied scope label—issues its own guard and capacity.
    embedded_read_session_limit: int | None = field(default=None, kw_only=True, compare=False, repr=False)
    embedded_read_fence: LocalReadFence = field(init=False, compare=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "embedded_read_fence", LocalReadFence(
            active_session_limit=self.embedded_read_session_limit,
        ))
        if type(self.runtime) is not ef_py.RuntimeFacade:
            raise TypeError("room observation requires the actual RuntimeFacade")
        if type(self.expected_room) is not ef_py.RuntimeEntityRef:
            raise TypeError("room observation requires an owner-issued RuntimeEntityRef")
        self._require_selected_room()
        if self.expected_result is not None:
            if type(self.expected_result) is not ef_py.RuntimeResultRef:
                raise TypeError("room observation requires an owner-issued RuntimeResultRef")
            if self.expected_result.request.episode.world != self.expected_room.world:
                raise RoomObservationRefusal("room_observation.selected_result_world_mismatch")
            self._require_selected_result()

    def _require_selected_room(self) -> None:
        if not self.runtime.runtime_entity_ref_is_current(self.expected_room):
            raise RoomObservationRefusal("room_observation.selected_room_not_current")

    def _require_selected_result(self) -> None:
        if self.expected_result is None:
            return
        if not self.runtime.runtime_result_ref_is_current(self.expected_result):
            raise RoomObservationRefusal("room_observation.selected_result_not_current")
        # Two independently current identities in the same World can refer
        # to different rooms. Check the exact real selected room's readout
        # against the actual completion owner, not merely the enclosing World.
        try:
            readout = self._read_selected_room()
            source_room = self.runtime.runtime_entity_ref(readout)
            source_result = self.runtime.runtime_result_ref(readout)
        except ValueError as error:
            raise RoomObservationRefusal("room_observation.selected_result_room_mismatch") from error
        if source_room != self.expected_room or source_result != self.expected_result:
            raise RoomObservationRefusal("room_observation.selected_result_room_mismatch")

    def _read_selected_room(self) -> ef_py.RoomTemperatureReadout:
        # Only the owner may translate its independently selected, still-live
        # identity to the existing internal local query. External serialization
        # is required across checking, reading and projecting publication.
        self._require_selected_room()
        local_ref = ef_py.WorldEntityRef()
        local_ref.world_index = self.expected_room.world.world_slot
        local_ref.entity_id = self.expected_room.entity_id
        try:
            return self.runtime.read_room_temperature(local_ref)
        except ValueError as error:
            raise RoomObservationRefusal("room_observation.selected_room_read_refused") from error

    def require_current(self) -> None:
        """Require the selected source lifetime, without creating a room sample.

        A result-pinned owner also checks the exact result/room relation.
        This check alone does not prove any detached publication is current.
        Caller serialization with all Native access remains required.
        """
        self._require_selected_room()
        self._require_selected_result()

    def read_selected(self) -> OwnerObservationProjection:
        """Actual selected World-truth read; trusted serialized local owner only.

        Reuse the same exact-source/publication guard as the Policy path. This
        does not perform Policy visibility admission or confer an AgentBinding.
        The returned projection is an owner-internal synchronous handoff, not
        a transferable live access lease.
        """
        return self._admit_readout(self._read_selected_room())

    def admit(
        self,
        policy: PolicyDescriptor,
        binding: AgentBinding,
        *,
        checkpoint: PolicyCheckpoint | None = None,
    ) -> PolicyAdmission:
        """Use one existing compatibility and visibility admission.

        This adapter never creates or augments the supplied role/visibility
        grants. Only its one exact observation and zero-dimensional record
        output contract are supported. A resource-backed consumer must supply
        its independently selected checkpoint metadata to the same Policy
        admission; the resource loader and its byte/pin checks remain separate.
        """
        self._require_selected_room()
        self._require_selected_result()
        if (
            policy.observation != ROOM_TEMPERATURE_OBSERVATION
            or policy.action != ROOM_TEMPERATURE_RECORD_OUTPUT
        ):
            raise RoomObservationRefusal("room_observation.unsupported_policy_contract")
        return admit_policy(
            policy,
            binding,
            field_catalogue={_FIELD.name: _FIELD},
            observation_version=(1, 0),
            observation_view=_VIEW,
            observation_view_admitter=self._admit_view,
            observation_input_admitter=self._admit_readout,
            action_versions={ROOM_TEMPERATURE_RECORD_OUTPUT.interface_ref: (1, 0)},
            action_dimensions={ROOM_TEMPERATURE_RECORD_OUTPUT.interface_ref: 0},
            action_timings={ROOM_TEMPERATURE_RECORD_OUTPUT.interface_ref: "window"},
            checkpoint=checkpoint,
        )

    def _admit_view(self, view: Any) -> _RoomObservationView:
        if view is not _VIEW:
            raise RoomObservationRefusal("room_observation.unsupported_view")
        self._require_selected_room()
        self._require_selected_result()
        return _VIEW

    def _admit_readout(self, readout: Any) -> OwnerObservationProjection:
        if type(readout) is not ef_py.RoomTemperatureReadout:
            raise TypeError("room_observation.requires_native_readout")

        def require_current() -> None:
            # This native issuer first verifies the exact W2 publication,
            # then returns its actual entity identity. Compare that identity
            # with the independently selected room; entity validity alone
            # cannot establish publication freshness.
            try:
                source_room = self.runtime.runtime_entity_ref(readout)
            except ValueError as error:
                raise RoomObservationRefusal("room_observation.publication_not_current") from error
            if source_room != self.expected_room:
                raise RoomObservationRefusal("room_observation.selected_room_mismatch")
            if self.expected_result is not None:
                try:
                    source_result = self.runtime.runtime_result_ref(readout)
                except ValueError as error:
                    raise RoomObservationRefusal("room_observation.result_publication_not_current") from error
                if source_result != self.expected_result:
                    raise RoomObservationRefusal("room_observation.selected_result_mismatch")

        require_current()
        values = MappingProxyType({_FIELD.name: readout.source_temperature_kelvin})
        source_facts = {
            "entity": self.expected_room,
            "binding_id": readout.binding_id,
            "graph_identity_digest": readout.graph_identity_digest,
            "parameter_overrides_sha256": readout.parameter_overrides_sha256,
            "identity_digest": readout.identity_digest,
            "publication_index": readout.publication_index,
            "source_publication_interval_seconds": readout.source_publication_interval_seconds,
            "source_temperature_kelvin": readout.source_temperature_kelvin,
        }
        if self.expected_result is not None:
            source_facts.update({
                "episode": self.expected_result.request.episode,
                "request": self.expected_result.request,
                "result": self.expected_result,
            })
        return OwnerObservationProjection(values, MappingProxyType(source_facts), require_current)
