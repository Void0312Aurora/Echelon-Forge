"""S1-A/B full-duration transit on the maintained facade command path."""

from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path

ensure_repo_imports()

from python.scenario.compiler import ScenarioCompiler, validate_group_composition
from python.rl.runtime.csg_replay import capture_csg_replay, iter_csg_spectator_frames
from python.rl.runtime.simulation_provider import create_scenario_runtime_adapter
from python.scenario.runtime.csg_transit import CsgTransitController


SCENARIOS = ["csg_s1_ford_vs_fujian_named_v1", "csg_s1_ford_mirror_v1"]


def test_transit_route_is_local_to_each_world_sharing_a_compiled_scenario():
    import ef_py

    path = resolve_repo_path("scenarios", "naval", "csg", f"{SCENARIOS[1]}.json")
    compiled = ScenarioCompiler.compile_path(path)
    adapter = create_scenario_runtime_adapter(2)
    assert adapter.load_database(resolve_repo_path("examples", "config", "database"))
    controllers = []
    for index in range(2):
        loader = adapter.make_scenario_loader(index)
        assert loader.load_compiled_scenario(compiled, seed=20261008) is None
        controllers.append(CsgTransitController(loader))

    first, second = controllers
    template = compiled.runtime_metadata.meta_config["csg"]["groups"][0]["transit"]
    speed = template["speed_mps"]
    first.groups[0]["route"]["speed_mps"] = speed + 1
    assert second.groups[0]["route"]["speed_mps"] == template["speed_mps"] == speed
    assert compiled.is_fresh()
    second.step()
    adapter.step_batch()
    guide = ef_py.WorldEntityRef()
    guide.world_index, guide.entity_id = 1, second.groups[0]["guide_id"]
    command, = adapter.get_mission_commands_maintained_batch([guide])
    assert command.shared_core.active and command.shared_core.cmd_speed_mps == pytest.approx(speed)


def test_transit_admits_native_station_population_once_and_preserves_it_through_turns(monkeypatch):
    adapter = create_scenario_runtime_adapter(1)
    assert adapter.load_database(resolve_repo_path("examples", "config", "database"))
    loader = adapter.make_scenario_loader(0)
    path = resolve_repo_path("scenarios", "naval", "csg", f"{SCENARIOS[1]}.json")
    assert loader.load_scenario(path, seed=20261008) is None
    controller = CsgTransitController(loader)
    assert len(controller.groups) == 2
    published = []
    original = loader.sim.set_station_relations

    def publish(stations):
        admitted = original(stations)
        if admitted:
            published.append(tuple(stations))
        return admitted

    monkeypatch.setattr(loader.sim, "set_station_relations", publish)
    controller.step()
    assert not published  # Initial movement orders are still in native transport.
    loader.sim.step()
    controller.step()
    assert len(published) == 2
    facade = adapter.facade
    views = [facade.read_station_relations(0, [row[0] for row in stations]) for stations in published]
    assert all(len(view.edges) > 1 for view in views)
    assert all(len({edge.reference_entity_id for edge in view.edges}) == 1 for view in views)
    for group in controller.groups:
        group["waypoint_index"] = 1  # Exercise the existing route-turn command path.
    for _ in range(3):
        controller.step()
        loader.sim.step()
    assert len(published) == 2
    assert all(facade.station_relations_are_current(view) for view in views)


def test_station_writer_rejects_incomplete_population_without_mutating_csg_or_sibling():
    import ef_py

    adapter = create_scenario_runtime_adapter(1)
    assert adapter.load_database(resolve_repo_path("examples", "config", "database"))
    loader = adapter.make_scenario_loader(0)
    path = resolve_repo_path("scenarios", "naval", "csg", f"{SCENARIOS[1]}.json")
    assert loader.load_scenario(path, seed=20261008) is None
    controller = CsgTransitController(loader)
    controller.step()
    loader.sim.step()
    controller.step()
    facade = adapter.facade
    first, second = controller.groups
    view = facade.read_station_relations(0, [row[0] for row in first["stations"]])
    other = facade.read_station_relations(0, [row[0] for row in second["stations"]])
    writer = facade.bind_station_relation_writer("test.exact.station.population", view)
    with pytest.raises(ValueError, match="exact source population"):
        facade.commit_station_relations(writer, [])
    assert facade.station_relations_are_current(view)
    assert facade.station_relations_are_current(other)
    updates = []
    for edge in view.edges:
        update = ef_py.StationRelationUpdate()
        update.entity_id = edge.entity_id
        update.reference_entity_id = edge.reference_entity_id
        update.station_radius_m = edge.station_radius_m + 100
        update.station_bearing_deg = edge.station_bearing_deg
        updates.append(update)
    facade.commit_station_relations(writer, updates)
    assert not facade.station_relations_are_current(view)
    assert facade.station_relations_are_current(other)
    with pytest.raises(ValueError, match="retired or foreign"):
        facade.commit_station_relations(writer, updates)
    # Ordinary movement must retain the newer relation, not replay initial station setup.
    current = facade.read_station_relations(0, [edge.entity_id for edge in view.edges])
    assert [edge.station_radius_m for edge in current.edges] == pytest.approx(
        [edge.station_radius_m + 100 for edge in view.edges]
    )
    controller.step()
    loader.sim.step()
    assert facade.station_relations_are_current(current)
    assert facade.station_relations_are_current(other)
    assert facade.batch_failure_status().healthy

    # A reserved source is rejected before workers start. Neither group
    # changes and the original writer remains usable for the exact population.
    reserved = facade.bind_station_relation_writer("test.command.bypass", current)
    assert reserved.writer_id == "test.command.bypass"
    with pytest.raises(RuntimeError, match="exclusive relation writer"):
        loader.sim.set_command(first["stations"][0][0], 0, 5, 0)
    assert facade.batch_failure_status().healthy
    assert facade.station_relations_are_current(current)
    assert facade.station_relations_are_current(other)
    facade.commit_station_relations(reserved, updates)
    assert facade.station_relations_are_current(other)
    loader.sim.step()
    assert facade.batch_failure_status().healthy


