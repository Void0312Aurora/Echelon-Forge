"""Selected current-publication pull contracts.

A cursor describes a comparison position, not a replay token, subscription,
delivery receipt, lease or authorization. Actual owner access and publication
currentness are checked by the selected live adapter on each invocation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol, TypeVar, runtime_checkable

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerService, ConsumerServiceSelection
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    RuntimeIdentityArtifactSelection,
    is_runtime_identity_sha256,
    read_verified_runtime_identity,
)


ROOM_TEMPERATURE_PUBLICATION_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING,
    "ef.runtime.ordinary_room_temperature.latest_publication",
    "1",
)


class PublicationProgress(str, Enum):
    """Comparison against the caller-selected position, not delivery status."""

    BASELINE = "baseline"
    SAME_INDEX = "same_index"
    NEXT = "next"
    GAP = "gap"


class PublicationRefusalCode(str, Enum):
    INVALID_CURSOR = "invalid_cursor"
    WRONG_CURSOR_SOURCE = "wrong_cursor_source"
    CURSOR_AHEAD_OF_PUBLICATION = "cursor_ahead_of_publication"
    OWNER_INDEX_REGRESSION = "owner_index_regression"


class PublicationRefusal(ValueError):
    """Local latest-position refusal, not an owner operation outcome."""

    def __init__(self, code: PublicationRefusalCode) -> None:
        if type(code) is not PublicationRefusalCode:
            raise TypeError("expected PublicationRefusalCode")
        self.code = code
        super().__init__(code.value)


@dataclass(frozen=True)
class PublicationSource:
    """Exact view and complete passive identity content for one source epoch.

    The existing Runtime v1 format includes its native lifetime/generation
    fields. No digest or detached identity grants owner selection or proves
    freshness. The live adapter compares against its independently prebound
    actual source, not one discovered from a caller cursor.
    """

    selection: ConsumerServiceSelection
    identity: RuntimeIdentityArtifactSelection
    identity_bytes: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if (type(self.selection) is not ConsumerServiceSelection
                or self.selection.family is not ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING):
            raise TypeError("expected an exact publication service selection")
        if type(self.identity) is not RuntimeIdentityArtifactSelection or type(self.identity.pin) is not ContentPin:
            raise TypeError("expected exact passive Runtime identity selection")
        read_verified_runtime_identity(self.identity_bytes, selection=self.identity)


@dataclass(frozen=True)
class PublicationCursor:
    """A caller-visible index bound to the complete selected view and source."""

    source: PublicationSource
    publication_index: int

    def __post_init__(self) -> None:
        if type(self.source) is not PublicationSource:
            raise TypeError("expected exact publication source")
        if type(self.publication_index) is not int or not 0 <= self.publication_index < (1 << 64):
            raise ValueError("publication index must be uint64")


@dataclass(frozen=True)
class PublicationPosition:
    """Latest owner-read cursor and its ordered comparison, if requested.

    With no previous position, coverage before the latest publication is
    unknown. A positive skipped count is the number of intervening indices
    between the selected comparison positions. No retained records, events,
    notification delivery or actual consumer receipt of those indices is
    established by this arithmetic.
    """

    prior: PublicationCursor | None
    cursor: PublicationCursor

    def __post_init__(self) -> None:
        if type(self.cursor) is not PublicationCursor:
            raise TypeError("expected exact latest publication cursor")
        if self.prior is not None:
            if type(self.prior) is not PublicationCursor:
                raise PublicationRefusal(PublicationRefusalCode.INVALID_CURSOR)
            if self.prior.source != self.cursor.source:
                raise PublicationRefusal(PublicationRefusalCode.WRONG_CURSOR_SOURCE)
            if self.prior.publication_index > self.cursor.publication_index:
                raise PublicationRefusal(PublicationRefusalCode.CURSOR_AHEAD_OF_PUBLICATION)

    @property
    def progress(self) -> PublicationProgress:
        if self.prior is None:
            return PublicationProgress.BASELINE
        delta = self.cursor.publication_index - self.prior.publication_index
        if delta == 0:
            return PublicationProgress.SAME_INDEX
        if delta == 1:
            return PublicationProgress.NEXT
        return PublicationProgress.GAP

    @property
    def skipped_publication_count(self) -> int | None:
        if self.prior is None:
            return None
        return max(0, self.cursor.publication_index - self.prior.publication_index - 1)


@dataclass(frozen=True)
class RoomTemperaturePublication:
    """Detached scalar observation and actual publication source evidence.

    The complete entity identity is in the position's source. It does not
    include a Native object, a callback, an operative identity, or arbitrary
    World/Information snapshots. The last publication interval is a source
    fact, not elapsed time across a gap.
    """

    position: PublicationPosition
    temperature_kelvin: float
    source_publication_interval_seconds: float | None
    binding_id: str
    graph_identity_digest: str
    parameter_overrides_sha256: str
    identity_digest: str

    def __post_init__(self) -> None:
        if type(self.position) is not PublicationPosition:
            raise TypeError("expected latest publication position")
        source = self.position.cursor.source
        if (source.selection != ROOM_TEMPERATURE_PUBLICATION_SERVICE
                or source.identity.kind != "runtime_entity_ref"):
            raise ValueError("expected exact room publication view and entity source")
        if (type(self.temperature_kelvin) is not float
                or not math.isfinite(self.temperature_kelvin) or self.temperature_kelvin < 0.0):
            raise ValueError("expected finite nonnegative Kelvin value")
        interval = self.source_publication_interval_seconds
        if self.position.cursor.publication_index == 0:
            if interval is not None:
                raise ValueError("initial room publication interval must be unavailable")
        elif type(interval) is not float or not math.isfinite(interval) or interval <= 0.0:
            raise ValueError("expected finite positive publication interval")
        if type(self.binding_id) is not str or not self.binding_id:
            raise ValueError("expected exact owner binding identifier")
        if any(not is_runtime_identity_sha256(value) for value in (
            self.graph_identity_digest, self.parameter_overrides_sha256, self.identity_digest,
        )):
            raise ValueError("expected lowercase SHA-256 source facts")


_ReadingT = TypeVar("_ReadingT", covariant=True)


@runtime_checkable
class LatestPublicationAccess(ConsumerService, Protocol[_ReadingT]):
    """Direct selected synchronous pull; structural matching is not admission."""

    @property
    def contract_ref(self) -> str: ...

    @property
    def contract_version(self) -> str: ...

    @property
    def closed(self) -> bool: ...

    def read_latest(self, *, cursor: PublicationCursor | None = None) -> _ReadingT: ...

    def close(self) -> None:
        """Release this access, not the actual owner."""
        ...
