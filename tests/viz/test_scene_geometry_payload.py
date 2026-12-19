from __future__ import annotations

from pathlib import Path
import subprocess

import pytest

from examples.viz.runtime.scene_geometry import (
  MAX_TERRAIN_GRID_DIM,
  SceneGeometryError,
  VIZ_SCENE_GEOMETRY_CONTRACT_VERSION,
  load_scene_geometry_payload,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
CHICAGO_BUNDLE = (
  REPO_ROOT
  / "tests"
  / "scenario"
  / "fixtures"
  / "environment_substrate"
  / "arnis_bundle_v1"
  / "chicago_river_phase1"
  / "expected"
)


@pytest.fixture(scope="module")
def payload() -> dict:
  return load_scene_geometry_payload("chicago_river")


def test_scene_geometry_payload_contract_and_evidence(payload: dict) -> None:
  assert payload["contract_version"] == VIZ_SCENE_GEOMETRY_CONTRACT_VERSION
  assert payload["coordinate_frame"] == "local_enu_m"
  assert payload["bundle"]["static_scene_contract"] == "cmo.static_scene_geometry.v1"

  evidence = payload["evidence"]
  assert evidence["display_only"] is True
  assert evidence["no_runtime_setup_application"] is True
  assert evidence["no_runtime_consumer_release"] is True
  assert evidence["no_movement_release"] is True
  assert evidence["no_los_cover_release"] is True
  assert evidence["no_held_capability_release"] is True


def test_scene_geometry_renders_only_resolved_objects(payload: dict) -> None:
  summary = payload["summary"]["by_feature_class"]
  assert len(payload["buildings"]) == summary["building"]["resolved"]
  assert len(payload["roads"]) == summary["road"]["resolved"]
  assert len(payload["water"]) == summary["hydrology"]["resolved"]

  held = payload["held"]
  assert held["rendered"] is False
  assert held["total"] == payload["summary"]["held"]
  assert held["total"] == sum(held["by_reason"].values())
  assert held["total"] > 0


def test_scene_geometry_terrain_is_downsampled_metric_grid(payload: dict) -> None:
  terrain = payload["terrain"]
  assert terrain["rows"] <= MAX_TERRAIN_GRID_DIM
  assert terrain["cols"] <= MAX_TERRAIN_GRID_DIM
  assert len(terrain["heights"]) == terrain["rows"]
  assert len(terrain["heights"][0]) == terrain["cols"]
  assert terrain["min_m"] <= terrain["max_m"]
  assert terrain["downsample_step"] >= 1
  assert terrain["landcover"]["sampling"] == "nearest_category_only"
  assert len(terrain["landcover"]["values"]) == terrain["rows"]

  extent = payload["region_extent"]
  assert extent["min_x"] < extent["max_x"]
  assert extent["min_y"] < extent["max_y"]


def test_scene_geometry_road_entries_keep_metric_attributes(payload: dict) -> None:
  road = payload["roads"][0]
  assert road["width_m"] > 0
  assert isinstance(road["highway_type"], str)
  assert road["kind"] in {"terrain_draped", "bridge_deck"}
  assert road["parts"], "road entries must carry centerline parts"
  first_point = road["parts"][0][0]
  assert len(first_point) == 3, "centerline points are draped xyz"
  assert road["corridor"], "road entries carry width-bearing corridor polygons"
  assert len(road["corridor"][0][0]) == 3

  building = payload["buildings"][0]
  assert building["top_m"] > building["base_m"]
  assert building["rings"][0]["role"] == "outer"
  assert len(building["rings"][0]["points"][0]) == 2


def test_scene_geometry_resolves_bridge_decks_from_abutment_anchors(payload: dict) -> None:
  bridges = [road for road in payload["roads"] if road["kind"] == "bridge_deck"]
  assert bridges, "chicago fixture must resolve bridge decks"
  for bridge in bridges:
    assert bridge["corridor"], "bridge decks carry corridor polygons"
    deck_z = [point[2] for part in bridge["parts"] for point in part]
    assert all(isinstance(z, float) for z in deck_z)
  # Subsurface roads stay held and are never rendered.
  assert payload["held"]["by_reason"].get("subsurface_profile_unresolved", 0) > 0
  assert "bridge_elevation_profile_unresolved" not in payload["held"]["by_reason"]


def test_scene_geometry_linear_water_keeps_width_and_all_segments(payload: dict) -> None:
  # The Chicago fixture carries two LineString river segments (3-point and
  # 2-point). Both must reach the payload with their authored width so the
  # renderers can stroke/ribbon them instead of fabricating polygons.
  line_entries = [
    entry for entry in payload["water"]
    if any(path["role"] == "line" for path in entry["paths"])
  ]
  assert len(line_entries) == 2, "both fixture river segments must survive"
  for entry in line_entries:
    assert entry["width_m"] > 0, "linear watercourses carry authored width"
    for path in entry["paths"]:
      assert path["role"] == "line"
      assert len(path["points"]) >= 2
  point_counts = sorted(
    len(entry["paths"][0]["points"]) for entry in line_entries
  )
  assert point_counts[0] == 2, "two-point continuation segment must not be dropped"

  polygon_entries = [
    entry for entry in payload["water"]
    if all(path["role"] != "line" for path in entry["paths"])
  ]
  for entry in polygon_entries:
    assert "width_m" not in entry, "polygon surfaces carry no width"


def test_scene_geometry_terrain_preserves_endpoints(payload: dict) -> None:
  # The resampled grid must span the full source extent: origin+step*(n-1)
  # lands exactly on the last source sample instead of dropping the final
  # east/south samples.
  import numpy as np

  from tests.tools.frozen_arnis_reader_evidence import (
    _artifact_list,
    _load_json,
    _one_artifact,
    _read_elevation,
  )

  bundle = _load_json(CHICAGO_BUNDLE / "bundle.json")
  artifacts = _artifact_list(bundle)
  elevation_artifact = _one_artifact(artifacts, kind="elevation_raster")
  _elevation, x_axis, y_axis = _read_elevation(CHICAGO_BUNDLE, elevation_artifact)

  terrain = payload["terrain"]
  x_last = terrain["origin_x"] + terrain["step_x"] * (terrain["cols"] - 1)
  y_last = terrain["origin_y"] + terrain["step_y"] * (terrain["rows"] - 1)
  assert x_last == pytest.approx(float(x_axis[-1]), abs=1e-3)
  assert y_last == pytest.approx(float(y_axis[-1]), abs=1e-3)
  assert np.isfinite(terrain["heights"][-1][-1])


def test_terrain_resampling_is_per_axis_and_alignment_safe() -> None:
  # A long, narrow raster must not collapse to one sample wide, and land
  # cover must resample onto exactly the same target grid as the heights.
  import numpy as np

  from tests.viz.frozen_scene_geometry_evidence import _terrain_payload

  rows, cols = 400, 10
  elevation = np.arange(rows * cols, dtype=np.float64).reshape(rows, cols)
  x_axis = np.linspace(0.0, cols - 1.0, cols)
  y_axis = np.linspace(0.0, -(rows - 1.0), rows)
  landcover = np.full((rows, cols), 80, dtype=np.uint8)

  terrain = _terrain_payload(
    elevation, x_axis, y_axis, landcover, {"80": "water"}, max_dim=100
  )
  assert terrain["rows"] == 100, "long axis clamps to max_dim"
  assert terrain["cols"] == 10, "short axis keeps full resolution"
  assert terrain["sampling"] == "bilinear_endpoint_preserving_per_axis"
  # Endpoints exact on both axes.
  assert terrain["origin_x"] + terrain["step_x"] * (terrain["cols"] - 1) == pytest.approx(
    float(x_axis[-1])
  )
  assert terrain["origin_y"] + terrain["step_y"] * (terrain["rows"] - 1) == pytest.approx(
    float(y_axis[-1])
  )
  # Corner heights are the exact source corners (bilinear at endpoints).
  assert terrain["heights"][0][0] == pytest.approx(float(elevation[0][0]))
  assert terrain["heights"][-1][-1] == pytest.approx(float(elevation[-1][-1]))
  values = terrain["landcover"]["values"]
  assert len(values) == terrain["rows"]
  assert len(values[0]) == terrain["cols"]


def test_building_rings_carry_polygon_grouping() -> None:
  # MultiPolygon buildings: each hole belongs to its own outer ring, so the
  # payload must keep the polygon index for renderer grouping.
  from tests.viz.frozen_scene_geometry_evidence import _building_entry

  item = {
    "object_id": "b:multi",
    "status": "resolved",
    "static_geometry": {
      "kind": "rigid_prism",
      "base_elevation_m": 10.0,
      "top_elevation_m": 20.0,
      "height_m": 10.0,
      "footprint_geometry_xy": {
        "type": "MultiPolygon",
        "coordinates": [
          [
            [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]],
            [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]],
          ],
          [
            [[20, 0], [30, 0], [30, 10], [20, 10], [20, 0]],
          ],
        ],
      },
    },
  }
  entry = _building_entry(item)
  assert entry is not None
  roles = [(ring["polygon"], ring["role"]) for ring in entry["rings"]]
  assert roles == [(0, "outer"), (0, "hole"), (1, "outer")]


