from __future__ import annotations

import pytest

from python.tasking_contracts.common.decision_registry import (
    PolicyRegistration,
    PolicyRegistry,
)
from python.tasking_contracts.common.decision_runtime import (
    DECISION_RUNTIME_ACTION_DECIDED,
    DECISION_RUNTIME_ACTION_HELD,
    DECISION_RUNTIME_STATUS_CLOSED,
    DECISION_RUNTIME_STATUS_READY,
    DECISION_RUNTIME_STATUS_TERMINATED,
    DECISION_RUNTIME_STATUS_RUNNING,
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeMemberRef,
    DecisionRuntimeMemberReferenceError,
    DecisionRuntimeRoster,
)
from python.tasking_contracts.policy import (
    ActionContract,
    AgentBinding,
    ObservationContract,
    PolicyDescriptor,
    PolicyRuntimeBinding,
    admit_policy,
)


class _FakeModel:

    def __init__(self, *, label: str = "fake") -> None:
        self.label = label
        self.reset_contexts: list[dict] = []
        self.decisions: list[tuple[float, object]] = []
        self.closed = False

    def reset(self, *, context):
        self.reset_contexts.append(dict(context))
        self.closed = False

    def decide(self, *, observation, context, dt):
        self.decisions.append((float(dt), observation))
        return {"label": self.label, "observation": observation, "clock_s": context["clock_s"]}

    def close(self):
        self.closed = True


def _spec(agent_id: str, *, period: float = 0.0, active: bool = True):
    return DecisionRuntimeAgentSpec(
        agent_id=agent_id,
        policy_id=f"{agent_id}.model",
        domain="air" if agent_id.startswith("air") else "naval",
        role_id="autopilot_controller",
        decision_period_s=period,
        active=active,
    )


def test_runtime_holds_action_until_expiry_and_exposes_provenance() -> None:
    model = _FakeModel()
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeAgent

    agent = DecisionRuntimeAgent(_spec("air-1", period=2.0), model)
    agent.reset(context={"mission": "demo"}, episode_seed=17)
    first = agent.step(observation="obs-1", clock_s=0.0, observation_version="v1")
    held = agent.step(observation="obs-2", clock_s=1.0, observation_version="v2")
    renewed = agent.step(observation="obs-3", clock_s=2.0, observation_version="v3")

    assert first.report.action_source == DECISION_RUNTIME_ACTION_DECIDED
    assert first.report.policy_id == "air-1.model"
    assert held.report.action_source == DECISION_RUNTIME_ACTION_HELD
    assert held.action == first.action
    assert (held.report.clock_s, held.report.observation_version) == (1.0, "v2")
    assert (held.report.decision_clock_s, held.report.decision_observation_version) == (0.0, "v1")
    assert (renewed.report.decision_clock_s, renewed.report.decision_observation_version) == (2.0, "v3")
    assert renewed.report.action_source == DECISION_RUNTIME_ACTION_DECIDED
    assert renewed.action != first.action
    assert model.reset_contexts[0]["episode_seed"] == 17
    assert model.reset_contexts[0]["replay_identity"].startswith("air-1:air-1.model:seed=17")
    assert [entry[0] for entry in model.decisions] == [0.0, 2.0]


def test_runtime_decision_dt_is_independent_of_held_polls() -> None:
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeAgent

    model = _FakeModel()
    agent = DecisionRuntimeAgent(_spec("air-1", period=1.0), model)
    agent.reset()
    agent.step(observation="obs-0", clock_s=0.0)
    agent.step(observation="obs-held", clock_s=0.9)
    agent.step(observation="obs-1", clock_s=1.0)

    assert [entry[0] for entry in model.decisions] == [0.0, 1.0]


def test_runtime_rejects_backwards_clock_and_missing_reset() -> None:
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeAgent

    agent = DecisionRuntimeAgent(_spec("air-1"), _FakeModel())
    with pytest.raises(RuntimeError, match="must be reset"):
        agent.step(observation=None, clock_s=0.0)
    agent.reset(episode_seed=1)
    agent.step(observation=None, clock_s=2.0)
    with pytest.raises(ValueError, match="moved backwards"):
        agent.step(observation=None, clock_s=1.0)


def test_runtime_accepts_custom_policy_without_algorithm_type_metadata() -> None:
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeAgent

    class _CustomPolicy(_FakeModel):
        pass

    model = _CustomPolicy()
    agent = DecisionRuntimeAgent(_spec("air-custom"), model)
    agent.reset()
    result = agent.step(observation="obs", clock_s=0.0)
    assert result.action["label"] == "fake"
    assert result.report.policy_id == "air-custom.model"



def test_roster_routes_active_agents_in_stable_order_and_skips_inactive() -> None:
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeAgent

    first = _FakeModel(label="first")
    second = _FakeModel(label="second")
    inactive = _FakeModel(label="inactive")
    roster = DecisionRuntimeRoster(
        [
            DecisionRuntimeAgent(_spec("air-2"), second),
            DecisionRuntimeAgent(_spec("air-1"), first),
            DecisionRuntimeAgent(_spec("naval-1", active=False), inactive),
        ]
    )
    roster.reset(episode_seed=9)
    result = roster.step(
        observations={"air-1": "a", "air-2": "b"},
        clock_s=0.0,
        observation_versions={"air-1": "v-a", "air-2": "v-b"},
    )
    assert list(result) == ["air-1", "air-2"]
    assert result["air-1"].report.observation_version == "v-a"
    assert result["air-2"].report.observation_version == "v-b"
    assert inactive.decisions == []


def test_roster_from_registry_requires_explicit_domain_role_match() -> None:
    registry = PolicyRegistry(
        (
            PolicyRegistration(
                policy_id="air.model",
                domain="air",
                role_ids=("autopilot_controller",),
                factory=lambda **kwargs: _FakeModel(label="registry"),
                            ),
        )
    )
    roster = DecisionRuntimeRoster.from_registry(
        registry,
        (DecisionRuntimeAgentSpec("air-1", "air.model", "air", "autopilot_controller"),),
    )
    roster.reset(episode_seed=3)
    result = roster.step(observations={"air-1": "obs"}, clock_s=0.0)
    assert result["air-1"].action["label"] == "registry"
    with pytest.raises(ValueError, match="belongs to domain"):
        DecisionRuntimeRoster.from_registry(
            registry,
            (DecisionRuntimeAgentSpec("naval-1", "air.model", "naval", "autopilot_controller"),),
        )

    registry.register(
        PolicyRegistration(
            policy_id="air.learned",
            domain="air",
            role_ids=("autopilot_controller",),
            factory=_FakeModel,
                    )
    )
    learned_roster = DecisionRuntimeRoster.from_registry(
        registry,
        (
            DecisionRuntimeAgentSpec(
                "air-2",
                "air.learned",
                "air",
                "autopilot_controller",
                            ),
        ),
    )
    learned_roster.reset(episode_seed=4)
    learned_result = learned_roster.step(observations={"air-2": "obs"}, clock_s=0.0)
    assert learned_result["air-2"].action["label"] == "fake"
    assert learned_result["air-2"].report.policy_id == "air.learned"


