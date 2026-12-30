from __future__ import annotations

import numpy as np
import copy
import pickle
import pytest
from types import SimpleNamespace

from python.tasking_contracts.air.execution.model import (
    AIR_SCRIPTED_EXECUTION_MODEL_ID,
    AirScriptedExecutionModel,
)
from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
from python.tasking_contracts.common.decision_registry import Policy
from python.tasking_contracts.air.execution.landing import ScriptedLandingController
from gym_envs.leader_env_parts.scripted_exec import ScriptedExecutiveController


def _observation(*, altitude_agl_m: float = 50.0, command_code: int = 1) -> dict:
    instruments = np.zeros((31,), dtype=np.float32)
    instruments[0] = 120.0
    instruments[2] = altitude_agl_m
    instruments[3] = altitude_agl_m
    instruments[9] = 90.0
    instruments[30] = 90.0
    return {
        "instruments": instruments,
        "mission": np.asarray([command_code, 90.0, 1000.0, 120.0], dtype=np.float32),
    }


def test_air_model_is_a_neutral_scripted_lifecycle_consumer() -> None:
    model = AirScriptedExecutionModel(action_dim=17, dt=0.05)
    assert isinstance(model, Policy)

    obs = _observation()
    model.reset(context={"observation": obs, "phase_name": "scramble"})
    action = model.decide(observation=obs, context={"phase_name": "scramble"}, dt=0.05)
    assert action.shape == (17,)
    assert np.isfinite(action).all()
    assert model.active_mode == "takeoff"


def test_air_model_switches_phase_controllers_without_kernel_or_rl_access() -> None:
    model = AirScriptedExecutionModel(action_dim=17, dt=0.05, transition_alt_agl_m=140.0)
    takeoff = _observation(altitude_agl_m=80.0, command_code=1)
    departure = _observation(altitude_agl_m=180.0, command_code=1)
    landing = _observation(altitude_agl_m=40.0, command_code=4)

    model.reset(context={"observation": takeoff, "phase_name": "scramble"})
    model.step(takeoff, phase_name="scramble")
    assert model.active_mode == "takeoff"
    model.step(departure, phase_name="departure")
    assert model.active_mode == "stable_flight"
    model.step(landing, phase_name="landing_final")
    assert model.active_mode == "landing_ils"


@pytest.mark.parametrize(
    "mode_index",
    [0, 1, 2],
    ids=["takeoff", "stable-flight", "landing"],
)
def test_air_private_controller_checkpoint_restores_independent_future(mode_index: int) -> None:
    def checkpoint_observation(*, altitude_agl_m, command_code):
        obs = _observation(altitude_agl_m=altitude_agl_m, command_code=command_code)
        instruments = np.zeros(42, dtype=np.float32)
        instruments[:31] = obs["instruments"]
        instruments[0] = 90.0
        instruments[9] = 84.0
        instruments[30] = 85.0
        instruments[-4:] = (1.0, 0.15, -0.1, 1600.0)
        obs["instruments"] = instruments
        return obs

    commands = (
        (checkpoint_observation(altitude_agl_m=2.0, command_code=1), "scramble"),
        (checkpoint_observation(altitude_agl_m=180.0, command_code=1), "departure"),
        (checkpoint_observation(altitude_agl_m=35.0, command_code=4), "landing_final"),
    )
    source = AirScriptedExecutionModel(
        action_dim=17, dt=0.05, transition_alt_agl_m=140.0, runway_length_m=2400.0,
    )
    source.reset(context={"observation": commands[0][0], "phase_name": commands[0][1]})
    for observation, phase in commands[: mode_index + 1]:
        source.step(observation, phase_name=phase)

    checkpoint = source.snapshot()
    branch = AirScriptedExecutionModel(
        action_dim=17, dt=0.05, transition_alt_agl_m=140.0, runway_length_m=2400.0,
    )
    peer = AirScriptedExecutionModel(
        action_dim=17, dt=0.05, transition_alt_agl_m=140.0, runway_length_m=2400.0,
    )
    branch.restore(checkpoint)
    peer.restore(checkpoint)
    assert branch.active_mode == peer.active_mode == source.active_mode

    # Exercise the current mode first: switching alone resets its controller
    # and would hide a missing integrator in the checkpoint.
    future = (commands[mode_index],) * 3 + commands[mode_index + 1 :] + commands
    expected_actions = []
    for observation, phase in future:
        branch_action = branch.step(observation, phase_name=phase)
        peer_action = peer.step(observation, phase_name=phase)
        assert np.array_equal(branch_action, peer_action)
        expected_actions.append(branch_action)
    # Advancing either restored branch does not mutate the source owner.
    assert source.snapshot()._state == checkpoint._state
    for (observation, phase), expected_action in zip(future, expected_actions):
        assert np.array_equal(
            source.step(observation, phase_name=phase),
            expected_action,
        )


