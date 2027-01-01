"""Actual native effective-elevation owner: historical values are not grants."""

from __future__ import annotations

import math
from pathlib import Path
import shutil
import sys

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402


RESOURCE_ROOT = (Path(__file__).resolve().parents[2] / "scenario/fixtures/environment_substrate/"
                 "arnis_bundle_v1/eastern_plain_infantry_phase1")


def _resource_request(root=RESOURCE_ROOT):
    request = ef_py.TerrainResourceRequest()
    request.resource_id = "eastern_plain.metric_terrain"
    request.exact_version = "1"
    pin = ef_py.ResourceContentPin()
    pin.profile = "raw-file-sha256.v1"
    pin.digest = "eea7c8bcb37baa31ede236276b390fb01657c3cb8b1564e30467ac83d51f51e2"
    request.descriptor_pin = pin
    request.resource_root = str(root)
    request.horizontal_frame = "local_enu_m"
    request.vertical_datum = "source_provider_native_unspecified"
    request.elevation_unit = "metre"
    request.coverage_id = "tile:arnis-6e12f07f117f6972:r0000:c0000"
    return request


def test_ordinary_facade_admits_exact_resource_and_converts_without_logical_change():
    runtime = ef_py.RuntimeFacade(2)
    before = runtime.read_terrain_elevation(0, 0.0, 0.0)
    sibling = runtime.read_terrain_elevation(1, 0.0, 0.0)
    request = _resource_request()
    assert runtime.admit_terrain_resource(request, before) == ef_py.TerrainResourceAdmission.Admitted
    row = runtime.read_terrain_elevation(0, 0.0, 0.0)
    assert before.source.same_state_instance(row.source)
    assert not before.source.same_logical_revision(row.source)
    assert not runtime.terrain_elevation_readout_is_current(before)
    for layout in (ef_py.TerrainRasterLayout.ColumnMajor, ef_py.TerrainRasterLayout.RowMajor):
        assert runtime.set_terrain_raster_layout(0, layout)
        current = runtime.read_terrain_elevation(0, 0.0, 0.0)
        assert current.elevation_m == row.elevation_m
        assert row.source.same_logical_revision(current.source)
        assert not runtime.terrain_elevation_readout_is_current(row)
        assert runtime.terrain_elevation_readout_is_current(sibling)
    # A representation-stale precondition cannot publish even identical bytes.
    assert runtime.admit_terrain_resource(request, row) == ef_py.TerrainResourceAdmission.SourceNotCurrent
    assert runtime.admit_terrain_resource(request, current) == ef_py.TerrainResourceAdmission.Admitted
    replaced = runtime.read_terrain_elevation(0, 0.0, 0.0)
    assert not current.source.same_logical_revision(replaced.source)
    # Exact metric admission remains an ordinary owner operation; the selected
    # resource closure is exercised by the native state-transfer suite.
    assert runtime.terrain_elevation_readout_is_current(replaced)


@pytest.mark.parametrize("field,value", [
    ("resource_id", "another_population"), ("exact_version", "2"),
    ("horizontal_frame", "wgs84"), ("vertical_datum", "egm96"),
    ("elevation_unit", "foot"), ("coverage_id", "another_tile"),
])
def test_resource_selection_rejections_preserve_current_field(field, value):
    runtime = ef_py.RuntimeFacade(1)
    before = runtime.read_terrain_elevation(0, 0.0, 0.0)
    request = _resource_request()
    setattr(request, field, value)
    assert runtime.admit_terrain_resource(request, before) == ef_py.TerrainResourceAdmission.UnsupportedSelection
    assert runtime.terrain_elevation_readout_is_current(before)


@pytest.mark.parametrize("profile,digest", [
    ("canonical-json.v1", "eea7c8bcb37baa31ede236276b390fb01657c3cb8b1564e30467ac83d51f51e2"),
    ("raw-file-sha256.v1", "0" * 64),
])
def test_resource_pin_rejections_preserve_current_field(profile, digest):
    runtime = ef_py.RuntimeFacade(1)
    before = runtime.read_terrain_elevation(0, 0.0, 0.0)
    request = _resource_request()
    request.descriptor_pin.profile = profile
    request.descriptor_pin.digest = digest
    assert runtime.admit_terrain_resource(request, before) == ef_py.TerrainResourceAdmission.UnsupportedSelection
    assert runtime.terrain_elevation_readout_is_current(before)