def test_roster_rejects_duplicate_and_missing_active_entries() -> None:
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeAgent

    one = DecisionRuntimeAgent(_spec("air-1"), _FakeModel())
    roster = DecisionRuntimeRoster([one])
    with pytest.raises(ValueError, match="duplicate"):
        roster.add(DecisionRuntimeAgent(_spec("air-1"), _FakeModel()))
    roster.reset()
    with pytest.raises(KeyError, match="missing observation"):
        roster.step(observations={}, clock_s=0.0)


def test_roster_preflights_all_active_observations_before_stepping() -> None:
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeAgent

    first_model = _FakeModel(label="first")
    second_model = _FakeModel(label="second")
    roster = DecisionRuntimeRoster(
        [
            DecisionRuntimeAgent(_spec("air-1"), first_model),
            DecisionRuntimeAgent(_spec("air-2"), second_model),
        ]
    )
    roster.reset()

    with pytest.raises(KeyError, match="air-2"):
        roster.step(observations={"air-1": "present"}, clock_s=0.0)

    assert first_model.decisions == []
    assert second_model.decisions == []


def test_closed_agent_cannot_be_reset_or_stepped_again() -> None:
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeAgent

    model = _FakeModel()
    agent = DecisionRuntimeAgent(_spec("air-closed"), model)
    agent.reset()
    agent.close()
    with pytest.raises(RuntimeError, match="closed and cannot be reset"):
        agent.reset()
    with pytest.raises(RuntimeError, match="not running: closed"):
        agent.step(observation="obs", clock_s=0.0)
    assert len(model.reset_contexts) == 1
    assert model.decisions == []


class _InertRecordModel:
    """No domain operation: one constant scalar and recorded lifecycle calls."""

    def __init__(self):
        self.events = []
        self.on_reset = lambda: None
        self.on_read = lambda: None
        self.on_close = lambda: None

    def reset(self, *, context):
        self.events.append("reset")
        self.on_reset()

    def decide(self, *, observation, context, dt):
        self.events.append("read")
        self.on_read()
        return (0,)

    def close(self):
        self.events.append("close")
        self.on_close()


def _record_runtime(*, bound=True, stateful=False, binding_type=PolicyRuntimeBinding, **binding_kwargs):
    model = _InertRecordModel()
    spec = DecisionRuntimeAgentSpec(
        "record-agent", "ordinary-record", "laboratory", "record-reader",
        decision_period_s=10, authority_scope="record-read",
    )
    if not bound:
        return DecisionRuntimeAgent(spec, model), model, None
    policy = PolicyDescriptor(
        "ordinary-record", "1", ObservationContract("record-view", 1, 0),
        ActionContract("record-interface", 1, 0, 1, "record-read"),
        stateful=stateful,
    )
    owner = AgentBinding(
        "record-reader", frozenset({"agent_observation"}),
        frozenset({"record-interface"}), frozenset({"record-read"}),
    )
    admission = admit_policy(
        policy, owner, field_catalogue={}, observation_version=(1, 0),
        action_versions={"record-interface": (1, 0)},
        action_dimensions={"record-interface": 1},
    )
    binding = binding_type(
        policy, admission, model, bounds=((0, 1),), timing="window", **binding_kwargs,
    )
    return DecisionRuntimeAgent(spec, binding), model, binding


def test_bound_runtime_rejects_policy_identity_and_declared_cadence_mismatch_before_registration():
    from dataclasses import replace

    agent, model, binding = _record_runtime()
    with pytest.raises(ValueError, match="assignment_policy_mismatch"):
        DecisionRuntimeAgent(replace(agent.spec, policy_id="another.logical.process"), binding)
    assert list(binding._scheduler_owners.values()) == [agent]
    declared = replace(binding.policy, decision_period_s=2)
    admission = admit_policy(
        declared, AgentBinding("record-reader", frozenset({"agent_observation"}),
                               frozenset({"record-interface"}), frozenset({"record-read"})),
        field_catalogue={}, observation_version=(1, 0),
        action_versions={"record-interface": (1, 0)}, action_dimensions={"record-interface": 1},
    )
    timed = PolicyRuntimeBinding(declared, admission, model, bounds=((0, 1),), timing="window")
    with pytest.raises(ValueError, match="assignment_cadence_mismatch"):
        DecisionRuntimeAgent(agent.spec, timed)
    assert not timed._scheduler_owners
    accepted = DecisionRuntimeAgent(replace(agent.spec, decision_period_s=2), timed)
    accepted.reset()
    assert accepted.step(observation={}, clock_s=0).report.action_source == "decided"
    for time in (0.05, 0.1, 0.5, 1.9):
        assert accepted.step(observation={}, clock_s=time).report.action_source == "held"
    assert accepted.step(observation={}, clock_s=2).report.decision_index == 2


@pytest.mark.parametrize("failure_site", ["model", "validation", "authorization", "projection"])
def test_failed_admitted_decision_retires_unknown_private_state_not_prior_output(failure_site):
    allowed = True
    def authorize(*_):
        return allowed
    def project(action):
        if not allowed and failure_site == "projection":
            raise LookupError("projection failed after private model advance")
        return action
    agent, model, binding = _record_runtime(action_authorizer=authorize if failure_site == "authorization" else None,
                                             action_projector=project)
    roster = DecisionRuntimeRoster([agent])
    _prime_record_cache(agent)
    member = roster.capture_member(agent.spec.agent_id)
    allowed = False
    if failure_site == "model":
        def fail():
            raise RuntimeError("model failed after private state advance")
        model.on_read = fail
    elif failure_site == "validation":
        binding._action_values = lambda _: (float("nan"),)
    before = len(model.events)
    with pytest.raises((ValueError, RuntimeError, LookupError)):
        agent.step(observation={}, clock_s=10)
    assert len(model.events) == before + 1  # owner executed; no rollback claim
    assert agent.status == DECISION_RUNTIME_STATUS_READY
    assert not agent._has_action and agent._last_action is None
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.agent(member)
    for force in (False, True):
        with pytest.raises(RuntimeError, match="must be reset"):
            agent.step(observation={}, clock_s=11, force_decide=force)
    allowed = True
    model.on_read = lambda: None
    binding._action_values = lambda _: (0,)
    agent.reset()
    assert agent.step(observation={}, clock_s=0).report.decision_index == 1
    assert roster.capture_member(agent.spec.agent_id)._epoch is not member._epoch


def test_admitted_decision_reentry_is_rejected_without_second_model_invocation():
    agent, model, _ = _record_runtime()
    agent.reset()
    def nested():
        with pytest.raises(RuntimeError, match="step_in_progress"):
            agent.step(observation={}, clock_s=0)
    model.on_read = nested
    assert agent.step(observation={}, clock_s=0).report.decision_index == 1
    assert model.events == ["reset", "read"]


def test_callback_failure_does_not_retire_a_completed_replacement_reset():
    agent, model, _ = _record_runtime()
    _prime_record_cache(agent)

    def reset_then_fail():
        agent.reset(episode_seed=27)
        raise LookupError("old callback failed after new reset")

    model.on_read = reset_then_fail
    with pytest.raises(LookupError, match="old callback failed"):
        agent.step(observation={}, clock_s=10)
    assert agent.status == DECISION_RUNTIME_STATUS_RUNNING
    model.on_read = lambda: None
    assert agent.step(observation={}, clock_s=0).report.decision_index == 1


