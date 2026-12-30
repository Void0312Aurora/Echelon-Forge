from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import numpy as np
import pytest

from python.runtime_bootstrap import ensure_repo_imports
from python.tasking_contracts.air.execution.model import AIR_SCRIPTED_EXECUTION_MODEL_ID
from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
from python.tasking_contracts.air.engagement.model import (
    AIR_COMBAT_C2_ROE_V2,
    AIR_SCRIPTED_ENGAGEMENT_MODEL_ID,
)
from python.tasking_contracts.air.ew.model import (
    AIR_SCRIPTED_EW_ACTION_MODEL_ID,
)
from python.mission_obs_taxonomy import mission_observation_dim, mission_observation_field_index
from python.tasking_contracts.naval.execution import (
    NAVAL_SCRIPTED_MODEL_REGISTRY,
    NAVAL_STATION_HOLD_MODEL_ID,
)
from python.tasking_contracts.common.decision_runtime import (
    DECISION_RUNTIME_ACTION_DECIDED,
    DECISION_RUNTIME_ACTION_HELD,
    DECISION_RUNTIME_STATUS_READY,
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeMemberReferenceError,
    DecisionRuntimeRoster,
)
from python.tasking_contracts.policy import (
    ActionContract, AgentBinding, FieldSpec, ObservationContract,
    PolicyDescriptor, PolicyRuntimeBinding, admit_policy,
)


def _native_policy_worlds():
    ensure_repo_imports()
    import ef_py

    facade = ef_py.RuntimeFacade(2)
    root = Path(__file__).resolve().parents[3]
    assert facade.load_database(str(root / "examples/config/database"))
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = [23, 23], [0.05, 0.05]
    spawns = []
    for index in range(2):
        spawn = ef_py.WorldSpawnRequest()
        spawn.world_index, spawn.type_name, spawn.entity_name = index, "F-16C_Block50", "Pilot"
        spawn.side, spawn.z, spawn.vy = ef_py.Side.Blue, 1200, 220
        spawns.append(spawn)
    setup.spawn_requests = spawns
    ids = facade.apply_world_setup(setup).entity_ids
    refs = []
    for index, entity_id in enumerate(ids):
        ref = ef_py.WorldEntityRef()
        ref.world_index, ref.entity_id = index, entity_id
        refs.append(ref)
    assert len(refs) == 2
    return facade, refs


def _native_policy_state(facade, ref):
    # Compare every scalar native observation/instrument field, including time,
    # pose, velocity, fuel, actuator positions and sensor flags, without tolerance.
    result = []
    for packet in (facade.get_agent_observations_batch([ref])[0],
                   facade.get_instrument_states_batch([ref])[0]):
        result.append({name: getattr(packet, name) for name in dir(packet)
                       if not name.startswith("_")
                       and isinstance(getattr(packet, name), (int, float, bool, str))})
    return result


def test_admitted_air_held_cadence_uses_actual_native_clock_while_physics_keeps_advancing():
    ensure_repo_imports()
    import ef_py
    from python.rl.runtime.air_policy import (
        AIR_EXECUTION_ARTIFACT, create_air_execution_policy_agent,
    )
    from python.simulation.air.observation import build_air_scripted_observation

    facade, (ref, _) = _native_policy_worlds()
    decisions = []
    runtime = create_air_execution_policy_agent(
        policy_id=AIR_SCRIPTED_EXECUTION_MODEL_ID, artifact=AIR_EXECUTION_ARTIFACT.read_bytes(),
        decision_period_s=0.2,
        action_authorizer=lambda _a, context, dt: decisions.append((context["clock_s"], dt)) or True,
        instrument_state=lambda: facade.get_instrument_states_batch([ref])[0],
    )
    native = facade.get_agent_observations_batch([ref])[0]
    observation = build_air_scripted_observation(native, facade.get_instrument_states_batch([ref])[0])
    runtime.reset(context={"observation": observation, "phase_name": "stable_flight"}, episode_seed=23)
    clocks, reports, held_action = [], [], None
    try:
        for _ in range(12):
            native = facade.get_agent_observations_batch([ref])[0]
            clock = float(native.sim_time)
            observation = build_air_scripted_observation(native, facade.get_instrument_states_batch([ref])[0])
            result = runtime.step(
                observation={name: observation[name].tolist() for name in ("instruments", "mission")},
                clock_s=clock, context={"phase_name": "stable_flight"},
            )
            clocks.append(clock)
            reports.append(result.report)
            if result.report.action_source == DECISION_RUNTIME_ACTION_HELD:
                assert result.action is held_action
            held_action = result.action
            assignment = ef_py.WorldPilotActionAssignment()
            assignment.world_index, assignment.entity_id, assignment.action = 0, ref.entity_id, result.action
            facade.set_pilot_actions_batch([assignment])
            facade.step_batch()
            after = facade.get_agent_observations_batch([ref])[0]
            assert after.sim_time > native.sim_time
            assert (after.x, after.y, after.z) != (native.x, native.y, native.z)
        assert clocks[0] == 0 and all(a < b for a, b in zip(clocks, clocks[1:]))
        assert len(decisions) == 3
        assert sum(r.action_source == DECISION_RUNTIME_ACTION_HELD for r in reports) == 9
        assert decisions[0] == (0, 0)
        assert all(dt >= 0.2 for _, dt in decisions[1:])
        assert [r.decision_index for r in reports if r.action_source == DECISION_RUNTIME_ACTION_DECIDED] == [1, 2, 3]
    finally:
        runtime.close()


