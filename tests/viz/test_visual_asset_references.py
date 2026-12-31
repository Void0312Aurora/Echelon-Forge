"""Working-tree contract for the viz visual assets.

The asset tree is the largest binary surface in the repository, so it carries
two standing rules: every model path must resolve to a file that is actually
shipped (an empty path selects the existing procedural ship visual), and
downloaded source packages must not re-land next to their runtime assets.
"""

from __future__ import annotations

import json
from pathlib import Path
import struct

import pytest


pytestmark = pytest.mark.static_check

REPO_ROOT = Path(__file__).resolve().parents[2]
STATIC_ROOT = REPO_ROOT / "examples" / "viz" / "web_viz" / "static"
ASSETS_DIR = STATIC_ROOT / "assets"
REGISTRY_PATH = REPO_ROOT / "examples" / "viz" / "assets" / "registry" / "default.json"
SOURCE_ARCHIVE_SUFFIXES = {".zip", ".7z", ".rar", ".tar", ".tgz"}
SHIPPED_MODELS = (
    "air_f16_default", "uav_mq9_reaper_game_ready", "uav_shahed136_red_surrogate",
    "missile_aim120_blue_default", "missile_r77_red_default", "naval_ddg51_flight_i",
)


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
  assert {entry["id"] for entry in entries if entry["visual"]["asset_path"]} == set(SHIPPED_MODELS)
  assert {path.relative_to(STATIC_ROOT).as_posix() for path in ASSETS_DIR.rglob("*.glb")} == {
      entry["visual"]["asset_path"].removeprefix("/static/")
      for entry in entries if entry["visual"]["asset_path"]
  }


@pytest.mark.parametrize("model_id", SHIPPED_MODELS)
def test_shipped_descriptor_matches_model_credit_and_notices(model_id):
  """Cross-check this exact inventory, not arbitrary developer assets or license grants."""
  from examples.viz.app.asset_registry import load_asset_registry

  registry = load_asset_registry(str(REGISTRY_PATH))
  entry = next(row for row in registry["entries"] if row["id"] == model_id)
  digest = entry["visual"]["asset_path"].rsplit("/", 1)[1].removesuffix(".glb")
  selected = registry.verified_assets[digest]
  resource = selected.resource
  assert resource.declaration.key.local_id == model_id
  # Independent inspection of asset.extras from the actual retained GLB JSON chunk.
  length, = struct.unpack_from("<I", selected.data, 12)
  credit = json.loads(selected.data[20:20 + length])["asset"]["extras"]
  assert credit["license"] == "CC-BY-4.0 (http://creativecommons.org/licenses/by/4.0/)"
  assert resource.license == credit["license"].split(" ", 1)[0]
  assert resource.source_ref == credit["source"]
  author, _, profile = credit["author"].partition(" (")
  profile = profile.removesuffix(")")
  assert author and profile
  notices = (REPO_ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8").splitlines()
  row, = [line for line in notices if line.startswith("| `") and resource.source_ref in line]
  relative = row.split("`", 2)[1]
  path = ASSETS_DIR / relative
  assert path.read_bytes() == selected.data
  detail = path.parent / "ATTRIBUTION.md"
  assert detail.relative_to(REPO_ROOT).as_posix() in row
  section, = [part for part in detail.read_text(encoding="utf-8").split("\n## ") if resource.source_ref in part]
  assert credit["title"] in row
  for value in (author, profile):
    assert value in row and value in section
  for value in (digest, path.name, "creativecommons.org/licenses/by/4.0/"):
    assert value in section
  if model_id.startswith("uav_"):
    assert resource.declaration.key.exact_version == "2"
    assert f"{resource.license} visualization asset by {author} from Sketchfab" in entry["realism"]["realism_note"]


@pytest.mark.parametrize("model_id,old_pin", [
    ("uav_mq9_reaper_game_ready", "917b2d79ea313956a88bc5b1694ddb977ea08f3579d5fff54879ac373bd62a59"),
    ("uav_shahed136_red_surrogate", "12eab27cf7c6ad2c8aa7affac87baa34f2e769e6066506deb1d60fbecd359c15"),
])
def test_uav_credit_revision_keeps_body_but_requires_new_selection(model_id, old_pin):
  from examples.viz.app.asset_registry import load_asset_registry
  from python.composition.declarations import ContentPin, DeclarationKey
  from python.content.presentation_resource import verify_selected_presentation_resource

  registry = load_asset_registry(str(REGISTRY_PATH))
  visual = next(row["visual"] for row in registry["entries"] if row["id"] == model_id)
  digest = visual["asset_path"].rsplit("/", 1)[1].removesuffix(".glb")
  data = registry.verified_assets[digest].data
  current = (REGISTRY_PATH.parent / f"{model_id}.presentation-resource.json").read_bytes()
  historical = current.replace(b'"exact_version":"2"', b'"exact_version":"1"').replace(
      b'"license":"CC-BY-4.0"', b'"license":"CC-BY (version unknown)"',
  )
  old = dict(expected_descriptor_pin=ContentPin("raw-file-sha256.v1", old_pin),
             expected_key=DeclarationKey("ef.viz", model_id, "1"), expected_owner_ref="examples.viz",
             expected_media_type="model/gltf-binary", expected_format_version="2.0")
  # The independent old raw pin, not merely a matching parsed object, is required.
  assert verify_selected_presentation_resource(historical, data, **old).data is data
  with pytest.raises(ValueError, match="descriptor identity mismatch"):
    verify_selected_presentation_resource(current, data, **old)
  with pytest.raises(ValueError, match="descriptor identity mismatch"):
    verify_selected_presentation_resource(historical, data, **{
        **old, "expected_descriptor_pin": ContentPin(**visual["descriptor_pin"]),
        "expected_key": DeclarationKey(**visual["resource_key"]),
    })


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