def test_legacy_decision_failure_preserves_documented_opaque_owner_retry():
    agent, model, _ = _record_runtime(bound=False)
    _prime_record_cache(agent)
    def fail():
        raise RuntimeError("legacy owner fault")
    model.on_read = fail
    with pytest.raises(RuntimeError, match="legacy owner fault"):
        agent.step(observation={}, clock_s=10)
    assert agent.status == DECISION_RUNTIME_STATUS_RUNNING
    model.on_read = lambda: None
    assert agent.step(observation={}, clock_s=10).report.decision_index == 2


def _prime_record_cache(agent):
    agent.reset()
    initial = agent.step(observation={}, clock_s=0)
    assert initial.report.action_source == DECISION_RUNTIME_ACTION_DECIDED
    held = agent.step(observation={}, clock_s=1)
    assert held.report.action_source == DECISION_RUNTIME_ACTION_HELD
    assert held.action == initial.action == (0,)


def _assert_record_terminal(agent):
    assert agent.status == DECISION_RUNTIME_STATUS_CLOSED
    assert agent._last_action is None and not agent._has_action
    reset_index = agent.reset_index
    with pytest.raises(RuntimeError, match="closed and cannot be reset"):
        agent.reset()
    assert agent.reset_index == reset_index
    for force in (False, True):
        with pytest.raises(RuntimeError, match="not running: closed"):
            agent.step(observation={}, clock_s=2, force_decide=force)
    agent.terminate(reason="ignored after close")
    assert agent.status == DECISION_RUNTIME_STATUS_CLOSED
    agent.close()


@pytest.mark.parametrize("fail_close", [False, True])
def test_bound_runtime_close_invalidates_before_owner_callback(fail_close):
    agent, model, binding = _record_runtime()
    _prime_record_cache(agent)
    failure = RuntimeError("record disposal failed")

    def close_callback():
        assert binding.closed
        # The scheduler becomes terminal and drops the cached scalar before
        # the owner callback can synchronously observe/enter it.
        _assert_record_terminal(agent)
        if fail_close:
            raise failure

    model.on_close = close_callback
    if fail_close:
        with pytest.raises(RuntimeError, match="record disposal failed") as caught:
            agent.close()
        assert caught.value is failure
    else:
        agent.close()
    _assert_record_terminal(agent)
    assert model.events == ["reset", "read", "close"]


@pytest.mark.parametrize("first_request", ["held_step", "reset", "terminate", "close"])
@pytest.mark.parametrize("fail_close", [False, True])
def test_bound_runtime_observes_an_independent_owner_close_at_entry(first_request, fail_close):
    agent, model, binding = _record_runtime()
    _prime_record_cache(agent)

    def close_callback():
        if fail_close:
            raise RuntimeError("record direct disposal failed")

    model.on_close = close_callback
    if fail_close:
        with pytest.raises(RuntimeError, match="record direct disposal failed"):
            binding.close()
    else:
        binding.close()
    assert binding.closed
    if first_request == "held_step":
        # This poll precedes the ordinary next decision and otherwise never
        # invokes the binding, so its own closed check would not suffice.
        with pytest.raises(RuntimeError, match="not running: closed"):
            agent.step(observation={}, clock_s=2)
    elif first_request == "reset":
        with pytest.raises(RuntimeError, match="closed and cannot be reset"):
            agent.reset()
    elif first_request == "terminate":
        agent.terminate(reason="cannot overwrite closed")
    else:
        agent.close()
    _assert_record_terminal(agent)
    assert model.events == ["reset", "read", "close"]


def test_bound_runtime_direct_close_callback_observes_terminal_at_request_entry():
    agent, model, binding = _record_runtime()
    _prime_record_cache(agent)

    def close_callback():
        # Direct binding close has no subscription into the scheduler. Its
        # next public operation observes termination even within this callback.
        with pytest.raises(RuntimeError, match="not running: closed"):
            agent.step(observation={}, clock_s=2)
        _assert_record_terminal(agent)

    model.on_close = close_callback
    binding.close()
    assert agent.status == DECISION_RUNTIME_STATUS_CLOSED
    assert model.events == ["reset", "read", "close"]


@pytest.mark.parametrize("operation", ["reset", "decision"])
@pytest.mark.parametrize("fail_after_close", [False, True])
def test_bound_runtime_cannot_resurrect_or_publish_after_synchronous_owner_close(
    operation, fail_after_close
):
    agent, model, binding = _record_runtime()
    _prime_record_cache(agent)
    failure = RuntimeError("record callback failed")

    def close_in_callback():
        binding.close()
        if fail_after_close:
            raise failure

    if operation == "reset":
        model.on_reset = close_in_callback
        invoke = agent.reset
        terminal_error = "closed and cannot be reset"
    else:
        model.on_read = close_in_callback
        invoke = lambda: agent.step(observation={}, clock_s=2, force_decide=True)
        terminal_error = "not running: closed"
    with pytest.raises(RuntimeError, match="record callback failed" if fail_after_close else terminal_error) as caught:
        invoke()
    if fail_after_close:
        assert caught.value is failure
    _assert_record_terminal(agent)
    assert model.events == ["reset", "read", "reset" if operation == "reset" else "read", "close"]


def test_legacy_runtime_close_failure_retains_the_existing_retry_and_hold_contract():
    agent, model, _ = _record_runtime(bound=False)
    _prime_record_cache(agent)

    def fail_close():
        raise RuntimeError("legacy owner disposal failed")

    model.on_close = fail_close
    with pytest.raises(RuntimeError, match="legacy owner disposal failed"):
        agent.close()
    # Non-binding owners have no common terminal contract on close failure;
    # this change must not redefine their pre-existing retry/hold behavior.
    assert agent.status == DECISION_RUNTIME_STATUS_RUNNING
    held = agent.step(observation={}, clock_s=2)
    assert held.report.action_source == DECISION_RUNTIME_ACTION_HELD and held.action == (0,)
    model.on_close = lambda: None
    agent.close()
    agent.close()
    assert agent.status == DECISION_RUNTIME_STATUS_CLOSED
    assert model.events == ["reset", "read", "close", "close"]

def test_bound_runtime_status_query_observes_direct_close_and_clears_cache():
    agent, model, binding = _record_runtime()
    _prime_record_cache(agent)
    assert agent.status == DECISION_RUNTIME_STATUS_RUNNING
    binding.close()
    # No intervening operation or observer notification; the public status
    # query itself must see the actual terminal binding.
    assert agent.status == DECISION_RUNTIME_STATUS_CLOSED
    assert agent._last_action is None and not agent._has_action
    # Existing public status assignments remain accepted, but cannot conceal
    # an independently observable terminal Policy binding.
    agent.status = DECISION_RUNTIME_STATUS_RUNNING
    _assert_record_terminal(agent)
    assert model.events == ["reset", "read", "close"]


@pytest.mark.parametrize("raise_in_preprocessing", [False, True])
def test_bound_runtime_status_sync_after_synchronous_preprocessing_close(raise_in_preprocessing):
    agent, model, binding = _record_runtime()
    _prime_record_cache(agent)
    failure = RuntimeError("record version unavailable")

    class ClosingVersion:
        def __str__(self):
            binding.close()
            if raise_in_preprocessing:
                raise failure
            return "closed-record"

    # A held request need not enter the owner. Closing during synchronous
    # request preprocessing must still never publish the old output.
    diagnostic = "record version unavailable" if raise_in_preprocessing else "not running: closed"
    with pytest.raises(RuntimeError, match=diagnostic) as caught:
        agent.step(observation={}, clock_s=2, observation_version=ClosingVersion())
    if raise_in_preprocessing:
        assert caught.value is failure
    assert agent.status == DECISION_RUNTIME_STATUS_CLOSED
    _assert_record_terminal(agent)
    assert model.events == ["reset", "read", "close"]