def test_air_private_checkpoint_is_opaque_and_restore_preflight_is_atomic() -> None:
    source = AirScriptedExecutionModel(action_dim=17, dt=0.05)
    observation = _observation(altitude_agl_m=30.0, command_code=4)
    source.reset(context={"observation": observation, "phase_name": "landing_final"})
    source.step(observation, phase_name="landing_final")
    checkpoint = source.snapshot()

    with pytest.raises(TypeError, match="checkpoint_not_transferable"):
        copy.copy(checkpoint)
    with pytest.raises(TypeError, match="checkpoint_not_transferable"):
        copy.deepcopy(checkpoint)
    with pytest.raises(TypeError, match="checkpoint_not_transferable"):
        pickle.dumps(checkpoint)

    incompatible = AirScriptedExecutionModel(action_dim=4, dt=0.05)
    with pytest.raises(ValueError, match="configuration_mismatch"):
        incompatible.restore(checkpoint)
    assert incompatible.takeoff_ctrl is incompatible.stable_ctrl is incompatible.landing_ctrl is None

    with pytest.raises(TypeError, match="checkpoint_kind"):
        incompatible.restore(object())
    assert incompatible.takeoff_ctrl is incompatible.stable_ctrl is incompatible.landing_ctrl is None

    prior = source.snapshot()
    with pytest.raises(RuntimeError, match="restore_requires_fresh_model"):
        source.restore(checkpoint)
    assert source.snapshot()._state == prior._state

    source.close()
    with pytest.raises(RuntimeError, match="snapshot_closed"):
        source.snapshot()


def test_air_private_checkpoint_retains_elapsed_decision_dt_not_invocation_count() -> None:
    observation = _observation(altitude_agl_m=800.0)
    source = AirScriptedExecutionModel(action_dim=4, dt=0.05)
    source.reset(context={"observation": observation})
    source.decide(observation=observation, context={}, dt=0.2)
    child = AirScriptedExecutionModel(action_dim=4, dt=0.05)
    child.restore(source.snapshot())
    for dt in (0.2, 0.0, 0.1, 0.35):
        assert np.array_equal(
            source.decide(observation=observation, context={}, dt=dt),
            child.decide(observation=observation, context={}, dt=dt),
        )


def test_air_private_checkpoint_rejects_uninitialized_failed_reset_and_closed_restore() -> None:
    source = AirScriptedExecutionModel(action_dim=4)
    with pytest.raises(RuntimeError, match="requires_completed_reset"):
        source.snapshot()
    # A failure after controller construction never publishes capture readiness.
    with pytest.raises(ValueError):
        source.reset(context={"observation": {"mission": ["not-a-number"]}})
    with pytest.raises(RuntimeError, match="requires_completed_reset"):
        source.snapshot()
    source.reset(context={"observation": _observation()})
    checkpoint = source.snapshot()
    source.close()
    child = AirScriptedExecutionModel(action_dim=4)
    child.restore(checkpoint)  # history does not depend on the source lifetime
    assert child.step(_observation()).shape == (4,)
    child.close()
    with pytest.raises(RuntimeError, match="restore_closed"):
        child.restore(checkpoint)


@pytest.mark.parametrize("custom", ["model", "controller", "controller-config", "nonfinite"])
def test_air_private_checkpoint_rejects_unclosed_owner_state(custom: str) -> None:
    source = AirScriptedExecutionModel(action_dim=4)
    source.reset(context={"observation": _observation()})
    if custom == "model":
        source.extra_state = []
    elif custom == "controller":
        source.takeoff_ctrl.extra_state = []
    elif custom == "controller-config":
        source.landing_ctrl._loc_full_scale_deg = 3.0
    else:
        source.stable_ctrl._alt_int = float("nan")
    with pytest.raises((TypeError, ValueError), match="checkpoint_"):
        source.snapshot()


@pytest.mark.parametrize("field,value", [
    ("dt", float("inf")), ("_configured_dt", float("nan")),
    ("transition_alt_agl_m", float("inf")), ("runway_length_m", -1.0),
    ("active_mode", "unselected"), ("action_dim", 0),
])
def test_air_private_checkpoint_validates_model_configuration_and_mode(field, value):
    source = AirScriptedExecutionModel(action_dim=4)
    source.reset(context={"observation": _observation()})
    setattr(source, field, value)
    with pytest.raises(ValueError, match="checkpoint_"):
        source.snapshot()


