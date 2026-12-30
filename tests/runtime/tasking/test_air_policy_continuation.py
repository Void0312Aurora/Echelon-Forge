"""Concrete Air model/binding/scheduler history, never a copied live assignment."""

from __future__ import annotations

import copy
from dataclasses import replace
import pickle

import numpy as np
import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.rl.runtime import air_policy as owner  # noqa: E402
from python.rl.runtime.air_continuation import (  # noqa: E402
    capture_air_policy_checkpoint, restore_air_policy_checkpoint,
)
from python.tasking_contracts.common.decision_runtime import (  # noqa: E402
    DecisionRuntimeAgent, DecisionRuntimeMemberReferenceError, DecisionRuntimeRoster,
)


def _observation():
    instruments = np.zeros(42, dtype=np.float32)
    instruments[0], instruments[2], instruments[3] = 100.0, 900.0, 900.0
    instruments[9], instruments[30] = 84.0, 85.0
    return {
        "instruments": instruments,
        "mission": np.asarray([1, 90, 1000, 120], dtype=np.float32),
    }


def _kwargs(**updates):
    options = dict(
        artifact=owner.AIR_EXECUTION_ARTIFACT.read_bytes(),
        descriptor=owner.AIR_EXECUTION_DESCRIPTOR.read_bytes(),
        action_authorizer=lambda *_: True, instrument_state=lambda: None,
    )
    options.update(updates)
    return options


def _restore(checkpoint, **options):
    options.setdefault("authorization_context", {"clock_s": 10.0})
    return restore_air_policy_checkpoint(checkpoint, **options)


def _source(*, initialized=True, **updates):
    agent = owner.create_air_execution_policy_agent(
        policy_id=owner.AIR_EXECUTION_CHECKPOINT.policy_id,
        decision_period_s=0.2, **_kwargs(**updates),
    )
    roster = DecisionRuntimeRoster([agent])
    if initialized:
        roster.reset(context_by_agent={agent.spec.agent_id: {"observation": _observation()}}, episode_seed=23)
    return agent, roster


def _step(agent, clock):
    return agent.step(
        observation={name: value.tolist() for name, value in _observation().items()}, clock_s=clock,
        context={"phase_name": "stable_flight"}, observation_version=f"clock:{clock}",
    )


def _action_values(action):
    return {name: getattr(action, name) for name in dir(action) if not name.startswith("_")}


@pytest.mark.parametrize("boundary", ["reset", "held", "decided"])
def test_air_continuation_preserves_private_state_clocks_held_output_and_future(boundary):
    source, roster = _source()
    children = []
    try:
        if boundary != "reset":
            for clock in (0.0, 0.05, 0.1, 0.2, 0.25):
                _step(source, clock)
            if boundary == "decided":
                _step(source, 0.4)
        expected = roster.capture_member(source.spec.agent_id)
        checkpoint = capture_air_policy_checkpoint(roster, expected)
        for _ in range(2):
            children.append(_restore(checkpoint, **_kwargs()))
        assert roster.agent(expected) is source
        assert all(child.model._current_reset_epoch() is not expected._epoch for child in children)
        if boundary != "reset":
            assert all(child._last_action is not source._last_action for child in children)
        for clock in (0.45, 0.5, 0.6, 0.65, 0.8, 0.95, 1.0):
            actual = _step(source, clock)
            for child in children:
                continued = _step(child, clock)
                assert continued.report == actual.report
                assert _action_values(continued.action) == _action_values(actual.action)
                assert child.model.model.snapshot()._state == source.model.model.snapshot()._state
        children[0]._last_action.throttle = 0.0
        assert children[1]._last_action.throttle == source._last_action.throttle != 0.0
    finally:
        for child in children:
            child.close()
        roster.close()