@pytest.mark.parametrize("change", ["missing", "truncated", "corrupt", "redirected"])
def test_resource_bytes_fail_atomically_after_existing_publication(tmp_path, change):
    root = tmp_path / "resource"
    shutil.copytree(RESOURCE_ROOT, root)
    runtime = ef_py.RuntimeFacade(1)
    request = _resource_request(root)
    assert runtime.admit_terrain_resource(
        request, runtime.read_terrain_elevation(0, 0.0, 0.0),
    ) == ef_py.TerrainResourceAdmission.Admitted
    before = runtime.read_terrain_elevation(0, 0.0, 0.0)
    raster = root / "expected/rasters/elevation.f32le"
    if change == "missing":
        raster.unlink()
    elif change == "truncated":
        with raster.open("r+b") as stream:
            stream.truncate(100)
    elif change == "corrupt":
        with raster.open("r+b") as stream:
            stream.write(b"bad!")
    else:
        if sys.platform == "win32":
            pytest.skip("file symlinks require an explicit Windows host privilege")
        raster.unlink()
        raster.symlink_to(RESOURCE_ROOT / "expected/rasters/elevation.f32le")
    assert runtime.admit_terrain_resource(request, before) == ef_py.TerrainResourceAdmission.ResourceRejected
    assert runtime.terrain_elevation_readout_is_current(before)
    assert runtime.read_terrain_elevation(0, 0.0, 0.0).elevation_m == before.elevation_m


def test_resource_precondition_rejects_foreign_reset_and_removed_worlds():
    runtime = ef_py.RuntimeFacade(2)
    before = runtime.read_terrain_elevation(1, 0.0, 0.0)
    foreign = ef_py.RuntimeFacade(2)
    request = _resource_request()
    assert foreign.admit_terrain_resource(request, before) == ef_py.TerrainResourceAdmission.SourceNotCurrent
    runtime.reset_batch()
    assert runtime.admit_terrain_resource(request, before) == ef_py.TerrainResourceAdmission.SourceNotCurrent
    reset = runtime.read_terrain_elevation(1, 0.0, 0.0)
    runtime.resize(1)
    assert runtime.admit_terrain_resource(request, reset) == ef_py.TerrainResourceAdmission.SourceNotCurrent
    runtime.resize(2)
    assert runtime.admit_terrain_resource(request, reset) == ef_py.TerrainResourceAdmission.SourceNotCurrent


def test_native_field_source_is_scoped_and_survives_unrelated_steps() -> None:
    runtime = ef_py.RuntimeFacade(2)
    first = runtime.read_terrain_elevation(0, 25_000.0, 25_000.0)
    other = runtime.read_terrain_elevation(1, 25_000.0, 25_000.0)
    assert first.source.kind == ef_py.StateKind.Field
    assert first.source.state_id == other.source.state_id == "environment.terrain.elevation"
    assert first.elevation_m == other.elevation_m == 2000.0
    assert not first.source.same_state_instance(other.source)
    assert runtime.terrain_elevation_readout_is_current(first)
    runtime.step_batch()
    assert runtime.terrain_elevation_readout_is_current(first)
    fresh = runtime.read_terrain_elevation(0, 25_000.0, 25_000.0)
    assert first.source.same_current_source(fresh.source)
    assert not runtime.set_terrain_raster_layout(0, ef_py.TerrainRasterLayout.ColumnMajor)
    assert runtime.terrain_elevation_readout_is_current(first)

    foreign = ef_py.RuntimeFacade(2)
    assert not foreign.terrain_elevation_readout_is_current(first)
    runtime.reset_batch()
    reset = runtime.read_terrain_elevation(0, 25_000.0, 25_000.0)
    assert first.source.state_id == reset.source.state_id
    assert not first.source.same_state_instance(reset.source)
    assert not runtime.terrain_elevation_readout_is_current(first)
    assert first.elevation_m == 2000.0
    runtime.resize(0)
    assert not runtime.terrain_elevation_readout_is_current(reset)


@pytest.mark.parametrize("x,y", [(math.nan, 0.0), (0.0, math.inf), (-math.inf, 0.0)])
def test_native_field_source_rejects_nonfinite_inputs(x: float, y: float) -> None:
    runtime = ef_py.RuntimeFacade(1)
    with pytest.raises(ValueError, match="finite coordinates"):
        runtime.read_terrain_elevation(0, x, y)


