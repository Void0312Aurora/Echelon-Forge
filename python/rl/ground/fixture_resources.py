"""Ground-owned byte snapshots of the single frozen Eastern fixture.

An alternate root only relocates the exact pinned population. Descriptor
interpretation, raster math and geometry policy remain with their owners.
"""
from pathlib import Path

from echelon_forge_sdk.composition.byte_facts import RawFileSnapshot, read_raw_file_snapshot
from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen
from python.scenario.resource_paths import UnsafeResourcePath, resolve_resource_child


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


def read_fixture_snapshot(root: Path, label: str) -> RawFileSnapshot:
    """Confine, read once and pin one literal member before any decoding.

    The resolved-path check is not an atomic filesystem open. Consumers use
    the returned owned bytes rather than reopening the selected path.
    """
    if label not in frozen.FIXED_FILES:
        raise FixtureResourceError(f"unrecognized Eastern fixture member: {label}")
    size, sha256 = frozen.FIXED_FILES[label]
    try:
        path = resolve_resource_child(Path(root), label, strict=True)
        snapshot = read_raw_file_snapshot(path)
    except UnsafeResourcePath:
        raise FixtureResourceError(f"Eastern fixture member escapes root: {label}") from None
    except OSError as exc:
        raise FixtureResourceError(f"failed to read Eastern fixture member {label}: {exc}") from exc
    if snapshot.size != size or snapshot.sha256 != sha256:
        raise FixtureResourceError(f"Eastern fixture member does not match frozen bytes: {label}")
    return snapshot


def read_terrain_snapshots(root: Path) -> tuple[RawFileSnapshot, RawFileSnapshot]:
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
