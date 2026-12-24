"""Selected Native ordinary-room latest-publication pull, trusted local only."""

from __future__ import annotations

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_publication import (
    ROOM_TEMPERATURE_PUBLICATION_SERVICE,
    PublicationCursor,
    PublicationPosition,
    PublicationRefusal,
    PublicationRefusalCode,
    PublicationSource,
    RoomTemperaturePublication,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE,
    SCHEMA_VERSION,
    RuntimeIdentityArtifactSelection,
)
from python.simulation.consumer_room import RoomTemperatureConsumerService
from python.simulation.native_identity_projection import project_native_entity_ref
from python.simulation.room_temperature_observation import (
    ROOM_TEMPERATURE_OBSERVATION,
    RoomTemperatureObservationOwner,
)


class RoomTemperatureLatestPublicationAccess:
    """One preselected actual entity and its current read-only publication.

    The trusted assembly selects a live room-only owner and exact view. Each
    invocation reuses its existing exact-source/currentness read. All native
    access, including advancement, reset and close, requires caller
    serialization. No subscription or retained publication log is created.
    """

    def __init__(
        self, owner: RoomTemperatureObservationOwner, *, contract_ref: str, contract_version: str,
    ) -> None:
        if type(owner) is not RoomTemperatureObservationOwner:
            raise TypeError("latest publication requires the actual selected observation owner")
        if not ROOM_TEMPERATURE_PUBLICATION_SERVICE.matches(
            self.family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        # A fixed result selection is a different exact view of a previous
        # native completion. It is not a progressing latest source.
        if owner.expected_result is not None:
            raise ConsumerRefusal(
                ConsumerRefusalReason.UNSUPPORTED_CONTRACT, "latest publication requires room-only selection",
            )
        identity_bytes, digest = project_native_entity_ref(owner.expected_room)
        self._source = PublicationSource(
            ROOM_TEMPERATURE_PUBLICATION_SERVICE,
            RuntimeIdentityArtifactSelection(
                "runtime_entity_ref", SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, digest),
            ),
            identity_bytes,
        )
        self._reader: RoomTemperatureConsumerService | None = RoomTemperatureConsumerService(
            owner,
            contract_ref=ROOM_TEMPERATURE_OBSERVATION.view_ref,
            contract_version=f"{ROOM_TEMPERATURE_OBSERVATION.major}.{ROOM_TEMPERATURE_OBSERVATION.minor}",
        )
        self._highest_index: int | None = None

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return ROOM_TEMPERATURE_PUBLICATION_SERVICE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return ROOM_TEMPERATURE_PUBLICATION_SERVICE.contract_ref

    @property
    def contract_version(self) -> str:
        return ROOM_TEMPERATURE_PUBLICATION_SERVICE.contract_version

    @property
    def source(self) -> PublicationSource:
        """Detached preselected source identity, not a live access proof."""
        return self._source

    @property
    def closed(self) -> bool:
        return self._reader is None

    def read_latest(self, *, cursor: PublicationCursor | None = None) -> RoomTemperaturePublication:
        reader = self._reader
        if reader is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        # A cursor cannot pick a different source or access a retired one.
        if cursor is not None:
            if type(cursor) is not PublicationCursor:
                raise PublicationRefusal(PublicationRefusalCode.INVALID_CURSOR)
            if cursor.source != self._source:
                raise PublicationRefusal(PublicationRefusalCode.WRONG_CURSOR_SOURCE)

        reading = reader.read()
        # The existing selected read owns currentness and the exact entity.
        # Do not infer currentness from the source projection or reuse an old
        # observation. An owner's unexpected error remains observable.
        facts = reading.source_facts
        latest = PublicationCursor(self._source, facts["publication_index"])
        if self._highest_index is not None and latest.publication_index < self._highest_index:
            raise PublicationRefusal(PublicationRefusalCode.OWNER_INDEX_REGRESSION)
        result = RoomTemperaturePublication(
            PublicationPosition(cursor, latest),
            reading.values["temperature_kelvin"],
            facts["source_publication_interval_seconds"],
            facts["binding_id"], facts["graph_identity_digest"],
            facts["parameter_overrides_sha256"], facts["identity_digest"],
        )
        self._highest_index = latest.publication_index
        return result

    def close(self) -> None:
        """Release only this selected local read, idempotently."""
        reader = self._reader
        self._reader = None
        if reader is not None:
            reader.close()