def test_native_field_readout_and_source_are_read_only_and_not_constructible() -> None:
    runtime = ef_py.RuntimeFacade(1)
    reading = runtime.read_terrain_elevation(0, 0.0, 0.0)
    with pytest.raises(TypeError):
        ef_py.TerrainElevationReadout()
    with pytest.raises(TypeError):
        ef_py.StateSourceReference()
    with pytest.raises(AttributeError):
        reading.elevation_m = -100.0
    with pytest.raises(AttributeError):
        reading.source.logical_revision = 100


@pytest.mark.parametrize("profile,elevation", [("flat", 0.0), ("legacy", 2000.0)])
def test_ordinary_facade_setup_admits_analytic_field_not_metric_raster(profile, elevation):
    runtime = ef_py.RuntimeFacade(2)
    before = runtime.read_terrain_elevation(0, 25_000.0, 25_000.0)
    sibling = runtime.read_terrain_elevation(1, 25_000.0, 25_000.0)
    request = ef_py.RuntimeWorldLayoutRequest()
    request.world_index = 0
    request.seed = 31
    request.terrain_type = profile
    runtime.apply_world_layout(request)
    current = runtime.read_terrain_elevation(0, 25_000.0, 25_000.0)
    assert current.elevation_m == elevation
    assert not runtime.terrain_elevation_readout_is_current(before)
    assert not before.source.same_state_instance(current.source)
    assert runtime.terrain_elevation_readout_is_current(sibling)
    # Public layout selection is not a raster importer. The owner keeps the
    # admitted analytic Field, including its current source facts, on failure.
    for layout in (ef_py.TerrainRasterLayout.RowMajor, ef_py.TerrainRasterLayout.ColumnMajor):
        assert not runtime.set_terrain_raster_layout(0, layout)
        after = runtime.read_terrain_elevation(0, 25_000.0, 25_000.0)
        assert current.source.same_current_source(after.source)
        assert after.elevation_m == elevation
    runtime.step_batch()
    assert runtime.terrain_elevation_readout_is_current(current)
    assert runtime.terrain_elevation_readout_is_current(sibling)


@pytest.mark.parametrize("layout", [True, False], ids=["layout", "batch"])
@pytest.mark.parametrize("profile", ["flat", "legacy"])
@pytest.mark.parametrize("held", [False, True], ids=["raster", "overlay"])
def test_analytic_setup_matches_fresh_world_after_metric_admission(layout, profile, held):
    from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen

    def setup(runtime, dt):
        if layout:
            one = ef_py.RuntimeWorldLayoutRequest()
            one.seed, one.terrain_type, one.time_steps = 17, profile, [dt]
            runtime.apply_world_layout(one)
        else:
            row = ef_py.WorldTerrainAssignment()
            row.terrain_type = profile
            runtime.apply_world_setup_batch([17], [row], [], [], [], [dt])

    fresh, reused = ef_py.RuntimeFacade(2), ef_py.RuntimeFacade(2)
    request = _resource_request()
    if held:
        pin = ef_py.ResourceContentPin()
        pin.profile, pin.digest = "raw-file-sha256.v1", frozen.FIXED_FILES["field_overlay.json"][1]
        request.field_overlay_pin = pin
    area = ef_py.TerrainCellBounds(100, 100, 101, 101)
    for index in range(2):
        previous = reused.read_terrain_elevation(index, 0, 0)
        assert reused.admit_terrain_resource(request, previous) == ef_py.TerrainResourceAdmission.Admitted
    assert reused.read_terrain_elevation_region(0, area) is not None
    reused.reset_batch()
    prior = reused.read_terrain_elevation_region(0, area)
    peer = reused.read_terrain_elevation_region(1, area)
    assert prior is not None and peer is not None
    with pytest.raises(ValueError):
        setup(reused, -1.0)
    assert reused.batch_failure_status().healthy
    assert reused.terrain_elevation_region_is_current(prior)
    assert reused.terrain_elevation_region_is_current(peer)

    setup(fresh, 0.1)
    setup(reused, 0.1)
    grid = prior.semantics
    x, y = grid.origin_x_m + 100 * grid.step_x_m, grid.origin_y_m + 100 * grid.step_y_m
    actual = reused.read_terrain_elevation(0, x, y)
    expected = fresh.read_terrain_elevation(0, x, y)
    assert actual.elevation_m == expected.elevation_m
    assert actual.source.representation_id == expected.source.representation_id
    assert not reused.terrain_elevation_region_is_current(prior)
    assert reused.read_terrain_elevation_region(0, area) is None
    assert not reused.set_terrain_raster_layout(0, ef_py.TerrainRasterLayout.ColumnMajor)
    assert reused.terrain_elevation_region_is_current(peer) == layout
    assert (reused.read_terrain_elevation_region(1, area) is not None) == layout
    assert reused.fork_native_branch(0, "a" * 64, 1) is not None