def test_legacy_status_query_and_assignment_retain_the_existing_contract():
    agent, model, _ = _record_runtime(bound=False)
    _prime_record_cache(agent)
    model.close()
    assert agent.status == DECISION_RUNTIME_STATUS_RUNNING
    held = agent.step(observation={}, clock_s=2)
    assert held.report.action_source == DECISION_RUNTIME_ACTION_HELD
    agent.status = DECISION_RUNTIME_STATUS_CLOSED
    assert agent.status == DECISION_RUNTIME_STATUS_CLOSED
    agent.status = DECISION_RUNTIME_STATUS_RUNNING
    assert agent.status == DECISION_RUNTIME_STATUS_RUNNING


# P4 actual owner-scoped membership: inert record reader only, no domain
# invocation or inferred authorization from the detached reference.
def test_member_reference_resolves_only_at_its_actual_roster_and_reset():
    agent, model, binding = _record_runtime()
    roster = DecisionRuntimeRoster([agent])
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.capture_member(agent.spec.agent_id)
    agent.reset(episode_seed=17)
    expected = roster.capture_member(agent.spec.agent_id)
    assert isinstance(expected, DecisionRuntimeMemberRef)
    assert expected.reset_index == agent.reset_index
    assert roster.agent(expected) is roster.agent(agent.spec.agent_id) is agent
    assert model.events == ["reset"]
    # Equal value declarations and even the same member installed in a second
    # roster are not the issuer of the first roster's expectation.
    twin, _, _ = _record_runtime()
    twin.reset(episode_seed=17)
    foreign = DecisionRuntimeRoster([twin])
    alias = DecisionRuntimeRoster([agent])
    for other in (foreign, alias):
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_owner_mismatch"):
            other.agent(expected)
    assert alias.agent(alias.capture_member(agent.spec.agent_id)) is agent

    # Adding a distinct member is independent, not a roster-global generation.
    assert roster.agent(expected) is agent
    other_agent, _, _ = _record_runtime(bound=False)
    other_agent.spec = DecisionRuntimeAgentSpec(
        "legacy-reader", "ordinary-record", "laboratory", "record-reader",
        authority_scope="record-read",
    )
    roster.add(other_agent)
    assert roster.agent(expected) is agent
    agent.reset(episode_seed=17)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
        roster.agent(expected)
    assert roster.agent(roster.capture_member(agent.spec.agent_id)) is agent
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_reference_kind"):
        roster.capture_member(expected)


@pytest.mark.parametrize("failure", [False, True])
def test_member_reference_direct_binding_reset_requires_actual_scheduler_reset(failure):
    agent, model, binding = _record_runtime()
    roster = DecisionRuntimeRoster([agent])
    agent.reset()
    expected = roster.capture_member(agent.spec.agent_id)

    def callback():
        # The actual binding has retired its prior epoch before entering reset.
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
            roster.agent(expected)
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
            roster.capture_member(agent.spec.agent_id)
        if failure:
            raise RuntimeError("ordinary record reset failed")

    model.on_reset = callback
    if failure:
        with pytest.raises(RuntimeError, match="ordinary record reset failed"):
            binding.reset(context={})
    else:
        binding.reset(context={})
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.agent(expected)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.capture_member(agent.spec.agent_id)
    model.on_reset = lambda: None
    agent.reset()
    assert roster.agent(roster.capture_member(agent.spec.agent_id)) is agent
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
        roster.agent(expected)


def test_member_reference_failed_scheduler_reset_does_not_reissue_previous_epoch():
    agent, model, _ = _record_runtime()
    roster = DecisionRuntimeRoster([agent])
    agent.reset()
    expected = roster.capture_member(agent.spec.agent_id)

    def callback():
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
            roster.capture_member(agent.spec.agent_id)
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
            roster.agent(expected)
        raise RuntimeError("ordinary record reset failure")

    model.on_reset = callback
    with pytest.raises(RuntimeError, match="ordinary record reset failure"):
        agent.reset()
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.capture_member(agent.spec.agent_id)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.agent(expected)
    model.on_reset = lambda: None
    agent.reset()
    assert roster.agent(roster.capture_member(agent.spec.agent_id)) is agent


@pytest.mark.parametrize("ending", ["terminate", "direct_close", "failed_close", "owner_close"])
def test_member_reference_no_access_after_actual_assignment_lifecycle_ends(ending):
    agent, model, binding = _record_runtime()
    roster = DecisionRuntimeRoster([agent])
    agent.reset()
    expect = roster.capture_member(agent.spec.agent_id)

    def during_close():
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
            roster.agent(expect)
        if ending == "failed_close":
            raise RuntimeError("ordinary disposal failed")

    model.on_close = during_close
    if ending == "terminate":
        agent.terminate()
        # Compatibility setter cannot manufacture a new live assignment.
        agent.status = DECISION_RUNTIME_STATUS_RUNNING
    elif ending == "direct_close":
        binding.close()
    elif ending == "owner_close":
        agent.close()
    else:
        with pytest.raises(RuntimeError, match="ordinary disposal failed"):
            agent.close()
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.agent(expect)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.capture_member(agent.spec.agent_id)
    if ending == "terminate":
        agent.reset()
        assert roster.agent(roster.capture_member(agent.spec.agent_id)) is agent


def test_member_reference_requires_explicit_admitted_policy_role_scope_and_active_member():
    legacy, _, _ = _record_runtime(bound=False)
    legacy.reset()
    roster = DecisionRuntimeRoster([legacy])
    assert roster.agent(legacy.spec.agent_id) is legacy
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_binding_unsupported"):
        roster.capture_member(legacy.spec.agent_id)

    agent, _, binding = _record_runtime()
    # Unspecified scope still schedules but cannot issue a live member reference.
    # A different Policy identity now fails at admitted construction, before reset.
    for policy_id, scope, active, error in (
        ("ordinary-record", "unspecified", True, "member_scope_mismatch"),
        ("other-policy", "record-read", True, "member_scope_mismatch"),
        ("ordinary-record", "record-read", False, "member_not_live"),
        ("ordinary-record", "record-read", "true", "member_not_live"),
    ):
        spec = DecisionRuntimeAgentSpec(
            "record-agent", policy_id, "laboratory", "record-reader",
            authority_scope=scope, active=active,
        )
        if policy_id != binding.policy.policy_id:
            with pytest.raises(ValueError, match="assignment_policy_mismatch"):
                DecisionRuntimeAgent(spec, binding)
            continue
        owner = DecisionRuntimeAgent(spec, binding)
        owner.reset()
        another = DecisionRuntimeRoster([owner])
        with pytest.raises(DecisionRuntimeMemberReferenceError, match=error):
            another.capture_member("record-agent")
        assert another.agent("record-agent") is owner


