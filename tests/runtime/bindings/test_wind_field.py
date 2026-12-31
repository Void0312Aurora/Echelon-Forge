"""The actual analytic wind owner is distinct from terrain and Policy authority."""

from __future__ import annotations

import gc
import math

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402


def _parameters(speed=20.0, direction=270.0, shear=2.0):
    result = ef_py.WindFieldParameters()
    result.speed_mps = speed
    result.direction_from_deg = direction
    result.shear_mps_per_km = shear
    return result


def test_actual_wind_has_independent_source_and_final_publisher():
    runtime = ef_py.RuntimeFacade(2)
    other = ef_py.RuntimeFacade(2)
    before = runtime.read_wind_field(0, 1000.0)
    sibling = runtime.read_wind_field(1, 1000.0)
    terrain = runtime.read_terrain_elevation(0, 0.0, 0.0)
    assert before.source.state_id == "environment.atmosphere.wind"
    assert before.source.kind == ef_py.StateKind.Field
    assert before.wind_to_mps == pytest.approx((14.0, 0.0, 0.0))
    assert not before.source.same_state_instance(sibling.source)
    assert not other.wind_field_readout_is_current(before)
    writer = runtime.bind_wind_field_writer("scenario.wind", before)
    assert writer.writer_id == "scenario.wind"
    assert writer.world_index == 0
    with pytest.raises(RuntimeError, match="already has"):
        runtime.bind_wind_field_writer("overlap", before)
    assert other.commit_wind_field(_parameters(), writer) == ef_py.WindFieldAdmission.SourceNotCurrent
    assert runtime.commit_wind_field(_parameters(), writer) == ef_py.WindFieldAdmission.Admitted
    current = runtime.read_wind_field(0, 1000.0)
    assert current.wind_to_mps == pytest.approx((22.0, 0.0, 0.0))
    assert before.source.same_state_instance(current.source)
    assert not before.source.same_logical_revision(current.source)
    assert not runtime.wind_field_readout_is_current(before)
    assert runtime.wind_field_readout_is_current(sibling)
    assert runtime.terrain_elevation_readout_is_current(terrain)
    assert runtime.commit_wind_field(_parameters(), writer) == ef_py.WindFieldAdmission.SourceNotCurrent
    runtime.step_batch()
    assert runtime.wind_field_readout_is_current(current)


@pytest.mark.parametrize("field", ["speed_mps", "direction_from_deg", "shear_mps_per_km"])
@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_invalid_wind_preserves_source_and_reservation(field, value):
    runtime = ef_py.RuntimeFacade(1)
    before = runtime.read_wind_field(0, 0.0)
    writer = runtime.bind_wind_field_writer("candidate", before)
    candidate = _parameters()
    setattr(candidate, field, value)
    assert runtime.commit_wind_field(candidate, writer) == ef_py.WindFieldAdmission.InvalidParameters
    assert runtime.wind_field_readout_is_current(before)
    assert runtime.commit_wind_field(_parameters(), writer) == ef_py.WindFieldAdmission.Admitted


def test_dropped_writer_releases_scope_but_reset_and_resize_retire_it():
    runtime = ef_py.RuntimeFacade(2)
    before = runtime.read_wind_field(0, 0.0)
    writer = runtime.bind_wind_field_writer("temporary", before)
    del writer
    gc.collect()
    writer = runtime.bind_wind_field_writer("replacement", before)
    runtime.reset_batch()
    assert not runtime.wind_field_readout_is_current(before)
    assert runtime.commit_wind_field(_parameters(), writer) == ef_py.WindFieldAdmission.SourceNotCurrent
    removed = runtime.read_wind_field(1, 0.0)
    writer = runtime.bind_wind_field_writer("removed", removed)
    runtime.resize(1)
    assert runtime.commit_wind_field(_parameters(), writer) == ef_py.WindFieldAdmission.SourceNotCurrent
    runtime.resize(2)
    assert not runtime.wind_field_readout_is_current(removed)
    with pytest.raises(ValueError, match="not current"):
        runtime.bind_wind_field_writer("stale", removed)


def test_owner_receipts_are_immutable_and_finite_altitude_is_required():
    runtime = ef_py.RuntimeFacade(1)
    reading = runtime.read_wind_field(0, -20.0)
    assert reading.wind_to_mps == pytest.approx((10.0, 0.0, 0.0))
    for value in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="finite altitude"):
            runtime.read_wind_field(0, value)
    for cls in (ef_py.WindFieldReadout, ef_py.WindFieldWriter):
        with pytest.raises(TypeError):
            cls()
    with pytest.raises(AttributeError):
        reading.altitude_m = 100.0