def test_air_continuation_history_survives_retirement_without_reviving_old_member():
    source, roster = _source()
    _step(source, 0.0)
    expected = roster.capture_member(source.spec.agent_id)
    checkpoint = capture_air_policy_checkpoint(roster, expected)
    roster.retire_member(expected)
    child = _restore(checkpoint, **_kwargs())
    child_roster = DecisionRuntimeRoster([child])
    try:
        with pytest.raises(DecisionRuntimeMemberReferenceError):
            roster.agent(expected)
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="owner_mismatch"):
            child_roster.agent(expected)
        fresh = child_roster.capture_member(child.spec.agent_id)
        assert fresh._epoch is not expected._epoch
        assert _step(child, 0.05).report.action_source == "held"
        with pytest.raises(ValueError, match="backwards"):
            _step(child, 0.0)
        for copy_operation in (copy.copy, copy.deepcopy, pickle.dumps):
            with pytest.raises(TypeError, match="checkpoint_not_transferable"):
                copy_operation(checkpoint)
    finally:
        child_roster.close()


def test_air_continuation_rechecks_destination_authority_before_releasing_held_output():
    source, roster = _source()
    try:
        _step(source, 0)
        checkpoint = capture_air_policy_checkpoint(roster, roster.capture_member(source.spec.agent_id))
        source_state = source.model.model.snapshot()
        calls = []

        def deny(action, context, dt):
            calls.append((action, context, dt))
            return "endpoint.revoked"

        with pytest.raises(ValueError, match="endpoint.revoked"):
            _restore(checkpoint, **_kwargs(action_authorizer=deny))
        assert len(calls) == 1
        assert calls[0][1]["continuation_restore"]
        assert calls[0][1]["decision_clock_s"] == 0
        assert calls[0][1]["decision_observation_version"] == "clock:0"
        assert calls[0][1]["clock_s"] == 10.0  # not the captured scheduler clock 0
        assert source.model.model.snapshot()._state == source_state._state
        child = _restore(checkpoint, **_kwargs())
        child.close()
        with pytest.raises(ValueError, match="endpoint.expired"):
            _restore(checkpoint, **_kwargs(action_authorizer=lambda _a, context, _dt: (
                True if context["clock_s"] < 1.0 else "endpoint.expired"
            )))
    finally:
        roster.close()


@pytest.mark.parametrize("authorization_context", [{}, {"clock_s": float("nan")}, {"clock_s": -1}, None])
def test_air_continuation_requires_independent_current_authorization_context(authorization_context):
    source, roster = _source()
    try:
        checkpoint = capture_air_policy_checkpoint(roster, roster.capture_member(source.spec.agent_id))
        with pytest.raises((ValueError, TypeError), match="authorization_"):
            _restore(checkpoint, **_kwargs(), authorization_context=authorization_context)
    finally:
        roster.close()


@pytest.mark.parametrize("member_change", ["reset", "alias", "custom", "legacy"])
def test_air_continuation_rejects_stale_shared_custom_and_unselected_resource(member_change):
    source, roster = _source(legacy_body_only=member_change == "legacy", descriptor=(
        None if member_change == "legacy" else owner.AIR_EXECUTION_DESCRIPTOR.read_bytes()
    ))
    alias = None
    try:
        expected = roster.capture_member(source.spec.agent_id)
        if member_change == "reset":
            source.reset(context={"observation": _observation()})
        elif member_change == "alias":
            alias = DecisionRuntimeAgent(replace(source.spec, agent_id="other"), source.model)
        elif member_change == "custom":
            source.extra_state = []
        with pytest.raises((DecisionRuntimeMemberReferenceError, TypeError, RuntimeError)):
            capture_air_policy_checkpoint(roster, expected)
    finally:
        if alias is not None:
            alias.close()
        roster.close()


@pytest.mark.parametrize("member", ["descriptor", "artifact"])
def test_air_continuation_rejects_wrong_exact_release_without_mutating_history(member):
    source, roster = _source()
    try:
        checkpoint = capture_air_policy_checkpoint(roster, roster.capture_member(source.spec.agent_id))
        options = _kwargs()
        options[member] += b" "
        with pytest.raises(ValueError, match="pin_mismatch|digest_mismatch"):
            _restore(checkpoint, **options)
        child = _restore(checkpoint, **_kwargs())
        child.close()
    finally:
        roster.close()


