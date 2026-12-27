"""Working-tree contract for the viz visual assets.

The asset tree is the largest binary surface in the repository, so it carries
two standing rules: every model path must resolve to a file that is actually
shipped (an empty path selects the existing procedural ship visual), and
downloaded source packages must not re-land next to their runtime assets.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


pytestmark = pytest.mark.static_check

REPO_ROOT = Path(__file__).resolve().parents[2]
STATIC_ROOT = REPO_ROOT / "examples" / "viz" / "web_viz" / "static"
ASSETS_DIR = STATIC_ROOT / "assets"
REGISTRY_PATH = REPO_ROOT / "examples" / "viz" / "assets" / "registry" / "default.json"
SOURCE_ARCHIVE_SUFFIXES = {".zip", ".7z", ".rar", ".tar", ".tgz"}


def test_registry_visual_assets_exist_on_disk() -> None:
  from examples.viz.app.asset_registry import load_asset_registry

  registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
  loaded = load_asset_registry(str(REGISTRY_PATH))
  assert loaded["resource_mode"] == "strict"
  selected_entries = {entry["id"]: entry for entry in loaded["entries"]}
  entries = registry["entries"]
  assert entries

  missing = []
  for entry in entries:
    visual = entry["visual"]
    asset_path = visual.get("asset_path")
    if not asset_path:
      assert entry["match"]["unit_type"] == "Ship"
      for dimension in ("fallback_hull_length_m", "fallback_hull_beam_m", "fallback_hull_height_m"):
        assert visual[dimension] > 0, entry["id"]
      continue
    assert isinstance(asset_path, str), entry["id"]
    assert asset_path.startswith("/static/"), asset_path
    shipped_file = STATIC_ROOT / asset_path[len("/static/") :]
    if not shipped_file.is_file():
      missing.append(f"{entry['id']} -> {asset_path}")
      continue
    selected_url = selected_entries[entry["id"]]["visual"]["asset_path"]
    assert selected_url.startswith("/api/viz/presentation/"), selected_url
    digest = selected_url.rsplit("/", 1)[-1][:-4]
    assert loaded.verified_assets[digest].data == shipped_file.read_bytes(), entry["id"]

  assert missing == []


def test_asset_tree_carries_no_raw_source_archives() -> None:
  archives = sorted(
    path.relative_to(ASSETS_DIR).as_posix()
    for path in ASSETS_DIR.rglob("*")
    if path.is_file() and path.suffix.lower() in SOURCE_ARCHIVE_SUFFIXES
  )

  assert archives == []


def test_retired_auxiliary_model_and_special_cases_are_absent() -> None:
  retired = "usns_patuxent_tao_201.glb"
  assert not (ASSETS_DIR / "naval" / retired).exists()
  registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
  auxiliary = next(entry for entry in registry["entries"] if entry["id"] == "naval_take1_procedural")
  assert auxiliary["visual"]["asset_path"] is None
  assert auxiliary["visual"]["fallback_hull_length_m"] == 215.0
  assert auxiliary["visual"]["fallback_hull_beam_m"] == 32.0
  scene = (STATIC_ROOT / "js" / "scene3d.js").read_text(encoding="utf-8")
  assert retired not in scene
  assert "OceanSupplyShip" not in scene