@pytest.mark.parametrize("legacy_body_only", [False, True], ids=["selected-resource", "legacy-body"])
def test_selectable_air_policy_native_parity_overhead_and_fail_closed(monkeypatch, legacy_body_only):
    ensure_repo_imports()
    import ef_py
    from python.rl.runtime.air_policy import (
        AIR_EXECUTION_ARTIFACT, AIR_EXECUTION_CHECKPOINT,
        admit_air_execution_policy, air_execution_policy_descriptor,
        create_air_execution_policy_agent,
    )
    from python.simulation.air.action import build_pilot_action
    from python.simulation.air.observation import build_air_scripted_observation
    from python.tasking_contracts.policy import PolicyCheckpointLoadError

    facade, refs = _native_policy_worlds()
    payload = AIR_EXECUTION_ARTIFACT.read_bytes()
    grants = {"open": True, "scope": "platform_control", "expires": 100.0}
    authorization_ns, projection_calls = [], []

    def authorize(_action, context, _dt):
        started = perf_counter_ns()
        allowed = (grants["open"] and grants["scope"] == context["authority_scope"]
                   and context["clock_s"] <= grants["expires"])
        authorization_ns.append(perf_counter_ns() - started)
        return True if allowed else "air.owner.action_forbidden"

    def instruments():
        projection_calls.append(True)
        return facade.get_instrument_states_batch([refs[0]])[0]

    def create(**overrides):
        kwargs = dict(policy_id=AIR_SCRIPTED_EXECUTION_MODEL_ID, artifact=payload,
                      action_authorizer=authorize, instrument_state=instruments,
                      legacy_body_only=legacy_body_only)
        kwargs.update(overrides)
        return create_air_execution_policy_agent(**kwargs)

    initial = [_native_policy_state(facade, ref) for ref in refs]
    # Provenance is checked against owner-pinned metadata, independently of bytes.
    for checkpoint in (None, replace(AIR_EXECUTION_CHECKPOINT, owner_ref="untrusted"),
                       replace(AIR_EXECUTION_CHECKPOINT, artifact_sha256="a" * 64)):
        with pytest.raises(ValueError, match="provenance_unverified"):
            create(checkpoint=checkpoint)
    with pytest.raises(PolicyCheckpointLoadError, match="digest_mismatch"):
        create(artifact=payload + b"tampered")
    with pytest.raises(ValueError):
        create(policy_id=AIR_SCRIPTED_ENGAGEMENT_MODEL_ID)

    policy = air_execution_policy_descriptor()
    field = policy.observation.required[0]
    bad_fields = (
        replace(field, name="missing.required"), replace(field, shape=(41,)),
        replace(field, unit="wrong_unit"), replace(field, source_layer="world_truth"),
    )
    rejected = [replace(policy, observation=replace(policy.observation, required=(bad,)))
                for bad in bad_fields]
    rejected += [replace(policy, observation=replace(policy.observation, major=2),
                         checkpoint=replace(AIR_EXECUTION_CHECKPOINT, observation_major=2)),
                 replace(policy, metadata={"author_labels": ["human", "commander", "community.new"]},
                         action=replace(policy.action, authority_scope="mission_command"))]
    codes = ("required_field_missing", "field_semantics_mismatch", "field_semantics_mismatch",
             "field_semantics_mismatch", "version_major_mismatch", "authority_scope_unauthorized")
    for descriptor, code in zip(rejected, codes):
        admission = admit_air_execution_policy(
            descriptor, checkpoint=AIR_EXECUTION_CHECKPOINT,
        )
        assert not admission.admitted
        assert any(code in item for item in admission.diagnostics)
        loaded = []
        with pytest.raises(ValueError, match="runtime_binding_not_admitted"):
            PolicyRuntimeBinding.from_checkpoint_artifact(
                descriptor, admission, payload, owner_loader=lambda data: loaded.append(data),
                bounds=((-1, 1),) * 4, timing="window",
            )
        assert not loaded
    assert not projection_calls
    assert [_native_policy_state(facade, ref) for ref in refs] == initial

    admission_ns = []
    for _ in range(26):
        started = perf_counter_ns()
        candidate = create()
        admission_ns.append(perf_counter_ns() - started)
        candidate.close()
    runtime = create()
    baseline = DecisionRuntimeAgent(runtime.spec, AIR_SCRIPTED_MODEL_REGISTRY.create_for(
        domain="air", role_id="autopilot_controller", policy_id=AIR_SCRIPTED_EXECUTION_MODEL_ID,
        action_dim=4, dt=0.05,
    ))

    def observe(index):
        return build_air_scripted_observation(
            facade.get_agent_observations_batch([refs[index]])[0],
            facade.get_instrument_states_batch([refs[index]])[0],
        )

    for agent in (runtime, baseline):
        agent.reset(context={"observation": observe(0), "phase_name": "stable_flight"}, episode_seed=23)
    policy_ns, baseline_ns, native_ns = [], [], []
    try:
        for index in range(40):
            clock = index * 0.05
            obs = observe(0)
            visible = {name: obs[name].tolist() for name in ("instruments", "mission")}
            start = perf_counter_ns()
            actual = runtime.step(observation=visible, clock_s=clock,
                                  context={"phase_name": "stable_flight"}).action
            policy_ns.append(perf_counter_ns() - start)
            direct_obs = observe(1)
            start = perf_counter_ns()
            expected = baseline.step(observation=direct_obs, clock_s=clock,
                                     context={"phase_name": "stable_flight"}).action
            expected = build_pilot_action(expected, action_mode="takeoff4", instrument_state=(
                facade.get_instrument_states_batch([refs[1]])[0]))
            baseline_ns.append(perf_counter_ns() - start)
            assert {name: getattr(actual, name) for name in dir(actual) if not name.startswith("_")
                    and not callable(getattr(actual, name))} == {
                name: getattr(expected, name) for name in dir(expected) if not name.startswith("_")
                and not callable(getattr(expected, name))}
            assignments = []
            for ref, action in zip(refs, (actual, expected)):
                assignment = ef_py.WorldPilotActionAssignment()
                assignment.world_index, assignment.entity_id = ref.world_index, ref.entity_id
                assignment.action = action
                assignments.append(assignment)
            facade.set_pilot_actions_batch(assignments)
            start = perf_counter_ns()
            facade.step_batch()
            native_ns.append(perf_counter_ns() - start)
            assert _native_policy_state(facade, refs[0]) == _native_policy_state(facade, refs[1])
        assert _native_policy_state(facade, refs[0]) != initial[0]
        state = [_native_policy_state(facade, ref) for ref in refs]
        projections = len(projection_calls)
        visible = {name: observe(0)[name].tolist() for name in ("instruments", "mission")}
        for invalid in ({"mission": visible["mission"]}, {**visible, "instruments": [0.0]}):
            with pytest.raises(ValueError, match="field_(value_missing|shape_mismatch)"):
                runtime.step(observation=invalid, clock_s=2)
        for key, value in (("open", False), ("scope", "mission_command"), ("expires", -1)):
            runtime.reset(context={"observation": obs, "phase_name": "stable_flight"}, episode_seed=23)
            original = grants[key]
            grants[key] = value
            with pytest.raises(ValueError, match="action_forbidden"):
                runtime.step(observation=visible, clock_s=2)
            grants[key] = original
            assert runtime.status == DECISION_RUNTIME_STATUS_READY
            with pytest.raises(RuntimeError, match="must be reset"):
                runtime.step(observation=visible, clock_s=2)
        runtime.reset(context={"observation": obs, "phase_name": "stable_flight"}, episode_seed=23)
        monkeypatch.setattr(runtime.model.model, "decide", lambda **_kwargs: np.asarray([2, 0, 0, 1]))
        with pytest.raises(ValueError, match="action_out_of_bounds"):
            runtime.step(observation=visible, clock_s=2)
        assert len(projection_calls) == projections
        assert [_native_policy_state(facade, ref) for ref in refs] == state
        # Warmup excluded; descriptive local timings, never a noisy CI threshold.
        measured = {"admission_median_ms": median(admission_ns[1:]) / 1e6,
                    "decision_authorization_projection_median_ms": median(policy_ns[5:]) / 1e6,
                    "direct_decision_projection_median_ms": median(baseline_ns[5:]) / 1e6,
                    "authorization_median_ms": median(authorization_ns[5:40]) / 1e6,
                    "native_two_world_step_median_ms": median(native_ns[5:]) / 1e6}
        overhead = (median(policy_ns[5:]) - median(baseline_ns[5:])) / 1e6
        measured.update(overhead_median_ms=overhead,
                        overhead_ratio=overhead / measured["native_two_world_step_median_ms"])
        print("RFC238_AIR_METRICS=" + json.dumps(measured, sort_keys=True))
    finally:
        runtime.close()
        baseline.close()
    assert runtime.model.model._closed


