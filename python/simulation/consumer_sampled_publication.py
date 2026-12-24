"""Owner-owned, bounded retention of explicitly sampled ordinary-room observations.

Trusted assembly/owner calls sample; consumers can only pull retained material.
All Native and buffer access is caller-serialized. This adapter is not a
Native event producer and cannot reconstruct unobserved publications.
"""

from __future__ import annotations

from collections import deque
from dataclasses import replace
from uuid import uuid4

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_publication import (
    ROOM_TEMPERATURE_PUBLICATION_SERVICE,
    PublicationPosition,
    RoomTemperaturePublication,
)
from echelon_forge_sdk.contracts.consumer_sampled_publication import (
    ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE,
    RoomTemperatureSampledPublicationPage,
    SampledPublicationCursor,
    SampledPublicationRefusal,
    SampledPublicationRefusalCode,
    SampledPublicationScope,
)
from python.simulation.consumer_publication import RoomTemperatureLatestPublicationAccess
from python.simulation.room_temperature_observation import RoomObservationRefusal, RoomTemperatureObservationOwner


class RoomTemperatureSampledPublicationOwner:
    """Retain actual latest-publication reads of one independently selected owner.

    One buffer generation, an explicit positive capacity, oldest-first eviction.
    Construction does not sample; only a trusted owner-side invocation of
    sample can append. Nothing advances or mutates the Native simulation.
    """

    def __init__(self, owner: RoomTemperatureObservationOwner, *, capacity: int) -> None:
        if type(capacity) is not int or capacity <= 0:
            raise ValueError("retained sample capacity must be a positive integer")
        self._reader = RoomTemperatureLatestPublicationAccess(
            owner,
            contract_ref=ROOM_TEMPERATURE_PUBLICATION_SERVICE.contract_ref,
            contract_version=ROOM_TEMPERATURE_PUBLICATION_SERVICE.contract_version,
        )
        self._owner: RoomTemperatureObservationOwner | None = owner
        self._scope = SampledPublicationScope(
            ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE, self._reader.source, uuid4(),
        )
        self._capacity = capacity
        self._samples: deque[RoomTemperaturePublication] = deque()
        self._evicted_sample_count = 0

    @property
    def closed(self) -> bool:
        return self._owner is None

    def _require_current(self) -> None:
        owner = self._owner
        if owner is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        try:
            # Lifetime only: no new observation, no consumer-triggered sample.
            owner.require_current()
        except RoomObservationRefusal as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error

    def _cursor(self, sample: RoomTemperaturePublication) -> SampledPublicationCursor:
        return SampledPublicationCursor(self._scope, sample.position.cursor.publication_index)

    def sample(self) -> SampledPublicationCursor:
        """Explicit owner-side observation; equal repeat does not append/evict."""
        # The actual latest reader independently guards owner lifetime and
        # closure as part of its exact publication read.
        observed = self._reader.read_latest()
        cursor = self._cursor(observed)
        if self._samples and self._cursor(self._samples[-1]) == cursor:
            if self._samples[-1] != observed:
                raise SampledPublicationRefusal(SampledPublicationRefusalCode.CONFLICTING_SAMPLE)
            return cursor
        # The existing latest adapter has already rejected Native index regression.
        if len(self._samples) == self._capacity:
            self._samples.popleft()
            self._evicted_sample_count += 1
        self._samples.append(observed)
        return cursor

    def subscribe(self, *, contract_ref: str, contract_version: str) -> RoomTemperatureSampledPublicationAccess:
        """Trusted local assembly creates an independent selected pull access."""
        return RoomTemperatureSampledPublicationAccess(
            self, contract_ref=contract_ref, contract_version=contract_version,
        )

    def _read_retained(
        self, *, limit: int, after: SampledPublicationCursor | None,
    ) -> RoomTemperatureSampledPublicationPage:
        self._require_current()
        if type(limit) is not int or limit <= 0:
            raise SampledPublicationRefusal(SampledPublicationRefusalCode.INVALID_LIMIT)
        if after is not None:
            if type(after) is not SampledPublicationCursor:
                raise SampledPublicationRefusal(SampledPublicationRefusalCode.INVALID_CURSOR)
            if after.scope != self._scope:
                raise SampledPublicationRefusal(SampledPublicationRefusalCode.WRONG_CURSOR_SCOPE)
        if not self._samples:
            if after is not None:
                raise SampledPublicationRefusal(SampledPublicationRefusalCode.CURSOR_NOT_RETAINED)
            return RoomTemperatureSampledPublicationPage(self._scope, None, None, None, (), 0)

        oldest, newest = self._cursor(self._samples[0]), self._cursor(self._samples[-1])
        start = 0
        if after is not None:
            if after.publication_index < oldest.publication_index:
                raise SampledPublicationRefusal(SampledPublicationRefusalCode.CURSOR_EXPIRED)
            if after.publication_index > newest.publication_index:
                raise SampledPublicationRefusal(SampledPublicationRefusalCode.CURSOR_AHEAD_OF_RETENTION)
            for start, sample in enumerate(self._samples, 1):
                if self._cursor(sample) == after:
                    break
            else:
                raise SampledPublicationRefusal(SampledPublicationRefusalCode.CURSOR_NOT_RETAINED)
        # Position comparisons describe only actual selected consecutive samples.
        # Do not infer or fabricate a single intervening observation.
        prior = after.source_cursor if after is not None else None
        publications: list[RoomTemperaturePublication] = []
        for index, sample in enumerate(self._samples):
            if index < start:
                continue
            if len(publications) == limit:
                break
            publications.append(replace(sample, position=PublicationPosition(prior, sample.position.cursor)))
            prior = sample.position.cursor
        return RoomTemperatureSampledPublicationPage(
            self._scope, after, oldest, newest, tuple(publications), self._evicted_sample_count,
        )

    def close(self) -> None:
        """Revoke this retention lifetime and release bound owner/sample references."""
        self._owner = None
        self._reader.close()
        self._samples.clear()


class RoomTemperatureSampledPublicationAccess:
    """Independent local subscription; explicit cursor, no hidden ack position."""

    def __init__(
        self, owner: RoomTemperatureSampledPublicationOwner, *, contract_ref: str, contract_version: str,
    ) -> None:
        if type(owner) is not RoomTemperatureSampledPublicationOwner:
            raise TypeError("subscription requires the actual sampled publication owner")
        if not ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE.matches(
            self.family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        owner._require_current()
        self._owner: RoomTemperatureSampledPublicationOwner | None = owner

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE.contract_ref

    @property
    def contract_version(self) -> str:
        return ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE.contract_version

    @property
    def closed(self) -> bool:
        return self._owner is None or self._owner.closed

    def read_retained(
        self, *, limit: int, after: SampledPublicationCursor | None = None,
    ) -> RoomTemperatureSampledPublicationPage:
        if self._owner is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        return self._owner._read_retained(limit=limit, after=after)

    def close(self) -> None:
        """Release only this subscription, idempotently."""
        self._owner = None
