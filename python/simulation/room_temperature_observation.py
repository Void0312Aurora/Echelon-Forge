"""Selected ordinary-room World owner to the existing admitted Policy input.

This view is explicitly source-layer world_truth, not a general agent view or
an authorization service. The owner selects an already issued public room
reference and supplies the existing AgentBinding; neither a numeric value nor
a detached identity can substitute for the live readout.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import ef_py

from python.tasking_contracts.policy import (
    ActionContract,
    AgentBinding,
    FieldSpec,
    ObservationContract,
    OwnerObservationProjection,
    PolicyAdmission,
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

    def __post_init__(self) -> None:
        if type(self.runtime) is not ef_py.RuntimeFacade:
            raise TypeError("room observation requires the actual RuntimeFacade")
        if type(self.expected_room) is not ef_py.RuntimeEntityRef:
            raise TypeError("room observation requires an owner-issued RuntimeEntityRef")
        self._require_selected_room()

    def _require_selected_room(self) -> None:
        if not self.runtime.runtime_entity_ref_is_current(self.expected_room):
            raise ValueError("room_observation.selected_room_not_current")

    def admit(self, policy: PolicyDescriptor, binding: AgentBinding) -> PolicyAdmission:
        """Use one existing compatibility and visibility admission.

        This adapter never creates or augments the supplied role/visibility
        grants. Only its one exact observation and zero-dimensional record
        output contract are supported.
        """
        self._require_selected_room()
        if (
            policy.observation != ROOM_TEMPERATURE_OBSERVATION
            or policy.action != ROOM_TEMPERATURE_RECORD_OUTPUT
        ):
            raise ValueError("room_observation.unsupported_policy_contract")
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
        )

    def _admit_view(self, view: Any) -> _RoomObservationView:
        if view is not _VIEW:
            raise ValueError("room_observation.unsupported_view")
        self._require_selected_room()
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
                raise ValueError("room_observation.publication_not_current") from error
            if source_room != self.expected_room:
                raise ValueError("room_observation.selected_room_mismatch")

        require_current()
        values = MappingProxyType({_FIELD.name: readout.source_temperature_kelvin})
        source = MappingProxyType({
            "entity": self.expected_room,
            "binding_id": readout.binding_id,
            "graph_identity_digest": readout.graph_identity_digest,
            "parameter_overrides_sha256": readout.parameter_overrides_sha256,
            "identity_digest": readout.identity_digest,
            "publication_index": readout.publication_index,
            "source_publication_interval_seconds": readout.source_publication_interval_seconds,
            "source_temperature_kelvin": readout.source_temperature_kelvin,
        })
        return OwnerObservationProjection(values, source, require_current)