def test_naval_policy_consumer_executes_native_station_hold_with_external_authority():
    ensure_repo_imports()
    from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv
    from python.tasking_contracts.policy import admit_policy

    root = Path(__file__).resolve().parents[3]
    env = WorldBatchVecEnv(
        scenario_path=str(root / "scenarios/naval/ddg51_take1_screen_contact_report_v1.json"),
        n_envs=2, action_mode="naval_station3", mission_obs_mode="basic", include_visual=False,
    )
    role, scope, interface = "naval_warfare_commander", "naval_station_command", "naval_station3"
    policy = PolicyDescriptor(
        NAVAL_STATION_HOLD_MODEL_ID, "1",
        ObservationContract("naval.station_hold", 1, 0),
        ActionContract(interface, 1, 0, 3, scope),
    )
    owner = AgentBinding(role, frozenset({"agent_observation"}), frozenset({interface}), frozenset({scope}))

    def admit(descriptor, grants=owner):
        return admit_policy(descriptor, grants, field_catalogue={}, observation_version=(1, 0),
                            action_versions={interface: (1, 0)}, action_dimensions={interface: 3})

    admission = admit(policy)
    assert admission.admitted
    assert not admit(policy, replace(owner, allowed_authority_scopes=frozenset())).admitted
    assert not admit(replace(policy, action=replace(policy.action, authority_scope="weapon_release"))).admitted
    open_mask = [True]

    def authorize(_action, context, _dt):
        # Existing Naval domain endpoint keeps station geometry, normalization,
        # command synchronization and native execution. Only its owner grants
        # this bounded N4 station surface; categories are never consulted.
        import ef_py

        task = env._handles[0].loader.task_order
        return (open_mask[0] and context["authority_scope"] == scope
                and task.service_profile == ef_py.ServiceProfile.Navy
                and task.task_family == ef_py.TaskFamily.Escort)

    model = NAVAL_SCRIPTED_MODEL_REGISTRY.create_for(
        domain="naval", role_id=role, policy_id=NAVAL_STATION_HOLD_MODEL_ID, action_dim=3,
    )
    binding = PolicyRuntimeBinding(
        policy, admission, model, bounds=((-1, 1),) * 3, timing="window",
        action_values=lambda values: values.tolist(), action_authorizer=authorize,
    )
    runtime = DecisionRuntimeAgent(DecisionRuntimeAgentSpec(
        "naval:screen", policy.policy_id, "naval", role, authority_scope=scope,
    ), binding)
    try:
        env.seed(23)
        env.reset()
        facade = env._runtime_adapter.facade
        import ef_py

        refs = []
        for index, handle in enumerate(env._handles):
            ref = ef_py.WorldEntityRef()
            ref.world_index, ref.entity_id = index, handle.agent_id
            refs.append(ref)
        initial = _native_policy_state(facade, refs[0])
        runtime.reset(episode_seed=23)
        # Real maintained Gym/facade path consumes the authorized policy action.
        for index in range(4):
            action = runtime.step(observation={}, clock_s=float(index)).action
            np.testing.assert_array_equal(action, np.zeros(3, dtype=np.float32))
            env.step(np.asarray([action, np.zeros(3, dtype=np.float32)], dtype=np.float32))
            assert _native_policy_state(facade, refs[0]) == _native_policy_state(facade, refs[1])
        assert _native_policy_state(facade, refs[0]) != initial
        before = [_native_policy_state(facade, ref) for ref in refs]
        open_mask[0] = False
        with pytest.raises(ValueError, match="action_owner_rejected"):
            runtime.step(observation={}, clock_s=4)
        assert [_native_policy_state(facade, ref) for ref in refs] == before
    finally:
        runtime.close()
        env.close()
    assert model._closed