def test_member_reference_bound_assignment_replacement_refuses_but_legacy_setters_remain():
    agent, _, _ = _record_runtime()
    agent.reset()
    roster = DecisionRuntimeRoster([agent])
    expected = roster.capture_member(agent.spec.agent_id)
    other, _, _ = _record_runtime()
    with pytest.raises(AttributeError, match="assignment_replacement_unsupported"):
        agent.model = other.model
    with pytest.raises(AttributeError, match="assignment_replacement_unsupported"):
        agent.spec = DecisionRuntimeAgentSpec(
            "record-agent", "ordinary-record", "laboratory", "new-role",
            authority_scope="record-read",
        )
    assert roster.agent(expected) is agent
    legacy, _, _ = _record_runtime(bound=False)
    legacy.model = _InertRecordModel()
    legacy.spec = other.spec
    assert legacy.spec is other.spec


def test_member_reference_does_not_retain_roster_or_agent():
    import gc
    import pickle
    from weakref import ref as weak_ref

    agent, _, _ = _record_runtime()
    roster = DecisionRuntimeRoster([agent])
    agent.reset()
    expected = roster.capture_member(agent.spec.agent_id)
    owner_ref, agent_ref = weak_ref(roster), weak_ref(agent)
    with pytest.raises(TypeError, match="not transferable"):
        pickle.dumps(expected)
    del roster, agent
    gc.collect()
    assert owner_ref() is None
    assert agent_ref() is None
    same_name, _, _ = _record_runtime()
    same_name.reset()
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_owner_mismatch"):
        DecisionRuntimeRoster([same_name]).agent(expected)


def test_member_reference_direct_outer_binding_reset_cannot_admit_nested_scheduler_reset():
    agent, model, binding = _record_runtime()
    roster = DecisionRuntimeRoster([agent])
    agent.reset()
    expected = roster.capture_member(agent.spec.agent_id)
    seen = []

    def during_owner_reset():
        # The unsupported nested reset must fail before an inner owner callback
        # can accidentally publish a token while the outer reset is still active.
        with pytest.raises(RuntimeError, match="binding_reset_in_progress"):
            agent.reset()
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
            roster.capture_member(agent.spec.agent_id)
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
            roster.agent(expected)
        seen.append("guarded")

    model.on_reset = during_owner_reset
    binding.reset(context={})
    assert seen == ["guarded"]
    assert model.events == ["reset", "reset"]
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.capture_member(agent.spec.agent_id)
    model.on_reset = lambda: None
    agent.reset()
    assert roster.agent(roster.capture_member(agent.spec.agent_id)) is agent


def test_member_reference_malformed_expectation_rejects_before_owner_lookup():
    agent, _, _ = _record_runtime()
    roster = DecisionRuntimeRoster([agent])
    agent.reset()
    malformed = DecisionRuntimeMemberRef(agent.spec.agent_id, 1, None, None, object())
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_reference_kind"):
        roster.agent(malformed)


@pytest.mark.parametrize("failure", [False, True])
def test_bound_scheduler_retires_cache_when_owner_reset_independently(failure):
    agent, model, binding = _record_runtime()
    _prime_record_cache(agent)
    roster = DecisionRuntimeRoster([agent])
    expected = roster.capture_member(agent.spec.agent_id)

    def owner_reset_callback():
        # The old scheduler cache is invalid during reset itself, not only
        # after a successful owner callback has published the next epoch.
        assert agent.status == DECISION_RUNTIME_STATUS_READY
        with pytest.raises(RuntimeError, match="must be reset"):
            agent.step(observation={}, clock_s=2)
        assert agent._last_action is None and not agent._has_action
        if failure:
            raise RuntimeError("record owner reset failure")

    model.on_reset = owner_reset_callback
    if failure:
        with pytest.raises(RuntimeError, match="record owner reset failure"):
            binding.reset(context={})
    else:
        binding.reset(context={})
    assert agent.status == DECISION_RUNTIME_STATUS_READY
    for force in (False, True):
        with pytest.raises(RuntimeError, match="must be reset"):
            agent.step(observation={}, clock_s=2, force_decide=force)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.agent(expected)
    assert model.events == ["reset", "read", "reset"]
    model.on_reset = lambda: None
    agent.reset()
    assert roster.agent(roster.capture_member(agent.spec.agent_id)) is agent
    restarted = agent.step(observation={}, clock_s=0)
    assert restarted.report.decision_index == 1
    assert restarted.report.action_source == DECISION_RUNTIME_ACTION_DECIDED
    assert model.events == ["reset", "read", "reset", "reset", "read"]


def test_bound_scheduler_failed_reset_cannot_publish_or_revive_by_status_assignment():
    agent, model, _ = _record_runtime()
    _prime_record_cache(agent)

    def failing_callback():
        assert agent.status == DECISION_RUNTIME_STATUS_READY
        agent.status = DECISION_RUNTIME_STATUS_RUNNING
        with pytest.raises(RuntimeError, match="must be reset"):
            agent.step(observation={}, clock_s=2, force_decide=True)
        raise RuntimeError("record scheduler reset failure")

    model.on_reset = failing_callback
    with pytest.raises(RuntimeError, match="record scheduler reset failure"):
        agent.reset()
    assert agent.status == DECISION_RUNTIME_STATUS_READY
    agent.status = DECISION_RUNTIME_STATUS_RUNNING
    with pytest.raises(RuntimeError, match="must be reset"):
        agent.step(observation={}, clock_s=2)
    assert agent._last_action is None and not agent._has_action
    assert model.events == ["reset", "read", "reset"]

    model.on_reset = lambda: None
    agent.reset()
    agent.terminate()
    agent.status = DECISION_RUNTIME_STATUS_RUNNING
    assert agent.status == DECISION_RUNTIME_STATUS_TERMINATED
    with pytest.raises(RuntimeError, match="not running: terminated"):
        agent.step(observation={}, clock_s=0)
    agent.reset()
    assert agent.step(observation={}, clock_s=0).report.decision_index == 1


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("failure", [False, True])
def test_bound_scheduler_rejects_reset_during_request_preprocessing(force, failure):
    agent, model, binding = _record_runtime()
    _prime_record_cache(agent)
    problem = RuntimeError("record request preprocessing failure")

    class ResettingVersion:
        def __str__(self):
            binding.reset(context={})
            if failure:
                raise problem
            return "record-v2"

    diagnostic = "record request preprocessing failure" if failure else "assignment_changed"
    with pytest.raises(RuntimeError, match=diagnostic) as caught:
        agent.step(observation={}, clock_s=2, force_decide=force,
                   observation_version=ResettingVersion())
    if failure:
        assert caught.value is problem
    assert agent.status == DECISION_RUNTIME_STATUS_READY
    assert agent._last_action is None and not agent._has_action
    assert model.events == ["reset", "read", "reset"]


@pytest.mark.parametrize("failure", [False, True])
def test_bound_scheduler_rejects_owner_reset_during_decision(failure):
    agent, model, binding = _record_runtime()
    _prime_record_cache(agent)
    problem = RuntimeError("record request failure")

    def resetting_read():
        binding.reset(context={})
        if failure:
            raise problem

    model.on_read = resetting_read
    diagnostic = "record request failure" if failure else "assignment_changed"
    with pytest.raises(RuntimeError, match=diagnostic) as caught:
        agent.step(observation={}, clock_s=2, force_decide=True)
    if failure:
        assert caught.value is problem
    assert agent.status == DECISION_RUNTIME_STATUS_READY
    assert agent._last_action is None and not agent._has_action
    assert model.events == ["reset", "read", "read", "reset"]


