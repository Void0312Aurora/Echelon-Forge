"""Selected inline ScenarioCompiler product inspection values.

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