def _air_observation() -> dict[str, np.ndarray]:
    instruments = np.zeros((31,), dtype=np.float32)
    instruments[0] = 120.0
    instruments[2] = 50.0
    instruments[3] = 50.0
    instruments[9] = 90.0
    instruments[30] = 90.0
    return {
        "instruments": instruments,
        "mission": np.asarray([1.0, 90.0, 1000.0, 120.0], dtype=np.float32),
    }


@pytest.mark.parametrize("domain", ["air", "naval"])
def test_maintained_models_preserve_policy_migration_parity_and_live_authorization(domain) -> None:
    if domain == "air":
        registry = AIR_SCRIPTED_MODEL_REGISTRY
        model_id, role, scope = AIR_SCRIPTED_EXECUTION_MODEL_ID, "autopilot_controller", "platform_control"
        dimension = 4
        fields = (
            FieldSpec("instruments", "Float32", (31,)), FieldSpec("mission", "Float32", (4,)),
        )
        owner_observation = _air_observation()
        visible = {name: value.tolist() for name, value in owner_observation.items()}
        reset_context = {"observation": owner_observation, "phase_name": "scramble"}
    else:
        registry = NAVAL_SCRIPTED_MODEL_REGISTRY
        model_id, role, scope = NAVAL_STATION_HOLD_MODEL_ID, "naval_warfare_commander", "naval_station_command"
        dimension, fields = 3, ()
        owner_observation, visible, reset_context = None, {}, {"scenario": "n4"}
    spec = DecisionRuntimeAgentSpec(
        "agent", model_id, domain, role, decision_period_s=1, authority_scope=scope,
    )
    policy = PolicyDescriptor(
        model_id, "1",
        ObservationContract(f"{domain}.qualification", 1, 0, required=fields),
        ActionContract(f"{domain}.qualification.action", 1, 0, dimension, scope),
    )
    admission = admit_policy(
        policy,
        AgentBinding(role, frozenset({"agent_observation"}),
                     frozenset({policy.action.interface_ref}), frozenset({scope})),
        field_catalogue={field.name: field for field in fields}, observation_version=(1, 0),
        action_versions={policy.action.interface_ref: (1, 0)},
        action_dimensions={policy.action.interface_ref: dimension},
        action_timings={policy.action.interface_ref: "window"},
    )
    assert admission.admitted
    raw_models = [registry.create_for(
        domain=domain, role_id=role, policy_id=model_id, action_dim=dimension,
    ) for _ in range(2)]
    authorized, projected = [], []

    def authorize(_action, context, _dt):
        authorized.append(context["clock_s"])
        return True if context.get("allowed") else "policy.action_mask_closed"

    def project_observation(values, _sources):
        return {field.name: np.asarray(value, dtype=np.float32) for field, value in zip(fields, values)}

    def project_action(action):
        projected.append(action)
        return action

    bound = PolicyRuntimeBinding(
        policy, admission, raw_models[1], bounds=((-1, 1),) * dimension, timing="window",
        observation_projector=project_observation, action_values=lambda action: action.tolist(),
        action_authorizer=authorize, action_projector=project_action,
    )
    direct, migrated = [DecisionRuntimeAgent(spec, model) for model in (raw_models[0], bound)]
    try:
        for runtime in (direct, migrated):
            runtime.reset(context=reset_context, episode_seed=23)
        for clock in (0, 0.1, 1):
            expected = direct.step(observation=owner_observation, clock_s=clock)
            actual = migrated.step(observation=visible, clock_s=clock, context={"allowed": True})
            np.testing.assert_array_equal(actual.action, expected.action)
            assert actual.report == expected.report
        assert authorized == [0, 1]
        with pytest.raises(ValueError, match="policy.action_mask_closed"):
            migrated.step(observation=visible, clock_s=2, context={"allowed": False})
        assert authorized == [0, 1, 2]
        assert len(projected) == 2
    finally:
        direct.close()
        migrated.close()
    assert all(model._closed for model in raw_models)


