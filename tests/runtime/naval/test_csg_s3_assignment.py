from __future__ import annotations

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path
from python.scenario.runtime.csg_s3_assignment import (
    HOSTILE_TRACK_CLASS,
    TacticalTrack,
    assign_target,
    rank_tracks,
)
from python.scenario.runtime.csg_s3_events import CsgS3EventLog


_DB_PATH = resolve_repo_path("examples", "config", "database")


def _load_ef_py():
    ensure_repo_imports()
    import ef_py

    return ef_py


def _track(
    track_id: int,
    entity_id: int,
    range_m: float,
    *,
    confidence: float = 0.8,
    classification: int = HOSTILE_TRACK_CLASS,
) -> TacticalTrack:
    return TacticalTrack(
        entity_id=entity_id,
        track_id=track_id,
        source_id=17,
        source=3,
        status=1,
        usability=2,
        quality=0.9,
        confidence=confidence,
        range_m=range_m,
        classification=classification,
        time_since_update_s=0.0,
    )


def _detection(ef_py, target_id: int, range_m: float, timestamp: float):
    detection = ef_py.Detection()
    detection.target_id = int(target_id)
    detection.range = float(range_m)
    detection.bearing = 0.0
    detection.elevation = 0.0
    detection.closing_speed = 250.0
    detection.signal_strength = 1.0
    detection.sensor_type = int(ef_py.SensorType.Radar)
    detection.local_sensor_hit = True
    detection.timestamp = float(timestamp)
    return detection


def test_naval_assignment_prefers_critical_band_and_is_order_independent() -> None:
    near = _track(20, 200, 2_000.0, confidence=0.6)
    far = _track(10, 100, 9_000.0, confidence=1.0)
    assert assign_target([far, near], shooter_id=17) == near
    assert assign_target([near, far], shooter_id=17) == near


def test_naval_assignment_tie_breaks_equal_tracks_by_source_identity() -> None:
    base = _track(20, 200, 2_000.0, confidence=0.9)
    source_a = TacticalTrack(**{**base.__dict__, "source_id": 11, "source": 3})
    source_b = TacticalTrack(**{**base.__dict__, "source_id": 22, "source": 3})
    assert rank_tracks([source_a, source_b]) == [source_a, source_b]
    assert rank_tracks([source_b, source_a]) == [source_a, source_b]

    log_fwd = CsgS3EventLog()
    log_rev = CsgS3EventLog()
    selected_fwd = assign_target([source_a, source_b], shooter_id=17, event_log=log_fwd)
    selected_rev = assign_target([source_b, source_a], shooter_id=17, event_log=log_rev)
    assert selected_fwd == source_a
    assert selected_rev == source_a
    assert log_fwd.events[0]["data"]["source_id"] == 11
    assert log_rev.events[0]["data"]["source_id"] == 11

    kind_a = TacticalTrack(**{**base.__dict__, "source_id": 11, "source": 2})
    kind_b = TacticalTrack(**{**base.__dict__, "source_id": 11, "source": 4})
    assert assign_target([kind_a, kind_b], shooter_id=17) == kind_a
    assert assign_target([kind_b, kind_a], shooter_id=17) == kind_a


def test_naval_assignment_rejects_non_tactical_tracks() -> None:
    stale = _track(1, 1, 1_000.0)
    stale = TacticalTrack(**{**stale.__dict__, "usability": 1})
    assert rank_tracks([stale]) == []


def test_naval_assignment_rejects_non_hostile_tracks() -> None:
    unknown = _track(1, 10, 1_000.0, classification=0)
    friendly = _track(2, 20, 1_000.0, classification=1)
    neutral = _track(3, 30, 1_000.0, classification=3)
    hostile = _track(4, 40, 2_000.0, classification=HOSTILE_TRACK_CLASS)
    assert rank_tracks([unknown, friendly, neutral]) == []
    assert assign_target([unknown, friendly, neutral, hostile], shooter_id=17) == hostile


def test_naval_assignment_emits_auditable_event() -> None:
    log = CsgS3EventLog()
    selected = assign_target([_track(3, 300, 8_000.0)], shooter_id=17, time_s=1.0, event_log=log)
    assert selected is not None
    row = log.events[0]
    assert row["event_type"] == "target_assigned"
    assert row["actor_id"] == 17
    assert row["target_id"] == 300
    assert row["data"]["track_id"] == 3


