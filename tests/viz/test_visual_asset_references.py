"""Working-tree contract for the viz visual assets.

The asset tree is the largest binary surface in the repository, so it carries
two standing rules: every registry entry must resolve to a file that is
actually shipped, and downloaded source packages must not re-land next to the
runtime assets they were extracted from.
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
  registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
  entries = registry["entries"]
  assert entries

  missing = []
  for entry in entries:
    asset_path = str(entry["visual"]["asset_path"])
    assert asset_path.startswith("/static/"), asset_path
    if not (STATIC_ROOT / asset_path[len("/static/") :]).is_file():
      missing.append(f"{entry['id']} -> {asset_path}")

  assert missing == []


def test_asset_tree_carries_no_raw_source_archives() -> None:
  archives = sorted(
    path.relative_to(ASSETS_DIR).as_posix()
    for path in ASSETS_DIR.rglob("*")
    if path.is_file() and path.suffix.lower() in SOURCE_ARCHIVE_SUFFIXES
  )

  assert archives == []