def test_air_private_checkpoint_preserves_custom_receiver_on_refusal():
    source = AirScriptedExecutionModel(action_dim=4)
    source.reset(context={"observation": _observation()})
    target = AirScriptedExecutionModel(action_dim=4)
    target.additional_state = ["must not be dropped"]
    with pytest.raises(TypeError, match="custom_state_unsupported"):
        target.restore(source.snapshot())
    assert target.takeoff_ctrl is target.stable_ctrl is target.landing_ctrl is None
    assert target.additional_state == ["must not be dropped"]


def test_air_model_is_registered_as_a_maintained_autopilot_model() -> None:
    entries = AIR_SCRIPTED_MODEL_REGISTRY.resolve(domain="air", role_id="autopilot_controller")
    assert [entry.policy_id for entry in entries] == [AIR_SCRIPTED_EXECUTION_MODEL_ID]
    model = AIR_SCRIPTED_MODEL_REGISTRY.create(AIR_SCRIPTED_EXECUTION_MODEL_ID, action_dim=2, dt=0.05)
    assert isinstance(model, AirScriptedExecutionModel)


def test_landing_controller_aligns_localizer_range_with_runway_geometry() -> None:
    controller = ScriptedLandingController(action_dim=17, runway_length_m=3000.0)
    cross = controller._estimate_cross_track_m(0.334, 274.0)
    assert 45.0 < cross < 52.0


def test_leader_scripted_entry_uses_neutral_runtime_envelope() -> None:
    observation = _observation(altitude_agl_m=80.0, command_code=1)
    env = SimpleNamespace(
        action_space=SimpleNamespace(shape=(17,)),
        unwrapped=SimpleNamespace(
            agent_id="Blue_F16",
            steps=0,
            sim=SimpleNamespace(get_time_step=lambda: 0.05),
            loader=SimpleNamespace(mission_phase_name="scramble", ils_beacons=[]),
        ),
    )
    controller = ScriptedExecutiveController(env)
    controller.reset(observation, episode_seed=7)
    first = controller.predict(observation)
    env.unwrapped.steps = 1
    second = controller.predict(observation)

    assert first.shape == (17,)
    assert second.shape == (17,)
    assert controller.runtime_report is not None
    assert controller.runtime_report.domain == "air"
    assert controller.runtime_report.action_source == "decided"
    assert controller.runtime_report.decision_index == 2
    assert controller.runtime_report.observation_version == "obs:1:reset:1"
    first_runtime_agent = controller._runtime_agent
    controller.reset(observation, episode_seed=8)
    assert controller._runtime_agent is first_runtime_agent
    assert controller.replay_identity == "Blue_F16:air.execution.phase_scripted:seed=8:reset=2"
    controller.close()
    assert first_runtime_agent.status == "closed"


def _executive_env():
    return SimpleNamespace(
        action_space=SimpleNamespace(shape=(17,)),
        unwrapped=SimpleNamespace(
            agent_id="Blue_F16", steps=0,
            sim=SimpleNamespace(get_time_step=lambda: 0.05),
            loader=SimpleNamespace(
                agent_id=1, mission_phase_name="landing_final",
                get_policy_agent_observation=lambda _agent_id: SimpleNamespace(x=0.0, y=0.0),
                ils_beacons=[dict(runway_id=1, cx=0.0, cy=0.0, length=2400.0)],
            ),
        ),
    )


@pytest.mark.parametrize("change", ["dt", "runway", "action_dim", "transition", "agent_id"])
def test_leader_reset_reselects_changed_configuration_and_retires_old_owner(change):
    observation = _observation(altitude_agl_m=35.0, command_code=4)
    env = _executive_env()
    controller = ScriptedExecutiveController(env)
    controller.reset(observation, episode_seed=7)
    controller.predict(observation)
    previous, model = controller._runtime_agent, controller._model
    if change == "dt":
        env.unwrapped.sim.get_time_step = lambda: 0.1
    elif change == "runway":
        # Same locator/id and beacon population; selected geometry changed.
        env.unwrapped.loader.ils_beacons[0]["length"] = 3200.0
    elif change == "action_dim":
        env.action_space.shape = (4,)
    elif change == "transition":
        controller.transition_alt_agl_m = 250.0
    else:
        env.unwrapped.agent_id = "Blue_F18"
    controller.reset(observation, episode_seed=8)
    fresh = ScriptedExecutiveController(env, transition_alt_agl_m=controller.transition_alt_agl_m)
    try:
        fresh.reset(observation, episode_seed=8)
        assert controller._runtime_agent is not previous
        assert previous.status == "closed"
        assert model._closed
        assert controller.runtime_report is None
        assert controller._model is not fresh._model
        assert controller._model.snapshot()._state == fresh._model.snapshot()._state
        for index in range(3):
            env.unwrapped.steps = index
            np.testing.assert_array_equal(controller.predict(observation), fresh.predict(observation))
            assert controller.runtime_report == fresh.runtime_report
        assert controller.landing_ctrl._runway_length_m == env.unwrapped.loader.ils_beacons[0]["length"]
        assert controller.predict(observation).shape == env.action_space.shape
    finally:
        controller.close()
        fresh.close()


