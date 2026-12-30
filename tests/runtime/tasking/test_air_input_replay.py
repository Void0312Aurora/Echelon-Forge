"""The real Air read_input/binding seam, not a new action admission shortcut."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest


@pytest.fixture
def owner(monkeypatch):
    from python.runtime_bootstrap import ensure_repo_imports

    ensure_repo_imports()
    from python.rl.runtime import air_input, air_policy

    monkeypatch.setattr(air_policy, "build_pilot_action", lambda values, **_: values)
    return air_input, air_policy


def _observation(value=0):
    return {"instruments": [value] * 42, "mission": [0] * 4, "undeclared_truth": [999]}


def _agent(owner, reader, *, authorize=lambda *_: True, policy_id="operator-test"):
    agent = owner[1].create_air_execution_input_agent(
        policy_id=policy_id, read_input=reader, action_authorizer=authorize, instrument_state=lambda: None,
    )
    agent.reset(episode_seed=23)
    return agent


def _record(owner, *, action=None, authorize=lambda *_: True):
    recorder = owner[0].AirExecutionInputRecorder(
        source_id="selected-host-input", read_input=lambda *_: [0, 0, 0, 1] if action is None else action,
    )
    agent = _agent(owner, recorder, authorize=authorize)
    return recorder, agent


@pytest.mark.parametrize("period", [-0.1, float("nan"), float("inf"), None])
def test_host_input_rejects_invalid_scheduler_period_before_any_callback(owner, period):
    def unexpected(*_args):
        pytest.fail("invalid cadence invoked a callback")

    with pytest.raises(ValueError, match="decision_period_s"):
        owner[1].create_air_execution_input_agent(
            policy_id="operator-test", read_input=unexpected, action_authorizer=unexpected,
            instrument_state=unexpected, decision_period_s=period,
        )


def test_input_receipt_is_detached_admitted_projection_not_authority_or_host_context(owner):
    value = [0, 0, 0, 1]
    recorder, agent = _record(owner, action=value)
    try:
        agent.step(observation=_observation(), clock_s=0, context={"host_secret": {"not_archived": True}})
        first, = recorder.receipts
        value[0] = 1
        assert first.values == (0, 0, 0, 1) and first.sequence == 1
        assert {name for name, _ in first.observation_fields} == {"instruments", "mission"}
        assert "host_secret" not in dict(first.context_facts)
        assert dict(first.context_facts)["policy_id"] == "operator-test"
        assert agent.model.policy.checkpoint is None
        with pytest.raises(FrozenInstanceError):
            first.source_id = "another"
        before = recorder.receipts
        agent.reset(episode_seed=23)
        agent.step(observation=_observation(), clock_s=0)
        assert before == (first,) and len(recorder.receipts) == 2
        assert recorder.receipts[1].sequence == 2
        assert dict(recorder.receipts[1].context_facts)["reset_index"] == 2
    finally:
        agent.close()


def test_replay_same_selected_input_is_independent_and_has_no_live_fallback(owner):
    recorder, source = _record(owner)
    try:
        source.step(observation=_observation(), clock_s=0, observation_version="obs:0")
    finally:
        source.close()
    replay = owner[0].AirExecutionInputReplay(recorder.receipts, source_id="selected-host-input")
    other = owner[0].AirExecutionInputReplay(recorder.receipts, source_id="selected-host-input")
    agent = _agent(owner, replay)
    try:
        output = agent.step(observation=_observation(), clock_s=0, observation_version="obs:0")
        assert output.action == (0, 0, 0, 1) and replay.consumed == 1 and other.consumed == 0
        with pytest.raises(ValueError, match="replay_exhausted"):
            agent.step(observation=_observation(), clock_s=0, observation_version="obs:0")
        assert replay.consumed == 1
        agent.reset(episode_seed=23)
        with pytest.raises(ValueError, match="replay_exhausted"):
            agent.step(observation=_observation(), clock_s=0)
    finally:
        agent.close()


@pytest.mark.parametrize("changed", ["observation", "clock", "policy", "version", "seed", "reset"])
def test_replay_mismatch_does_not_consume_and_requires_exact_selected_scheduler(owner, changed):
    recorder, source = _record(owner)
    try:
        source.step(observation=_observation(), clock_s=0, observation_version="obs:0")
    finally:
        source.close()
    replay = owner[0].AirExecutionInputReplay(recorder.receipts, source_id="selected-host-input")
    agent = _agent(owner, replay, policy_id="changed" if changed == "policy" else "operator-test")
    try:
        if changed in ("seed", "reset"):
            agent.reset(episode_seed=99 if changed == "seed" else 23)
        with pytest.raises(ValueError, match="replay_request_changed"):
            agent.step(observation=_observation(1 if changed == "observation" else 0),
                       clock_s=0.1 if changed == "clock" else 0,
                       observation_version="changed" if changed == "version" else "obs:0")
        assert replay.consumed == 0
    finally:
        agent.close()
    correct = _agent(owner, replay)
    try:
        correct.step(observation=_observation(), clock_s=0, observation_version="obs:0")
        assert replay.consumed == 1
    finally:
        correct.close()


@pytest.mark.parametrize("failure", ["authority", "boolean", "precision", "dimension", "nan", "infinity"])
def test_returned_input_receipt_does_not_bypass_later_validation_or_current_authority(owner, failure):
    action = {"boolean": [True, 0, 0, 1], "precision": [1 + 1e-10, 0, 0, 1],
              "dimension": [0, 0], "nan": [float("nan"), 0, 0, 1],
              "infinity": [float("inf"), 0, 0, 1]}.get(failure, [0, 0, 0, 1])
    allowed = failure != "authority"
    recorder, source = _record(owner, action=action, authorize=lambda *_: allowed)
    try:
        with pytest.raises(ValueError):
            source.step(observation=_observation(), clock_s=0)
        sample, = recorder.receipts
        assert sample.values == tuple(action)
        assert type(sample.values[0]) is type(action[0])
    finally:
        source.close()
    replay = owner[0].AirExecutionInputReplay(recorder.receipts, source_id="selected-host-input")
    agent = _agent(owner, replay, authorize=lambda *_: allowed)
    try:
        with pytest.raises(ValueError):
            agent.step(observation=_observation(), clock_s=0)
        assert replay.consumed == 1  # Candidate supplied is not action admitted.
    finally:
        agent.close()


def test_input_exception_and_invalid_observation_publish_no_receipt(owner):
    def fail(*_):
        raise RuntimeError("input provider failed")

    recorder = owner[0].AirExecutionInputRecorder(source_id="selected", read_input=fail)
    agent = _agent(owner, recorder)
    try:
        with pytest.raises(ValueError, match="field_value_missing"):
            agent.step(observation={"mission": [0] * 4}, clock_s=0)
        assert recorder.receipts == ()
        with pytest.raises(RuntimeError, match="input provider failed"):
            agent.step(observation=_observation(), clock_s=0)
        assert recorder.receipts == ()
    finally:
        agent.close()


def test_callback_recursion_retires_assignment_and_reset_preserves_input_order(owner):
    def read(observation, context, dt):
        if recursive["enabled"]:
            return recorder(observation, context, dt)
        return [0, 0, 0, 1]

    recursive = {"enabled": False}
    recorder = owner[0].AirExecutionInputRecorder(source_id="selected", read_input=read)
    agent = _agent(owner, recorder)
    try:
        agent.step(observation=_observation(), clock_s=0)
        first, = recorder.receipts
        recursive["enabled"] = True
        with pytest.raises(RuntimeError, match="read_in_progress"):
            agent.step(observation=_observation(), clock_s=0.1)
        assert recorder.receipts == (first,)
        recursive["enabled"] = False
        # Recorder readiness does not revive a scheduler assignment whose
        # owner failed after entry. No second read until a completed reset.
        with pytest.raises(RuntimeError, match="must be reset"):
            agent.step(observation=_observation(), clock_s=0.1)
        assert recorder.receipts == (first,)
        agent.reset(episode_seed=23)
        agent.step(observation=_observation(), clock_s=0)
        assert [sample.sequence for sample in recorder.receipts] == [1, 2]
        assert [dict(sample.context_facts)["reset_index"] for sample in recorder.receipts] == [1, 2]
    finally:
        agent.close()

    replay = owner[0].AirExecutionInputReplay(recorder.receipts, source_id="selected")
    receiver = _agent(owner, replay)
    try:
        receiver.step(observation=_observation(), clock_s=0)
        with pytest.raises(ValueError, match="replay_request_changed"):
            receiver.step(observation=_observation(), clock_s=0.1)
        assert replay.consumed == 1
        receiver.reset(episode_seed=23)
        receiver.step(observation=_observation(), clock_s=0)
        assert replay.consumed == 2
    finally:
        receiver.close()


def test_returned_input_records_even_when_callback_revokes_current_rights(owner):
    rights = {"open": True}

    def revoke(*_):
        rights["open"] = False
        return [0, 0, 0, 1]

    recorder = owner[0].AirExecutionInputRecorder(source_id="selected", read_input=revoke)
    agent = _agent(owner, recorder, authorize=lambda *_: rights["open"])
    try:
        with pytest.raises(ValueError, match="owner_rejected"):
            agent.step(observation=_observation(), clock_s=0)
        assert len(recorder.receipts) == 1
    finally:
        agent.close()


@pytest.mark.parametrize("changed", ["source", "sequence", "context", "observation", "values"])
def test_replay_selection_rejects_incomplete_or_wrong_source_receipt_closure(owner, changed):
    recorder, source = _record(owner)
    try:
        source.step(observation=_observation(), clock_s=0)
    finally:
        source.close()
    sample, = recorder.receipts
    updates = {"source": {"source_id": "different"}, "sequence": {"sequence": 2},
               "context": {"context_facts": sample.context_facts[:-1]},
               "observation": {"observation_fields": (("instruments", b""), ("mission", b""))},
               "values": {"values": ([0],)}}[changed]
    with pytest.raises(ValueError, match="receipt"):
        owner[0].AirExecutionInputReplay((replace(sample, **updates),), source_id="selected-host-input")