@pytest.mark.parametrize("layout", [False, True])
@pytest.mark.parametrize("changed", [False, True])
def test_rebuild_retires_only_replaced_wind_scopes(layout, changed):
    runtime = ef_py.RuntimeFacade(2)
    runtime.apply_world_setup_batch([42, 43], [], [], [], [], [0.2])
    before = runtime.read_wind_field(0, 0.0)
    peer = runtime.read_wind_field(1, 0.0)
    writer = runtime.bind_wind_field_writer("previous", before)
    other = runtime.bind_wind_field_writer("peer", peer)
    if layout:
        request = ef_py.RuntimeWorldLayoutRequest()
        request.seed, request.time_steps = 99, [0.1]
        if changed:
            request.wind_speed_mps, request.wind_dir_from_deg = 17.0, 270.0
            request.anchor_latitude_deg, request.anchor_longitude_deg = 32.0, 115.0
        runtime.apply_world_layout(request)
    else:
        wind = ef_py.WorldWindAssignment()
        wind.speed_mps, wind.dir_from_deg = 17.0, 270.0
        frame = ef_py.WorldGeodeticAnchorAssignment()
        frame.latitude_deg, frame.longitude_deg = 32.0, 115.0
        runtime.apply_world_setup_batch(
            [99], [], [wind] if changed else [], [], [], [0.1], [], [frame] if changed else [],
        )
    assert runtime.batch_failure_status().healthy
    assert runtime.world_time_step(0) == 0.1
    assert runtime.world_time_step(1) == (0.2 if layout else 0.1)
    assert not runtime.wind_field_readout_is_current(before)
    assert runtime.wind_field_readout_is_current(peer) == layout
    stale, admitted = ef_py.WindFieldAdmission.SourceNotCurrent, ef_py.WindFieldAdmission.Admitted
    assert runtime.commit_wind_field(_parameters(), writer) == stale
    current = runtime.read_wind_field(0, 0.0)
    assert not current.source.same_state_instance(before.source)
    assert current.wind_to_mps[0] == pytest.approx(17.0 if changed else 0.0)
    assert runtime.commit_wind_field(_parameters(), other) == (admitted if layout else stale)


def test_invalid_setup_and_layout_leave_both_writers_usable():
    runtime = ef_py.RuntimeFacade(2)
    readings = [runtime.read_wind_field(i, 0.0) for i in range(2)]
    writers = [runtime.bind_wind_field_writer("prior", row) for row in readings]
    steps = [runtime.world_time_step(i) for i in range(2)]
    invalid = ef_py.WorldWindAssignment()
    invalid.world_index, invalid.speed_mps = 1, math.nan
    with pytest.raises(ValueError):
        runtime.apply_world_setup_batch([99], [], [invalid], [], [], [0.1])
    request = ef_py.RuntimeWorldLayoutRequest()
    request.time_steps, request.anchor_latitude_deg = [0.1], 91.0
    with pytest.raises(ValueError):
        runtime.apply_world_layout(request)
    assert runtime.batch_failure_status().healthy
    assert [runtime.world_time_step(i) for i in range(2)] == steps
    assert all(runtime.wind_field_readout_is_current(row) for row in readings)
    for writer in writers:
        assert runtime.commit_wind_field(_parameters(), writer) == ef_py.WindFieldAdmission.Admitted


def test_layout_fault_after_time_step_change_still_quarantines_batch():
    runtime = ef_py.RuntimeFacade(1)
    writer = runtime.bind_wind_field_writer("prior", runtime.read_wind_field(0, 0.0))
    request = ef_py.RuntimeWorldLayoutRequest()
    request.time_steps, request.terrain_type = [0.1], "not-a-terrain"
    with pytest.raises(ValueError, match="Unknown terrain_type"):
        runtime.apply_world_layout(request)
    assert not runtime.batch_failure_status().healthy
    with pytest.raises(RuntimeError, match="failed-closed"):
        runtime.commit_wind_field(_parameters(), writer)
    runtime.reset_batch()
    assert runtime.commit_wind_field(_parameters(), writer) == ef_py.WindFieldAdmission.SourceNotCurrent