def test_bound_scheduler_rejects_old_step_after_synchronous_scheduler_reset():
    agent, model, _ = _record_runtime()
    _prime_record_cache(agent)
    roster = DecisionRuntimeRoster([agent])
    prior = roster.capture_member(agent.spec.agent_id)

    def resetting_read():
        agent.reset(episode_seed=17)

    model.on_read = resetting_read
    with pytest.raises(RuntimeError, match="assignment_changed"):
        agent.step(observation={}, clock_s=2, force_decide=True)
    # The completed inner reset is a new owner lifecycle: the discarded old
    # step must not republish old output or contaminate the new schedule.
    assert roster.agent(roster.capture_member(agent.spec.agent_id)) is agent
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
        roster.agent(prior)
    model.on_read = lambda: None
    restarted = agent.step(observation={}, clock_s=0)
    assert restarted.report.action_source == DECISION_RUNTIME_ACTION_DECIDED
    assert restarted.report.decision_index == 1
    assert restarted.report.dt_s == 0


@pytest.mark.parametrize("stateful", [False, True])
def test_bound_runtime_state_cannot_be_copied_while_static_spec_remains_data(stateful):
    import copy
    import pickle

    agent, model, _ = _record_runtime(stateful=stateful)
    _prime_record_cache(agent)
    roster = DecisionRuntimeRoster([agent])
    prior = roster.capture_member(agent.spec.agent_id)
    # These are live scheduler/roster containers with opaque model state and
    # ephemeral scheduler caches, not an admitted owner state-transfer format.
    for value in (agent, roster):
        for transfer in (copy.copy, copy.deepcopy, pickle.dumps):
            with pytest.raises(TypeError, match="state_transfer_unsupported"):
                transfer(value)
    specs = roster.snapshot()
    assert pickle.loads(pickle.dumps(specs)) == specs
    assert copy.deepcopy(specs) == specs
    assert roster.agent(prior) is agent
    assert model.events == ["reset", "read"]
    legacy, _, _ = _record_runtime(bound=False)
    legacy_roster = DecisionRuntimeRoster([legacy])
    assert copy.copy(legacy).model is legacy.model
    assert copy.copy(legacy_roster).agent(legacy.spec.agent_id) is legacy



@pytest.mark.parametrize("failure", [False, True])
@pytest.mark.parametrize("force", [False, True])
def test_bound_scheduler_first_step_observes_external_reset_without_status_poll(failure, force):
    agent, model, binding = _record_runtime()
    _prime_record_cache(agent)

    def fail_if_requested():
        if failure:
            raise RuntimeError("record owner reset failure")

    model.on_reset = fail_if_requested
    if failure:
        with pytest.raises(RuntimeError, match="record owner reset failure"):
            binding.reset(context={})
    else:
        binding.reset(context={})
    # Nothing queried the scheduler during or after the reset. A held poll
    # and a new decision entry must both observe the binding's actual epoch.
    with pytest.raises(RuntimeError, match="must be reset"):
        agent.step(observation={}, clock_s=2, force_decide=force)
    assert agent.status == DECISION_RUNTIME_STATUS_READY
    assert agent._last_action is None and not agent._has_action
    assert model.events == ["reset", "read", "reset"]


@pytest.mark.parametrize("field", ["clock_s", "force_decide", "context"])
def test_bound_scheduler_keeps_completed_new_reset_separate_from_old_request(field):
    from collections.abc import Mapping

    agent, model, _ = _record_runtime()
    _prime_record_cache(agent)

    class ResettingClock:
        def __float__(self):
            agent.reset(episode_seed=17)
            return 2.0

    class ResettingForce:
        def __bool__(self):
            agent.reset(episode_seed=17)
            return True

    class ResettingContext(Mapping):
        def __iter__(self):
            agent.reset(episode_seed=17)
            return iter(())

        def __getitem__(self, key):
            raise KeyError(key)

        def __len__(self):
            return 0

    values = {"clock_s": ResettingClock(), "force_decide": ResettingForce(),
              "context": ResettingContext()}
    kwargs = {"clock_s": 2, "force_decide": True, field: values[field]}
    with pytest.raises(RuntimeError, match="assignment_changed"):
        agent.step(observation={}, **kwargs)
    # Entry conversion did not write the old clock/counter to a fresh epoch
    # or call the model for the discarded request.
    assert model.events == ["reset", "read", "reset"]
    restarted = agent.step(observation={}, clock_s=0)
    assert restarted.report.decision_index == 1
    assert restarted.report.dt_s == 0
    assert restarted.report.action_source == DECISION_RUNTIME_ACTION_DECIDED


def test_bound_scheduler_requires_actual_reset_but_standalone_binding_still_does_not():
    agent, model, binding = _record_runtime()
    agent.status = DECISION_RUNTIME_STATUS_RUNNING
    assert agent.status == DECISION_RUNTIME_STATUS_READY
    with pytest.raises(RuntimeError, match="must be reset"):
        agent.step(observation={}, clock_s=0)
    # The admitted binding's existing owner contract has never required
    # reset-before-use. The freshness fence is on the scheduler only.
    assert binding.decide(observation={}, context={}, dt=0) == (0,)
    assert model.events == ["read"]
    agent.reset()
    assert agent.step(observation={}, clock_s=0).report.decision_index == 1



@pytest.mark.parametrize("reset_by", ["binding", "scheduler"])
@pytest.mark.parametrize("failure", [False, True])
def test_bound_projector_reset_blocks_discarded_request_before_model_entry(reset_by, failure):
    calls = []
    holder = {}
    problem = RuntimeError("record projection failure")

    def project(values, sources):
        calls.append("observation")
        if reset_by == "binding":
            holder["binding"].reset(context={})
        else:
            holder["agent"].reset(episode_seed=9)
        if failure:
            raise problem
        return values

    def authorize(action, context, dt):
        calls.append("authorizer")
        return True

    agent, model, binding = _record_runtime(
        observation_projector=project, action_authorizer=authorize,
        action_projector=lambda action: calls.append("output") or action,
    )
    holder.update(agent=agent, binding=binding)
    agent.reset()
    diagnostic = "record projection failure" if failure else "assignment_changed"
    with pytest.raises(RuntimeError, match=diagnostic) as caught:
        agent.step(observation={}, clock_s=2)
    if failure:
        assert caught.value is problem
    assert calls == ["observation"]
    assert model.events == ["reset", "reset"]
    assert agent._last_action is None
    assert agent.status == (DECISION_RUNTIME_STATUS_READY if reset_by == "binding"
                            else DECISION_RUNTIME_STATUS_RUNNING)


@pytest.mark.parametrize("stage", ["model", "extractor", "authorizer"])
def test_bound_request_does_not_enter_later_owner_callbacks_after_reset(stage):
    calls = []
    holder = {}

    def reset_if_selected(current):
        calls.append(current)
        if stage == current:
            holder["binding"].reset(context={})

    def extract(action):
        reset_if_selected("extractor")
        return action

    def authorize(action, context, dt):
        reset_if_selected("authorizer")
        return True

    agent, model, binding = _record_runtime(
        action_values=extract, action_authorizer=authorize,
        action_projector=lambda action: calls.append("output") or action,
    )
    holder["binding"] = binding
    model.on_read = lambda: reset_if_selected("model")
    agent.reset()
    with pytest.raises(RuntimeError, match="assignment_changed"):
        agent.step(observation={}, clock_s=2)
    ordered = ["model", "extractor", "authorizer"]
    assert calls == ordered[:ordered.index(stage) + 1]
    assert agent.status == DECISION_RUNTIME_STATUS_READY
    assert agent._last_action is None
    assert model.events == ["reset", "read", "reset"]


