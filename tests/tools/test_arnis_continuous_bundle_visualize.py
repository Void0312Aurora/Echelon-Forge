"""Historical preview mathematics over controlled in-memory values, not bundles."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from tests.tools.frozen_arnis_reader_evidence import ContinuousBundleVisualizationError
from tests.tools.frozen_preview_evidence import (
    CONTINUOUS_PREVIEW_TITLE,
    STATIC_SCENE_PREVIEW_TITLE,
    _coordinate_metrics,
    _elevation_metrics,
    _landcover_metrics,
    render_controlled_preview,
)
from tests.tools.frozen_static_geometry_evidence import derive_static_scene_geometry


def _controlled_inputs() -> dict:
    """Small direct math case: never write a descriptor, vector or raw input file."""
    x = -3.75 + np.arange(14, dtype=np.float64) * 0.75
    y = 4.25 - np.arange(12, dtype=np.float64) * 0.75
    mx, my = np.meshgrid(x, y)
    elevation = (
        101.25 + 0.19 * mx - 0.11 * my
        + 0.37 * np.sin(mx * 0.55) + 0.21 * np.cos(my * 0.7)
    ).astype("<f4")
    landcover = np.full((12, 14), 30, dtype=np.uint8)
    landcover[:, 7:] = 50
    landcover[5:8, :] = 80

    def feature(kind: str, label: str, coordinates: list, **attributes) -> dict:
        return {
            "feature_id": f"synthetic:{kind}:{label}",
            "geometry": {"type": "Polygon" if kind != "road" else "LineString", "coordinates": coordinates},
            "attributes": attributes,
        }

    road_attributes = {
        "vertical_anchor_mode": "terrain_draped", "vertical_placement_resolved": True,
        "vertical_anchor_source": "continuous_dem_surface", "width_m": 0.6,
        "layer": 0, "bridge": False, "tunnel": False, "covered": False,
    }
    vectors = {
        "road": {"features": [
            feature("road", "1", [[-2.63, 2.41], [-0.47, 1.13], [2.38, -0.61], [4.27, -2.37]], **road_attributes),
            feature("road", "bridge-held", [[-2.17, -1.39], [0.61, -1.73], [3.43, -2.11]], **{
                **road_attributes, "vertical_anchor_mode": "elevated_profile",
                "vertical_placement_resolved": False, "vertical_anchor_source": "osm_bridge_without_deck_elevation",
                "width_m": 6.4, "layer": 1, "bridge": True, "covered": True,
            }),
            feature("road", "covered-resolved", [[-1.91, 3.19], [0.83, 2.87], [3.61, 2.53]], **{
                **road_attributes, "width_m": 0.4, "covered": True,
            }),
            feature("road", "positive-layer-building-passage-held", [[-2.29, -2.89], [0.49, -3.13], [3.17, -3.41]], **{
                **road_attributes, "vertical_anchor_mode": "elevated_profile",
                "vertical_placement_resolved": False,
                "vertical_anchor_source": "positive_layer_requires_metric_elevated_profile",
                "width_m": 1.1, "layer": 1, "tunnel": True,
            }),
        ]},
        "building": {"features": [
            feature("building", "1", [[[0.37, 2.63], [1.84, 2.63], [1.84, 1.22], [0.37, 1.22], [0.37, 2.63]]],
                    vertical_anchor_mode="terrain_rigid", vertical_placement_resolved=True,
                    vertical_anchor_source="continuous_dem_foundation", base_offset_m=1.25,
                    base_offset_source="synthetic_test", height_m=12.5),
            feature("building", "roof-held", [[[-2.41, 3.11], [-1.33, 3.11], [-1.33, 2.27], [-2.41, 2.27], [-2.41, 3.11]]],
                    vertical_anchor_mode="elevated_profile", vertical_placement_resolved=False,
                    vertical_anchor_source="osm_layer_without_absolute_base", height_m=3.0),
        ]},
        "hydrology": {"features": [
            feature("hydrology", "1", [[[-3.18, 0.44], [5.12, 0.19], [5.12, -0.72], [-3.18, -0.48], [-3.18, 0.44]]],
                    vertical_anchor_mode="water_surface_from_dem", vertical_placement_resolved=True,
                    vertical_anchor_source="continuous_dem_preview_surface"),
        ]},
    }
    return {
        "bundle": {"bundle_id": "synthetic:in-memory-math", "coordinate_frame": "local_enu_m"},
        "elevation": elevation, "elevation_x": x, "elevation_y": y,
        "landcover": landcover, "landcover_x": x, "landcover_y": y,
        "elevation_artifact": {"artifact_id": "math:elevation", "sha256": hashlib.sha256(elevation.tobytes()).hexdigest()},
        "vector_artifacts": {kind: {"artifact_id": f"math:{kind}", "sha256": "0" * 64} for kind in vectors},
        "vectors": vectors,
    }


def _derive(source: dict) -> dict:
    return derive_static_scene_geometry(**{key: source[key] for key in (
        "bundle", "elevation", "elevation_x", "elevation_y", "elevation_artifact", "vectors", "vector_artifacts",
    )})


def test_controlled_math_writes_preview_and_metrics(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    source = _controlled_inputs()
    output = tmp_path / "preview"
    result = render_controlled_preview(output, **source, vertical_exaggeration=6.0)
    for key, name in (
        ("image_path", "continuous_field_overlay.png"), ("metrics_path", "continuous_field_metrics.json"),
        ("static_geometry_path", "static_scene_geometry.json"), ("static_preview_path", "static_scene_preview.png"),
    ):
        assert result[key] == output / name
    for key in ("image_path", "static_preview_path"):
        assert result[key].read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        assert result[key].stat().st_size > 10_000
    metrics = json.loads(result["metrics_path"].read_text(encoding="utf-8"))
    assert metrics["visualization"]["title"] == CONTINUOUS_PREVIEW_TITLE
    assert metrics["visualization"]["vertical_exaggeration"] == 6.0
    assert metrics["visualization"]["draped_vector_path_count"] == 7
    assert metrics["lineage_flags"] == {"accepted": True, "scope": "controlled_in_memory_math_only"}
    assert metrics["dem"]["finite_ratio"] == 1.0
    assert metrics["dem"]["min_m"] < metrics["dem"]["max_m"]
    assert metrics["landcover"]["render_interpolation"] == "nearest_categorical"
    assert metrics["landcover"]["numeric_interpolation_applied"] is False
    for coordinate_metrics in metrics["coordinate_metrics"].values():
        assert coordinate_metrics["integer_x_ratio"] == 0.0
        assert coordinate_metrics["integer_y_ratio"] == 0.0
        assert coordinate_metrics["nearest_1m_grid_rmse_m"] > 0.1
    scene = json.loads(result["static_geometry_path"].read_text(encoding="utf-8"))
    assert scene == _derive(source)
    assert scene["contract_version"] == "cmo.static_scene_geometry.v1"
    assert scene["release"]["state"] == "no_runtime_consumer_release"
    assert scene["release"]["runtime_authority"] is False
    assert scene["source_bundle"]["bundle_id"] == "synthetic:in-memory-math"
    assert scene["source_bundle"]["elevation_artifact"]["sha256"]
    assert set(scene["source_bundle"]["vector_artifacts"]) == {"road", "building", "hydrology"}
    assert scene["summary"] == {
        "total": 7, "resolved": 5, "held": 2,
        "by_feature_class": {
            "building": {"total": 2, "resolved": 1, "held": 1},
            "road": {"total": 4, "resolved": 3, "held": 1},
            "hydrology": {"total": 1, "resolved": 1, "held": 0},
        },
    }
    assert metrics["static_scene"]["summary"] == scene["summary"]
    assert metrics["static_scene"]["preview_title"] == STATIC_SCENE_PREVIEW_TITLE
    assert metrics["static_scene"]["preview_path"] == "static_scene_preview.png"


def test_controlled_static_math_preserves_full_geometry_and_held_assertions() -> None:
    # Mandatory independent math coverage also runs without optional plotting.
    source = _controlled_inputs()
    scene = _derive(source)
    assert scene["summary"] == {
        "total": 7, "resolved": 5, "held": 2,
        "by_feature_class": {
            "building": {"total": 2, "resolved": 1, "held": 1},
            "road": {"total": 4, "resolved": 3, "held": 1},
            "hydrology": {"total": 1, "resolved": 1, "held": 0},
        },
    }
    by_id = {item["source_feature_id"]: item for item in scene["objects"]}
    building = by_id["synthetic:building:1"]
    building_geometry = source["vectors"]["building"]["features"][0]["geometry"]
    assert building["status"] == "resolved"
    assert building["source_geometry_xy"] == building_geometry
    assert building["static_geometry"]["footprint_geometry_xy"] == building_geometry
    assert building["static_geometry"]["xy_interpolation_applied"] is False
    assert building["static_geometry"]["height_m"] == 12.5
    assert building["static_geometry"]["foundation"]["sample_count"] == 5
    assert building["static_geometry"]["foundation"]["relief_m"] >= 0.0
    road = by_id["synthetic:road:1"]
    road_geometry = source["vectors"]["road"]["features"][0]["geometry"]
    assert road["status"] == "resolved"
    assert road["source_geometry_xy"] == road_geometry
    assert road["static_geometry"]["centerline_geometry_xy"] == road_geometry
    assert road["static_geometry"]["centerline_xy_interpolation_applied"] is False
    assert len(road["static_geometry"]["corridor_segments"]) == 3
    assert all(len(part["polygon_xyz"]) == 4 for part in road["static_geometry"]["corridor_segments"])
    assert road["static_geometry"]["corridor_clipped_to_dem_extent"] is False
    assert road["static_geometry"]["clipped_segment_count"] == 0
    assert road["static_geometry"]["skipped_segment_count"] == 0
    assert by_id["synthetic:building:roof-held"]["status"] == "held"
    assert by_id["synthetic:building:roof-held"]["static_geometry"] is None
    bridge = by_id["synthetic:road:bridge-held"]
    assert bridge["status"] == "resolved"
    assert bridge["anchor"]["covered"] is True
    geometry = bridge["static_geometry"]
    assert geometry["kind"] == "abutment_interpolated_deck"
    assert geometry["deck_profile"]["method"] == "linear_interpolation_between_abutment_dem_anchors"
    assert geometry["deck_profile"]["deck_elevation_measured"] is False
    assert len(geometry["deck_profile"]["abutments"]) == 1
    abutment = geometry["deck_profile"]["abutments"][0]
    assert abutment["span_length_m"] > 0.0
    assert geometry["corridor_clipped_to_dem_extent"] is False
    assert len(geometry["corridor_segments"]) == 2
    heights = [point[2] for part in geometry["centerline_parts_xyz"] for point in part]
    assert heights[0] == pytest.approx(abutment["start_elevation_m"])
    assert heights[-1] == pytest.approx(abutment["end_elevation_m"])
    covered = by_id["synthetic:road:covered-resolved"]
    assert covered["status"] == "resolved"
    assert covered["anchor"]["covered"] is True
    assert covered["static_geometry"]["kind"] == "terrain_draped_corridor"
    passage = by_id["synthetic:road:positive-layer-building-passage-held"]
    assert passage["status"] == "held"
    assert passage["hold_reason"] == "elevated_profile_unresolved"
    assert passage["anchor"]["layer"] == 1
    assert passage["anchor"]["tunnel"] is True
    assert passage["static_geometry"] is None


def test_controlled_metric_assertions_do_not_depend_on_optional_plotting():
    source = _controlled_inputs()
    dem = _elevation_metrics(source["elevation"])
    assert dem["finite_ratio"] == 1.0
    assert dem["sample_count"] == dem["finite_count"] == 168
    assert dem["min_m"] < dem["max_m"]
    landcover = _landcover_metrics(source["landcover"])
    assert landcover["render_interpolation"] == "nearest_categorical"
    assert landcover["numeric_interpolation_applied"] is False
    assert sum(landcover["class_counts"].values()) == 168
    for document in source["vectors"].values():
        metrics = _coordinate_metrics(document)
        assert metrics["integer_x_ratio"] == metrics["integer_y_ratio"] == 0.0
        assert metrics["nearest_1m_grid_rmse_m"] > 0.1


def test_boundary_road_corridor_is_clipped_without_changing_source_centerline() -> None:
    source = _controlled_inputs()
    geometry = {"type": "LineString", "coordinates": [[-3.75, 4.0], [0.23, 4.0], [5.9, 4.0]]}
    road = source["vectors"]["road"]["features"][0]
    road["geometry"] = geometry
    road["attributes"]["width_m"] = 1.5
    item = next(item for item in _derive(source)["objects"] if item["source_feature_id"] == road["feature_id"])
    assert item["status"] == "resolved"
    assert item["source_geometry_xy"] == geometry
    result = item["static_geometry"]
    assert result["centerline_geometry_xy"] == geometry
    assert result["centerline_xy_interpolation_applied"] is False
    assert result["corridor_clipped_to_dem_extent"] is True
    assert result["clipped_segment_count"] == 2
    assert result["skipped_segment_count"] == 0
    assert len(result["corridor_segments"]) == 2
    min_x, max_x, min_y, max_y = result["dem_clip_extent_xy_m"]
    for segment in result["corridor_segments"]:
        assert segment["clipped_to_dem_extent"] is True
        assert len(segment["polygon_xyz"]) >= 3
        for x, y, z in segment["polygon_xyz"]:
            assert min_x <= x <= max_x
            assert min_y <= y <= max_y
            assert np.isfinite(z)


@pytest.mark.parametrize("missing_attribute", ["vertical_anchor_source", "covered"])
def test_preview_fails_before_writing_when_required_placement_is_missing(tmp_path, missing_attribute):
    source = _controlled_inputs()
    del source["vectors"]["road"]["features"][0]["attributes"][missing_attribute]
    output = tmp_path / "preview"
    with pytest.raises(ContinuousBundleVisualizationError, match=missing_attribute):
        render_controlled_preview(output, **source)
    assert not output.exists()


@pytest.mark.parametrize(("kind", "attribute", "value", "error"), [
    ("building", "base_offset_m", -0.25, "base_offset_m must be non-negative"),
    ("building", "base_offset_m", float("nan"), "base_offset_m must be finite"),
    ("building", "height_m", float("inf"), "height_m must be finite and positive"),
    ("road", "layer", 0.5, "layer must be a finite integer"),
    ("road", "layer", float("nan"), "layer must be a finite integer"),
    ("road", "width_m", 0, "width_m must be finite and positive"),
    ("road", "vertical_placement_resolved", "true", "vertical_placement_resolved must be boolean"),
])
def test_preview_fails_before_writing_for_invalid_measurements(tmp_path, kind, attribute, value, error):
    source = _controlled_inputs()
    source["vectors"][kind]["features"][0]["attributes"][attribute] = value
    output = tmp_path / "preview"
    with pytest.raises(ContinuousBundleVisualizationError, match=error):
        render_controlled_preview(output, **source)
    assert not output.exists()


@pytest.mark.parametrize(("updates", "reason"), [
    ({"layer": 2, "vertical_anchor_mode": "elevated_profile", "vertical_placement_resolved": False}, "elevated_profile_unresolved"),
    ({"tunnel": True, "vertical_anchor_mode": "subsurface_profile", "vertical_placement_resolved": False}, "subsurface_profile_unresolved"),
    ({"layer": 1, "tunnel": True, "vertical_anchor_mode": "elevated_profile", "vertical_placement_resolved": False}, "elevated_profile_unresolved"),
    ({"bridge": True, "tunnel": True, "vertical_anchor_mode": "elevated_profile", "vertical_placement_resolved": False}, "elevated_profile_unresolved"),
    ({"covered": True}, None),
])
def test_road_profile_evidence_is_held_without_guessing_height(updates, reason):
    source = _controlled_inputs()
    source["vectors"]["road"]["features"][0]["attributes"].update(updates)
    road = next(item for item in _derive(source)["objects"] if item["source_feature_id"] == "synthetic:road:1")
    assert road["status"] == ("held" if reason else "resolved")
    if reason:
        assert road["hold_reason"] == reason
        assert road["static_geometry"] is None
    for key in ("layer", "bridge", "tunnel", "covered"):
        assert road["anchor"][key] == source["vectors"]["road"]["features"][0]["attributes"][key]


def test_nonfinite_dem_holds_geometry_instead_of_guessing_height():
    source = _controlled_inputs()
    source["elevation"][:] = np.nan
    scene = _derive(source)
    assert scene["summary"]["resolved"] == 0
    assert all(item["static_geometry"] is None for item in scene["objects"])


def test_integer_coordinates_are_legitimate_controlled_geometry():
    source = _controlled_inputs()
    geometry = {"type": "LineString", "coordinates": [[-1, 0], [1, 0]]}
    source["vectors"]["road"]["features"][0]["geometry"] = geometry
    road = next(item for item in _derive(source)["objects"] if item["source_feature_id"] == "synthetic:road:1")
    assert road["status"] == "resolved"
    assert road["source_geometry_xy"] == geometry
