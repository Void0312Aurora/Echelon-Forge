"""Admission of maintained whole-command lists with a live station reservation."""

from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402


def test_station_conflicts_preserve_commands_and_the_accepted_writer():
    runtime = ef_py.RuntimeFacade(2)
    runtime.set_worker_threads(2)
    assert runtime.load_database(str(Path(__file__).resolve().parents[3] / "examples/config/database"))
    spawns = []
    for i, world in enumerate((0, 0, 1)):
        ship = ef_py.WorldSpawnRequest()
        ship.type_name = "DDG-51_Flight_I_USS_Arleigh_Burke"
        ship.world_index, ship.entity_name = world, f"Ship{i}"
        ship.x, ship.vy = 200.0 * i, 8.0
        spawns.append(ship)
    ids = runtime.apply_world_setup_batch([42, 43], [], [], [], spawns)
    refs, links = [], []
    for ship, entity in zip(spawns, ids, strict=True):
        ref = ef_py.WorldEntityRef()
        ref.world_index, ref.entity_id = ship.world_index, entity
        link = ef_py.WorldCommandLinkAssignment()
        link.world_index, link.entity_id = ref.world_index, entity
        link.latency_s, link.drop_probability = 0.0, 0.0
        refs.append(ref)
        links.append(link)
    runtime.set_command_links_batch(links)

    def order(i, speed):
        cmd = ef_py.MissionCommand()
        cmd.active, cmd.command_code, cmd.cmd_speed_mps = True, 2, speed
        row = ef_py.WorldMissionCommandMaintainedAssignment()
        row.world_index, row.entity_id = refs[i].world_index, ids[i]
        row.mission_command = ef_py.mission_command_maintained_batch_contract(cmd)
        return row

    runtime.set_mission_commands_maintained_batch([order(i, 8) for i in range(3)])
    views = [runtime.read_station_relations(r.world_index, [r.entity_id]) for r in refs]
    writer = runtime.bind_station_relation_writer("formation", views[0])
    for prefix in ([], [order(1, 13)], [order(2, 14)]):
        with pytest.raises(RuntimeError, match="exclusive relation writer"):
            runtime.set_mission_commands_maintained_batch([*prefix, order(0, 12)])
        assert runtime.batch_failure_status().healthy
        assert all(runtime.station_relations_are_current(v) for v in views)
        commands = runtime.get_mission_commands_maintained_batch(refs)
        assert [c.shared_core.cmd_speed_mps for c in commands] == [8, 8, 8]
    update = ef_py.StationRelationUpdate()
    update.entity_id, update.reference_entity_id = ids[0], ids[1]
    update.station_radius_m, update.station_bearing_deg = 150.0, 90.0
    runtime.commit_station_relations(writer, [update])
    edge, = runtime.read_station_relations(0, [ids[0]]).edges
    assert (edge.reference_entity_id, edge.station_radius_m) == (ids[1], 150.0)
    runtime.step_batch()
    assert runtime.batch_failure_status().healthy


def test_window_checks_mission_reservations_before_publishing_pilot_controls():
    runtime = ef_py.RuntimeFacade(1)
    assert runtime.load_database(str(Path(__file__).resolve().parents[3] / "examples/config/database"))
    ship = ef_py.WorldSpawnRequest()
    ship.type_name, ship.entity_name = "DDG-51_Flight_I_USS_Arleigh_Burke", "Ship"
    aircraft = ef_py.WorldSpawnRequest()
    aircraft.type_name, aircraft.entity_name = "F-16C_Block50", "Pilot"
    aircraft.z, aircraft.vy = 5000.0, 200.0
    ship_id, pilot_id = runtime.apply_world_setup_batch([42], [], [], [], [ship, aircraft])
    link = ef_py.WorldCommandLinkAssignment()
    link.entity_id, link.latency_s, link.drop_probability = ship_id, 0.0, 0.0
    runtime.set_command_links_batch([link])
    command = ef_py.MissionCommand()
    command.active, command.command_code, command.cmd_speed_mps = True, 2, 8.0
    row = ef_py.WorldMissionCommandMaintainedAssignment()
    row.entity_id = ship_id
    row.mission_command = ef_py.mission_command_maintained_batch_contract(command)
    runtime.set_mission_commands_maintained_batch([row])
    ref = ef_py.WorldEntityRef()
    ref.entity_id = ship_id
    view = runtime.read_station_relations(0, [ship_id])
    writer = runtime.bind_station_relation_writer("formation", view)
    before = runtime.native_snapshot_facts(0)
    generation = runtime.batch_failure_status().generation
    command.cmd_speed_mps = 12.0

    def action(entity, *, pilot=False, mission=False):
        request = ef_py.RuntimeWindowActionRequest()
        request.source_layer, request.input_snapshot_version = "policy", "obs:0"
        intent = request.action_intent
        intent.source_id, intent.action_family = f"control:{entity}", "direct_control"
        intent.target.entity_id, intent.merge_policy = entity, "last_write_wins"
        intent.has_pilot_action, intent.has_mission_command = pilot, mission
        if pilot:
            intent.pilot_action.throttle, intent.pilot_action.stick_roll = 0.37, 0.2
        if mission:
            intent.mission_command = command
        return request

    window = ef_py.RuntimeWindowRequest()
    window.window_id = "window:reserved"
    window.export_observation = window.export_engagement = window.export_diagnostics = False
    pilot = action(pilot_id, pilot=True)
    mission = action(ship_id, mission=True)
    for inputs in ([mission], [pilot, mission], [action(ship_id, pilot=True, mission=True)]):
        window.action_requests = inputs
        with pytest.raises(RuntimeError, match="exclusive relation writer"):
            runtime.run_window(window)
        status = runtime.batch_failure_status()
        assert status.healthy and status.generation == generation
        after = runtime.native_snapshot_facts(0)
        assert (after.step, after.state_digest) == (before.step, before.state_digest)
        assert runtime.station_relations_are_current(view)
        current, = runtime.get_mission_commands_maintained_batch([ref])
        assert current.shared_core.cmd_speed_mps == 8.0

    update = ef_py.StationRelationUpdate()
    update.entity_id = ship_id
    runtime.commit_station_relations(writer, [update])
    window.action_requests = [pilot, mission]
    result = runtime.run_window(window)
    assert len(result.context.accepted_inputs) == len(result.injected_inputs) == 2
    assert runtime.native_snapshot_facts(0).step == before.step + 1
    current, = runtime.get_mission_commands_maintained_batch([ref])
    assert current.shared_core.cmd_speed_mps == 12.0
    assert runtime.batch_failure_status().healthy
