"""Exercise the installed surface-ship owner through the ordinary facade.

Invoke outside the checkout with -I -B and the exact production wheel being
qualified. This is not a direct-kernel or general catalog-transfer probe.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys
import zipfile


def exercise_station_history() -> None:
    import ef_py

    source = ef_py.RuntimeFacade(1)
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = [378], [0.25]
    # Transfer reconstructs by name, not by the local allocation order.
    spawns = []
    for i, name in enumerate(("Zulu", "Alpha")):
        spawn = ef_py.WorldSpawnRequest()
        spawn.entity_name, spawn.type_name = name, "Ship"
        spawn.x, spawn.side = i * 200.0, ef_py.Side.Blue
        spawns.append(spawn)
    setup.spawn_requests = spawns
    ids = source.apply_world_setup(setup).entity_ids
    assert len(ids) == 2
    commands = []
    for entity in ids:
        command = ef_py.MissionCommand()
        command.active, command.cmd_speed_mps, command.command_code = True, 8.0, 2
        assignment = ef_py.WorldMissionCommandMaintainedAssignment()
        assignment.entity_id, assignment.world_index = entity, 0
        assignment.mission_command = ef_py.mission_command_maintained_batch_contract(command)
        commands.append(assignment)
    source.set_mission_commands_maintained_batch(commands)
    source.step_batch()

    def updates(local, radius):
        result = []
        for index, entity in enumerate(local):
            update = ef_py.StationRelationUpdate()
            update.entity_id, update.reference_entity_id = entity, local[1 - index]
            update.station_radius_m, update.station_bearing_deg = radius, 90.0 + index * 180.0
            result.append(update)
        return result

    def capture(owner, local):
        return owner.capture_single_world(owner.native_snapshot_expectation(0), local)

    def read(owner, local):
        view = owner.read_station_relations(0, list(reversed(local)))
        assert owner.station_relations_are_current(view)
        assert view.source.same_current_source(owner.read_station_relations(0, local).source)
        assert [row.entity_id for row in view.edges] == sorted(local)
        assert {r.entity_id: r.reference_entity_id for r in view.edges} == dict(zip(local, reversed(local)))
        assert sorted((r.entity_serial, r.reference_serial) for r in view.edges) == [(1, 2), (2, 1)]
        return view

    initial = source.read_station_relations(0, ids)
    writer = source.bind_station_relation_writer("initial", initial)
    source.commit_station_relations(writer, updates(ids, 200.0))
    before = read(source, ids)
    assert before.source.same_state_instance(initial.source)
    assert not before.source.same_logical_revision(initial.source)
    reservation = source.bind_station_relation_writer("source", before)
    saved = capture(source, ids)
    child, mapped = ef_py.RuntimeFacade.restore_single_world(saved)
    assert (ids[0] < ids[1]) != (mapped[0] < mapped[1])
    assert saved.same_state_as(capture(child, mapped))
    after = read(child, mapped)
    assert after.source.state_id == before.source.state_id == "naval.station_relation.1.2"
    assert not after.source.same_state_instance(before.source)
    assert not child.station_relations_are_current(before)
    assert not source.station_relations_are_current(after)
    local_writer = child.bind_station_relation_writer("child", after)
    try:
        child.commit_station_relations(reservation, updates(mapped, 250.0))
    except ValueError as error:
        assert "retired or foreign" in str(error)
    else:
        raise AssertionError("matching logical labels granted cross-World write authority")
    assert child.station_relations_are_current(after)
    child.commit_station_relations(local_writer, updates(mapped, 250.0))
    assert not child.station_relations_are_current(after)
    assert source.station_relations_are_current(before)
    assert not saved.same_state_as(capture(child, mapped))
    source.commit_station_relations(reservation, updates(ids, 250.0))
    changed = read(child, mapped)
    assert changed.source.same_state_instance(after.source)
    assert not changed.source.same_logical_revision(after.source)
    for _ in range(3):
        source.step_batch()
        child.step_batch()
        assert child.station_relations_are_current(changed)
        assert capture(source, ids).same_state_as(capture(child, mapped))


def main(wheel: Path) -> None:
    import ef_py

    assert sys.flags.isolated and "sitecustomize" not in sys.modules
    root = Path(ef_py.__file__).resolve().parent
    assert root.is_relative_to(Path(sys.prefix).resolve()), root
    assert not Path.cwd().resolve().is_relative_to(root)
    assert not hasattr(ef_py, "SimulationKernel")
    assert not hasattr(ef_py, "WorldBatchRuntime")
    exercise_station_history()
    database = root / "examples/config/database"
    definition = database / "ships/units/ddg51_flight_i_uss_arleigh_burke.json"
    with zipfile.ZipFile(wheel) as archive:
        assert archive.read(definition.relative_to(root).as_posix()) == definition.read_bytes()

    facade = ef_py.RuntimeFacade(2)
    assert facade.load_database(str(database))
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = [31, 32], [0.25, 0.5]
    spawns, maritime_assignments = [], []
    for index in range(2):
        spawn = ef_py.WorldSpawnRequest()
        spawn.world_index, spawn.type_name = index, "DDG-51_Flight_I_USS_Arleigh_Burke"
        spawn.entity_name, spawn.side = f"InstalledShip{index}", ef_py.Side.Blue
        spawn.y, spawn.vy = 100.0 * index, 8.0
        spawns.append(spawn)
        maritime = ef_py.WorldMaritimeAssignment()
        maritime.world_index, maritime.configured = index, True
        maritime.sea_state, maritime.wave_heading_deg, maritime.wave_period_s = 3.0, 0.0, 8.0
        maritime_assignments.append(maritime)
    setup.spawn_requests, setup.maritime_assignments = spawns, maritime_assignments
    ids = facade.apply_world_setup(setup).entity_ids
    assert len(ids) == 2 and all(ids)
    refs = []
    for index, entity_id in enumerate(ids):
        ref = ef_py.WorldEntityRef()
        ref.world_index, ref.entity_id = index, entity_id
        refs.append(ref)
    before = facade.get_agent_observations_batch(refs)
    assert [row.y for row in before] == [0.0, 100.0]
    assert all(row.sim_time == 0.0 and row.speed > 0.0 for row in before)
    facade.step_batch()
    after = facade.get_agent_observations_batch(refs)
    assert [row.sim_time for row in after] == [0.25, 0.5]
    assert [facade.world_time_step(i) for i in range(2)] == [0.25, 0.5]
    assert after[1].y - before[1].y > after[0].y - before[0].y > 0.0
    assert all(row.speed > 0.0 and row.z == 0.0 for row in after)
    assert all(math.isfinite(getattr(row, name)) for row in after
               for name in ("x", "y", "z", "vx", "vy", "vz", "heading", "pitch", "roll"))
    assert any(abs(row.pitch) + abs(row.roll) > 0.0 for row in after)
    assert facade.batch_failure_status().healthy
    assert not any(name in sys.modules for name in ("torch", "stable_baselines3", "tests", "tools"))
    print("Installed station history, canonical logical identity and independent local writers passed")
    print("Installed ordinary ship facade, shipped profile, maritime response and independent intervals passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    main(parser.parse_args().wheel.resolve(strict=True))
