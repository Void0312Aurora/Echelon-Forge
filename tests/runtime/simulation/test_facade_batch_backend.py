from __future__ import annotations

from types import SimpleNamespace

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py
import numpy as np
import pytest

from python.runtime_bootstrap import resolve_repo_path
from python.simulation import create_scenario_backend, create_single_backend
from python.simulation.air.tasking import make_scripted_c2_task_manager
from python.simulation.air.director import AirDirectorInput, AirScriptedDirector
from python.tasking_contracts.air.execution import AirScriptedExecutionModel
from python.mission_obs_taxonomy import mission_observation_dim
from python.simulation.air.observation import AIR_SCRIPTED_MISSION_MODE


DATABASE = resolve_repo_path("examples", "config", "database")
SCENARIO = resolve_repo_path(
    "scenarios", "air_combat", "air_combat_1v1_headon_sensor_smoke_v1.json"
)


def _setup(seeds: tuple[int, ...]) -> ef_py.BatchWorldSetupRequest:
    request = ef_py.BatchWorldSetupRequest()
    request.seeds = list(seeds)
    request.time_steps = [0.05]
    spawns = []
    for name, y_m in (("Lead", 0.0), ("Wing", -120.0)):
        spawn = ef_py.WorldSpawnRequest()
        spawn.world_index = 0
        spawn.side = ef_py.Side.Blue
        spawn.type_name = "F-16C_Block50"
        spawn.entity_name = name
        spawn.x = 0.0
        spawn.y = y_m
        spawn.z = 1200.0
        spawn.heading = 90.0
        spawn.vx = 180.0
        spawns.append(spawn)
    request.spawn_requests = spawns
    return request


def _action(throttle: float) -> ef_py.PilotAction:
    action = ef_py.PilotAction()
    action.active = True
    action.throttle = throttle
    return action


def test_facade_batch_runs_two_agents_and_roundtrips_scripted_c2_order() -> None:
    backend = create_single_backend(
        backend_id="facade_batch",
        database_path=DATABASE,
        setup_factory=_setup,
    )
    try:
        backend.seed(17)
        initial = backend.reset()
        assert len(initial.entity_keys) == 2
        lead_key, wing_key = initial.entity_keys
        assert lead_key[0] == wing_key[0] == 0
        assert lead_key[1] != wing_key[1]
        assert all(float(obs.sim_time) == 0.0 for obs in initial.observations)

        loader = SimpleNamespace(
            agent_id=lead_key[1],
            scenario_data={},
            mission_cmd={"target_altitude": 1200.0, "target_speed": 180.0},
            waypoints=[],
            waypoint_idx=0,
        )
        manager = make_scripted_c2_task_manager()
        manager.reset(loader)
        backend.submit_task_orders({lead_key: loader.task_order})
        chain = backend.read_command_chain()
        assert int(chain["task_orders"][0].shared_core.assignee_id) == lead_key[1]
        assert ef_py.task_order_maintained_air_tasking_identity(chain["task_orders"][0]).task_type == ef_py.TaskType.Scramble

        observations = backend.air_scripted_observations()
        assert len(observations) == 2
        assert observations[0]["instruments"].shape == (42,)
        assert observations[0]["contacts"].shape == (8, 5)
        assert observations[0]["rwr"].shape == (8, 4)
        assert observations[0]["mission"].shape == (mission_observation_dim(AIR_SCRIPTED_MISSION_MODE),)
        explicit = backend.air_scripted_observations(mode="nav_v2_cooperative_takeoff_v1")
        assert explicit[0]["mission"].shape == (mission_observation_dim("nav_v2_cooperative_takeoff_v1"),)
        scripted_model = AirScriptedExecutionModel(action_dim=17)
        scripted_action = scripted_model.step(observations[0], phase_name="transit_to_station")
        assert scripted_action.shape == (17,)
        assert np.isfinite(scripted_action).all()

        native = initial
        direct_input = AirDirectorInput(
            entity_id=lead_key[1],
            sim_time_s=0.0,
            observation=native.observations[0],
            instruments=native.instruments[0],
            mission_command=SimpleNamespace(
                command_code=1,
                cmd_heading_deg=90.0,
                cmd_altitude_m=1200.0,
                cmd_speed_mps=180.0,
                roe_state=3,
                authorization_to_fire=True,
                assigned_target_id=9002,
                assigned_target_track_id=7002,
                assigned_target_source_id=lead_key[1],
                assigned_target_snapshot_time_s=0.0,
                engagement_authority_holder_id=lead_key[1],
                engagement_authority_grantor_id=100,
                task_group_id=17,
                objective_node_id=42,
                objective_area_id=9,
                threat_state=4,
            ),
            waypoint_count=3,
            remaining_waypoints=3,
            ils=(1.0, 0.0, 0.0, 9000.0),
            task_name="TASK_SCRAMBLE",
        )
        decision = AirScriptedDirector().decide(direct_input)
        backend.submit_air_director_decisions({lead_key: decision})
        direct_chain = backend.read_command_chain()
        assert direct_chain["task_orders"][0].shared_core.assignee_id == lead_key[1]
        assert direct_chain["leader_intents"][0].shared_core.command_code == decision.leader_intent.command_code
        assert direct_chain["pilot_reports"][0].shared_core.sender_id == lead_key[1]
        assert direct_chain["mission_commands"][0].shared_core.command_code == decision.mission_command.command_code
        assert direct_chain["leader_intents"][0].shared_core.assigned_target_id == 9002
        assert direct_chain["leader_intents"][0].shared_core.assigned_target_track_id == 7002
        assert direct_chain["leader_intents"][0].shared_core.authorization_to_fire is True
        assert direct_chain["mission_commands"][0].shared_core.assigned_target_id == 9002
        assert direct_chain["mission_commands"][0].shared_core.assigned_target_track_id == 7002
        assert direct_chain["mission_commands"][0].shared_core.authorization_to_fire is True
        assert direct_chain["pilot_reports"][0].shared_core.task_group_id == 17

        current = backend.step({lead_key: _action(1.0), wing_key: _action(0.25)})
        assert len(current.observations) == 2
        assert all(float(obs.sim_time) > 0.0 for obs in current.observations)
        assert float(current.instruments[0].throttle_pos) > float(current.instruments[1].throttle_pos)
        with pytest.raises(KeyError, match="every controlled entity"):
            backend.step({lead_key: _action(0.1)})
        persisted_chain = backend.read_command_chain()
        assert persisted_chain["mission_commands"][0].shared_core.assigned_target_id == 9002
        assert persisted_chain["pilot_reports"][0].shared_core.sender_id == lead_key[1]
        with pytest.raises(KeyError, match="uncontrolled"):
            backend.step({(0, 999999): _action(1.0)})

        replay = backend.reset()
        assert len(replay.entity_keys) == 2
        assert all(float(obs.sim_time) == 0.0 for obs in replay.observations)
    finally:
        backend.close()