@pytest.mark.parametrize("failure", ["registration", "reset"])
def test_leader_failed_replacement_keeps_prior_selection_without_partial_publication(monkeypatch, failure):
    observation = _observation(altitude_agl_m=35.0, command_code=4)
    env = _executive_env()
    controller = ScriptedExecutiveController(env)
    controller.reset(observation, episode_seed=7)
    controller.predict(observation)
    previous, model = controller._runtime_agent, controller._model
    report, state = controller.runtime_report, model.snapshot()._state
    candidates = []
    create = AIR_SCRIPTED_MODEL_REGISTRY.create_for

    def record(**options):
        candidate = create(**options)
        candidates.append(candidate)
        return candidate

    monkeypatch.setattr(AIR_SCRIPTED_MODEL_REGISTRY, "create_for", record)
    if failure == "registration":
        controller.model_id = "air.execution.missing"
        expected, match, invalid = KeyError, "unknown Policy", observation
    else:
        env.unwrapped.loader.ils_beacons[0]["length"] = 3200.0
        expected, match, invalid = TypeError, "observation.*dict", None
    try:
        with pytest.raises(expected, match=match):
            controller.reset(invalid, episode_seed=8)
        assert controller._runtime_agent is previous
        assert controller._model is model
        assert previous.status == "running"
        assert previous.episode_seed == 7
        assert controller.runtime_report is report
        assert model.snapshot()._state == state
        assert all(candidate._closed for candidate in candidates)
        assert len(candidates) == (failure == "reset")
        controller.model_id = AIR_SCRIPTED_EXECUTION_MODEL_ID
        # Explicit successful retry selects current inputs; failure did not do it.
        controller.reset(observation, episode_seed=9)
        assert controller._runtime_agent.episode_seed == 9
        assert np.isfinite(controller.predict(observation)).all()
    finally:
        controller.close()


def test_leader_failed_initial_reset_closes_candidate_and_allows_explicit_retry(monkeypatch):
    env = _executive_env()
    controller = ScriptedExecutiveController(env)
    candidates = []
    create = AIR_SCRIPTED_MODEL_REGISTRY.create_for

    def record(**options):
        candidate = create(**options)
        candidates.append(candidate)
        return candidate

    monkeypatch.setattr(AIR_SCRIPTED_MODEL_REGISTRY, "create_for", record)
    with pytest.raises(TypeError, match="observation.*dict"):
        controller.reset(None, episode_seed=7)
    assert controller._runtime_agent is controller._model is None
    assert candidates[0]._closed
    try:
        controller.reset(_observation(), episode_seed=8)
        assert controller._model is candidates[1]
        assert controller._runtime_agent.episode_seed == 8
    finally:
        controller.close()


def test_leader_equal_reset_selection_reuses_runtime_but_clears_episode_state():
    observation = _observation(altitude_agl_m=35.0, command_code=4)
    env = _executive_env()
    controller = ScriptedExecutiveController(env)
    controller.reset(observation, episode_seed=7)
    controller.predict(observation)
    previous = controller._runtime_agent
    # New input objects with equal selected values are not a resource change.
    env.unwrapped.loader.ils_beacons = [dict(env.unwrapped.loader.ils_beacons[0])]
    try:
        controller.reset(observation, episode_seed=8)
        assert controller._runtime_agent is previous
        assert previous.reset_index == 2
        assert controller.runtime_report is None
        np.testing.assert_array_equal(controller.predict(observation).shape, (17,))
        assert controller.runtime_report.decision_index == 1
        controller.close()
        controller.close()
        controller.reset(observation, episode_seed=9)
        assert controller._runtime_agent is not previous
        assert controller._runtime_agent.reset_index == 1
    finally:
        controller.close()