def test_scripted_runtime_spec_constructor_covers_all_maintained_domains() -> None:
    specs = (
        DecisionRuntimeAgentSpec(
            agent_id="air:lead",
            policy_id=AIR_SCRIPTED_EXECUTION_MODEL_ID,
            domain="air",
            role_id="autopilot_controller",
        ),
        DecisionRuntimeAgentSpec(
            agent_id="naval:screen",
            policy_id=NAVAL_STATION_HOLD_MODEL_ID,
            domain="naval",
            role_id="naval_warfare_commander",
        ),
        DecisionRuntimeAgentSpec(
            agent_id="joint:director",
            policy_id="joint.scripted_coordination.v1",
            domain="joint",
            role_id="joint_coordination_director",
        ),
    )

    assert tuple(spec.domain for spec in specs) == ("air", "naval", "joint")


def test_air_and_naval_models_share_one_runtime_roster_envelope() -> None:
    air_agent_id = "air:lead"
    naval_agent_id = "naval:screen"
    air_model = AIR_SCRIPTED_MODEL_REGISTRY.create_for(
        domain="air",
        role_id="autopilot_controller",
        policy_id=AIR_SCRIPTED_EXECUTION_MODEL_ID,
        action_dim=17,
        dt=0.05,
    )
    naval_model = NAVAL_SCRIPTED_MODEL_REGISTRY.create_for(
        domain="naval",
        role_id="naval_warfare_commander",
        policy_id=NAVAL_STATION_HOLD_MODEL_ID,
        action_dim=3,
    )
    roster = DecisionRuntimeRoster(
        (
            DecisionRuntimeAgent(
                DecisionRuntimeAgentSpec(
                    agent_id=air_agent_id,
                    policy_id=AIR_SCRIPTED_EXECUTION_MODEL_ID,
                    domain="air",
                    role_id="autopilot_controller",
                    decision_period_s=1.0,
                    authority_scope="platform_control",
                ),
                air_model,
            ),
            DecisionRuntimeAgent(
                DecisionRuntimeAgentSpec(
                    agent_id=naval_agent_id,
                    policy_id=NAVAL_STATION_HOLD_MODEL_ID,
                    domain="naval",
                    role_id="naval_warfare_commander",
                    decision_period_s=1.0,
                    authority_scope="naval_station_command",
                ),
                naval_model,
            ),
        )
    )
    try:
        roster.reset(
            context_by_agent={
                air_agent_id: {"observation": _air_observation(), "phase_name": "scramble"},
                naval_agent_id: {"scenario": "n4"},
            },
            episode_seed=7,
        )
        first = roster.step(
            observations={air_agent_id: _air_observation(), naval_agent_id: None},
            clock_s=0.0,
            observation_versions={air_agent_id: "air:0", naval_agent_id: "naval:0"},
        )
        second = roster.step(
            observations={air_agent_id: _air_observation(), naval_agent_id: None},
            clock_s=0.1,
            observation_versions={air_agent_id: "air:1", naval_agent_id: "naval:1"},
        )
        assert list(first) == [air_agent_id, naval_agent_id]
        assert first[air_agent_id].report.domain == "air"
        assert first[naval_agent_id].report.domain == "naval"
        assert first[air_agent_id].report.action_source == DECISION_RUNTIME_ACTION_DECIDED
        assert first[naval_agent_id].report.action_source == DECISION_RUNTIME_ACTION_DECIDED
        assert second[air_agent_id].report.action_source == DECISION_RUNTIME_ACTION_HELD
        assert second[naval_agent_id].report.action_source == DECISION_RUNTIME_ACTION_HELD
        assert first[air_agent_id].action.shape == (17,)
        assert first[naval_agent_id].action.shape == (3,)
        assert roster.agent(air_agent_id).replay_identity.endswith("seed=7:reset=1")
        assert roster.agent(naval_agent_id).replay_identity.endswith("seed=7:reset=1")
    finally:
        roster.close()


