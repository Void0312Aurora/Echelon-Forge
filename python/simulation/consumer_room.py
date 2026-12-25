"""Trusted caller-serialized consumer read of one actual selected room.

Construction is at the trusted owner assembly edge. No facade, policy grant,
local numerical lookup, event stream or generic host/session handle escapes
through the supported consumer service API.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from echelon_forge_sdk.contracts.consumer_capabilities import (
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
)
from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection,
)
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
from python.simulation.room_temperature_observation import (
    ROOM_TEMPERATURE_OBSERVATION,
    RoomObservationRefusal,
    RoomTemperatureObservationOwner,
)


_ROOM_TEMPERATURE_SERVICE_SELECTION = ConsumerServiceSelection(
    ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS,
    ROOM_TEMPERATURE_OBSERVATION.view_ref,
    f"{ROOM_TEMPERATURE_OBSERVATION.major}.{ROOM_TEMPERATURE_OBSERVATION.minor}",
)


@dataclass(frozen=True)
class RoomTemperatureReading:
    """Point-in-time owner values and provenance; never a live validity claim."""

    contract_ref: str
    contract_version: str
    values: Mapping[str, Any]
    source_facts: Mapping[str, Any]


class RoomTemperatureConsumerService:
    """One exact local World read; no creation, advancement or agent view.

    The caller must externally serialize access to the whole native owner,
    including other consumers, reset, resize and step. The constructor only
    accepts the actual selected observation owner and an explicit matching
    contract. Holding this service does not grant authorization or freshness.
    """

    def __init__(
        self, owner: RoomTemperatureObservationOwner, *, contract_ref: str, contract_version: str,
    ) -> None:
        if type(owner) is not RoomTemperatureObservationOwner:
            raise TypeError("room consumer requires the actual selected observation owner")
        if not _ROOM_TEMPERATURE_SERVICE_SELECTION.matches(
            self.family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        self._owner: RoomTemperatureObservationOwner | None = owner

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return _ROOM_TEMPERATURE_SERVICE_SELECTION.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return _ROOM_TEMPERATURE_SERVICE_SELECTION.contract_ref

    @property
    def contract_version(self) -> str:
        return _ROOM_TEMPERATURE_SERVICE_SELECTION.contract_version

    @property
    def closed(self) -> bool:
        return self._owner is None

    def read(self) -> RoomTemperatureReading:
        if self._owner is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        try:
            projection = self._owner.read_selected()
        except RoomObservationRefusal as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        # Return only the existing immutable owner values/facts. The guarded
        # owner callback is not returned or represented as an access token.
        return RoomTemperatureReading(
            self.contract_ref, self.contract_version, projection.values, projection.source_facts,
        )

    def close(self) -> None:
        """Release only this local adapter's owner reference; idempotent."""
        self._owner = None


def create_room_temperature_read_host(
    owner: RoomTemperatureObservationOwner,
) -> EmbeddedReadHost[RoomTemperatureReading]:
    """Trusted assembly of a Host already bound to one actual selected room."""
    if type(owner) is not RoomTemperatureObservationOwner:
        raise TypeError("room consumer Host requires the actual selected observation owner")
    selection = _ROOM_TEMPERATURE_SERVICE_SELECTION

    def open_reader() -> RoomTemperatureConsumerService:
        return RoomTemperatureConsumerService(
            owner, contract_ref=selection.contract_ref, contract_version=selection.contract_version,
        )

    return EmbeddedReadHost(bindings=(EmbeddedReadBinding(
        selection, open_reader, owner_read_fences=(owner.embedded_read_fence,),
    ),))
