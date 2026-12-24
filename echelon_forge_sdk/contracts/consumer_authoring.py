"""Selected inline and prebound prefab ScenarioCompiler inspection values.

Source pin and compiler-measured semantic digest are different facts. This
passive readout is not an independent compiler, live materialization receipt,
underlying world identity, or authorization to execute any compiled product.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection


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