@pytest.mark.parametrize("stem", SCENARIOS)
def test_full_duration_surface_screen_holds_through_two_turns_and_stop(stem: str) -> None:
    path = resolve_repo_path("scenarios", "naval", "csg", f"{stem}.json")
    source = json.loads(Path(path).read_text(encoding="utf-8"))
    replay = capture_csg_replay(path, seed=20261008)
    frames = replay["frames"]
    assert len(frames) == source["environment"]["max_steps"] + 1 == 7201
    assert replay["duration_s"] == 3600.0
    assert replay["replay_evidence"]["frame_count"] == len(frames)
    assert len(replay["replay_evidence"]["frame_digest_sha256"]) == 64
    assert replay["replay_evidence"]["canonicalization"].endswith("allow_nan=false")
    assert math.isfinite(float(replay["throughput"]["native_step_avg_wall_ms"]))
    assert replay["throughput"]["native_step_avg_wall_ms"] >= 0.0
    assert math.isfinite(float(replay["throughput"]["scripted_command_avg_wall_ms"]))
    assert replay["throughput"]["scripted_command_avg_wall_ms"] >= 0.0
    assert len(replay["verification"]["transit"]) == 2
    assert all(g["complete"] and g["waypoint_index"] == 3 for g in replay["verification"]["transit"])
    initial = {u["name"]: u for u in frames[0]["units"]}
    for frame in frames:
        assert {u["name"] for u in frame["units"]} == set(initial)
        assert all(math.isfinite(float(u[axis])) for u in frame["units"]
                   for axis in ("x", "y", "z", "heading", "speed"))
    for group in source["groups"]:
        gid = group["group_id"]
        guide_name = f"{gid}__{group['transit']['guide_member_id']}"
        guide_initial = initial[guide_name]
        surface_names = [name for name, unit in initial.items()
                         if name.startswith(f"{gid}__") and unit["type"] == "Ship"]
        for name in surface_names:
            if name == guide_name:
                continue
            dx = initial[name]["x"] - guide_initial["x"]
            dy = initial[name]["y"] - guide_initial["y"]
            errors = []
            for frame in frames:
                units = {u["name"]: u for u in frame["units"]}
                errors.append(math.hypot(units[name]["x"] - units[guide_name]["x"] - dx,
                                         units[name]["y"] - units[guide_name]["y"] - dy))
            # Scenario acceptance bounds, not calibrated operational accuracy:
            # <1.5 km during maneuvering; <250 m after the terminal settling leg.
            assert max(errors) < 1500.0, (name, max(errors))
            assert max(errors[-601:]) < 250.0, (name, max(errors[-601:]))
            final = next(u for u in frames[-1]["units"] if u["name"] == name)
            assert final["speed"] < 0.1, (name, final["speed"])
        guide_final = next(u for u in frames[-1]["units"] if u["name"] == guide_name)
        assert guide_final["speed"] < 0.1
        assert abs(guide_final["y"] - guide_initial["y"]) > 1500.0


def test_transit_route_validation_fails_closed() -> None:
    path = resolve_repo_path("scenarios", "naval", "csg", f"{SCENARIOS[1]}.json")
    source = json.loads(Path(path).read_text(encoding="utf-8"))
    root = Path(resolve_repo_path("."))
    for key, value in (("guide_member_id", "ssn"), ("speed_mps", -1.0),
                       ("arrival_radius_m", 0.0), ("waypoint_offsets_m", []),
                       ("waypoint_offsets_m", [[float("nan"), 0.0]]), ("unknown", 1)):
        bad = copy.deepcopy(source)
        bad["groups"][0]["transit"][key] = value
        with pytest.raises(ValueError):
            validate_group_composition(bad, project_root=root)


def test_transit_replay_matches_live_spectator_with_same_seed() -> None:
    path = resolve_repo_path("scenarios", "naval", "csg", f"{SCENARIOS[1]}.json")
    replay = capture_csg_replay(path, seed=20261008, max_steps=40)
    live = list(iter_csg_spectator_frames(path, seed=20261008, max_steps=40))
    assert live == replay["frames"]
    canonical_live = json.dumps(
        live, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    assert hashlib.sha256(canonical_live).hexdigest() == replay["replay_evidence"]["frame_digest_sha256"]
    assert any(u["speed"] > 0.0 for u in live[-1]["units"] if u["type"] == "Ship")
