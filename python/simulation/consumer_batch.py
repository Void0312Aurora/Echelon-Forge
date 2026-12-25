"""Actual preselected bounded multi-World room observation adapter."""

from __future__ import annotations

from echelon_forge_sdk.contracts.consumer_batch import (
    MAX_BATCH_ROWS,
    ROOM_TEMPERATURE_BATCH_COLUMNS,
    ROOM_TEMPERATURE_BATCH_SERVICE,
    OwnedFloat64Rows,
    RoomTemperatureBatchMember,
    RoomTemperatureBatchReading,
)
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_publication import ROOM_TEMPERATURE_PUBLICATION_SERVICE
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
from python.simulation.consumer_publication import RoomTemperatureLatestPublicationAccess
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner


class RoomTemperatureBatchReadService:
    """Read actual selected entities in stable assembler order.

    No arbitrary source selection, world mutation, native view or training is
    provided. Whole-owner access must be externally serialized. Independent
    reads are not a concurrent multi-World snapshot barrier. Expected owner
    refusals occupy their own missing rows; unexpected failures propagate.
    """

    def __init__(self, owners: tuple[RoomTemperatureObservationOwner, ...], *,
                 contract_ref: str, contract_version: str) -> None:
        if not ROOM_TEMPERATURE_BATCH_SERVICE.matches(
            self.family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if (type(owners) is not tuple or not 1 <= len(owners) <= MAX_BATCH_ROWS
                or any(type(owner) is not RoomTemperatureObservationOwner for owner in owners)):
            raise ValueError("batch requires bounded exact selected actual owners")
        runtime = owners[0].runtime
        if any(owner.runtime is not runtime for owner in owners):
            raise ValueError("batch members must share one actual runtime")
        readers = tuple(
            RoomTemperatureLatestPublicationAccess(
                owner, contract_ref=ROOM_TEMPERATURE_PUBLICATION_SERVICE.contract_ref,
                contract_version=ROOM_TEMPERATURE_PUBLICATION_SERVICE.contract_version,
            ) for owner in owners
        )
        if len({reader.source for reader in readers}) != len(readers):
            raise ValueError("duplicate selected batch source")
        self._readers: tuple[RoomTemperatureLatestPublicationAccess, ...] | None = readers

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return ROOM_TEMPERATURE_BATCH_SERVICE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return ROOM_TEMPERATURE_BATCH_SERVICE.contract_ref

    @property
    def contract_version(self) -> str:
        return ROOM_TEMPERATURE_BATCH_SERVICE.contract_version

    @property
    def closed(self) -> bool:
        return self._readers is None

    def read(self) -> RoomTemperatureBatchReading:
        if self._readers is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        members = []
        rows = []
        for reader in self._readers:
            try:
                published = reader.read_latest()
            except ConsumerRefusal as error:
                if error.reason is not ConsumerRefusalReason.OWNER_REFUSED:
                    raise
                members.append(RoomTemperatureBatchMember(reader.source, None, error.reason))
                rows.append((None, None))
            else:
                members.append(RoomTemperatureBatchMember(reader.source, published, None))
                rows.append((published.temperature_kelvin, published.source_publication_interval_seconds))
        return RoomTemperatureBatchReading(
            tuple(members), OwnedFloat64Rows.from_rows(ROOM_TEMPERATURE_BATCH_COLUMNS, tuple(rows)),
        )

    def close(self) -> None:
        readers = self._readers
        self._readers = None
        for reader in readers or ():
            reader.close()


def create_room_temperature_batch_read_host(
    owners: tuple[RoomTemperatureObservationOwner, ...],
) -> EmbeddedReadHost[RoomTemperatureBatchReading]:
    """Trusted assembly binds the complete ordered source set."""

    selection = ROOM_TEMPERATURE_BATCH_SERVICE

    def open_reader() -> RoomTemperatureBatchReadService:
        return RoomTemperatureBatchReadService(
            owners, contract_ref=selection.contract_ref, contract_version=selection.contract_version,
        )

    # Validate the exact assembly at construction, even before connection.
    open_reader().close()
    return EmbeddedReadHost(bindings=(EmbeddedReadBinding(
        selection, open_reader, owner_read_fences=tuple(dict.fromkeys(owner.embedded_read_fence for owner in owners)),
    ),))