def test_measured_cell_regions_refine_and_correspond_only_in_their_actual_world():
    from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen

    facade = ef_py.RuntimeFacade(2)
    bounds = ef_py.TerrainCellBounds
    relation = ef_py.TerrainRegionRelation
    area = bounds(0, 0, 100, 100)
    assert facade.read_terrain_elevation_region(0, area) is None
    assert facade.read_terrain_elevation(0, 25000, 25000).elevation_m == 2000
    for index in range(2):
        result = facade.admit_terrain_resource(_resource_request(), facade.read_terrain_elevation(index, 0, 0))
        assert result == ef_py.TerrainResourceAdmission.Admitted
    left = facade.read_terrain_elevation_region(0, area)
    other = facade.read_terrain_elevation_region(1, area)
    assert left.world_index == 0 and other.world_index == 1
    assert left.relation_to(other) == relation.Incompatible
    assert left.source.same_current_source(facade.read_terrain_elevation(0, 0, 0).source)
    grid = left.semantics
    assert grid.descriptor_sha256 == _resource_request().descriptor_pin.digest
    assert (grid.rows, grid.columns) == frozen.SHAPE
    assert (grid.step_x_m, grid.step_y_m) == frozen.STEP_XY_M
    assert grid.vertical_datum == frozen.ELEVATION_METADATA["vertical_datum"]
    assert grid.tile_id == frozen.TILE_ID and grid.elevation_source == frozen.ELEVATION_METADATA["source_provider"]
    for invalid in (bounds(-1, 0, 1, 1), bounds(0, 0, 0, 10), bounds(1, 1, grid.columns + 1, 5)):
        assert facade.read_terrain_elevation_region(0, invalid) is None
    assert facade.refine_terrain_elevation_region(left, area) is None
    right = facade.read_terrain_elevation_region(0, bounds(50, 50, 150, 150))
    assert right.relation_to(left) == left.relation_to(right) == relation.Overlap
    child = facade.refine_terrain_elevation_region(right, bounds(50, 50, 100, 100))
    assert child.relation_to(left) == child.relation_to(right) == relation.StrictRefinement
    assert facade.refine_terrain_elevation_region(child, area) is None
    point = facade.refine_terrain_elevation_region(child, bounds(50, 50, 51, 51))
    scalar = facade.read_terrain_elevation(0, grid.origin_x_m + 50 * grid.step_x_m, grid.origin_y_m + 50 * grid.step_y_m)
    assert child.minimum_m <= point.minimum_m == scalar.elevation_m == point.maximum_m <= child.maximum_m
    with pytest.raises(AttributeError):
        point.minimum_m = 1000
    with pytest.raises(TypeError):
        ef_py.TerrainElevationRegion()
    with pytest.raises(TypeError):
        facade.admit_terrain_resource(_resource_request(), point)
    foreign = ef_py.RuntimeFacade(1)
    assert not foreign.terrain_elevation_region_is_current(left)
    assert foreign.correspond_terrain_elevation_region(left) is None
    assert facade.set_terrain_raster_layout(0, ef_py.TerrainRasterLayout.ColumnMajor)
    assert facade.terrain_elevation_region_is_current(other)
    assert not facade.terrain_elevation_region_is_current(left)
    assert facade.refine_terrain_elevation_region(left, child.bounds) is None
    mapped = facade.correspond_terrain_elevation_region(left)
    assert mapped.same_logical_region(left) and mapped.relation_to(left) == relation.Incompatible
    assert facade.terrain_elevation_region_is_current(mapped)
    result = facade.admit_terrain_resource(_resource_request(), facade.read_terrain_elevation(0, 0, 0))
    assert result == ef_py.TerrainResourceAdmission.Admitted
    assert facade.correspond_terrain_elevation_region(mapped) is None
    facade.reset_batch()
    assert not facade.terrain_elevation_region_is_current(other)
    assert facade.correspond_terrain_elevation_region(other) is None
    facade.resize(0)
    assert facade.refine_terrain_elevation_region(other, child.bounds) is None