def test_one_air_roster_can_route_execution_engagement_and_ew_roles() -> None:
    engagement_id = "air:engagement"
    ew_id = "air:ew"
    air_obs = _air_observation()
    combat_mission = np.zeros((mission_observation_dim(AIR_COMBAT_C2_ROE_V2),), dtype=np.float32)
    for name in (
        "authorization_to_fire",
        "target_contact_present",
        "fire_mask_open",
        "launch_window_open",
        "shot_budget_remaining",
    ):
        combat_mission[mission_observation_field_index(AIR_COMBAT_C2_ROE_V2, name)] = 1.0
    engagement_obs = {**air_obs, "mission": combat_mission}
    ew_obs = {**air_obs, "rwr": np.asarray([[45.0, 0.8, 1.0, 1.0]], dtype=np.float32)}
    engagement_model = AIR_SCRIPTED_MODEL_REGISTRY.create_for(
        domain="air",
        role_id="air_tactical_engagement_controller",
        policy_id=AIR_SCRIPTED_ENGAGEMENT_MODEL_ID,
        action_dim=17,
        dt=0.05,
        # Since 20fb170a the engagement model fires only from a declared
        # station; the fixture loadout exposes station 1.
        weapon_station_id=1,
    )
    ew_model = AIR_SCRIPTED_MODEL_REGISTRY.create_for(
        domain="air",
        role_id="air_ew_action_controller",
        policy_id=AIR_SCRIPTED_EW_ACTION_MODEL_ID,
        dt=0.05,
    )
    roster = DecisionRuntimeRoster(
        (
            DecisionRuntimeAgent(
                DecisionRuntimeAgentSpec(
                    agent_id=engagement_id,
                    policy_id=AIR_SCRIPTED_ENGAGEMENT_MODEL_ID,
                    domain="air",
                    role_id="air_tactical_engagement_controller",
                    decision_period_s=1.0,
                    authority_scope="air_weapons_c2",
                ),
                engagement_model,
            ),
            DecisionRuntimeAgent(
                DecisionRuntimeAgentSpec(
                    agent_id=ew_id,
                    policy_id=AIR_SCRIPTED_EW_ACTION_MODEL_ID,
                    domain="air",
                    role_id="air_ew_action_controller",
                    decision_period_s=1.0,
                    authority_scope="air_ew_response",
                ),
                ew_model,
            ),
        )
    )
    try:
        roster.reset(
            context_by_agent={
                engagement_id: {"observation": engagement_obs, "phase_name": "scramble"},
                ew_id: {
                    "observation": ew_obs,
                    "phase_name": "scramble",
                    "response_doctrine": "countermeasure_ready",
                },
            },
            episode_seed=7,
        )
        first = roster.step(
            observations={engagement_id: engagement_obs, ew_id: ew_obs},
            clock_s=0.0,
            observation_versions={engagement_id: "air:combat:0", ew_id: "air:ew:0"},
            context_by_agent={ew_id: {"response_doctrine": "countermeasure_ready"}},
        )
        second = roster.step(
            observations={engagement_id: engagement_obs, ew_id: ew_obs},
            clock_s=0.1,
            observation_versions={engagement_id: "air:combat:1", ew_id: "air:ew:1"},
            context_by_agent={ew_id: {"response_doctrine": "countermeasure_ready"}},
        )
        assert list(first) == [engagement_id, ew_id]
        assert first[engagement_id].action.shape == (17,)
        assert first[ew_id].action.shape == (14,)
        assert float(first[engagement_id].action[14]) == 1.0
        assert np.allclose(first[ew_id].action[12:14], np.asarray([1.0, 1.0], dtype=np.float32))
        assert second[engagement_id].report.action_source == DECISION_RUNTIME_ACTION_HELD
        assert second[ew_id].report.action_source == DECISION_RUNTIME_ACTION_HELD
    finally:
        roster.close()


def test_air_host_input_and_automation_share_admission_actions_and_real_native_outcome():
    ensure_repo_imports()
    import ef_py

    from python.rl.runtime.air_policy import (
        AIR_EXECUTION_ARTIFACT, AIR_EXECUTION_CHECKPOINT, create_air_execution_input_agent,
        create_air_execution_policy_agent,
    )
    from python.simulation.air.observation import build_air_scripted_observation

    facade, refs = _native_policy_worlds()
    source_outputs = []
    visible_fields = []
    grants = {"open": True}

    def authorize(_action, context, _dt):
        return grants["open"] and context["authority_scope"] == "platform_control"

    def read_input(observation, context, dt):
        visible_fields.append(set(observation))
        assert "world_truth_secret" not in observation
        assert "policy_checkpoint_sha256" not in context
        return source_outputs[-1]

    automated = create_air_execution_policy_agent(
        policy_id=AIR_EXECUTION_CHECKPOINT.policy_id, artifact=AIR_EXECUTION_ARTIFACT.read_bytes(),
        action_authorizer=authorize, instrument_state=lambda: facade.get_instrument_states_batch([refs[0]])[0],
    )
    host_input = create_air_execution_input_agent(
        policy_id="owner.operator-input.v1", read_input=read_input, action_authorizer=authorize,
        instrument_state=lambda: facade.get_instrument_states_batch([refs[1]])[0],
    )
    controller = automated.model.model
    decide = controller.decide

    def capture(**kwargs):
        value = decide(**kwargs)
        source_outputs.append(value.copy())
        return value

    controller.decide = capture

    def observe(index):
        raw = build_air_scripted_observation(
            facade.get_agent_observations_batch([refs[index]])[0],
            facade.get_instrument_states_batch([refs[index]])[0],
        )
        return {name: raw[name].tolist() for name in ("instruments", "mission")}

    try:
        for owner in (automated, host_input):
            owner.reset(context={"observation": observe(0), "phase_name": "stable_flight"}, episode_seed=23)
        for index in range(12):
            now = index * 0.05
            automatic_action = automated.step(observation=observe(0), clock_s=now,
                                              context={"phase_name": "stable_flight"}).action
            supplied = {**observe(1), "world_truth_secret": [999]}
            input_action = host_input.step(observation=supplied, clock_s=now).action
            assert {name: getattr(automatic_action, name) for name in dir(automatic_action)
                    if not name.startswith("_") and not callable(getattr(automatic_action, name))} == {
                        name: getattr(input_action, name) for name in dir(input_action)
                        if not name.startswith("_") and not callable(getattr(input_action, name))}
            assignments = []
            for reference, action in zip(refs, (automatic_action, input_action)):
                assignment = ef_py.WorldPilotActionAssignment()
                assignment.world_index, assignment.entity_id = reference.world_index, reference.entity_id
                assignment.action = action
                assignments.append(assignment)
            facade.set_pilot_actions_batch(assignments)
            facade.step_batch()
            assert _native_policy_state(facade, refs[0]) == _native_policy_state(facade, refs[1])
        assert visible_fields and all(fields == {"instruments", "mission"} for fields in visible_fields)
        grants["open"] = False
        before = [_native_policy_state(facade, reference) for reference in refs]
        for owner in (automated, host_input):
            with pytest.raises(ValueError, match="field_value_missing"):
                owner.step(observation={"mission": [0, 0, 0, 0]}, clock_s=1)
            with pytest.raises(ValueError, match="owner_rejected"):
                owner.step(observation=observe(0), clock_s=1)
            assert owner.status == DECISION_RUNTIME_STATUS_READY
            with pytest.raises(RuntimeError, match="must be reset"):
                owner.step(observation=observe(0), clock_s=1)
        grants["open"] = True
        for owner in (automated, host_input):
            owner.reset(context={"observation": observe(0), "phase_name": "stable_flight"}, episode_seed=23)
            assert owner.step(observation=observe(0), clock_s=1).report.decision_index == 1
        assert [_native_policy_state(facade, reference) for reference in refs] == before
        assert host_input.model.policy.checkpoint is None
    finally:
        automated.close()
        host_input.close()


