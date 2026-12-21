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


def test_maintained_facade_proxy_composition_contract_positive_negative_and_missing_capability(
    tmp_path: Path,
) -> None:
    import json

    from gym_envs.scenario_loader.loading import (
        begin_loaded_world,
        validate_scenario_composition_for_runtime,
    )
    from python.rl.runtime.world_batch.adapter import RuntimeFacadeAdapter
    from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv
    from python.tasking_contracts.common.runtime_contract import ScenarioLoaderRuntime

    # 1. Native RuntimeFacade distinguishes omission from explicit empty plan (R5-02),
    #    explicitly demarcates certified vs uncertified development compositions (R5-03),
    #    and fails closed on invalid or contradicting inputs.
    default_facade = ef_py.RuntimeFacade(1)
    assert default_facade.domain_profile() == "all"
    assert default_facade.pipeline_phase_policy() == "semantic_causal_phases"
    assert default_facade.composition_certification_status() == "certified_maintained"
    assert default_facade.export_composition_evidence().available

    # Explicit empty plan must never silently select the default plan.
    with pytest.raises((ValueError, RuntimeError)):
        ef_py.RuntimeFacade(1, "")
    with pytest.raises((ValueError, RuntimeError)):
        ef_py.RuntimeFacade(1, "", domain_profile="core,ground")
    with pytest.raises((ValueError, RuntimeError)):
        ef_py.RuntimeFacade(1, domain_profile="")
    with pytest.raises((ValueError, RuntimeError)):
        ef_py.RuntimeFacade(1, pipeline_phase_policy="")

    # Combining an explicit closed plan with development composition overrides fails closed.
    default_plan_path = (
        REPO_ROOT
        / "tests"
        / "architecture"
        / "composition"
        / "fixtures"
        / "default_resolved_execution_plan.v1.json"
    )
    default_plan_json = default_plan_path.read_text(encoding="utf-8")
    certified_from_plan = ef_py.RuntimeFacade(1, default_plan_json)
    assert certified_from_plan.composition_certification_status() == "certified_maintained"
    assert certified_from_plan.export_composition_evidence().available
    with pytest.raises((ValueError, RuntimeError)):
        ef_py.RuntimeFacade(1, default_plan_json, domain_profile="core,air")
    with pytest.raises((ValueError, RuntimeError)):
        ef_py.RuntimeFacade(1, default_plan_json, pipeline_phase_policy="legacy")

    subset_facade = ef_py.RuntimeFacade.create_development_composition(
        1,
        domain_profile="core,ground",
        pipeline_phase_policy="legacy",
    )
    assert subset_facade.domain_profile() == "core,ground"
    assert subset_facade.pipeline_phase_policy() == "legacy_registration_order"
    assert subset_facade.composition_certification_status() == "uncertified_development"
    subset_ev = subset_facade.export_composition_evidence()
    assert not subset_ev.available
    assert subset_ev.error_code == "composition_evidence.uncertified_development_composition"

    legacy_full_facade = ef_py.RuntimeFacade.create_development_composition(
        1,
        domain_profile="all",
        pipeline_phase_policy="legacy",
    )
    assert legacy_full_facade.composition_certification_status() == "uncertified_development"
    legacy_ev = legacy_full_facade.export_composition_evidence()
    assert not legacy_ev.available
    assert legacy_ev.error_code == "composition_evidence.uncertified_development_composition"

    with pytest.raises((ValueError, RuntimeError)):
        ef_py.RuntimeFacade(1, domain_profile="core,nonexistent")
    with pytest.raises((ValueError, RuntimeError)):
        ef_py.RuntimeFacade(1, pipeline_phase_policy="unknown_policy")

    # 2. Maintained facade-backed ScenarioLoader proxy enforces matching declarations and rejects
    #    mismatched domain_profile or pipeline_phase_policy without bypassing raw-kernel quarantine.
    ground_scenario = _minimal_ground_scenario(
        domain_profile="core,ground",
        pipeline_phase_policy="semantic",
    )
    ground_adapter = RuntimeFacadeAdapter(
        1,
        domain_profile="core,ground",
        pipeline_phase_policy="semantic",
    )
    assert ground_adapter.load_database(DATABASE_DIR)
    ground_loader = ground_adapter.make_scenario_loader(0)
    assert isinstance(ground_loader.sim, ScenarioLoaderRuntime)
    assert not isinstance(ground_loader.sim, ef_py.SimulationKernel)
    assert ground_loader.sim.domain_profile() == "core,ground"
    assert ground_loader.sim.pipeline_phase_policy() == "semantic_causal_phases"
    begin_loaded_world(ground_loader, scenario_data=dict(ground_scenario))
    assert ground_loader.scenario_data["domain_profile"] == "core,ground"

    # Mismatched domain_profile on maintained facade-backed proxy fails closed.
    air_adapter = RuntimeFacadeAdapter(
        1,
        domain_profile="core,air",
        pipeline_phase_policy="semantic",
    )
    air_loader = air_adapter.make_scenario_loader(0)
    with pytest.raises(ValueError, match="missing: ground"):
        begin_loaded_world(air_loader, scenario_data=dict(ground_scenario))

    # Mismatched pipeline_phase_policy on maintained facade-backed proxy fails closed.
    legacy_adapter = RuntimeFacadeAdapter(
        1,
        domain_profile="core,ground",
        pipeline_phase_policy="legacy",
    )
    legacy_loader = legacy_adapter.make_scenario_loader(0)
    with pytest.raises(ValueError, match="pipeline_phase_policy"):
        begin_loaded_world(legacy_loader, scenario_data=dict(ground_scenario))

    # 3. Missing verification capability fails closed for explicit declarations (never silently skipped).
    class _MissingDomainStub:
        def pipeline_phase_policy(self) -> str:
            return "semantic_causal_phases"

    class _MissingPhaseStub:
        def domain_profile(self) -> str:
            return "all"

    with pytest.raises(RuntimeError, match="does not expose domain_profile"):
        validate_scenario_composition_for_runtime(ground_scenario, _MissingDomainStub())
    with pytest.raises(RuntimeError, match="does not expose pipeline_phase_policy"):
        validate_scenario_composition_for_runtime(ground_scenario, _MissingPhaseStub())
    # Undeclared scenarios do not require optional verification on minimal pure-Python stubs.
    validate_scenario_composition_for_runtime({"scenario_name": "undeclared"}, object())

    # 4. Maintained WorldBatchVecEnv constructs its facade from scenario-declared composition options
    #    and runs reset + step through the facade-backed ScenarioLoader path end to end.
    base_scenario_path = REPO_ROOT / "scenarios" / "air_combat" / "air_combat_1v1_headon_sensor_smoke_v1.json"
    base_data = json.loads(base_scenario_path.read_text(encoding="utf-8"))
    base_data["domain_profile"] = "core,air,ew"
    base_data["pipeline_phase_policy"] = "semantic"
    custom_scenario_path = tmp_path / "air_ew_semantic_vec_env.json"
    custom_scenario_path.write_text(json.dumps(base_data), encoding="utf-8")

    vec_env = WorldBatchVecEnv(
        scenario_path=str(custom_scenario_path),
        n_envs=1,
        database_path=DATABASE_DIR,
        include_visual=False,
        include_proprio=True,
    )
    try:
        assert vec_env._runtime_adapter.domain_profile() == "core,air,ew"
        assert vec_env._runtime_adapter.pipeline_phase_policy() == "semantic_causal_phases"
        vec_env.reset()
        assert vec_env._handles[0].loader.sim.domain_profile() == "core,air,ew"
        assert vec_env._handles[0].loader.sim.pipeline_phase_policy() == "semantic_causal_phases"
        action = vec_env.action_space.sample()
        vec_env.step([action])
    finally:
        vec_env.close()
