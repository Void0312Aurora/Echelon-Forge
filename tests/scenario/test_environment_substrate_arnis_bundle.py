"""Independent assertions over the two originals, not a retired schema importer.

The former catalog/component materialization assertions now check their source
facts and fixed owner mirror directly. Schema-specific synthetic admission and
serialization are retired; pure placement/math negatives live in the preview
math tests and byte/path negatives at the common/fixed-resource boundaries.
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import pytest

from tests.scenario.frozen_arnis_fixture_evidence import (
    FROZEN_FILE_PINS,
    FROZEN_VECTOR_FILES,
    _HISTORICAL_PATCH_SHA256,
    verify_frozen_population,
)
from tests.tools.frozen_arnis_reader_evidence import (
    FROZEN_CLASS_LEGEND,
    FROZEN_GRIDS,
    load_frozen_reference_inputs,
)
from tests.tools.frozen_preview_evidence import _coordinate_metrics, _elevation_metrics, _landcover_metrics
from tests.tools.frozen_static_geometry_evidence import derive_static_scene_geometry


_NAMES = tuple(FROZEN_FILE_PINS)
_GENERATOR = {
    "id": "arnis", "version": "3.0.0", "upstream_revision": "af521c99124b5e07ecba018ea54f2ac47b6441d5",
    "exporter_version": "cmo.phase1.v1", "exporter_patch_id": "0001-cmo-continuous-bundle-export-v1",
    "exporter_patch_sha256": _HISTORICAL_PATCH_SHA256,
}
_LINEAGE = {
    "contract": "arnis_continuous_metric.v1", "representation": "continuous_metric_2_5d",
    "export_stage": "post_semantic_processing_pre_render_quantization",
    "geometry": {"source_stage": "projected_from_wgs84_f64", "storage": "json_float64",
                 "quantization_step_m": None, "block_projection_applied": False},
    "elevation": {"source_stage": "postprocessed_metric_dem", "storage": "float32_le",
                  "vertical_quantization_step_m": None, "minecraft_y_transform_applied": False,
                  "minecraft_y_roundtrip": False},
    "landcover": {"source_stage": "source_classification_metric_grid", "block_palette_roundtrip": False},
    "minecraft_world_read": False, "anvil_region_read": False, "voxelization_applied": False,
}
_EXPECTED_COUNTS = {
    "chicago_river_phase1": {"road": 425, "building": 76, "hydrology": 8},
    "eastern_plain_infantry_phase1": {"road": 5, "building": 4, "hydrology": 2},
}
_EXPECTED_ANCHORS = {
    "chicago_river_phase1": {
        "road": {("terrain_draped", True): 329, ("elevated_profile", False): 49, ("subsurface_profile", False): 47},
        "building": {("terrain_rigid", True): 66, ("elevated_profile", False): 10},
        "hydrology": {("water_surface_from_dem", True): 8},
    },
    "eastern_plain_infantry_phase1": {
        "road": {("terrain_draped", True): 4, ("elevated_profile", False): 1},
        "building": {("terrain_rigid", True): 4},
        "hydrology": {("water_surface_from_dem", True): 2},
    },
}
_EXPECTED_CLASSES = {
    "chicago_river_phase1": {"0": 90, "10": 4071, "30": 921, "50": 70466, "60": 9143, "80": 26197},
    "eastern_plain_infantry_phase1": {"10": 268991, "30": 1160542, "40": 772775, "50": 6676, "60": 1125, "80": 82086},
}


def _assert_original_coordinate_metrics(actual, historical):
    assert actual.keys() == historical.keys()
    for kind, expected in historical.items():
        summary = actual[kind]
        assert summary.keys() == expected.keys()
        for key, original in expected.items():
            value = summary[key]
            assert type(value) is type(original)
            if key == "nearest_1m_grid_rmse_m":
                # NumPy hypot/sqrt/reductions differ by an ulp across Windows
                # and Linux (observed 0.3914178015066829 vs .39141780150668287).
                # Only this recomputed summary permits rounding noise: 1e-14
                # relative / 1e-15 m absolute, far below the 0.1 m precision
                # assertion. Counts, keys, ratios, original bytes and static
                # scene deterministic/equivalence checks all remain exact.
                assert math.isfinite(value) and math.isfinite(original)
                assert value == pytest.approx(original, rel=1e-14, abs=1e-15)
            else:
                assert value == original


@pytest.fixture(scope="module", params=_NAMES)
def original(request):
    evidence = verify_frozen_population(request.param)
    return evidence, load_frozen_reference_inputs(request.param)


def test_original_descriptor_artifact_and_source_join_has_all_independent_pins(original):
    evidence, source = original
    bundle = source["bundle"]
    request = evidence.json("request.json")
    provenance = evidence.json("expected/provenance.json")
    assert len(bundle["artifacts"]) == 6
    assert request["expected"]["bundle_manifest_sha256"] == evidence.snapshots["expected/bundle.json"].sha256
    assert bundle["generator"] == request["generator"] == _GENERATOR
    assert bundle["lineage"] == provenance["lineage"] == _LINEAGE
    assert provenance["exporter_patch_sha256"] == _HISTORICAL_PATCH_SHA256
    assert provenance["generator"] == {key: _GENERATOR[key] for key in ("id", "version", "upstream_revision")}
    source_input = request["source_input"]
    assert (source_input["sha256"], source_input["byte_length"]) == FROZEN_FILE_PINS[evidence.name][source_input["path"]]
    assert provenance["source_inputs"][0]["sha256"] == source_input["sha256"]
    assert provenance["source_inputs"][0]["byte_length"] == source_input["byte_length"]
    assert provenance["source_inputs"][0]["provider"] == "openstreetmap"
    for artifact in bundle["artifacts"]:
        relative = "expected/" + artifact["path"]
        assert (artifact["sha256"], artifact["byte_length"]) == FROZEN_FILE_PINS[evidence.name][relative]
        assert artifact["metadata"]["lineage"]["representation"] == "continuous_metric_2_5d"
    assert bundle["coordinate_frame"] == "local_enu_m"
    assert provenance["coordinate_system"]["coordinate_frame"] == "local_enu_m"
    assert provenance["coordinate_system"]["axis_mapping"] == {"x": "east", "y": "north"}
    assert bundle["request"]["scale"] == 1.0
    assert bundle["request"]["rotation_deg"] == 0.0
    assert bundle["request"]["overture"] is False
    assert bundle["request"]["source_input_sha256"] == source_input["sha256"]
    assert request["required_actual_sources"] == {
        "elevation_provider": "usgs_3dep", "landcover_provider": "ESA WorldCover 2021 v200",
    }


def test_original_feature_counts_components_and_vertical_placement_facts(original):
    evidence, source = original
    vectors = source["vectors"]
    counts = {kind: len(value["features"]) for kind, value in vectors.items()}
    assert counts == _EXPECTED_COUNTS[evidence.name]
    assert sum(counts.values()) + 2 == (511 if evidence.name == _NAMES[0] else 13)
    request = evidence.json("request.json")
    assert request["expected"]["feature_counts"] == {
        "buildings": counts["building"], "roads": counts["road"], "hydrology": counts["hydrology"],
    }
    anchors = {
        kind: Counter((f["attributes"]["vertical_anchor_mode"], f["attributes"]["vertical_placement_resolved"])
                      for f in value["features"])
        for kind, value in vectors.items()
    }
    assert anchors == _EXPECTED_ANCHORS[evidence.name]
    assert sum(count for entries in anchors.values() for (_, resolved), count in entries.items() if resolved) == (
        403 if evidence.name == _NAMES[0] else 10
    )
    assert sum(count for entries in anchors.values() for (_, resolved), count in entries.items() if not resolved) == (
        106 if evidence.name == _NAMES[0] else 1
    )
    # Former component counts now attach to their original independent facts,
    # not a new EnvironmentManifest built by another importer.
    assert sum(f["attributes"]["surface_class"] != "unspecified" for f in vectors["road"]["features"]) == (
        213 if evidence.name == _NAMES[0] else 3
    )
    building_ids = [f["provenance"]["source_feature_id"] for f in vectors["building"]["features"]
                    if f["provenance"]["source_feature_type"] == "way"]
    assert len(building_ids) == len(set(building_ids))
    assert Counter(f["attributes"]["height_semantics"] for f in vectors["building"]["features"]) == (
        {"physical_vertical_extent_m": 66, "physical_roof_thickness_m": 10}
        if evidence.name == _NAMES[0] else {"physical_vertical_extent_m": 4}
    )
    for kind, document in vectors.items():
        assert document["feature_class"] == kind
        assert document["coordinate_frame"] == "local_enu_m"
        for feature in document["features"]:
            assert feature["provenance"]["source_provider"] == "openstreetmap"
            assert feature["lineage"]["geometry_source_stage"] == "projected_from_wgs84_f64"
            assert feature["lineage"]["block_projection_applied"] is False
            for measurement in feature["lineage"]["measurements"].values():
                assert measurement["derived_from_block_count"] is False
                assert measurement["derived_from_block_range"] is False
            if kind == "building":
                assert feature["attributes"]["height_m"] > 0


def test_original_grids_precision_provider_units_and_landcover_are_unchanged(original):
    evidence, source = original
    shape, origin, step = FROZEN_GRIDS[evidence.name]
    artifacts = {entry["kind"]: entry for entry in source["bundle"]["artifacts"] if entry["kind"] != "vector_features"}
    elevation = artifacts["elevation_raster"]
    metadata = elevation["metadata"]
    assert elevation["dtype"] == "float32_le"
    assert tuple(elevation["shape"]) == shape == source["elevation"].shape
    assert tuple(metadata["origin_xy_m"]) == origin
    assert tuple(metadata["step_xy_m"]) == step
    assert metadata["units"] == "m"
    assert metadata["grid_registration"] == "point"
    assert metadata["source_provider"] == "usgs_3dep"
    assert metadata["contributing_sources"] == {"usgs_3dep": 2 if evidence.name == _NAMES[0] else 25}
    assert metadata["missing_source_units"] == 0
    assert metadata["vertical_datum"] == "source_provider_native_unspecified"
    assert metadata["minecraft_scaling_applied"] is False
    assert metadata["processing_stage"] == "postprocess_meters_pre_minecraft_scale"
    assert metadata["lineage"]["minecraft_y_transform_applied"] is False
    assert metadata["lineage"]["minecraft_y_roundtrip"] is False
    assert np.isfinite(source["elevation"]).all()
    minimum, maximum = (
        (175.592529296875, 184.5631103515625) if evidence.name == _NAMES[0]
        else (443.9601135253906, 453.78753662109375)
    )
    assert float(source["elevation"].min()) == minimum
    assert float(source["elevation"].max()) == maximum
    landcover = artifacts["landcover_raster"]
    assert landcover["dtype"] == "uint8"
    assert landcover["metadata"]["classification_scheme"] == "ESA_WorldCover_2021_v200"
    assert landcover["metadata"]["class_legend"] == FROZEN_CLASS_LEGEND
    assert landcover["metadata"]["source_native_resolution_m"] == 10.0
    assert _landcover_metrics(source["landcover"])["class_counts"] == _EXPECTED_CLASSES[evidence.name]
    if evidence.name == _NAMES[0]:
        extent = source["bundle"]["region_extent"]
        assert math.isclose(extent["max_x"] - extent["min_x"], 331.1168754437471)
        assert math.isclose(extent["max_y"] - extent["min_y"], 333.58478003334514)
        for document in source["vectors"].values():
            metrics = _coordinate_metrics(document)
            assert metrics["integer_x_ratio"] < 0.05
            assert metrics["integer_y_ratio"] < 0.05
            assert metrics["nearest_1m_grid_rmse_m"] > 0.1


def test_original_static_math_is_deterministic_and_preserves_distinct_held_counts(original):
    evidence, source = original
    args = {key: source[key] for key in (
        "bundle", "elevation", "elevation_x", "elevation_y", "elevation_artifact", "vectors", "vector_artifacts",
    )}
    scene = derive_static_scene_geometry(**args)
    assert scene == derive_static_scene_geometry(**args)
    assert scene["release"]["runtime_authority"] is False
    assert scene["release"]["runtime_consumers_enabled"] == []
    if evidence.name == _NAMES[0]:
        assert scene["summary"] == {
            "total": 509, "resolved": 446, "held": 63,
            "by_feature_class": {
                "building": {"total": 76, "resolved": 66, "held": 10},
                "road": {"total": 425, "resolved": 372, "held": 53},
                "hydrology": {"total": 8, "resolved": 8, "held": 0},
            },
        }
        assert Counter(item["hold_reason"] for item in scene["objects"] if item["status"] == "held") == {
            "vertical_placement_unresolved": 10, "subsurface_profile_unresolved": 47, "elevated_profile_unresolved": 6,
        }
    else:
        assert scene == evidence.json("preview/static_scene_geometry.json")
        metrics = evidence.json("preview/continuous_field_metrics.json")
        assert metrics["dem"] == _elevation_metrics(source["elevation"])
        assert metrics["landcover"] == _landcover_metrics(source["landcover"])
        _assert_original_coordinate_metrics(
            {kind: _coordinate_metrics(value) for kind, value in source["vectors"].items()},
            metrics["coordinate_metrics"],
        )
        assert metrics["lineage_flags"] == {**_LINEAGE, "accepted": True}
        assert metrics["static_scene"]["summary"] == scene["summary"]
    for item in scene["objects"]:
        feature = next(f for f in source["vectors"][item["feature_class"]]["features"] if f["feature_id"] == item["source_feature_id"])
        assert item["source_geometry_xy"] == feature["geometry"]
        if item["status"] == "held":
            assert item["static_geometry"] is None


@pytest.mark.parametrize("rmse", [0.3914178015066829, 0.39141780150668287])
def test_original_coordinate_metric_comparison_accepts_observed_platform_roundoff(rmse):
    evidence = verify_frozen_population("eastern_plain_infantry_phase1")
    historical = evidence.json("preview/continuous_field_metrics.json")["coordinate_metrics"]
    actual = {kind: dict(summary) for kind, summary in historical.items()}
    actual["hydrology"]["nearest_1m_grid_rmse_m"] = rmse
    _assert_original_coordinate_metrics(actual, historical)


@pytest.mark.parametrize(("key", "value"), [
    ("feature_count", 3),
    ("feature_count", 2.0),
    ("path_count", 3),
    ("vertex_count", 11),
    ("integer_x_ratio", 0.5000000000000001),
    ("unexpected_summary_field", 0),
    ("nearest_1m_grid_rmse_m", 0.3914178016066829),
    ("nearest_1m_grid_rmse_m", float("nan")),
    ("nearest_1m_grid_rmse_m", float("inf")),
])
def test_original_coordinate_metric_comparison_rejects_changed_summary_facts(key, value):
    evidence = verify_frozen_population("eastern_plain_infantry_phase1")
    historical = evidence.json("preview/continuous_field_metrics.json")["coordinate_metrics"]
    actual = {kind: dict(summary) for kind, summary in historical.items()}
    actual["hydrology"][key] = value
    with pytest.raises(AssertionError):
        _assert_original_coordinate_metrics(actual, historical)


def test_original_provenance_releases_no_capability_or_runtime_authority(original):
    evidence, source = original
    assert source["bundle"]["capability_claims"] == []
    assert source["bundle"]["no_held_capability_release"] is True
    assert evidence.json("expected/provenance.json")["capability_boundary"] == {
        "static_environment_data_only": True, "no_held_capability_release": True, "no_runtime_setup_release": True,
    }
    if evidence.name == _NAMES[0]:
        rights = evidence.json("source_manifest.json")["artifact_rights_boundary"]
        assert rights == {"bundle_has_mixed_source_rights": True, "repository_apache_license_relicenses_fixture_data": False,
                          "source_licenses_apply_per_artifact": True}


def test_eastern_owner_literal_mirror_preserves_every_original_metadata_and_vector_field():
    from python.scenario.environment_substrate import _eastern_plain_fixture_data as owner

    evidence = verify_frozen_population("eastern_plain_infantry_phase1")
    source = load_frozen_reference_inputs(evidence.name)
    assert owner.FIXED_FILES == {path: (size, digest) for path, (digest, size) in FROZEN_FILE_PINS[evidence.name].items()}
    shape, origin, step = FROZEN_GRIDS[evidence.name]
    assert owner.SHAPE == shape
    assert owner.ORIGIN_XY_M == origin
    assert owner.STEP_XY_M == step
    descriptor = source["bundle"]
    artifacts = {entry["artifact_id"]: entry for entry in descriptor["artifacts"]}
    assert owner.ELEVATION_METADATA == artifacts["artifact:elevation"]["metadata"]
    assert owner.LANDCOVER_METADATA == artifacts["artifact:landcover"]["metadata"]
    for key, value in owner.SOURCE_IDENTITY.items():
        assert value == descriptor[key]
    assert owner.TILE_ID == descriptor["tile_scheme"]["tile_id"]
    for kind, relative in FROZEN_VECTOR_FILES.items():
        features = evidence.json(relative)["features"]
        assert len(owner.VECTOR_FEATURES[kind]) == len(features)
        for row, feature in zip(owner.VECTOR_FEATURES[kind], features):
            feature_id, points, width, polygon, attributes = row
            assert feature_id == feature["feature_id"]
            expected = feature["geometry"]["coordinates"]
            assert polygon == (feature["geometry"]["type"] == "Polygon")
            assert points == tuple(tuple(point) for point in (expected[0] if polygon else expected))
            assert attributes == feature["attributes"]
            assert width == feature["attributes"].get("width_m", 0.0)
