"""Bounded retained-sample pull declarations; not a Native event log.

Only a selected owner can sample, retain and deliver actual observations.
The cursor is a local retained position, not a delivery receipt or authority.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol, TypeVar, runtime_checkable
from uuid import UUID

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerService, ConsumerServiceSelection
from echelon_forge_sdk.contracts.consumer_publication import (
    ROOM_TEMPERATURE_PUBLICATION_SERVICE,
    PublicationCursor,
    PublicationSource,
    RoomTemperaturePublication,
)


ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING,
    "ef.runtime.ordinary_room_temperature.sampled_publications",
    "1",
)


class SampledPublicationRefusalCode(str, Enum):
    INVALID_CURSOR = "invalid_cursor"
    WRONG_CURSOR_SCOPE = "wrong_cursor_scope"
    CURSOR_EXPIRED = "cursor_expired"
    CURSOR_NOT_RETAINED = "cursor_not_retained"
    CURSOR_AHEAD_OF_RETENTION = "cursor_ahead_of_retention"
    INVALID_LIMIT = "invalid_limit"
    CONFLICTING_SAMPLE = "conflicting_sample"


class SampledPublicationRefusal(ValueError):
    """Retained-sample policy refusal, distinct from Native owner outcomes."""

    def __init__(self, code: SampledPublicationRefusalCode) -> None:
        if type(code) is not SampledPublicationRefusalCode:
            raise TypeError("expected SampledPublicationRefusalCode")
        self.code = code
        super().__init__(code.value)


@dataclass(frozen=True)
class SampledPublicationScope:
    """An exact sampled service, actual source, and one retention lifetime.

    Rebuilding a buffer for the same source creates a new retention generation.
    This ephemeral detached identity does not identify a raw Native owner,
    grant access, or promise source currentness or persistence.
    """

    selection: ConsumerServiceSelection
    source: PublicationSource
    generation: UUID

    def __post_init__(self) -> None:
        if (type(self.selection) is not ConsumerServiceSelection
                or self.selection.family is not ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING):
            raise TypeError("expected exact sampled publication service selection")
        if type(self.source) is not PublicationSource or type(self.generation) is not UUID:
            raise TypeError("expected exact publication source and retention generation")


@dataclass(frozen=True)
class SampledPublicationCursor:
    """One sampled Native publication index within an exact retention scope."""

    scope: SampledPublicationScope
    publication_index: int

    def __post_init__(self) -> None:
        if type(self.scope) is not SampledPublicationScope:
            raise TypeError("expected exact sampled publication scope")
        # Reuse the existing uint64 publication position validation.
        PublicationCursor(self.scope.source, self.publication_index)

    @property
    def source_cursor(self) -> PublicationCursor:
        return PublicationCursor(self.scope.source, self.publication_index)


@dataclass(frozen=True)
class RoomTemperatureSampledPublicationPage:
    """Actual retained observations and bounds at one serialized pull.

    Bounds describe the buffer, not the Native latest publication. The page
    contains no synthetic events. Intervening Native indices (if any) appear
    only as position gaps; evicted_sample_count counts actual dropped samples.
    """

    scope: SampledPublicationScope
    prior: SampledPublicationCursor | None
    oldest_retained: SampledPublicationCursor | None
    newest_retained: SampledPublicationCursor | None
    publications: tuple[RoomTemperaturePublication, ...]
    evicted_sample_count: int

    def __post_init__(self) -> None:
        if (type(self.scope) is not SampledPublicationScope
                or self.scope.selection != ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE
                or self.scope.source.selection != ROOM_TEMPERATURE_PUBLICATION_SERVICE
                or self.scope.source.identity.kind != "runtime_entity_ref"):
            raise ValueError("expected exact sampled room publication service and source")
        for cursor in (self.prior, self.oldest_retained, self.newest_retained):
            if cursor is not None and (type(cursor) is not SampledPublicationCursor or cursor.scope != self.scope):
                raise ValueError("expected cursor in page's exact retention scope")
        if type(self.evicted_sample_count) is not int or self.evicted_sample_count < 0:
            raise ValueError("evicted sample count must be a nonnegative integer")
        if type(self.publications) is not tuple:
            raise TypeError("publications must be an immutable tuple")
        oldest, newest = self.oldest_retained, self.newest_retained
        if oldest is None or newest is None:
            if oldest is not None or newest is not None or self.prior is not None or self.publications:
                raise ValueError("empty retention cannot contain positions or publications")
            if self.evicted_sample_count:
                raise ValueError("empty live retention cannot have evicted samples")
            return
        if oldest.publication_index > newest.publication_index:
            raise ValueError("retained bounds are reversed")
        if self.evicted_sample_count > oldest.publication_index:
            raise ValueError("evicted samples cannot exceed earlier Native positions")
        if self.prior is not None and not (
            oldest.publication_index <= self.prior.publication_index <= newest.publication_index
        ):
            raise ValueError("prior position must be retained")
        if not self.publications:
            if self.prior != newest:
                raise ValueError("empty page must be at newest retained cursor")
            return

        previous = self.prior.source_cursor if self.prior is not None else None
        for publication in self.publications:
            if type(publication) is not RoomTemperaturePublication:
                raise TypeError("expected detached room publication")
            current = publication.position.cursor
            if (current.source != self.scope.source or publication.position.prior != previous
                    or not oldest.publication_index <= current.publication_index <= newest.publication_index):
                raise ValueError("publication must follow prior position in exact retained source")
            if previous is None:
                if current.publication_index != oldest.publication_index:
                    raise ValueError("baseline page begins at oldest retained publication")
            elif current.publication_index <= previous.publication_index:
                raise ValueError("retained publication positions must strictly increase")
            previous = current

    @property
    def next_cursor(self) -> SampledPublicationCursor | None:
        """Pass explicitly to the next pull; not an acknowledgement."""
        if self.publications:
            return SampledPublicationCursor(self.scope, self.publications[-1].position.cursor.publication_index)
        return self.prior

    @property
    def has_more(self) -> bool:
        """Additional samples retained at this pull, not a readiness promise."""
        return self.next_cursor != self.newest_retained


_PageT = TypeVar("_PageT", covariant=True)


@runtime_checkable
class SampledPublicationAccess(ConsumerService, Protocol[_PageT]):
    """Direct selected pull subscription to an owner's bounded sampled history."""

    @property
    def contract_ref(self) -> str: ...

    @property
    def contract_version(self) -> str: ...

    @property
    def closed(self) -> bool: ...

    def read_retained(self, *, limit: int, after: SampledPublicationCursor | None = None) -> _PageT:
        """Never advances the source or implicitly acknowledges a publication."""
        ...

    def close(self) -> None:
        """Release this subscription, not the owner or other subscriptions."""
        ...
