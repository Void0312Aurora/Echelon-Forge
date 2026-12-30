"""Retained transport for Environment's existing exact metric terrain admission.

No raster/descriptor interpretation lives here. The immutable native owner table
fixes this population; native Environment independently verifies and decodes it.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterator

from python.composition.byte_facts import RawFileSnapshot, read_raw_file_snapshot
from python.composition.declarations import ContentPin, Declaration, DeclarationKey
from python.scenario.resource_paths import resolve_resource_child

from . import _eastern_plain_fixture_data as frozen

TERRAIN_KIND = "environment.metric_terrain_descriptor"
TERRAIN_MEMBER_KIND = "environment.metric_terrain_member"
OVERLAY_PATH = "field_overlay.json"
OVERLAY_KIND = "environment.held_field_overlay"
_DESCRIPTOR_ONLY = "ef.selected-metric-terrain.v1"
_WITH_OVERLAY = "ef.selected-metric-terrain-with-held-overlay.v1"
DESCRIPTOR_PATH = "expected/bundle.json"
# The same finite closure consumed by DefaultEnvironmentModel, not all fixture
# reports or the independently owned field overlay.
TERRAIN_PATHS = (
    "request.json", "input/osm_extract_synthetic.json", DESCRIPTOR_PATH,
    "expected/checksums.sha256", "expected/provenance.json",
    "expected/vectors/hydrology.cmo.json", "expected/vectors/roads.cmo.json",
    "expected/vectors/buildings.cmo.json",
    "expected/rasters/elevation.f32le", "expected/rasters/landcover.u8",
)


@dataclass(frozen=True)
class SelectedTerrainResource:
    declaration: Declaration
    descriptor: RawFileSnapshot
    members: tuple[tuple[str, RawFileSnapshot], ...]
    overlay: RawFileSnapshot | None = None

    def _files(self):
        yield DESCRIPTOR_PATH, self.descriptor
        yield from self.members
        if self.overlay is not None:
            yield OVERLAY_PATH, self.overlay

    def __post_init__(self) -> None:
        declaration = self.declaration
        if (not isinstance(declaration, Declaration) or declaration.kind != TERRAIN_KIND
                or declaration.key.local_id != "eastern_plain.metric_terrain"
                or declaration.key.exact_version != "1"
                or declaration.content_pin != ContentPin("raw-file-sha256.v1", frozen.FIXED_FILES[DESCRIPTOR_PATH][1])):
            raise ValueError("terrain_resource.selection_unsupported")
        members = tuple(self.members)
        if any(not isinstance(row, tuple) or len(row) != 2 or not isinstance(row[0], str)
               or not isinstance(row[1], RawFileSnapshot) for row in members):
            raise ValueError("terrain_resource.member_invalid")
        by_path = dict(members)
        if (len(by_path) != len(members)
                or set(by_path) != set(TERRAIN_PATHS) - {DESCRIPTOR_PATH}):
            raise ValueError("terrain_resource.member_inventory_mismatch")
        object.__setattr__(self, "members", tuple((path, by_path[path]) for path in TERRAIN_PATHS if path != DESCRIPTOR_PATH))
        for path, snapshot in self._files():
            if (not isinstance(snapshot, RawFileSnapshot)
                    or (snapshot.size, snapshot.sha256) != frozen.FIXED_FILES[path]):
                raise ValueError("terrain_resource.frozen_bytes_mismatch")

    @classmethod
    def read(cls, root: Path, *, namespace: str = "environment", with_overlay: bool = False) -> SelectedTerrainResource:
        """Explicit read-once acquisition; no discovery or root fallback."""
        snapshots = {path: read_raw_file_snapshot(resolve_resource_child(Path(root), path, strict=True))
                     for path in TERRAIN_PATHS}
        descriptor = snapshots.pop(DESCRIPTOR_PATH)
        declaration = Declaration(DeclarationKey(namespace, "eastern_plain.metric_terrain", "1"),
                                  TERRAIN_KIND, "native.environment",
                                  content_pin=ContentPin("raw-file-sha256.v1", descriptor.sha256))
        overlay = (read_raw_file_snapshot(resolve_resource_child(Path(root), OVERLAY_PATH, strict=True))
                   if with_overlay else None)
        return cls(declaration, descriptor, tuple(snapshots.items()), overlay)

    def to_metadata(self) -> dict:
        key = self.declaration.key
        return {
            "schema_version": _WITH_OVERLAY if self.overlay is not None else _DESCRIPTOR_ONLY,
            **({"field_overlay_pin": {"profile": "raw-file-sha256.v1", "digest": self.overlay.sha256}}
               if self.overlay is not None else {}),
            "key": {"namespace": key.namespace, "local_id": key.local_id, "exact_version": key.exact_version},
            "owner_ref": self.declaration.owner_ref,
            "descriptor_pin": {"profile": self.declaration.content_pin.profile, "digest": self.descriptor.sha256},
            "files": [{"path": path, "base64": base64.b64encode(snapshot.data).decode("ascii")}
                      for path, snapshot in self._files()],
        }

    @classmethod
    def from_metadata(cls, value: dict) -> SelectedTerrainResource:
        if not isinstance(value, dict) or value.get("schema_version") not in (_DESCRIPTOR_ONLY, _WITH_OVERLAY):
            raise ValueError("terrain_resource.transport_invalid")
        fields = {"schema_version", "key", "owner_ref", "descriptor_pin", "files"}
        paths = TERRAIN_PATHS
        if value["schema_version"] == _WITH_OVERLAY:
            fields.add("field_overlay_pin")
            paths = (*paths, OVERLAY_PATH)
            if value.get("field_overlay_pin") != {"profile": "raw-file-sha256.v1",
                                                  "digest": frozen.FIXED_FILES[OVERLAY_PATH][1]}:
                raise ValueError("terrain_resource.overlay_selection_unsupported")
        if (set(value) != fields
                or not isinstance(value["key"], dict) or set(value["key"]) != {"namespace", "local_id", "exact_version"}
                or not isinstance(value["descriptor_pin"], dict) or set(value["descriptor_pin"]) != {"profile", "digest"}
                or not isinstance(value["files"], list) or len(value["files"]) != len(paths)):
            raise ValueError("terrain_resource.transport_invalid")
        snapshots = {}
        for row in value["files"]:
            if (not isinstance(row, dict) or set(row) != {"path", "base64"}
                    or not isinstance(row["path"], str) or row["path"] not in paths
                    or row["path"] in snapshots or not isinstance(row["base64"], str)
                    or len(row["base64"]) != 4 * ((frozen.FIXED_FILES[row["path"]][0] + 2) // 3)):
                raise ValueError("terrain_resource.transport_member_invalid")
            data = base64.b64decode(row["base64"], validate=True)
            if base64.b64encode(data).decode("ascii") != row["base64"]:
                raise ValueError("terrain_resource.transport_encoding_invalid")
            snapshots[row["path"]] = RawFileSnapshot(Path(row["path"]), data)
        declaration = Declaration(DeclarationKey(**value["key"]), TERRAIN_KIND, value["owner_ref"],
                                  content_pin=ContentPin(**value["descriptor_pin"]))
        descriptor = snapshots.pop(DESCRIPTOR_PATH)
        overlay = snapshots.pop(OVERLAY_PATH, None)
        return cls(declaration, descriptor, tuple(snapshots.items()), overlay)

    @contextmanager
    def materialized_root(self) -> Iterator[Path]:
        """Operation-private locator for the unchanged native admission owner."""
        with TemporaryDirectory(prefix="ef-selected-terrain-") as directory:
            root = Path(directory)
            for label, snapshot in self._files():
                path = root / label
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(snapshot.data)
            yield root


def validate_terrain_scenario_context(environment: dict, overrides: dict | None = None) -> None:
    """This fixed local metric grid admits no inferred transform or reprojection."""
    if ("terrain_type" in environment and environment["terrain_type"] != "flat") or "geodetic_anchor" in environment:
        raise ValueError("terrain_resource.scenario_frame_or_terrain_conflict")
    randomization = environment.get("randomization", {})
    if ((isinstance(randomization, dict) and "world_yaw_range" in randomization)
            or (overrides is not None and "world_yaw_range" in overrides)):
        raise ValueError("terrain_resource.world_rotation_unsupported")