@pytest.mark.parametrize("withdraw", [False, True], ids=["return-to-script", "withdraw-during-input"])
def test_periodic_air_roster_switches_actual_resource_and_host_input_at_held_boundary(withdraw):
    ensure_repo_imports()
    import ef_py

    from python.rl.runtime.air_continuation import capture_air_policy_checkpoint
    from python.rl.runtime.air_input import AirExecutionInputRecorder
    from python.rl.runtime.air_policy import (
        AIR_EXECUTION_ARTIFACT, create_air_execution_input_agent, create_air_execution_policy_agent,
    )
    from python.simulation.air.observation import build_air_scripted_observation

    facade, (ref, _) = _native_policy_worlds()
    allowed = True
    checks = []
    period = 0.2

    def authorize(_action, context, dt):
        checks.append((context["policy_id"], context["clock_s"], dt, allowed))
        return allowed and context["authority_scope"] == "platform_control"

    def instruments():
        return facade.get_instrument_states_batch([ref])[0]

    def observe():
        native = facade.get_agent_observations_batch([ref])[0]
        raw = build_air_scripted_observation(native, instruments())
        return native.sim_time, {name: raw[name].tolist() for name in ("instruments", "mission")}

    def script():
        return create_air_execution_policy_agent(
            policy_id=AIR_SCRIPTED_EXECUTION_MODEL_ID, artifact=AIR_EXECUTION_ARTIFACT.read_bytes(),
            action_authorizer=authorize, instrument_state=instruments, decision_period_s=period,
        )

    def submit(result):
        assert allowed and result.report.action_source == DECISION_RUNTIME_ACTION_DECIDED
        item = ef_py.WorldPilotActionAssignment()
        item.world_index, item.entity_id, item.action = ref.world_index, ref.entity_id, result.action
        facade.set_pilot_actions_batch([item])
        facade.step_batch()

    def read_input(observation, context, dt):
        nonlocal allowed
        assert set(observation) == {"mission", "instruments"} and dt == 0
        assert "policy_checkpoint_sha256" not in context and context["agent_id"] == "air:execution"
        allowed = not withdraw
        return (0.0, 0.0, 0.0, 0.5)

    recorder = AirExecutionInputRecorder(source_id="selected-host", read_input=read_input)

    def host(cadence):
        return create_air_execution_input_agent(
            policy_id="host-input", read_input=recorder, action_authorizer=authorize,
            instrument_state=instruments, decision_period_s=cadence,
        )

    first = script()
    roster = DecisionRuntimeRoster([first])
    try:
        start, observation = observe()
        first.reset(context={"observation": observation, "phase_name": "stable_flight"}, episode_seed=23)
        previous = roster.capture_member("air:execution")
        initial = first.step(observation=observation, clock_s=start, context={"phase_name": "stable_flight"})
        submit(initial)
        now, observation = observe()
        assert start < now < start + period
        held = first.step(observation=observation, clock_s=now)
        assert held.report.action_source == DECISION_RUNTIME_ACTION_HELD and held.action is initial.action
        capture_air_policy_checkpoint(roster, previous)
        before = _native_policy_state(facade, ref)
        wrong = host(0.0)
        try:
            with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_replacement_incompatible"):
                roster.replace_member(previous, wrong)
            assert roster.agent(previous) is first and not recorder.receipts
        finally:
            wrong.close()
        operator = host(period)
        roster.replace_member(previous, operator)
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
            capture_air_policy_checkpoint(roster, previous)
        assert first.status == "closed" and operator.status == "ready"
        operator.reset(episode_seed=23)
        current = roster.capture_member("air:execution")
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_resource_unsupported"):
            capture_air_policy_checkpoint(roster, current)
        assert _native_policy_state(facade, ref) == before and not recorder.receipts
        request = dict(observation={**observation, "world_truth_secret": [999]}, clock_s=now)
        if withdraw:
            with pytest.raises(ValueError, match="owner_rejected"):
                roster.agent(current).step(**request)
            assert checks[-1] == ("host-input", now, 0, False) and len(recorder.receipts) == 1
            assert operator.status == "ready" and _native_policy_state(facade, ref) == before
            with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
                roster.agent(current)
            return
        decision = roster.agent(current).step(**request)
        assert decision.report.decision_index == 1 and decision.report.dt_s == 0
        assert decision.action is not held.action and decision.action.throttle == 0.5
        assert checks[-1] == ("host-input", now, 0, True)
        submit(decision)
        later, observation = observe()
        assert now < later < now + period
        again = operator.step(observation=observation, clock_s=later)
        assert again.report.action_source == DECISION_RUNTIME_ACTION_HELD and again.action is decision.action
        assert len(recorder.receipts) == 1 and len(checks) == 2
        fresh = script()
        roster.replace_member(current, fresh)
        assert operator.status == "closed" and fresh.status == "ready"
        fresh.reset(context={"observation": observation, "phase_name": "stable_flight"}, episode_seed=23)
        replacement = roster.capture_member("air:execution")
        result = roster.agent(replacement).step(observation=observation, clock_s=later,
                                                context={"phase_name": "stable_flight"})
        assert result.report.decision_index == 1 and result.report.dt_s == 0
        assert checks[-1] == (AIR_SCRIPTED_EXECUTION_MODEL_ID, later, 0, True)
        capture_air_policy_checkpoint(roster, replacement)
        submit(result)
        assert observe()[0] > later and len(recorder.receipts) == 1
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
            roster.agent(previous)  # Same scripted identity and reset index, different epoch.
    finally:
        roster.close()


