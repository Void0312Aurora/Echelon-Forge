"""Trusted caller-serialized consumer read of one actual selected room.

Construction is at the trusted owner assembly edge. No facade, policy grant,
local numerical lookup, event stream or generic host/session handle escapes
through the supported consumer service API.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from python.runtime_contracts.consumer_capabilities import (
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
)
from python.runtime_contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from python.simulation.room_temperature_observation import (
    ROOM_TEMPERATURE_OBSERVATION,
    RoomObservationRefusal,
    RoomTemperatureObservationOwner,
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
        if (
            type(contract_ref) is not str
            or type(contract_version) is not str
            or contract_ref != ROOM_TEMPERATURE_OBSERVATION.view_ref
            or contract_version != self.contract_version
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        self._owner: RoomTemperatureObservationOwner | None = owner

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return ROOM_TEMPERATURE_OBSERVATION.view_ref

    @property
    def contract_version(self) -> str:
        return f"{ROOM_TEMPERATURE_OBSERVATION.major}.{ROOM_TEMPERATURE_OBSERVATION.minor}"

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
