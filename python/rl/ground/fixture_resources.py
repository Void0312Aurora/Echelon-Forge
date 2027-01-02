"""Ground-owned byte snapshots of the single frozen Eastern fixture.

An alternate root only relocates the exact pinned population. Descriptor
interpretation, raster math and geometry policy remain with their owners.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from python.composition.byte_facts import RawFileSnapshot, read_raw_file_snapshot
from python.composition.declarations import ContentPin
from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen
from python.scenario.environment_substrate.terrain_resource import DESCRIPTOR_PATH, OVERLAY_PATH, SelectedTerrainResource
from python.scenario.resource_paths import UnsafeResourcePath, resolve_resource_child

if TYPE_CHECKING:
    from python.scenario.world_resources import CompiledWorldBundle


DEFAULT_FIXTURE_DIR = (
    Path(__file__).resolve().parents[3]
    / "tests"
    / "scenario"
    / "fixtures"
    / "environment_substrate"
    / "arnis_bundle_v1"
    / "eastern_plain_infantry_phase1"
)


class FixtureResourceError(ValueError):
    """A required member of the fixed Eastern population failed verification."""


@dataclass(frozen=True, slots=True, init=False)
class SelectedGroundFixture:
    """One historical World selection, with no fallback to a checkout.

    Ground's acceptance data stays separate from the native terrain closure.
    Only immutable bytes are shared by the predictor, proxy and native probe.
    """

    world_pin: ContentPin
    terrain: SelectedTerrainResource
    acceptance: RawFileSnapshot

    def __init__(self, bundle: CompiledWorldBundle, *, expected: ContentPin) -> None:
        from python.scenario.world_resources import CompiledWorldBundle

        if type(bundle) is not CompiledWorldBundle or type(expected) is not ContentPin:
            raise FixtureResourceError("a compiled World and independent pin are required")
        bundle.verify(expected)
        self._bind_verified(bundle)

    def _bind_verified(self, bundle: CompiledWorldBundle) -> None:
        terrain = bundle.terrain
        if terrain is None or terrain.overlay is None or not any(
            product.role == "ground_acceptance" for product in bundle.products
        ):
            raise FixtureResourceError("selected World requires terrain, field overlay and Ground acceptance")
        object.__setattr__(self, "world_pin", bundle.declaration.content_pin)
        object.__setattr__(self, "terrain", terrain)
        object.__setattr__(self, "acceptance", bundle.product("ground_acceptance").snapshot)

    @classmethod
    def read(cls, root: Path, selection_file: str, *, sha256: str) -> SelectedGroundFixture:
        """Select an existing World publication by an independent document pin."""
        from python.scenario.world_resources import read_world_publication

        bundle, _ = read_world_publication(root, selection_file, sha256)
        # The reader already verified the selection's independent manifest pin.
        fixture = cls.__new__(cls)
        fixture._bind_verified(bundle)
        return fixture

    def member(self, label: str) -> RawFileSnapshot:
        if label == "field_acceptance.json":
            return self.acceptance
        if label == OVERLAY_PATH and self.terrain.overlay is not None:
            return self.terrain.overlay
        if label == DESCRIPTOR_PATH:
            return self.terrain.descriptor
        for path, snapshot in self.terrain.members:
            if path == label:
                return snapshot
        raise FixtureResourceError(f"unselected World fixture member: {label}")


FixtureSource = Path | SelectedGroundFixture


def fixture_source(value: str | FixtureSource | None) -> FixtureSource:
    if isinstance(value, SelectedGroundFixture):
        return value
    return DEFAULT_FIXTURE_DIR if value is None else Path(value)


def read_fixture_snapshot(root: FixtureSource, label: str) -> RawFileSnapshot:
    """Confine, read once and pin one literal member before any decoding.

    The resolved-path check is not an atomic filesystem open. Consumers use
    the returned owned bytes rather than reopening the selected path.
    """
    if label not in frozen.FIXED_FILES:
        raise FixtureResourceError(f"unrecognized Eastern fixture member: {label}")
    size, sha256 = frozen.FIXED_FILES[label]
    try:
        if isinstance(root, SelectedGroundFixture):
            snapshot = root.member(label)
        else:
            path = resolve_resource_child(Path(root), label, strict=True)
            snapshot = read_raw_file_snapshot(path)
    except UnsafeResourcePath:
        raise FixtureResourceError(f"Eastern fixture member escapes root: {label}") from None
    except OSError as exc:
        raise FixtureResourceError(f"failed to read Eastern fixture member {label}: {exc}") from exc
    if snapshot.size != size or snapshot.sha256 != sha256:
        raise FixtureResourceError(f"Eastern fixture member does not match frozen bytes: {label}")
    return snapshot


def read_terrain_snapshots(root: FixtureSource) -> tuple[RawFileSnapshot, RawFileSnapshot]:
    """Verify retained terrain evidence and return the two owned raster bytes.

    Historical descriptor/vector files are evidence pins, not format inputs.
    Their numeric/grid/vector values come from the checked-in owner table.
    """
    for label in (
        "expected/bundle.json",
        "expected/provenance.json",
        "expected/checksums.sha256",
        "expected/vectors/buildings.cmo.json",
        "expected/vectors/hydrology.cmo.json",
        "expected/vectors/roads.cmo.json",
    ):
        read_fixture_snapshot(root, label)
    return (
        read_fixture_snapshot(root, frozen.RASTER_FILES["elevation"][0]),
        read_fixture_snapshot(root, frozen.RASTER_FILES["landcover"][0]),
    )