def test_air_recorded_callback_replay_reproduces_actual_native_trajectory_with_fresh_rights():
    ensure_repo_imports()
    import ef_py

    from python.rl.runtime.air_input import AirExecutionInputRecorder, AirExecutionInputReplay
    from python.rl.runtime.air_policy import (
        AIR_EXECUTION_ARTIFACT, AIR_EXECUTION_CHECKPOINT, create_air_execution_input_agent,
        create_air_execution_policy_agent,
    )
    from python.simulation.air.observation import build_air_scripted_observation

    def observe(facade, ref):
        raw = build_air_scripted_observation(facade.get_agent_observations_batch([ref])[0],
                                           facade.get_instrument_states_batch([ref])[0])
        return {name: raw[name].tolist() for name in ("instruments", "mission")}

    def step_native(facade, refs, actions):
        assignments = []
        for ref, action in zip(refs, actions):
            assignment = ef_py.WorldPilotActionAssignment()
            assignment.world_index, assignment.entity_id, assignment.action = ref.world_index, ref.entity_id, action
            assignments.append(assignment)
        facade.set_pilot_actions_batch(assignments)
        facade.step_batch()

    facade, refs = _native_policy_worlds()
    values = []
    recorder = AirExecutionInputRecorder(source_id="host:recorded-control", read_input=lambda *_: values[-1])
    automated = create_air_execution_policy_agent(
        policy_id=AIR_EXECUTION_CHECKPOINT.policy_id, artifact=AIR_EXECUTION_ARTIFACT.read_bytes(),
        action_authorizer=lambda *_: True, instrument_state=lambda: facade.get_instrument_states_batch([refs[0]])[0],
    )
    live = create_air_execution_input_agent(
        policy_id="host-input", read_input=recorder, action_authorizer=lambda *_: True,
        instrument_state=lambda: facade.get_instrument_states_batch([refs[1]])[0],
    )
    controller = automated.model.model
    decide = controller.decide

    def capture(**options):
        value = decide(**options)
        values.append(value.copy())
        return value

    controller.decide = capture
    expected = []
    try:
        automated.reset(context={"observation": observe(facade, refs[0]), "phase_name": "stable_flight"}, episode_seed=23)
        live.reset(episode_seed=23)
        for index in range(12):
            now = index * 0.05
            action = automated.step(observation=observe(facade, refs[0]), clock_s=now,
                                    context={"phase_name": "stable_flight"}).action
            supplied = live.step(observation={**observe(facade, refs[1]), "hidden": [999]},
                                 clock_s=now, observation_version=f"obs:{index}").action
            step_native(facade, refs, (action, supplied))
            assert _native_policy_state(facade, refs[0]) == _native_policy_state(facade, refs[1])
            expected.append(_native_policy_state(facade, refs[1]))
    finally:
        automated.close()
        live.close()
    assert len(recorder.receipts) == 12

    destination, new_refs = _native_policy_worlds()
    replay = AirExecutionInputReplay(recorder.receipts, source_id="host:recorded-control")
    rights = {"open": True}
    calls = []
    restored_input = create_air_execution_input_agent(
        policy_id="host-input", read_input=replay,
        action_authorizer=lambda *_: calls.append(rights["open"]) or rights["open"],
        instrument_state=lambda: destination.get_instrument_states_batch([new_refs[0]])[0],
    )
    try:
        restored_input.reset(episode_seed=23)
        for index in range(12):
            result = restored_input.step(observation=observe(destination, new_refs[0]), clock_s=index * 0.05,
                                         observation_version=f"obs:{index}")
            assert result.report.action_source == "decided"
            step_native(destination, new_refs[:1], (result.action,))
            assert _native_policy_state(destination, new_refs[0]) == expected[index]
        assert calls == [True] * 12 and replay.consumed == 12
    finally:
        restored_input.close()

    # Same evidence in another freshly selected owner confers no current rights.
    denied_facade, denied_refs = _native_policy_worlds()
    denied_replay = AirExecutionInputReplay(recorder.receipts, source_id="host:recorded-control")
    denied = create_air_execution_input_agent(
        policy_id="host-input", read_input=denied_replay, action_authorizer=lambda *_: False,
        instrument_state=lambda: pytest.fail("revoked input reached native projection"),
    )
    try:
        denied.reset(episode_seed=23)
        before = _native_policy_state(denied_facade, denied_refs[0])
        with pytest.raises(ValueError, match="owner_rejected"):
            denied.step(observation=observe(denied_facade, denied_refs[0]), clock_s=0, observation_version="obs:0")
        assert denied_replay.consumed == 1
        assert _native_policy_state(denied_facade, denied_refs[0]) == before
    finally:
        denied.close()
