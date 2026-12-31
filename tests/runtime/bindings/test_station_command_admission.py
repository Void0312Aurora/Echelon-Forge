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
