"""Read the one retained display-only scene transport snapshot.

No bundle parsing, geometry derivation, provider imports, or runtime setup
responsibility lives at this owner. The old source path is provenance only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes


VIZ_SCENE_GEOMETRY_CONTRACT_VERSION = "examples.viz.scene_geometry.arnis_static_scene.v1"
MAX_TERRAIN_GRID_DIM = 168

_CHICAGO_SNAPSHOT_ID = "chicago_river"
_SNAPSHOT_OWNER_ROOT = Path(__file__).resolve().parents[1]
_CHICAGO_SNAPSHOT_RELATIVE_PATH = Path("assets") / "scene_geometry" / "chicago_river_snapshot.json"
_CHICAGO_SNAPSHOT_SHA256 = "a21f9dbe2919613f4664ddd6e78bd29a494d846b2627612b8a6436c031ae6354"
_CHICAGO_SNAPSHOT_SIZE = 526339


class SceneGeometryError(RuntimeError):
    pass


def load_scene_geometry_payload(snapshot_id: str) -> dict[str, Any]:
    """Select the fixed owner snapshot; all other selectors fail closed."""
    if snapshot_id != _CHICAGO_SNAPSHOT_ID:
        raise SceneGeometryError(f"unknown scene geometry snapshot: {snapshot_id!r}")
    try:
        owner_root = _SNAPSHOT_OWNER_ROOT.resolve(strict=True)
        path = (owner_root / _CHICAGO_SNAPSHOT_RELATIVE_PATH).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise SceneGeometryError(f"scene geometry snapshot unavailable: {snapshot_id}") from exc
    if not path.is_relative_to(owner_root):
        raise SceneGeometryError(f"scene geometry snapshot escapes owner root: {snapshot_id}")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise SceneGeometryError(f"scene geometry snapshot unavailable: {snapshot_id}") from exc
    if not matches_raw_bytes(data, sha256=_CHICAGO_SNAPSHOT_SHA256, size=_CHICAGO_SNAPSHOT_SIZE):
        raise SceneGeometryError(f"scene geometry snapshot byte identity mismatch: {snapshot_id}")
    try:
        payload = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SceneGeometryError(f"invalid scene geometry snapshot: {snapshot_id}") from exc
    if not isinstance(payload, dict) or payload.get("contract_version") != VIZ_SCENE_GEOMETRY_CONTRACT_VERSION:
        raise SceneGeometryError(f"scene geometry snapshot contract mismatch: {snapshot_id}")
    return payload


__all__ = [
    "VIZ_SCENE_GEOMETRY_CONTRACT_VERSION",
    "MAX_TERRAIN_GRID_DIM",
    "SceneGeometryError",
    "load_scene_geometry_payload",
]
