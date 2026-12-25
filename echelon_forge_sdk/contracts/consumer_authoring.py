"""Selected inline and prebound prefab ScenarioCompiler inspection values.

Source pin and compiler-measured semantic digest are different facts. This
passive readout is not an independent compiler, live materialization receipt,
underlying world identity, or authorization to execute any compiled product.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import math

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    is_runtime_identity_sha256, read_runtime_identity,
)


INLINE_SCENARIO_INSPECTION = ConsumerServiceSelection(
    ConsumerCapabilityFamily.WORLD_AUTHORING,
    "ef.scenario.inline_compiled_inspection", "1",
)


@dataclass(frozen=True)
class InlineScenarioSelection:
    """Independently selected raw source bytes, not a scenario locator."""

    source: PinnedByteSelection

    def __post_init__(self) -> None:
        if type(self.source) is not PinnedByteSelection:
            raise TypeError("expected a pinned raw source selection")


@dataclass(frozen=True)
class InlineScenarioInspection:
    """Detached actual compiler result; no private runtime metadata or DTOs.

    compiled_bytes are the existing ScenarioCompiler semantic JSON encoding,
    and compiled_semantic_sha256 is its actual owner-measured digest. This is
    an inspection of a selected inline compile, not proof of materialization,
    an admitted runtime layout, general dependency closure or execution.
    """

    selection: InlineScenarioSelection
    scenario_name: str
    zone_count: int
    entity_count: int
    warnings: tuple[str, ...]
    compiled_semantic_sha256: str
    compiled_bytes: bytes = field(repr=False)


PREBOUND_PREFAB_SCENARIO_INSPECTION = ConsumerServiceSelection(
    ConsumerCapabilityFamily.WORLD_AUTHORING,
    "ef.scenario.prebound_prefab_compiled_inspection", "1",
)


@dataclass(frozen=True)
class PrefabSourceSelection:
    """A literal top-level import reference and its independent raw-byte expectation.

    The reference is not a locator. The compiler owner's selected ingress
    admits only exact relative non-aliased reference labels.
    """

    file_ref: str
    content: PinnedByteSelection

    def __post_init__(self) -> None:
        if type(self.file_ref) is not str or not self.file_ref.strip():
            raise ValueError("expected explicit prefab reference label")
        if type(self.content) is not PinnedByteSelection:
            raise TypeError("expected independent prefab byte selection")


@dataclass(frozen=True)
class PreboundPrefabScenarioSelection:
    """Exact source and nonempty set of independently selected prefab inputs."""

    source: PinnedByteSelection
    prefabs: tuple[PrefabSourceSelection, ...]

    def __post_init__(self) -> None:
        if type(self.source) is not PinnedByteSelection:
            raise TypeError("expected independently selected source bytes")
        if (
            type(self.prefabs) is not tuple or not self.prefabs
            or any(type(value) is not PrefabSourceSelection for value in self.prefabs)
        ):
            raise TypeError("expected nonempty immutable prefab selections")
        if len({item.file_ref for item in self.prefabs}) != len(self.prefabs):
            raise ValueError("duplicate independently selected prefab reference")


@dataclass(frozen=True)
class PreboundPrefabScenarioInspection:
    """Actual selected compiler product and bound top-level import occurrences.

    The repeated occurrence tuple follows authored order, with the actual
    bound pinned prefab source for each occurrence. The selection contains the
    complete independent prebound input set for this narrow compiler profile.
    It is not a general dependency graph, full runtime metadata/build
    identity, asset closure or materialization receipt.
    """

    selection: PreboundPrefabScenarioSelection
    import_occurrences: tuple[PrefabSourceSelection, ...]
    scenario_name: str
    zone_count: int
    entity_count: int
    warnings: tuple[str, ...]
    compiled_semantic_sha256: str
    compiled_bytes: bytes = field(repr=False)


STATIC_SCENARIO_MATERIALIZATION = ConsumerServiceSelection(
    ConsumerCapabilityFamily.WORLD_AUTHORING,
    "ef.scenario.selected_static_world_materialization", "1",
)
STATIC_SCENARIO_MATERIALIZATION_V2 = ConsumerServiceSelection(
    STATIC_SCENARIO_MATERIALIZATION.family,
    STATIC_SCENARIO_MATERIALIZATION.contract_ref, "2",
)
STATIC_SCENARIO_MATERIALIZATION_V3 = ConsumerServiceSelection(
    STATIC_SCENARIO_MATERIALIZATION.family,
    STATIC_SCENARIO_MATERIALIZATION.contract_ref, "3",
)
MAX_SELECTED_STATIC_WORLDS = 16


@dataclass(frozen=True)
class StaticScenarioFrameAnchor:
    """Exact local-frame datum in degrees and metres, not a spatial query.

    Longitude is a finite authored value, without normalizing its value
    modulo 360: the maintained owner stores that exact value.
    """

    latitude_deg: float
    longitude_deg: float
    height_m: float

    def __post_init__(self) -> None:
        if (
            any(type(value) is not float or not math.isfinite(value)
                for value in (self.latitude_deg, self.longitude_deg, self.height_m))
            or not -90.0 < self.latitude_deg < 90.0
        ):
            raise ValueError("expected finite local-frame anchor with latitude inside (-90, 90)")


@dataclass(frozen=True)
class StaticScenarioMaritimeSettings:
    """Selected configured sea/wave override, not a sampled water field.

    None at the environment settings level means no override. In particular
    an explicit calm sea remains distinguishable from an unconfigured provider.
    """

    sea_state: float
    wave_heading_deg: float
    wave_period_s: float

    def __post_init__(self) -> None:
        if (
            any(type(value) is not float or not math.isfinite(value) for value in (
                self.sea_state, self.wave_heading_deg, self.wave_period_s,
            ))
            or not 0.0 <= self.sea_state <= 12.0
            or not 0.0 <= self.wave_heading_deg < 360.0
            or self.wave_period_s < 2.0
        ):
            raise ValueError("expected canonical finite sea/wave override")


@dataclass(frozen=True)
class StaticScenarioEnvironmentSettings:
    """Exact ambient provider settings within the selected deterministic profile.

    The base wind/sun values already lie inside the provider's canonical
    ranges; this value neither normalizes authored inputs nor samples a field.
    No thermocline or other environment layer is selected by this profile.
    """

    wind_speed_mps: float
    wind_dir_from_deg: float
    wind_shear_mps_per_km: float
    sun_azimuth_deg: float
    sun_elevation_deg: float
    maritime: StaticScenarioMaritimeSettings | None = None

    def __post_init__(self) -> None:
        if (
            any(type(value) is not float or not math.isfinite(value) for value in (
                self.wind_speed_mps, self.wind_dir_from_deg, self.wind_shear_mps_per_km,
                self.sun_azimuth_deg, self.sun_elevation_deg,
            ))
            or self.wind_speed_mps < 0.0
            or not 0.0 <= self.wind_dir_from_deg < 360.0
            or not 0.0 <= self.sun_azimuth_deg < 360.0
            or not -90.0 <= self.sun_elevation_deg <= 90.0
        ):
            raise ValueError("expected canonical finite base wind and sun settings")
        if self.maritime is not None and type(self.maritime) is not StaticScenarioMaritimeSettings:
            raise TypeError("expected optional exact configured sea/wave override")


@dataclass(frozen=True)
class StaticScenarioMaterializationSelection:
    """Independent source, exact compiler product bytes and per-World seeds.

    This authoring choice is not authorization to execute, source relocation,
    complete runtime resource closure or a general Host operation admission.
    Version 2 strengthens the detached evidence with a separately selected
    exact frame anchor; version 3 additionally selects ambient provider
    settings independently. The default version 1 remains its original profile.
    """

    authoring: InlineScenarioSelection | PreboundPrefabScenarioSelection
    expected_product: PinnedByteSelection
    seeds: tuple[int, ...]
    contract_version: str = STATIC_SCENARIO_MATERIALIZATION.contract_version
    expected_anchor: StaticScenarioFrameAnchor | None = None
    expected_environment: StaticScenarioEnvironmentSettings | None = None

    def __post_init__(self) -> None:
        if type(self.authoring) not in (InlineScenarioSelection, PreboundPrefabScenarioSelection):
            raise TypeError("expected independently selected supported authoring source")
        if type(self.expected_product) is not PinnedByteSelection or self.expected_product.size_bytes <= 0:
            raise ValueError("expected an independently pinned nonempty compiler product")
        if (
            type(self.seeds) is not tuple or not 0 < len(self.seeds) <= MAX_SELECTED_STATIC_WORLDS
            or any(type(seed) is not int or not 0 <= seed < 2**32 for seed in self.seeds)
        ):
            raise ValueError("expected bounded exact uint32 per-World seeds")
        if type(self.contract_version) is not str or self.contract_version not in (
            STATIC_SCENARIO_MATERIALIZATION.contract_version,
            STATIC_SCENARIO_MATERIALIZATION_V2.contract_version,
            STATIC_SCENARIO_MATERIALIZATION_V3.contract_version,
        ):
            raise ValueError("unsupported selected static materialization contract version")
        if self.contract_version in (
            STATIC_SCENARIO_MATERIALIZATION_V2.contract_version,
            STATIC_SCENARIO_MATERIALIZATION_V3.contract_version,
        ):
            if type(self.expected_anchor) is not StaticScenarioFrameAnchor:
                raise TypeError("v2/v3 requires independently selected local-frame anchor")
        elif self.expected_anchor is not None:
            raise ValueError("explicit local-frame selection requires v2 or v3 materialization")
        if self.contract_version == STATIC_SCENARIO_MATERIALIZATION_V3.contract_version:
            if type(self.expected_environment) is not StaticScenarioEnvironmentSettings:
                raise TypeError("v3 requires independently selected ambient environment settings")
        elif self.expected_environment is not None:
            raise ValueError("explicit ambient settings selection requires v3 materialization")


@dataclass(frozen=True)
class StaticScenarioZoneEvidence:
    """Actual provider's normalized rectangular zone geometry.

    Coordinates are in the selected World's local frame; heading and surface
    code use the maintained owner's zone definition convention. This does not
    claim environment response, arbitrary shapes, elevation or layer queries.
    """

    name: str
    x: float
    y: float
    width: float
    length: float
    heading: float
    surface_type: int

    def __post_init__(self) -> None:
        if type(self.name) is not str:
            raise TypeError("expected actual zone name")
        if (
            any(type(value) is not float or not math.isfinite(value)
                for value in (self.x, self.y, self.width, self.length, self.heading))
            or self.width <= 0 or self.length <= 0
        ):
            raise ValueError("expected finite rectangular zone with positive dimensions")
        if type(self.surface_type) is not int or not 0 <= self.surface_type < 2**8:
            raise ValueError("expected exact Native provider surface code")


@dataclass(frozen=True)
class StaticScenarioGeometryEvidence:
    """Detached supported projection of actual provider geometry, not a grant."""

    flat_terrain: bool
    zones: tuple[StaticScenarioZoneEvidence, ...]
    frame_anchor: StaticScenarioFrameAnchor | None = None

    def __post_init__(self) -> None:
        if type(self.flat_terrain) is not bool:
            raise TypeError("expected actual flat terrain setting")
        if type(self.zones) is not tuple or any(type(zone) is not StaticScenarioZoneEvidence for zone in self.zones):
            raise TypeError("expected immutable actual zones in provider order")
        if self.frame_anchor is not None and type(self.frame_anchor) is not StaticScenarioFrameAnchor:
            raise TypeError("expected optional detached actual local-frame anchor")


@dataclass(frozen=True)
class StaticScenarioWorldEvidence:
    """Detached Native observation immediately following actual setup.

    The Native world payload digest identifies the owner's supported World
    snapshot payload; clock and scenario settings (including zones) are
    separate codec payloads. It does not establish full layout parity or
    state closure, cross-release reproducibility, or an owner access handle.
    Configured cadence and seed are read from that owner. Geometry, when
    present, is independently read back from the actual selected provider;
    None retains compatibility with older detached evidence without readback.
    Ambient provider readback is a separate selected v3 projection; older
    profiles carry no verified ambient settings.
    """

    world_identity: bytes = field(repr=False)
    episode_seed: int
    configured_time_step_s: float
    native_world_payload_sha256: str
    native_geometry: StaticScenarioGeometryEvidence | None = None
    native_environment: StaticScenarioEnvironmentSettings | None = None

    def __post_init__(self) -> None:
        if type(self.world_identity) is not bytes:
            raise TypeError("expected detached actual World identity bytes")
        read_runtime_identity(self.world_identity, expected_kind="runtime_world_ref",
                              expected_sha256=raw_sha256(self.world_identity))
        if type(self.episode_seed) is not int or not 0 <= self.episode_seed < 2**32:
            raise ValueError("expected exact uint32 episode seed")
        if (type(self.configured_time_step_s) is not float or not math.isfinite(self.configured_time_step_s)
                or self.configured_time_step_s <= 0):
            raise ValueError("expected finite positive configured cadence")
        if not is_runtime_identity_sha256(self.native_world_payload_sha256):
            raise ValueError("expected actual Native World payload digest")
        if self.native_geometry is not None and type(self.native_geometry) is not StaticScenarioGeometryEvidence:
            raise TypeError("expected optional detached actual provider geometry")
        if self.native_environment is not None and type(self.native_environment) is not StaticScenarioEnvironmentSettings:
            raise TypeError("expected optional detached actual ambient provider settings")


@dataclass(frozen=True)
class StaticScenarioMaterializationEvidence:
    """One successful selected static setup, observed at the actual owner.

    Consumer values are historical and do not establish currentness, operation
    status, deployment support, Runtime build lock or authority to mutate.
    """

    selection: StaticScenarioMaterializationSelection
    inspection: InlineScenarioInspection | PreboundPrefabScenarioInspection
    worlds: tuple[StaticScenarioWorldEvidence, ...]

    def __post_init__(self) -> None:
        if type(self.selection) is not StaticScenarioMaterializationSelection:
            raise TypeError("expected exact materialization selection")
        if (
            type(self.inspection) not in (InlineScenarioInspection, PreboundPrefabScenarioInspection)
            or self.inspection.selection != self.selection.authoring
            or self.inspection.entity_count != 0
            or not self.selection.expected_product.matches(self.inspection.compiled_bytes)
            or raw_sha256(self.inspection.compiled_bytes) != self.inspection.compiled_semantic_sha256
        ):
            raise ValueError("actual compiler product does not match independent selection")
        if (
            type(self.worlds) is not tuple or len(self.worlds) != len(self.selection.seeds)
            or any(type(world) is not StaticScenarioWorldEvidence for world in self.worlds)
            or tuple(world.episode_seed for world in self.worlds) != self.selection.seeds
        ):
            raise ValueError("actual selected World observations do not match expected seeds")
        geometry = tuple(world.native_geometry for world in self.worlds)
        if self.selection.contract_version in (
            STATIC_SCENARIO_MATERIALIZATION_V2.contract_version,
            STATIC_SCENARIO_MATERIALIZATION_V3.contract_version,
        ) and any(value is None or value.frame_anchor != self.selection.expected_anchor for value in geometry):
            raise ValueError("actual local-frame anchor readback must match independent v2/v3 selection")
        ambient = tuple(world.native_environment for world in self.worlds)
        if self.selection.contract_version == STATIC_SCENARIO_MATERIALIZATION_V3.contract_version:
            if any(value != self.selection.expected_environment for value in ambient):
                raise ValueError("actual ambient environment readback must match independent v3 selection")
        elif any(value is not None for value in ambient):
            raise ValueError("ambient environment readback requires independent v3 selection")
        if any(value is not None for value in geometry):
            if any(
                value is None or not value.flat_terrain or len(value.zones) != self.inspection.zone_count
                for value in geometry
            ):
                raise ValueError("actual static geometry readback must cover the exact flat World set")
            selected_geometries = tuple(Counter(value.zones) for value in geometry if value is not None)
            if any(selected != selected_geometries[0] for selected in selected_geometries):
                raise ValueError("actual static World geometries must agree")
            anchors = tuple(value.frame_anchor for value in geometry if value is not None)
            if any(anchor != anchors[0] for anchor in anchors):
                raise ValueError("actual static World local-frame anchors must agree")
        identities = [read_runtime_identity(world.world_identity, expected_kind="runtime_world_ref",
                                           expected_sha256=raw_sha256(world.world_identity))
                      for world in self.worlds]
        if (
            tuple(identity["world_slot"] for identity in identities) != tuple(range(len(identities)))
            or any(identity["incarnation"] != identities[0]["incarnation"] for identity in identities)
            or len({world.world_identity for world in self.worlds}) != len(self.worlds)
        ):
            raise ValueError("World evidence must identify exact ordered slots of one owner incarnation")
