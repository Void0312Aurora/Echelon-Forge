"""Detached selected authored Environment substrate projection, not World facts."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Mapping

from echelon_forge_sdk.composition.values import freeze_json_mapping
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection


STATIC_ENVIRONMENT_PROJECTION = ConsumerServiceSelection(
    ConsumerCapabilityFamily.ENVIRONMENT, "ef.environment_substrate.world_zone_projection_inspection", "1",
)


def _text(value: str) -> None:
    if type(value) is not str or not value.strip():
        raise ValueError("expected a nonempty exact label")


def _finite_floats(*values: float) -> None:
    if any(type(value) is not float or not math.isfinite(value) for value in values):
        raise ValueError("expected detached finite owner-projected floats")


@dataclass(frozen=True)
class StaticEnvironmentProjectionSelection:
    """Prebound exact owner metadata and expected setup-product byte facts.

    The source and product pins bind raw immutable bytes independently; neither
    is a World identity, owner semantic digest, external resource locator,
    publisher authentication or authorization. A trusted assembly supplies all
    expected facts before the Consumer opens the selected local read.
    """

    source_ref: str
    manifest_id: str
    profile_id: str
    coordinate_frame: str
    source: PinnedByteSelection
    expected_setup_product: PinnedByteSelection

    def __post_init__(self) -> None:
        for value in (self.source_ref, self.manifest_id, self.profile_id, self.coordinate_frame):
            _text(value)
        if type(self.source) is not PinnedByteSelection or type(self.expected_setup_product) is not PinnedByteSelection:
            raise TypeError("expected independent raw source and setup-product pins")


@dataclass(frozen=True)
class StaticEnvironmentRegionExtent:
    """Declared source extent in the selected manifest frame, not coverage data."""

    min_x: float
    min_y: float
    max_x: float
    max_y: float

    def __post_init__(self) -> None:
        _finite_floats(self.min_x, self.min_y, self.max_x, self.max_y)


@dataclass(frozen=True)
class StaticProjectedSurfaceZone:
    """Owner-projected authored rectangle, not a live environment query result."""

    source_object_id: str
    name: str
    x: float
    y: float
    width: float
    length: float
    heading: float
    surface: str
    source_evidence: Mapping[str, Any]

    def __post_init__(self) -> None:
        for value in (self.source_object_id, self.name, self.surface):
            _text(value)
        _finite_floats(self.x, self.y, self.width, self.length, self.heading)
        object.__setattr__(self, "source_evidence", freeze_json_mapping(self.source_evidence))


@dataclass(frozen=True)
class StaticEnvironmentProjectionReading:
    """Exact source bytes and existing owner's detached setup metadata.

    ``source_bytes`` are the selected metadata serialization. ``setup_bytes``
    are the adapter's ascii-finite JSON serialization of the actual owner
    result (not an established Environment semantic digest/profile). Both
    match the independent selections. The rows do not assert any realized
    World state, terrain/weather facts, coverage, units conversion or rights.
    """

    selection: StaticEnvironmentProjectionSelection
    source_schema_version: str
    source_contract_version: str
    setup_contract_version: str
    target: str
    region_extent: StaticEnvironmentRegionExtent
    zones: tuple[StaticProjectedSurfaceZone, ...]
    projection_evidence: Mapping[str, Any]
    source_bytes: bytes = field(repr=False)
    setup_bytes: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.selection) is not StaticEnvironmentProjectionSelection:
            raise TypeError("expected an exact static environment selection")
        for value in (self.source_schema_version, self.source_contract_version, self.setup_contract_version, self.target):
            _text(value)
        if type(self.region_extent) is not StaticEnvironmentRegionExtent:
            raise TypeError("expected the detached declared extent")
        if type(self.zones) is not tuple or any(type(zone) is not StaticProjectedSurfaceZone for zone in self.zones):
            raise TypeError("expected immutable typed projected zone values")
        if not self.selection.source.matches(self.source_bytes) or not self.selection.expected_setup_product.matches(self.setup_bytes):
            raise ValueError("detached source or setup bytes do not match selection")
        object.__setattr__(self, "projection_evidence", freeze_json_mapping(self.projection_evidence))