def test_scene_geometry_matches_independent_frozen_reference(payload: dict) -> None:
  from tests.viz.frozen_scene_geometry_evidence import load_historical_chicago_reference

  assert payload == load_historical_chicago_reference()


def test_scene_geometry_returns_detached_snapshots() -> None:
  a = load_scene_geometry_payload("chicago_river")
  a["evidence"]["display_only"] = False
  b = load_scene_geometry_payload("chicago_river")
  assert b["evidence"]["display_only"] is True


def test_scene_geometry_raw_bytes_survive_crlf_checkout(tmp_path: Path, monkeypatch) -> None:
  from examples.viz.runtime import scene_geometry

  relative = "examples/viz/assets/scene_geometry/chicago_river_snapshot.json"
  # Also runs from an extracted non-Git sdist. The real owner loader below
  # independently checks the original digest/size after the CRLF checkout.
  original = (REPO_ROOT / relative).read_bytes()
  root = tmp_path / "source"
  root.mkdir()
  subprocess.run(["git", "init", "-q", str(root)], check=True)
  subprocess.run(["git", "-C", str(root), "config", "core.autocrlf", "true"], check=True)
  subprocess.run(["git", "-C", str(root), "config", "core.safecrlf", "false"], check=True)
  (root / ".gitattributes").write_bytes((REPO_ROOT / ".gitattributes").read_bytes())
  snapshot = root / relative
  snapshot.parent.mkdir(parents=True)
  snapshot.write_bytes(original)
  (root / "control.txt").write_bytes(b"text control\n")
  subprocess.run(["git", "-C", str(root), "add", "."], check=True)
  checked_out = tmp_path / "crlf checkout"
  subprocess.run([
    "git", "-C", str(root), "checkout-index", "--all", f"--prefix={checked_out.as_posix()}/",
  ], check=True)
  assert (checked_out / "control.txt").read_bytes() == b"text control\r\n"
  assert (checked_out / relative).read_bytes() == original
  monkeypatch.setattr(scene_geometry, "_SNAPSHOT_OWNER_ROOT", checked_out / "examples/viz")
  assert load_scene_geometry_payload("chicago_river")["evidence"]["display_only"] is True