def test_native_shared_picture_has_two_remote_tactical_tracks_and_no_local_detections() -> None:
    ef_py = _load_ef_py()
    kernel = ef_py.SimulationKernel()
    kernel.reset(20261251)
    kernel.set_time_step(0.5)
    assert kernel.load_database(_DB_PATH)

    def spawn(side: object, x: float, y: float) -> int:
        return int(kernel.spawn_unit(
            side, "DDG-51_Flight_I_USS_Arleigh_Burke", x, y, 0.0,
            heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
        ))

    sensor = spawn(ef_py.Side.Blue, 0.0, 0.0)
    shooter_a = spawn(ef_py.Side.Blue, 30_000.0, 0.0)
    shooter_b = spawn(ef_py.Side.Blue, 32_000.0, 5_000.0)
    red_a = spawn(ef_py.Side.Red, -15_000.0, 55_000.0)
    red_b = spawn(ef_py.Side.Red, -20_000.0, 55_000.0)
    kernel.set_contact_list(red_a, [_detection(ef_py, sensor, 57_009.0, 0.0)])
    missile_a = int(kernel.fire_missile(red_a, sensor))
    kernel.set_contact_list(red_b, [_detection(ef_py, sensor, 58_524.0, 0.0)])
    missile_b = int(kernel.fire_missile(red_b, sensor))

    for index in range(4):
        contacts = [
            _detection(ef_py, missile_a, 10_000.0 - index * 100.0, index * 0.5),
            _detection(ef_py, missile_b, 10_500.0 - index * 100.0, index * 0.5),
        ]
        kernel.set_contact_list(sensor, contacts)
        kernel.step()

    for shooter in (shooter_a, shooter_b):
        remote = [
            track for track in kernel.get_track_debug_view(shooter)
            if int(track.entity_id) in {missile_a, missile_b}
        ]
        assert len(remote) == 2
        assert all(int(track.source) == 3 for track in remote)
        assert all(int(track.status) == 1 and int(track.usability) == 2 for track in remote)
        assert len(kernel.get_detections(shooter)) == 0


def test_native_mission_step_assigns_remote_track_and_releases_vls() -> None:
    ef_py = _load_ef_py()
    kernel = ef_py.SimulationKernel()
    kernel.reset(20261252)
    kernel.set_time_step(0.5)
    assert kernel.load_database(_DB_PATH)
    sensor = int(kernel.spawn_unit(
        ef_py.Side.Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 0.0, 0.0,
        heading=0.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    shooter = int(kernel.spawn_unit(
        ef_py.Side.Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", 30_000.0, 0.0, 0.0,
        heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    red = int(kernel.spawn_unit(
        ef_py.Side.Red, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 55_000.0, 0.0,
        heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    kernel.set_contact_list(red, [_detection(ef_py, sensor, 55_000.0, 0.0)])
    target = int(kernel.fire_missile(red, sensor))
    warmup_steps = 10
    for _ in range(warmup_steps):
        kernel.step()
    for index in range(4):
        kernel.set_contact_list(
            sensor,
            [_detection(ef_py, target, 10_000.0 - index * 100.0, (warmup_steps + index) * 0.5)],
        )
        kernel.step()

    mission = ef_py.MissionCommand()
    mission.active = True
    mission.command_code = 36
    mission.roe_state = 2
    mission.authorization_to_fire = True
    mission.engagement_authority_holder_id = shooter
    mission.engagement_authority_grantor_id = sensor
    mission.warfare_role_code = int(ef_py.NavalWarfareRole.AirDefenseCommander)
    mission.officer_in_tactical_command = sensor
    kernel.set_mission_command(shooter, mission)
    kernel.set_contact_list(shooter, [])
    before = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    kernel.step()
    after = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    assigned = kernel.get_mission_command(shooter)

    assert int(assigned.assigned_target_id) == target
    assert int(assigned.assigned_target_source_id) == shooter
    assert int(assigned.threat_state) in {1, 2, 3}
    assert after[1] == before[1] - 1.0
    assert any(bool(event.accepted) for event in kernel.export_recent_engagement_events().launch_events)
