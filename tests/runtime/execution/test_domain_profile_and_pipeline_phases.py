"""End-to-end tests for #392 domain-profile selection and #391 semantic pipeline phases."""

from __future__ import annotations

from pathlib import Path

import pytest

ef_py = pytest.importorskip("ef_py")

from gym_envs.scenario_loader import (  # noqa: E402
    ScenarioLoader,
    create_kernel_for_scenario,
    resolve_scenario_composition_options,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
DATABASE_DIR = str(REPO_ROOT / "examples" / "config" / "database")


def _minimal_ground_scenario(*, domain_profile="core,ground", pipeline_phase_policy=None) -> dict:
    data: dict = {
        "scenario_name": "ground_domain_profile_test",
        "meta": {"domain": "ground"},
        "environment": {
            "time_step": 0.1,
            "terrain_type": "flat",
            "wind": {"speed_mps": 0.0, "dir_from_deg": 0.0, "shear_mps_per_km": 0.0},
        },
        "entities": [
            {
                "name": "BlueSquad",
                "type": "Ground_Platoon_MVP",
                "side": "Blue",
                "is_agent": True,
                "pos": [0.0, 0.0, 0.0],
                "vel": [0.0, 0.0, 0.0],
                "heading": 90.0,
            },
        ],
        "mission_command": {
            "command_code": 1,
            "target_heading": 90.0,
            "target_speed": 2.0,
            "target_altitude": 0.0,
        },
    }
    if domain_profile is not None:
        data["domain_profile"] = domain_profile
    if pipeline_phase_policy is not None:
        data["pipeline_phase_policy"] = pipeline_phase_policy
    return data


def test_simulation_kernel_and_world_batch_domain_profile_and_phase_policy_bindings() -> None:
    default_sim = ef_py.SimulationKernel()
    assert default_sim.domain_profile() == "all"
    assert default_sim.pipeline_phase_policy() == "semantic_causal_phases"

    ground_sim = ef_py.SimulationKernel("core,ground")
    assert ground_sim.domain_profile() == "core,ground"
    assert ground_sim.pipeline_phase_policy() == "semantic_causal_phases"

    legacy_air_sim = ef_py.SimulationKernel(
        domain_profile="air,ew",
        pipeline_phase_policy="legacy",
    )
    assert legacy_air_sim.domain_profile() == "core,air,ew"
    assert legacy_air_sim.pipeline_phase_policy() == "legacy_registration_order"

    batch = ef_py.WorldBatchRuntime(2, domain_profile="core,naval")
    assert batch.world_count() == 2
    assert batch.domain_profile() == "core,naval"
    assert batch.pipeline_phase_policy() == "semantic_causal_phases"
    batch.resize(3)
    assert batch.world_count() == 3
    assert batch.world_raw_quarantine(2).domain_profile() == "core,naval"
    assert batch.world_raw_quarantine(2).pipeline_phase_policy() == "semantic_causal_phases"
    batch.set_time_step(0.1)
    batch.step_batch()
    assert batch.batch_healthy()

    with pytest.raises((ValueError, RuntimeError)):
        ef_py.SimulationKernel("core,nonexistent_domain")
    with pytest.raises((ValueError, RuntimeError)):
        ef_py.SimulationKernel("all", "nonexistent_policy")
    with pytest.raises((ValueError, RuntimeError)):
        ef_py.WorldBatchRuntime(1, domain_profile="unknown_domain")


def test_scenario_loader_resolves_constructs_and_validates_domain_profile() -> None:
    assert resolve_scenario_composition_options({}) == ("all", "semantic_causal_phases")
    assert resolve_scenario_composition_options(
        {"composition_domains": ["ground", "ew"], "pipeline_phase_policy": "legacy"}
    ) == ("core,ground,ew", "legacy_registration_order")
    assert ScenarioLoader.resolve_composition_options(
        {"composition": {"domains": ["air"], "pipeline_phase_policy": "semantic"}}
    ) == ("core,air", "semantic_causal_phases")

    with pytest.raises(ValueError, match="conflicting domain_profile"):
        resolve_scenario_composition_options(
            {"domain_profile": "core,air", "composition_domains": ["ground"]}
        )
    with pytest.raises(ValueError, match="unknown domain_profile token"):
        resolve_scenario_composition_options({"domain_profile": "core,space"})
    with pytest.raises(ValueError, match="unknown pipeline_phase_policy"):
        resolve_scenario_composition_options({"pipeline_phase_policy": "random_order"})

    scenario = _minimal_ground_scenario(
        domain_profile="core,ground",
        pipeline_phase_policy="semantic",
    )
    sim = create_kernel_for_scenario(scenario)
    assert sim.load_database(DATABASE_DIR)
    assert sim.domain_profile() == "core,ground"
    assert sim.pipeline_phase_policy() == "semantic_causal_phases"

    loader = ScenarioLoader(sim)
    agent_id = loader.load_scenario_data(scenario, seed=42)
    assert agent_id is not None
    sim.step()
    assert sim.is_unit_active(agent_id)

    # Incompatible domain profile fails closed instead of silently running without required systems.
    air_only_sim = ef_py.SimulationKernel("core,air")
    incompatible_loader = ScenarioLoader(air_only_sim)
    with pytest.raises(ValueError, match="missing: ground"):
        incompatible_loader.load_scenario_data(scenario, seed=42)

    # Incompatible pipeline phase policy fails closed.
    legacy_ground_sim = ef_py.SimulationKernel("core,ground", "legacy")
    policy_mismatch_loader = ScenarioLoader(legacy_ground_sim)
    with pytest.raises(ValueError, match="pipeline_phase_policy"):
        policy_mismatch_loader.load_scenario_data(scenario, seed=42)