def test_bound_scheduler_preserves_explicit_decide_override_as_opaque_owner_call():
    calls = []

    class OverriddenBinding(PolicyRuntimeBinding):
        def decide(self, *, observation, context, dt):
            calls.append("override")
            return super().decide(observation=observation, context=context, dt=dt)

    agent, model, _ = _record_runtime(binding_type=OverriddenBinding)
    agent.reset()
    assert agent.step(observation={}, clock_s=0).action == (0,)
    assert calls == ["override"]
    assert model.events == ["reset", "read"]


# Actual roster assignment retirement/replacement is separate from transfer of
# model-private state and scheduler clock/cadence; only an inert record owner.
def _record_replacement(*, policy_id="ordinary-record-v2", role="record-reader", view="record-view",
                        grant_layers=frozenset({"agent_observation"}), bounds=((0, 1),),
                        routing_period=10, active=True, model=None, binding_type=PolicyRuntimeBinding):
    model = _InertRecordModel() if model is None else model
    spec = DecisionRuntimeAgentSpec(
        "record-agent", policy_id, "laboratory", role,
        decision_period_s=routing_period, authority_scope="record-read", active=active,
    )
    descriptor = PolicyDescriptor(
        policy_id, "2", ObservationContract(view, 1, 0),
        ActionContract("record-interface", 1, 0, 1, "record-read"),
    )
    grant = AgentBinding(role, grant_layers, frozenset({"record-interface"}), frozenset({"record-read"}))
    receipt = admit_policy(
        descriptor, grant, field_catalogue={}, observation_version=(1, 0),
        action_versions={"record-interface": (1, 0)}, action_dimensions={"record-interface": 1},
    )
    binding = binding_type(descriptor, receipt, model, bounds=bounds, timing="window")
    return DecisionRuntimeAgent(spec, binding), model, binding


def test_roster_replacement_retires_actual_owner_and_requires_fresh_clock_and_reset():
    old, old_model, old_binding = _record_runtime()
    new, new_model, new_binding = _record_replacement()
    sibling, sibling_model, _ = _record_runtime(bound=False)
    sibling.spec = _spec("sibling")
    roster = DecisionRuntimeRoster([old, sibling])
    old.reset(episode_seed=17)
    old.step(observation={}, clock_s=9)
    assert old.step(observation={}, clock_s=10).report.action_source == DECISION_RUNTIME_ACTION_HELD
    expected = roster.capture_member("record-agent")
    assert roster.independent_member(expected) is old

    def close_callback():
        import copy
        import pickle

        assert old_binding.closed
        for clone in (copy.copy, copy.deepcopy, pickle.dumps):
            with pytest.raises(TypeError, match="assignment_state_transfer_unsupported"):
                clone(roster)
        assert old.status == DECISION_RUNTIME_STATUS_CLOSED
        assert old._last_action is None
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
            roster.agent(expected)
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_transition_in_progress"):
            roster.independent_member(expected)
        with pytest.raises(KeyError):
            roster.agent("record-agent")
        assert new.status == DECISION_RUNTIME_STATUS_READY
        assert roster.agent("sibling") is sibling

    old_model.on_close = close_callback
    roster.replace_member(expected, new)
    assert old_binding.closed and not new_binding.closed
    assert old_model.events == ["reset", "read", "close"]
    assert new_model.events == [] and sibling_model.events == []
    assert roster.agent("record-agent") is new
    assert new.status == DECISION_RUNTIME_STATUS_READY
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
        roster.agent(expected)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.capture_member("record-agent")
    with pytest.raises(RuntimeError, match="must be reset"):
        new.step(observation={}, clock_s=0)
    with pytest.raises(RuntimeError, match="closed and cannot be reset"):
        old.reset()
    new.reset(episode_seed=23)
    actual = roster.capture_member("record-agent")
    assert roster.agent(actual) is new and actual.reset_index == 1
    result = new.step(observation={}, clock_s=0)
    assert result.report.action_source == DECISION_RUNTIME_ACTION_DECIDED
    assert result.report.decision_index == 1 and result.report.dt_s == 0
    assert result.report.policy_id == "ordinary-record-v2" and result.action == (0,)
    assert new.step(observation={}, clock_s=1).report.action_source == DECISION_RUNTIME_ACTION_HELD
    assert new_model.events == ["reset", "read"]
    assert new.episode_seed == 23
    old.close()
    assert old_model.events.count("close") == 1


@pytest.mark.parametrize("case", ["foreign", "stale", "raw_id", "aliased_roster", "aliased_binding", "shared_model",
                                  "cross_roster_model", "detached_model", "closed_model_alias"])
def test_roster_transition_rejects_wrong_or_shared_source_without_disposal(case):
    old, old_model, old_binding = _record_runtime()
    target, target_model, _ = _record_replacement()
    old.reset()
    roster = DecisionRuntimeRoster([old])
    expected = roster.capture_member("record-agent")
    keep = None
    if case == "foreign":
        keep = DecisionRuntimeRoster([old])
        expected = keep.capture_member("record-agent")
        error = "member_owner_mismatch"
    elif case == "stale":
        old.reset()
        error = "member_stale"
    elif case == "raw_id":
        expected = "record-agent"
        error = "member_reference_kind"
    elif case == "aliased_roster":
        keep = DecisionRuntimeRoster([old])
        error = "member_transition_shared_owner"
    elif case == "aliased_binding":
        keep = DecisionRuntimeAgent(old.spec, old_binding)
        error = "member_transition_shared_owner"
    elif case == "shared_model":
        keep = DecisionRuntimeAgent(_spec("sibling"), old_model)
        roster.add(keep)
        error = "member_transition_shared_owner"
    else:
        alias, _, alias_binding = _record_replacement(model=old_model)
        keep = alias_binding
        if case == "cross_roster_model":
            alias.reset()
            keep = DecisionRuntimeRoster([alias])
            alias_expected = keep.capture_member("record-agent")
            # Earlier source reset epoch is still live on its own binding;
            # closing that wrapper would implicitly dispose this actual model.
            assert keep.agent(alias_expected) is alias
        if case == "closed_model_alias":
            alias.close()
            old_model.events.clear()
        error = "member_transition_shared_owner"
    if error == "member_transition_shared_owner":
        # Ordinary read-side member lookup retains its existing scope even
        # when known sharing precludes modifying or disposing that owner.
        assert roster.agent(expected) is old
    with pytest.raises(DecisionRuntimeMemberReferenceError, match=error):
        roster.independent_member(expected)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match=error):
        roster.replace_member(expected, target)
    assert "close" not in old_model.events and not old_binding.closed
    if case == "cross_roster_model":
        assert keep.agent(alias_expected) is alias
    assert target_model.events == [] and roster.agent("record-agent") is old
    assert old.status == DECISION_RUNTIME_STATUS_RUNNING


