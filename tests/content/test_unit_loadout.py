"""Authored station lookup and native admission of the reconciled Su-35S."""
from __future__ import annotations

import json
from pathlib import Path

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py

from python.content.unit_loadout import find_unit_record, station_for, station_stores, stations_carrying


DATABASE = Path(__file__).resolve().parents[2] / "examples/config/database"


def test_su35s_public_tier_c_r73_and_all_hardpoint_limits(tmp_path) -> None:
    name = "Su-35S_Flanker-E"
    _, unit = find_unit_record(name, root=DATABASE)
    stations = station_stores(name, root=DATABASE)
    assert stations == {1: ("R-73",), 2: ("R-77-1",), 9: ("R-77-1",), 10: ("R-73",)}
    assert station_for(name, "R-73", root=DATABASE) == 1
    assert stations_carrying(name, "R-77-1", root=DATABASE) == (2, 9)
    hardpoints = {item["station_id"]: item for item in unit["hardpoints"]}
    assert set(hardpoints) == set(range(1, 13))
    assert {station: hardpoints[station]["capacity_kg"] for station in range(1, 13)} == {
        1: 150, 2: 300, 3: 500, 4: 1000, 5: 800, 6: 800,
        7: 1000, 8: 500, 9: 300, 10: 150, 11: 150, 12: 150,
    }
    assert all("Rail" in hardpoints[station]["type"] for station in (1, 10))
    assert all("Pylon" in hardpoints[station]["type"] for station in (2, 9))
    for station, stores in stations.items():
        records = [find_unit_record(store, root=DATABASE)[1] for store in stores]
        assert sum(record["mass_kg"] for record in records) <= hardpoints[station]["capacity_kg"]
    _, r73 = find_unit_record("R-73", root=DATABASE)
    assert r73["mass_kg"] == 105.0
    assert r73["flight_model"]["max_speed"] == 850.0
    assert r73["guidance"]["type"] == "IR"
    assert 7.4 <= r73["warhead"]["mass_kg"] <= 8.0
    assert r73["fuze"]["type"] == "radar_proximity"
    assert r73["_provenance"]["tier"] == "C"
    assert r73["_provenance"]["parameters"]["length_m"]["value"] == 2.90
    assert r73["_provenance"]["parameters"]["diameter_m"]["value"] == 0.17
    runtime = ef_py.WorldBatchRuntime(1)
    assert runtime.load_database(str(DATABASE))
    plan = runtime.resolve_factory_platform_spawn_plan(0, name)
    assert plan.admitted
    assert plan.rejection_reason == ""
    # Re-load the exact authored unit through UnitDefinitionLoader, then exercise
    # DefaultUnitFactory materialization rather than relying on JSON-only checks.
    snapshot = tmp_path / "su35s.json"
    snapshot.write_text(json.dumps({"units": [unit]}), encoding="utf-8")
    facade = ef_py.RuntimeFacade(1)
    assert facade.load_database(str(DATABASE))
    assert facade.load_unit_definitions(str(snapshot))
    spawn = ef_py.WorldSpawnRequest()
    spawn.type_name, spawn.side, spawn.z = name, ef_py.Side.Blue, 3000.0
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps, setup.spawn_requests = [123], [0.05], [spawn]
    assert len(facade.apply_world_setup(setup).entity_ids) == 1
