"""Actual native effective-elevation owner: historical values are not grants."""

from __future__ import annotations

import math

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402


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