@pytest.mark.parametrize("mutation", ["clock", "output", "receiver-reset", "receiver-close"])
def test_air_continuation_rejects_incomplete_or_reentrant_state(monkeypatch, mutation):
    source, roster = _source()
    try:
        _step(source, 0)
        expected = roster.capture_member(source.spec.agent_id)
        if mutation in ("clock", "output"):
            if mutation == "clock":
                source._last_clock_s = float("nan")
            else:
                source._last_action.fire_weapon = True
            with pytest.raises(ValueError, match="continuation_"):
                capture_air_policy_checkpoint(roster, expected)
            return
        checkpoint = capture_air_policy_checkpoint(roster, expected)
        created = []
        factory = owner.create_air_execution_policy_agent

        def create(**kwargs):
            result = factory(**kwargs)
            created.append(result)
            return result

        def authorize(*_):
            if mutation == "receiver-close":
                created[0].close()
            else:
                created[0].reset(context={"observation": _observation()})
            return True

        monkeypatch.setattr(owner, "create_air_execution_policy_agent", create)
        with pytest.raises(RuntimeError, match="closed|changed|fresh_agent"):
            _restore(checkpoint, **_kwargs(action_authorizer=authorize))
        assert len(created) == 1 and created[0].model.closed
        assert roster.agent(expected) is source
    finally:
        roster.close()


def test_air_policy_and_native_branch_checkpoints_drive_equal_future_without_shared_state():
    import ef_py
    from python.simulation.air.observation import build_air_scripted_observation

    facade = ef_py.RuntimeFacade(1)
    # The current native transfer profile admits only the built-in catalog;
    # external F-16/database transfer remains a distinct unimplemented closure.
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = [23], [0.05]
    spawn = ef_py.WorldSpawnRequest()
    spawn.world_index, spawn.type_name, spawn.entity_name = 0, "Aircraft", "Pilot"
    spawn.side, spawn.z, spawn.vy = ef_py.Side.Blue, 1200, 220
    setup.spawn_requests = [spawn]
    entity_id, = facade.apply_world_setup(setup).entity_ids
    fork = facade.fork_native_branch_if_current(0, facade.native_snapshot_expectation(0), "a" * 64, 64)
    assert fork.status == ef_py.RuntimeNativeBranchForkStatus.Forked
    parent = fork.take_branch()
    ref = ef_py.WorldEntityRef()
    ref.world_index, ref.entity_id = 0, entity_id

    def packet(branch):
        return branch.read_observation_packet([ref])

    def observation(branch):
        value = packet(branch)
        obs = build_air_scripted_observation(value.agent_observations[0], value.instrument_states[0])
        return {name: obs[name].tolist() for name in ("instruments", "mission")}

    def advance(branch, agent, clock):
        decision = agent.step(
            observation=observation(branch), clock_s=clock, context={"phase_name": "stable_flight"},
        )
        assignment = ef_py.WorldPilotActionAssignment()
        assignment.world_index, assignment.entity_id, assignment.action = 0, entity_id, decision.action
        assert branch.step_pilot_actions([assignment])
        return decision

    def native_state(branch):
        value = packet(branch)
        return tuple(
            {name: getattr(row, name) for name in dir(row) if not name.startswith("_")
             and isinstance(getattr(row, name), (int, float, bool, str))}
            for row in (*value.agent_observations, *value.instrument_states)
        )

    source, roster = _source(initialized=False, instrument_state=lambda: packet(parent).instrument_states[0])
    child = None
    try:
        roster.reset(context_by_agent={source.spec.agent_id: {"observation": observation(parent)}}, episode_seed=23)
        for tick in range(6):
            advance(parent, source, tick * 0.05)
        checkpoint = capture_air_policy_checkpoint(roster, roster.capture_member(source.spec.agent_id))
        native_child = parent.checkpoint()
        assert native_child.runtime_world_ref() != parent.runtime_world_ref()
        child = restore_air_policy_checkpoint(
            checkpoint, **_kwargs(instrument_state=lambda: packet(native_child).instrument_states[0]),
            authorization_context={"clock_s": packet(native_child).source_time_s},
        )
        initial = native_state(parent)
        for tick in range(6, 18):
            first = advance(parent, source, tick * 0.05)
            second = advance(native_child, child, tick * 0.05)
            assert first.report == second.report
            assert _action_values(first.action) == _action_values(second.action)
            assert native_state(parent) == native_state(native_child)
        assert native_state(parent) != initial
        retained = native_state(native_child)
        advance(parent, source, 18 * 0.05)
        assert native_state(native_child) == retained
    finally:
        if child is not None:
            child.close()
        roster.close()
