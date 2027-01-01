"""Actual scripted callers select configuration from their executing native owner."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
import shutil

import pytest


@pytest.mark.parametrize("name,cooperative,scenario", [
    ("air_combat_scripted_demo", False,
     "1v1/air_combat_1v1_c2_roe_terminal_generic_aircraft_surrogate_v1.json"),
    ("air_combat_ew_scripted_demo", False, "air_combat_1v1_c2_roe_ew_terminal_v1.json"),
    ("air_cooperative_combat_scripted_demo", True, "cooperative_air_2v1_scripted_c2_roe_engagement_v1.json"),
    ("air_cooperative_combat_ew_scripted_demo", True, "cooperative_air_2v2_scripted_c2_roe_ew_terminal_v1.json"),
])
def test_demo_uses_its_executing_database_not_shipped_loadout(tmp_path, monkeypatch, name, cooperative, scenario):
    from python.content import unit_loadout

    module = importlib.import_module("tools.diagnostics." + name)
    root = Path(__file__).resolve().parents[3]
    database = tmp_path / "database"
    shutil.copytree(root / "examples/config/database", database)
    platform = database / "aircraft/units/f16c_block50.json"
    record = json.loads(platform.read_text(encoding="utf-8"))
    # The shipped owner selects station 2. This independent database puts all
    # AMRAAM stores at station 3 instead, without changing parser/admission.
    record["default_loadout"] = {key: value for key, value in record["default_loadout"].items()
                                 if value != "AIM-120C-7"}
    record["default_loadout"]["3"] = "AIM-120C-7"
    platform.write_text(json.dumps(record), encoding="utf-8")
    create_name = "create_cooperative_backend" if cooperative else "create_single_backend"
    create = getattr(module, create_name)
    create_model = module.AIR_SCRIPTED_MODEL_REGISTRY.create_for
    selected_stations = []

    def create_selected(**kwargs):
        return create(**dict(kwargs, database_path=str(database)))

    def no_ambient_reader(*args, **kwargs):
        raise AssertionError("executing demo reopened ambient authored JSON")

    def record_model(**kwargs):
        selected_stations.append(kwargs["weapon_station_id"])
        return create_model(**kwargs)

    monkeypatch.setattr(module, create_name, create_selected)
    monkeypatch.setattr(unit_loadout, "station_for", no_ambient_reader)
    monkeypatch.setattr(module.AIR_SCRIPTED_MODEL_REGISTRY, "create_for", record_model)
    # A copied legacy database need not reproduce the shipped owner's sensor
    # acquisition frame. Exercise the actual release, not a fixed launch time.
    options = dict(scenario_path=str(root / "scenarios/air_combat" / scenario), seed=20260516, max_steps=600)
    if name == "air_combat_scripted_demo":
        options.update(action_mode="air_combat_hybrid_v1", post_launch_assessment=False)
    elif name == "air_combat_ew_scripted_demo":
        options.update(response_doctrine="countermeasure_ready")
    result = module.run_demo(**options)
    assert selected_stations == [3] * (2 if cooperative else 1)
    releases = result["release_executed_steps"]
    assert releases == result["fire_once_accepted_steps"]
    if cooperative:
        assert len(releases) == 2 and all(len(steps) == 1 for steps in releases)
    else:
        assert len(releases) == 1 and 1 <= releases[0] <= result["steps"]
