from __future__ import annotations

import numpy as np
import pytest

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
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeRoster,
)
from python.tasking_contracts.policy import (
    ActionContract, AgentBinding, FieldSpec, ObservationContract,
    PolicyDescriptor, PolicyRuntimeBinding,
)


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
        f"qualification.{domain}", "1", ("community.unknown", "commander"),
        ObservationContract(f"{domain}.qualification", 1, 0, required=fields),
        ActionContract(f"{domain}.qualification.action", 1, 0, dimension, scope),
        legacy_model_kind="scripted",
    )
    admission = spec.legacy_adapter.admit_policy(
        registry, policy,
        AgentBinding(role, frozenset({"agent_observation"}),
                     frozenset({policy.action.interface_ref}), frozenset({scope})),
        field_catalogue={field.name: field for field in fields}, observation_version=(1, 0),
        action_versions={policy.action.interface_ref: (1, 0)},
        action_dimensions={policy.action.interface_ref: dimension},
        action_timings={policy.action.interface_ref: "window"},
    )
    assert admission.admitted
    raw_models = [registry.create_for(
        domain=domain, role_id=role, model_id=model_id, model_kind="scripted", action_dim=dimension,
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
            model_id=AIR_SCRIPTED_EXECUTION_MODEL_ID,
            domain="air",
            role_id="autopilot_controller",
        ),
        DecisionRuntimeAgentSpec(
            agent_id="naval:screen",
            model_id=NAVAL_STATION_HOLD_MODEL_ID,
            domain="naval",
            role_id="naval_warfare_commander",
        ),
        DecisionRuntimeAgentSpec(
            agent_id="joint:director",
            model_id="joint.scripted_coordination.v1",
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
        model_id=AIR_SCRIPTED_EXECUTION_MODEL_ID,
        action_dim=17,
        dt=0.05,
    )
    naval_model = NAVAL_SCRIPTED_MODEL_REGISTRY.create_for(
        domain="naval",
        role_id="naval_warfare_commander",
        model_id=NAVAL_STATION_HOLD_MODEL_ID,
        action_dim=3,
    )
    roster = DecisionRuntimeRoster(
        (
            DecisionRuntimeAgent(
                DecisionRuntimeAgentSpec(
                    agent_id=air_agent_id,
                    model_id=AIR_SCRIPTED_EXECUTION_MODEL_ID,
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
                    model_id=NAVAL_STATION_HOLD_MODEL_ID,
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
        model_id=AIR_SCRIPTED_ENGAGEMENT_MODEL_ID,
        action_dim=17,
        dt=0.05,
        # Since 20fb170a the engagement model fires only from a declared
        # station; the fixture loadout exposes station 1.
        weapon_station_id=1,
    )
    ew_model = AIR_SCRIPTED_MODEL_REGISTRY.create_for(
        domain="air",
        role_id="air_ew_action_controller",
        model_id=AIR_SCRIPTED_EW_ACTION_MODEL_ID,
        dt=0.05,
    )
    roster = DecisionRuntimeRoster(
        (
            DecisionRuntimeAgent(
                DecisionRuntimeAgentSpec(
                    agent_id=engagement_id,
                    model_id=AIR_SCRIPTED_ENGAGEMENT_MODEL_ID,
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
                    model_id=AIR_SCRIPTED_EW_ACTION_MODEL_ID,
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