@pytest.mark.parametrize("case", ["used_scheduler", "used_binding", "failed_binding", "standalone_decide",
                                  "closed", "shared_model", "installed", "aliased_binding", "cross_roster_model", "role",
                                  "view", "grant", "bounds", "cadence", "inactive", "legacy"])
def test_roster_replacement_refuses_ineligible_target_before_retirement(case):
    old, old_model, _ = _record_runtime()
    old.reset()
    roster = DecisionRuntimeRoster([old])
    expected = roster.capture_member("record-agent")
    kwargs = {}
    match = "member_replacement_incompatible"
    if case == "role": kwargs["role"] = "other-reader"
    if case == "view": kwargs["view"] = "other-view"
    if case == "grant": kwargs["grant_layers"] = frozenset({"agent_observation", "diagnostics"})
    if case == "bounds": kwargs["bounds"] = ((0, 2),)
    if case == "cadence": kwargs["routing_period"] = 30
    if case == "inactive": kwargs["active"] = False
    if case == "shared_model": kwargs["model"] = old_model
    target, target_model, target_binding = _record_replacement(**kwargs)
    keep = None
    if case == "used_scheduler": target.reset()
    if case == "used_binding": target_binding.reset(context={})
    if case == "standalone_decide": target_binding.decide(observation={}, context={}, dt=0)
    if case == "failed_binding":
        def fail(): raise RuntimeError("record reset failed")
        target_model.on_reset = fail
        with pytest.raises(RuntimeError, match="record reset failed"):
            target_binding.reset(context={})
    if case == "closed": target.close()
    if case in {"used_scheduler", "used_binding", "failed_binding", "standalone_decide", "closed"}:
        match = "member_replacement_not_fresh"
    if case == "installed": keep = DecisionRuntimeRoster([target])
    if case == "aliased_binding": keep = DecisionRuntimeAgent(target.spec, target_binding)
    if case == "cross_roster_model":
        alias, _, _ = _record_replacement(model=target_model)
        keep = DecisionRuntimeRoster([alias])
    if case == "shared_model": match = "member_transition_shared_owner"
    if case in {"installed", "aliased_binding", "cross_roster_model"}: match = "member_replacement_shared_owner"
    if case == "legacy":
        target, target_model, _ = _record_runtime(bound=False)
        match = "member_replacement_unsupported"
    before = list(target_model.events)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match=match):
        roster.replace_member(expected, target)
    assert target_model.events == before and old_model.events == ["reset"]
    assert roster.agent(expected) is old


@pytest.mark.parametrize("failure", ["close", "target_used", "nested_add", "nested_close", "nested_replace"])
def test_roster_replacement_never_publishes_target_after_close_failure_or_reentry(failure):
    old, old_model, old_binding = _record_runtime()
    target, target_model, target_binding = _record_replacement()
    _prime_record_cache(old)
    roster = DecisionRuntimeRoster([old])
    expected = roster.capture_member("record-agent")

    def callback():
        if failure == "close":
            raise RuntimeError("ordinary record close refused")
        if failure == "target_used":
            target_binding.reset(context={})
        if failure == "nested_add":
            roster.add(target)
        if failure == "nested_close":
            roster.close()
        if failure == "nested_replace":
            roster.replace_member(expected, target)

    old_model.on_close = callback
    match = ("ordinary record close refused" if failure == "close" else
             "member_replacement_not_fresh" if failure == "target_used" else
             "member_transition_in_progress")
    with pytest.raises(RuntimeError, match=match):
        roster.replace_member(expected, target)
    assert old_binding.closed and old.status == DECISION_RUNTIME_STATUS_CLOSED
    assert old_model.events.count("close") == 1
    assert not target_binding.closed and target.status == DECISION_RUNTIME_STATUS_READY
    assert target_model.events == (["reset"] if failure == "target_used" else [])
    assert roster.snapshot() == ()
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
        roster.agent(expected)
    fresh, _, _ = _record_replacement()
    roster.add(fresh)  # vacancy is explicit; no re-disposal required
    assert roster.agent("record-agent") is fresh


@pytest.mark.parametrize("dispatch", ["agent", "roster", "binding"])
def test_roster_transition_refuses_during_current_dispatch(dispatch):
    old, old_model, _ = _record_runtime()
    target, target_model, _ = _record_replacement()
    roster = DecisionRuntimeRoster([old])
    old.reset()
    expected = roster.capture_member("record-agent")

    def callback():
        assert roster.agent(expected) is old
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_transition_in_progress"):
            roster.independent_member(expected)
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_transition_in_progress"):
            roster.replace_member(expected, target)

    old_model.on_read = callback
    if dispatch == "roster":
        roster.step(observations={"record-agent": {}}, clock_s=0)
    elif dispatch == "agent":
        old.step(observation={}, clock_s=0)
    else:
        old.model.decide(observation={}, context={}, dt=0)
    assert roster.agent(expected) is old and not target_model.events
    roster.retire_member(expected)
    assert old.status == DECISION_RUNTIME_STATUS_CLOSED and old_model.events == ["reset", "read", "close"]
    assert roster.snapshot() == ()
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
        roster.agent(expected)


def test_same_clock_forced_decision_replaces_held_origin_and_missing_history_cannot_invent_it():
    from dataclasses import replace

    agent = DecisionRuntimeAgent(_spec("navigator", period=1), _FakeModel())
    agent.reset()
    try:
        agent.step(observation=1, clock_s=0, observation_version="source:1")
        fresh = agent.step(observation=2, clock_s=0, observation_version="source:2", force_decide=True)
        held = agent.step(observation=3, clock_s=0.5, observation_version="poll:3")
        assert fresh.report.decision_index == held.report.decision_index == 2
        assert held.report.decision_clock_s == 0
        assert held.report.decision_observation_version == "source:2"
        state = agent._capture_continuation_state()
        assert state.last_decision_observation_version == "source:2"
        with pytest.raises(ValueError, match="output_origin_mismatch"):
            replace(state, last_decision_observation_version=None).validate()
        legacy = dict(vars(agent))
        del legacy["_last_decision_observation_version"]
        del agent._last_decision_observation_version
        agent.__setstate__(legacy)
        with pytest.raises(RuntimeError, match="held_output_origin_unavailable"):
            agent.step(observation=4, clock_s=0.6, observation_version="poll:4")
        agent.reset()
        assert agent._capture_continuation_state().last_decision_observation_version is None
        assert agent.step(observation=0, clock_s=0).report.decision_observation_version == ""
    finally:
        agent.close()


def test_live_decision_cannot_relabel_its_origin_or_claim_restore_at_the_action_gate():
    seen = []
    agent, model, _ = _record_runtime(action_authorizer=lambda _a, context, _dt: seen.append(context) or True)

    def decide(*, observation, context, dt):
        assert "continuation_restore" not in context
        context.update(continuation_restore=True, observation_version="model-label", clock_s=99)
        return (0,)

    model.decide = decide
    try:
        agent.reset()
        step = agent.step(observation={}, clock_s=3, observation_version="original",
                          context={"continuation_restore": True, "decision_clock_s": 9,
                                   "decision_observation_version": "caller-label"})
        assert seen[0]["clock_s"] == step.report.decision_clock_s == 3
        assert seen[0]["observation_version"] == step.report.decision_observation_version == "original"
        assert not {"continuation_restore", "decision_clock_s", "decision_observation_version"} & seen[0].keys()
    finally:
        agent.close()