def test_scene_geometry_rejects_missing_or_changed_snapshot(tmp_path: Path, monkeypatch) -> None:
  from examples.viz.runtime import scene_geometry

  with pytest.raises(SceneGeometryError, match="unknown scene geometry snapshot"):
    load_scene_geometry_payload(str(tmp_path / "missing"))
  with pytest.raises(SceneGeometryError, match="unknown scene geometry snapshot"):
    load_scene_geometry_payload(str(CHICAGO_BUNDLE))

  relative_path = scene_geometry._CHICAGO_SNAPSHOT_RELATIVE_PATH
  original = (scene_geometry._SNAPSHOT_OWNER_ROOT / relative_path).read_bytes()
  missing = tmp_path / relative_path
  missing.parent.mkdir(parents=True)
  monkeypatch.setattr(scene_geometry, "_SNAPSHOT_OWNER_ROOT", tmp_path)
  with pytest.raises(SceneGeometryError, match="snapshot unavailable"):
    load_scene_geometry_payload("chicago_river")
  missing.write_bytes(original + b" ")
  with pytest.raises(SceneGeometryError, match="byte identity mismatch"):
    load_scene_geometry_payload("chicago_river")


def test_scene_geometry_rejects_same_byte_snapshot_outside_owner(tmp_path: Path, monkeypatch) -> None:
  from examples.viz.runtime import scene_geometry

  relative_path = scene_geometry._CHICAGO_SNAPSHOT_RELATIVE_PATH
  original = (scene_geometry._SNAPSHOT_OWNER_ROOT / relative_path).read_bytes()
  owner_root = tmp_path / "owner"
  snapshot = owner_root / relative_path
  snapshot.parent.mkdir(parents=True)
  outside = tmp_path / "outside.json"
  outside.write_bytes(original)
  try:
    snapshot.symlink_to(outside)
  except (OSError, NotImplementedError) as exc:
    pytest.skip(f"file symlinks unavailable: {exc}")

  monkeypatch.setattr(scene_geometry, "_SNAPSHOT_OWNER_ROOT", owner_root)
  with pytest.raises(SceneGeometryError, match="snapshot escapes owner root"):
    load_scene_geometry_payload("chicago_river")