def test_facade_batch_requires_reset_and_rejects_invalid_roster() -> None:
    backend = create_single_backend(
        backend_id="facade_batch",
        database_path=DATABASE,
        setup_factory=_setup,
        controlled_spawn_indices=(2,),
    )
    try:
        with pytest.raises(RuntimeError, match="reset"):
            backend.step({})
        with pytest.raises(ValueError, match="controlled spawn indices"):
            backend.reset()
    finally:
        backend.close()


def test_air_private_checkpoint_drives_equal_native_future_without_reloading_configuration() -> None:
    from python.simulation.air.action import build_pilot_action

    backends = [create_single_backend(
        backend_id="facade_batch", database_path=DATABASE, setup_factory=_setup,
    ) for _ in range(2)]
    models = [AirScriptedExecutionModel(action_dim=17, dt=0.05) for _ in backends]
    try:
        for backend, model in zip(backends, models):
            backend.seed(17)
            backend.reset()
            model.reset(context={"observation": backend.air_scripted_observations()[0]})

        def advance(backend, model):
            observation = backend.air_scripted_observations()[0]
            action = model.decide(observation=observation, context={"phase_name": "stable_flight"}, dt=0.05)
            lead_key, wing_key = backend.entity_keys
            packet = backend.step({lead_key: build_pilot_action(action), wing_key: _action(0.25)})
            return action, tuple(
                {name: getattr(value, name) for name in dir(value)
                 if not name.startswith("_") and isinstance(getattr(value, name), (int, float, bool, str))}
                for value in (*packet.observations, *packet.instruments)
            )

        # Evolve two genuinely independent native owners to the same boundary.
        for _ in range(5):
            first_action, first_state = advance(backends[0], models[0])
            second_action, second_state = advance(backends[1], models[1])
            assert np.array_equal(first_action, second_action)
            assert first_state == second_state

        checkpoint = models[0].snapshot()
        resumed = AirScriptedExecutionModel(action_dim=17, dt=0.05)
        resumed.restore(checkpoint)
        models[1].close()
        models[1] = resumed
        for _ in range(8):
            first_action, first_state = advance(backends[0], models[0])
            second_action, second_state = advance(backends[1], models[1])
            assert np.array_equal(first_action, second_action)
            assert first_state == second_state
    finally:
        for model in models:
            model.close()
        for backend in backends:
            backend.close()


def test_facade_batch_seed_derives_one_seed_per_world() -> None:
    backend = create_single_backend(
        backend_id="facade_batch",
        database_path=DATABASE,
        setup_factory=_setup,
        world_count=3,
    )
    try:
        assert backend.seed(17) == (17, 18, 19)
    finally:
        backend.close()


def test_facade_scenario_backend_compiles_and_materializes_without_setup_factory() -> None:
    backend = create_scenario_backend(
        backend_id="facade_batch",
        database_path=DATABASE,
        scenario_path=SCENARIO,
    )
    try:
        backend.seed(23)
        first = backend.reset()
        replay = backend.reset()
        assert len(first.entity_keys) == len(replay.entity_keys) == 2
        assert all(entity_id > 0 for _, entity_id in first.entity_keys + replay.entity_keys)
        assert first.entity_keys != replay.entity_keys
        assert [float(obs.sim_time) for obs in first.observations] == [0.0, 0.0]
        assert [float(obs.sim_time) for obs in replay.observations] == [0.0, 0.0]
    finally:
        backend.close()


def test_facade_batch_multiworld_terminal_requires_world_qualified_ids() -> None:
    backend = create_single_backend(
        backend_id="facade_batch",
        database_path=DATABASE,
        setup_factory=_setup,
        world_count=2,
    )
    try:
        backend.seed(17)
        snapshot = backend.reset()
        with pytest.raises(ValueError, match="world-qualified"):
            backend.evaluate_air_combat_terminal(
                own_entity_ids=(snapshot.entity_keys[0][1],),
                target_entity_ids=(snapshot.entity_keys[1][1],),
                entity_keys=snapshot.entity_keys,
            )
    finally:
        backend.close()
