"""Actual scripted Joint graph/model/scheduler/inbox/transport continuation."""

from __future__ import annotations

import copy
from dataclasses import replace
import pickle

import numpy as np
import pytest

from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
from python.tasking_contracts.common.decision_registry import PolicyRegistry, PolicyRegistration
from python.tasking_contracts.common.decision_runtime import DecisionRuntimeAgent, DecisionRuntimeRoster
from python.tasking_contracts.joint.continuation import JointRuntimeCheckpoint
from python.tasking_contracts.joint.coordination import (
    JOINT_SCRIPTED_MODEL_REGISTRY, SCRIPTED_JOINT_TASK_GRAPH_VERSION,
    ScriptedJointCoordinationIntent, ScriptedJointTaskGraph,
)
from python.tasking_contracts.joint.runtime import ScriptedJointRuntimeConsumer
from python.tasking_contracts.naval.execution import NAVAL_SCRIPTED_MODEL_REGISTRY


def _graph():
    return ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "continuation.joint.v1",
        "task_group_id": 17, "coordination_mode": "support",
        "nodes": [
            dict(node_id="joint:director", domain="joint", role_id="joint_coordination_director",
                 authority_scope="task_graph_coordination", payload_ref="joint.coordination.task_graph_scripted",
                 task_group_id=17, coordination_mode="support", service_profile="joint"),
            dict(node_id="air:lead", domain="air", role_id="autopilot_controller",
                 authority_scope="platform_control", payload_ref="air.execution.phase_scripted",
                 task_group_id=17, coordination_mode="support", service_profile="air_force"),
            dict(node_id="naval:screen", domain="naval", role_id="naval_warfare_commander",
                 authority_scope="naval_station_command", payload_ref="naval.station.screen_hold",
                 task_group_id=17, coordination_mode="support", service_profile="navy"),
        ],
        "authority_edges": [
            dict(parent_node_id="joint:director", child_node_id=target, relationship="commands")
            for target in ("air:lead", "naval:screen")
        ],
    })


def _observations():
    instruments = np.zeros(42, dtype=np.float32)
    instruments[0], instruments[2], instruments[3] = 100, 900, 900
    instruments[9], instruments[30] = 84, 85
    return {"joint:director": {}, "air:lead": {
        "instruments": instruments, "mission": np.asarray([1, 90, 1000, 120], dtype=np.float32),
    }, "naval:screen": None}


def _consumer(**options):
    consumer = ScriptedJointRuntimeConsumer(
        _graph(), registries={"air": AIR_SCRIPTED_MODEL_REGISTRY, "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
                              "joint": JOINT_SCRIPTED_MODEL_REGISTRY},
        factory_kwargs_by_node={"air:lead": {"action_dim": 17, "dt": 0.05}}, **options,
    )
    consumer.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}}, episode_seed=23)
    return consumer


def _step(consumer, clock):
    return consumer.step(observations=_observations(), clock_s=clock,
                         context_by_node={"air:lead": {"phase_name": "stable_flight"}},
                         observation_versions={"air:lead": f"obs:{clock}"})


def _intent(target="air:lead"):
    return ScriptedJointCoordinationIntent(
        "joint:director", _graph().graph_id, 17, "support", (target,), 0, "version:0",
        "available", "task_graph_coordination",
    )


def _restore(checkpoint, authorizer=None, graph=None):
    return ScriptedJointRuntimeConsumer.from_checkpoint(
        checkpoint, graph=graph or _graph(), command_authorizer=authorizer,
    )


def _equal_steps(actual, expected):
    assert actual.keys() == expected.keys()
    for node_id in actual:
        assert actual[node_id].report == expected[node_id].report
        if type(actual[node_id].action) is np.ndarray:
            np.testing.assert_array_equal(actual[node_id].action, expected[node_id].action)
        else:
            assert actual[node_id].action == expected[node_id].action


def test_joint_history_preserves_availability_values_without_reissuing_live_writer():
    source = _consumer()
    child = None
    edge = ("joint:director", "air:lead")
    writer = source.command_link.bind_edge_availability_writer("selected-host", (edge,))
    try:
        source.command_link.commit_edge_availability(writer, availability_by_edge={edge: False}, clock_s=0)
        checkpoint = source.snapshot()
        child = _restore(checkpoint)
        with pytest.raises(ValueError, match="unavailable"):
            child.command_link.require_route(*edge)
        with pytest.raises(ValueError, match="not_current"):
            child.command_link.commit_edge_availability(writer, availability_by_edge={edge: True}, clock_s=0)
        fresh = child.command_link.bind_edge_availability_writer("receiver", (edge,))
        child.command_link.commit_edge_availability(fresh, availability_by_edge={edge: True}, clock_s=0)
        with pytest.raises(ValueError, match="overlap"):
            source.command_link.set_edge_available(*edge, available=True, clock_s=0)
        source.command_link.commit_edge_availability(writer, availability_by_edge={edge: False}, clock_s=0)
        child.command_link.require_route(*edge)
        child.command_link.restore(child.command_link.snapshot())
        with pytest.raises(ValueError, match="not_current"):
            child.command_link.commit_edge_availability(fresh, availability_by_edge={edge: True}, clock_s=0)
    finally:
        writer.close()
        if child is not None:
            child.close()
        source.close()


def test_joint_relay_history_retains_topology_and_rechecks_independent_receiver_hops():
    source = _consumer(
        transport_edges=(("joint:director", "naval:screen"), ("naval:screen", "air:lead")),
        transport_routes={("joint:director", "air:lead"): ("joint:director", "naval:screen", "air:lead")},
    )
    child = None
    try:
        _step(source, 0)
        queued, = source.route_intent(_intent(), clock_s=0.1, delay_s=0.1)
        checkpoint = source.snapshot()
        child = _restore(checkpoint)
        assert child.command_link.transport_routes == source.command_link.transport_routes
        _equal_steps(_step(child, 0.2), _step(source, 0.2))
        assert child.pending_command_inboxes == source.pending_command_inboxes == {"air:lead": (queued,)}
        child.command_link.set_node_available("naval:screen", available=False, clock_s=0.2)
        _step(child, 1)
        assert child.pending_command_inboxes == {}
        assert child.command_rejections[-1].reason == "transport_unavailable_before_consumption"
        assert source.pending_command_inboxes == {"air:lead": (queued,)}
        source.command_link.require_route("joint:director", "air:lead")
        fork = source.command_link.fork()
        try:
            assert type(fork) is type(source.command_link)
            assert fork.transport_routes == source.command_link.transport_routes
        finally:
            fork.close()
    finally:
        if child is not None:
            child.close()
        source.close()


@pytest.mark.parametrize("boundary", ["reset", "held", "decided"])
def test_joint_continues_real_models_cadence_outputs_rng_queue_and_delivered_inbox(boundary):
    source = _consumer()
    children = []
    try:
        if boundary != "reset":
            _step(source, 0)
            source.route_intent(_intent(), clock_s=0.1, delay_s=0.1, ttl_s=4)
            _step(source, 0.25)
            assert source.pending_command_inboxes
            if boundary == "decided":
                _step(source, 1)
        source.route_intent(_intent(), clock_s=1 if boundary == "decided" else 0.25, delay_s=2, ttl_s=5)
        source.route_intent(_intent("naval:screen"), clock_s=1 if boundary == "decided" else 0.25,
                            delay_s=4, ttl_s=0.2)
        checkpoint = source.snapshot()
        children = [_restore(checkpoint), _restore(checkpoint)]
        for child in children:
            assert child.graph == source.graph and child.graph is not source.graph
            assert child.pending_command_inboxes == source.pending_command_inboxes
            assert child.command_link.pending == source.command_link.pending
            assert child.last_delivered_commands == source.last_delivered_commands
            for node in source.active_node_ids:
                assert child.roster.agent(node).model is not source.roster.agent(node).model
        for clock in (1.25, 1.5, 2, 2.5, 3):
            expected = _step(source, clock)
            for child in children:
                _equal_steps(_step(child, clock), expected)
                assert child.pending_command_inboxes == source.pending_command_inboxes
                assert child.command_rejections == source.command_rejections
                assert child.command_link.receipts == source.command_link.receipts
                assert child.command_link.counts == source.command_link.counts
                assert child.roster.agent("air:lead").model.snapshot()._state == source.roster.agent("air:lead").model.snapshot()._state
            for owner in (source, *children):
                owner.route_intent(_intent(), clock_s=clock, delay_s=0.1, ttl_s=1, drop_prob=0.4)
        assert source.command_link.counts.get("expired", 0) == 1
        children[0].roster.agent("air:lead")._last_action[:] = 0
        assert np.any(children[1].roster.agent("air:lead")._last_action)
        assert np.any(source.roster.agent("air:lead")._last_action)
        children[0].command_link.set_edge_available("joint:director", "air:lead", available=False, clock_s=3)
        assert children[1].command_link.pending == source.command_link.pending
    finally:
        for child in children:
            child.close()
        source.close()


@pytest.mark.parametrize("reason", ["expiry", "authority", "transport"])
def test_restored_delivered_inbox_rechecks_actual_destination_at_consumption(reason):
    source = _consumer(command_authorizer=lambda *_: True)
    child = None
    try:
        _step(source, 0)
        item = source.route_intent(_intent(), clock_s=0.1, ttl_s=0.5 if reason == "expiry" else 5)[0]
        _step(source, 0.25)
        checkpoint = source.snapshot()
        with pytest.raises(ValueError, match="current_authorizer_required"):
            _restore(checkpoint)
        child = _restore(checkpoint, authorizer=lambda *_: reason != "authority")
        if reason == "transport":
            child.command_link.set_edge_available("joint:director", "air:lead", available=False, clock_s=0.25)
        assert child.pending_command_inboxes == {"air:lead": (item,)}
        _step(child, 1)
        expected = {"expiry": "expired_before_consumption", "authority": "command_scope_rejected",
                    "transport": "transport_unavailable_before_consumption"}[reason]
        assert child.command_rejections[-1].reason == expected
        assert child.pending_command_inboxes == {}
        assert source.pending_command_inboxes == {"air:lead": (item,)}
    finally:
        if child:
            child.close()
        source.close()


def test_history_survives_source_close_but_never_restores_source_callback_or_rewinds_owner():
    def old_authorizer(*_):
        raise AssertionError("checkpoint must not retain source callback")

    source = _consumer(command_authorizer=old_authorizer)
    _step(source, 0)
    checkpoint = source.snapshot()
    source.close()
    child = _restore(checkpoint, authorizer=lambda *_: True)
    try:
        assert _step(child, 0.5)["air:lead"].report.action_source == "held"
        child.route_intent(_intent(), clock_s=0.5)
        with pytest.raises(ValueError, match="backwards"):
            child.command_link.deliver(clock_s=0.25)
        child.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}})
        assert child.command_link.pending == ()
        assert _step(child, 0)["air:lead"].report.action_source == "decided"
        for operation in (copy.copy, copy.deepcopy, pickle.dumps):
            with pytest.raises(TypeError, match="not_transferable"):
                operation(checkpoint)
        with pytest.raises(TypeError, match="owner_issued"):
            JointRuntimeCheckpoint()
        with pytest.raises(AttributeError, match="immutable"):
            checkpoint._state = None
        with pytest.raises(TypeError, match="checkpoint_kind"):
            _restore(object())
        with pytest.raises(ValueError, match="graph_mismatch"):
            _restore(checkpoint, graph=replace(_graph(), graph_id="different"), authorizer=lambda *_: True)
    finally:
        child.close()


@pytest.mark.parametrize("closure", ["mutable_pending", "mutable_delivered", "custom_model", "custom_consumer", "shared_member", "shared_model", "copied_member", "copied_roster"])
def test_unsupported_closure_fails_before_publishing_or_changing_source(closure):
    source = _consumer()
    alias = None
    try:
        _step(source, 0)
        if closure.startswith("mutable"):
            source.command_link.send(source_node_id="joint:director", target_node_id="air:lead",
                                     payload={"mutable": []}, clock_s=0, delay_s=0 if closure.endswith("delivered") else 1)
            if closure.endswith("delivered"):
                _step(source, 0.25)
        elif closure == "custom_model":
            source.roster.agent("air:lead").model.future_state = 1
        elif closure == "custom_consumer":
            source.extra_inbox = []
        elif closure == "shared_member":
            alias = DecisionRuntimeRoster([source.roster.agent("air:lead")])
        elif closure == "copied_member":
            alias = copy.copy(source.roster.agent("air:lead"))
        elif closure == "copied_roster":
            alias = copy.copy(source.roster)
        else:
            agent = source.roster.agent("air:lead")
            alias = DecisionRuntimeAgent(agent.spec, agent.model)
        before = source.command_link.pending, source.pending_command_inboxes, source.command_link.counts
        with pytest.raises(TypeError, match="unsupported"):
            source.snapshot()
        assert (source.command_link.pending, source.pending_command_inboxes, source.command_link.counts) == before
        assert alias is not None or not closure.startswith("shared")
    finally:
        source.close()


def test_snapshot_during_authorizer_callback_rejects_incomplete_operation():
    observed = []
    source = None

    def authorize(*_):
        with pytest.raises(RuntimeError, match="idle_open_owner"):
            source.snapshot()
        observed.append(True)
        return True

    source = _consumer(command_authorizer=authorize)
    try:
        source.route_intent(_intent(), clock_s=0)
        assert observed == [True]
        source.snapshot()
    finally:
        source.close()


def test_arbitrary_registered_policy_is_not_given_a_universal_codec():
    class Custom:
        def reset(self, *, context):
            pass

        def decide(self, *, observation, context, dt):
            return None

        def close(self):
            pass

    graph = _graph()
    graph = replace(graph, nodes=tuple(replace(node, payload_ref="air.custom") if node.domain == "air" else node for node in graph.nodes))
    consumer = ScriptedJointRuntimeConsumer(graph, registries={
        "air": PolicyRegistry((PolicyRegistration("air.custom", "air", ("autopilot_controller",), Custom),)),
        "naval": NAVAL_SCRIPTED_MODEL_REGISTRY, "joint": JOINT_SCRIPTED_MODEL_REGISTRY,
    })
    try:
        consumer.reset()
        with pytest.raises(TypeError, match="concrete model codec"):
            consumer.snapshot()
    finally:
        consumer.close()


def test_delivered_inbox_reaches_actual_model_once_after_restore(monkeypatch):
    source = _consumer()
    child = None
    try:
        _step(source, 0)
        delivered = source.route_intent(_intent(), clock_s=0.1, ttl_s=3)[0]
        _step(source, 0.25)
        child = _restore(source.snapshot())
        seen = []
        model = child.roster.agent("air:lead").model
        decide = model.decide

        def witness(*, observation, context, dt):
            seen.append(context["joint_command_inbox"])
            return decide(observation=observation, context=context, dt=dt)

        # Instrument the restored actual model only after its supported capture.
        monkeypatch.setattr(model, "decide", witness)
        assert _step(child, 0.5)["air:lead"].report.action_source == "held"
        assert seen == []
        _step(child, 1)
        assert seen == [(delivered,)]
        _step(child, 2)
        assert seen == [(delivered,), ()]
        assert source.pending_command_inboxes == {"air:lead": (delivered,)}
    finally:
        if child:
            child.close()
        source.close()


@pytest.mark.parametrize("mutation", ["before_reset", "closed", "terminated", "invalid_vector", "extra_link", "extra_scheduler"])
def test_incomplete_or_custom_future_state_has_no_checkpoint(mutation):
    source = _consumer()
    try:
        if mutation == "before_reset":
            source.close()
            source = ScriptedJointRuntimeConsumer(
                _graph(), registries={"air": AIR_SCRIPTED_MODEL_REGISTRY, "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
                                      "joint": JOINT_SCRIPTED_MODEL_REGISTRY},
                factory_kwargs_by_node={"air:lead": {"action_dim": 17}},
            )
        else:
            _step(source, 0)
            if mutation == "closed":
                source.close()
            elif mutation == "terminated":
                source.roster.agent("air:lead").terminate(reason="qualification")
            elif mutation == "invalid_vector":
                source.roster.agent("air:lead")._last_action[0] = np.nan
            elif mutation == "extra_link":
                source.command_link.future_queue = []
            else:
                source.roster.agent("air:lead").future_cache = []
        with pytest.raises((TypeError, RuntimeError), match="unsupported|not_running|idle_open_owner"):
            source.snapshot()
    finally:
        source.close()


def test_receiver_failure_disposes_unpublished_models_and_leaves_source_unchanged(monkeypatch):
    from python.tasking_contracts.air.execution.model import AirScriptedExecutionModel

    source = _consumer()
    try:
        _step(source, 0)
        original = source.roster.agent("air:lead").model
        before = original.snapshot()._state
        checkpoint = source.snapshot()
        disposed = []
        close = AirScriptedExecutionModel.close

        def fail_restore(self, _checkpoint):
            assert self is not original
            raise ValueError("qualification.receiver_preparation_failed")

        def witness_close(self):
            disposed.append(self)
            close(self)

        monkeypatch.setattr(AirScriptedExecutionModel, "restore", fail_restore)
        monkeypatch.setattr(AirScriptedExecutionModel, "close", witness_close)
        with pytest.raises(ValueError, match="receiver_preparation_failed"):
            _restore(checkpoint)
        assert len(disposed) == 1 and disposed[0] is not original
        assert disposed[0]._closed
        assert original.snapshot()._state == before
        assert _step(source, 0.5)["air:lead"].report.action_source == "held"
    finally:
        source.close()


def test_same_air_role_can_have_separate_models_and_independent_cadences():
    graph = _graph()
    lead = next(node for node in graph.nodes if node.domain == "air")
    graph = replace(graph, nodes=graph.nodes + (replace(lead, node_id="air:wing"),))
    source = ScriptedJointRuntimeConsumer(
        graph, registries={"air": AIR_SCRIPTED_MODEL_REGISTRY, "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
                           "joint": JOINT_SCRIPTED_MODEL_REGISTRY},
        factory_kwargs_by_node={"air:lead": {"action_dim": 4}, "air:wing": {"action_dim": 17}},
    )
    child = None
    try:
        wing = source.roster.agent("air:wing")
        wing.spec = replace(wing.spec, decision_period_s=0.5)
        observations = _observations()
        observations["air:wing"] = observations["air:lead"]
        source.reset(context_by_node={node: {"observation": observations[node]}
                                      for node in ("air:lead", "air:wing")})
        source.step(observations=observations, clock_s=0)
        child = _restore(source.snapshot(), graph=replace(graph))
        for clock in (0.25, 0.5, 0.75, 1):
            expected = source.step(observations=observations, clock_s=clock)
            actual = child.step(observations=observations, clock_s=clock)
            _equal_steps(actual, expected)
            if clock == 0.5:
                assert actual["air:lead"].report.action_source == "held"
                assert actual["air:wing"].report.action_source == "decided"
    finally:
        if child:
            child.close()
        source.close()


def test_checkpoint_preserves_rejection_tail_and_independent_endpoint_availability():
    source = _consumer()
    child = None
    try:
        _step(source, 0)
        item = source.route_intent(_intent(), clock_s=0.1, ttl_s=0.2)[0]
        _step(source, 0.15)
        _step(source, 0.5)
        assert source.command_rejections[-1].envelope == item
        source.command_link.set_node_available("naval:screen", available=False, clock_s=0.5)
        child = _restore(source.snapshot())
        assert child.command_rejections == source.command_rejections
        with pytest.raises(KeyError, match="active graph nodes"):
            child.route_intent(_intent("naval:screen"), clock_s=0.5)
        child.command_link.set_node_available("naval:screen", available=True, clock_s=0.5)
        child.route_intent(_intent("naval:screen"), clock_s=0.5)
        with pytest.raises(KeyError, match="active graph nodes"):
            source.route_intent(_intent("naval:screen"), clock_s=0.5)
        assert source.command_link.pending == ()
    finally:
        if child:
            child.close()
        source.close()


def test_partial_decision_failure_requires_completed_reset_before_new_checkpoint():
    source = _consumer()
    try:
        _step(source, 0)
        checkpoint = source.snapshot()
        source.route_intent(_intent(), clock_s=0.1, ttl_s=3)
        # Air is first in the sorted roster: its clocks/private model advance
        # before the invalid domain observation fails. Never certify that as a
        # completed Joint consume boundary merely because calls are now idle.
        bad = _observations()
        bad["air:lead"] = None
        with pytest.raises(TypeError, match="observation must be a dict"):
            source.step(observations=bad, clock_s=1)
        with pytest.raises(RuntimeError, match="completed_reset_after_failure"):
            source.snapshot()
        # A previously completed history remains independent of later failure.
        child = _restore(checkpoint)
        try:
            assert _step(child, 0.5)["air:lead"].report.action_source == "held"
        finally:
            child.close()
        with pytest.raises(TypeError, match="requires context"):
            source.reset()
        with pytest.raises(RuntimeError, match="completed_reset_after_failure"):
            source.snapshot()
        source.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}})
        source.snapshot()
    finally:
        source.close()


def _admitted_consumer(**updates):
    return _consumer(coordination_policy_authorizer=updates.pop("coordination_policy_authorizer", lambda *_: True),
                     **updates)


def _restore_admitted(checkpoint, **updates):
    options = dict(graph=_graph(), command_authorizer=lambda *_: True,
                   coordination_policy_authorizer=lambda *_: True,
                   coordination_authorization_context={"clock_s": 10.0})
    options.update(updates)
    return ScriptedJointRuntimeConsumer.from_checkpoint(checkpoint, **options)


@pytest.mark.parametrize("boundary", ["reset", "held", "decided"])
def test_admitted_director_continues_fresh_policy_epoch_and_actual_pending_inboxes(boundary):
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeMemberReferenceError
    from python.tasking_contracts.policy import PolicyRuntimeBinding

    source = _admitted_consumer()
    children = []
    try:
        if boundary != "reset":
            _step(source, 0)
            source.route_intent(source.roster.agent("joint:director")._last_action,
                                clock_s=0.1, delay_s=0.1, ttl_s=4)
            _step(source, 0.25)
            if boundary == "decided":
                _step(source, 1)
        source.route_intent(_intent(), clock_s=1 if boundary == "decided" else 0.25, delay_s=2, ttl_s=4)
        director = source.roster.agent("joint:director")
        assert type(director.model) is PolicyRuntimeBinding and director.model.policy.checkpoint is None
        reference = source.roster.capture_member("joint:director")
        checkpoint = source.snapshot()
        children = [_restore_admitted(checkpoint), _restore_admitted(checkpoint)]
        for child in children:
            restored = child.roster.agent("joint:director")
            assert restored.model is not director.model and restored.model.model is not director.model.model
            assert restored.model._current_reset_epoch() is not reference._epoch
            with pytest.raises(DecisionRuntimeMemberReferenceError):
                child.roster.agent(reference)
            assert child.roster.independent_member(child.roster.capture_member("joint:director")) is restored
        for clock in (1.25, 1.5, 2, 2.5, 3):
            expected = _step(source, clock)
            for child in children:
                _equal_steps(_step(child, clock), expected)
                assert child.command_link.pending == source.command_link.pending
                assert child.pending_command_inboxes == source.pending_command_inboxes
                assert child.command_link.receipts == source.command_link.receipts
                assert child.command_link.counts == source.command_link.counts
                child.snapshot()
            for owner in (source, *children):
                owner.route_intent(owner.roster.agent("joint:director")._last_action,
                                   clock_s=clock, delay_s=0.1, ttl_s=1, drop_prob=0.4)
        source.roster.agent(reference)  # Capture did not retire the source assignment.
    finally:
        for child in children:
            child.close()
        source.close()


def test_admitted_director_receives_no_domain_fields_and_current_policy_rights_are_separate(monkeypatch):
    observed, authorizations = [], []
    rights = {"open": True}
    source = _admitted_consumer(
        coordination_policy_authorizer=lambda *_: authorizations.append(rights["open"]) or rights["open"],
    )
    binding = source.roster.agent("joint:director").model
    decide = binding.model.decide

    def witness(*, observation, context, dt):
        observed.append(observation)
        return decide(observation=observation, context=context, dt=dt)

    # Instrument only execution; this custom private state is not checkpointable.
    monkeypatch.setattr(binding.model, "decide", witness)
    try:
        observations = _observations()
        observations["joint:director"] = {"undeclared_world_truth": [999]}
        intent = source.step(observations=observations, clock_s=0)["joint:director"].action
        assert observed == [()] and authorizations == [True]
        rights["open"] = False
        with pytest.raises(ValueError, match="owner_rejected"):
            _step(source, 1)
        assert authorizations == [True, False] and source.command_link.pending == ()
        assert intent.producer_id == "joint:director"  # An output is not a grant.
        with pytest.raises(RuntimeError, match="completed_reset_after_failure"):
            source.snapshot()
    finally:
        source.close()


@pytest.mark.parametrize("mutation", ["source", "target", "graph", "scope", "clock", "group", "version"])
def test_admitted_director_checks_opaque_dto_before_current_owner_callback(mutation, monkeypatch):
    calls = []
    source = _admitted_consumer(coordination_policy_authorizer=lambda *_: calls.append(True) or True)
    model = source.roster.agent("joint:director").model.model
    decide = model.decide
    changes = {"source": dict(producer_id="other"), "target": dict(target_node_ids=("foreign",)),
               "graph": dict(graph_id="other"), "scope": dict(authority_scope="platform_control"),
               "clock": dict(clock_s=99), "group": dict(task_group_id=True),
               "version": dict(observation_version="changed")}

    def invalid(**kwargs):
        return replace(decide(**kwargs), **changes[mutation])

    monkeypatch.setattr(model, "decide", invalid)
    try:
        with pytest.raises(ValueError, match="policy.action_owner_validation_failed") as caught:
            _step(source, 0)
        assert type(caught.value.__cause__) is ValueError
        assert str(caught.value.__cause__) == (
            "joint.policy.intent_context_mismatch" if mutation in ("clock", "version")
            else "joint.policy.intent_contract_mismatch"
        )
        assert calls == [] and source.command_link.pending == ()
    finally:
        source.close()


@pytest.mark.parametrize("missing", ["callback", "context", "clock", "denied"])
def test_admitted_receiver_requires_independent_current_authority_and_clock(missing):
    source = _admitted_consumer()
    try:
        _step(source, 0)
        checkpoint = source.snapshot()
        changes = {"callback": dict(coordination_policy_authorizer=None),
                   "context": dict(coordination_authorization_context=None),
                   "clock": dict(coordination_authorization_context={"clock_s": float("nan")}),
                   "denied": dict(coordination_policy_authorizer=lambda *_: False)}[missing]
        before = source.command_link.pending, source.roster.agent("joint:director")._last_action
        with pytest.raises((ValueError, TypeError), match="required|owner_rejected"):
            _restore_admitted(checkpoint, **changes)
        assert (source.command_link.pending, source.roster.agent("joint:director")._last_action) == before
        source.snapshot()
    finally:
        source.close()


def test_admitted_restore_held_intent_is_history_but_uses_destination_clock_and_no_source_callback():
    source_calls, current_calls = [], []
    source = _admitted_consumer(coordination_policy_authorizer=lambda *_: source_calls.append(True) or True)
    child = None
    try:
        _step(source, 0)
        checkpoint = source.snapshot()
        source.close()

        def authorize(action, context, dt):
            current_calls.append((action.clock_s, context["clock_s"], dt, context.get("continuation_restore")))
            return True

        child = _restore_admitted(checkpoint, coordination_policy_authorizer=authorize)
        assert source_calls == [True] and current_calls == [(0, 10, 0, True)]
        assert _step(child, 0.5)["joint:director"].report.action_source == "held"
        assert len(current_calls) == 1  # Existing scheduler cache contract.
        _step(child, 1)
        assert current_calls[-1] == (1, 1, 1, None)
    finally:
        if child:
            child.close()
        source.close()


@pytest.mark.parametrize("alias", ["binding", "raw_model", "roster", "extra_endpoint"])
def test_admitted_director_checkpoint_rejects_known_aliases_and_custom_endpoint_state(alias):
    source = _admitted_consumer()
    retained = None
    try:
        _step(source, 0)
        director = source.roster.agent("joint:director")
        if alias == "binding":
            retained = DecisionRuntimeAgent(director.spec, director.model)
        elif alias == "raw_model":
            retained = DecisionRuntimeAgent(director.spec, director.model.model)
        elif alias == "roster":
            retained = DecisionRuntimeRoster([director])
        else:
            object.__setattr__(director.model._action_authorizer, "future", [])
        with pytest.raises((TypeError, RuntimeError), match="shared|unsupported"):
            source.snapshot()
        assert retained is not None or alias == "extra_endpoint"
    finally:
        source.close()


def test_admitted_director_receiver_failure_disposes_all_new_models(monkeypatch):
    from python.tasking_contracts.joint.coordination import ScriptedJointCoordinationModel

    source = _admitted_consumer()
    disposed = []
    original_close = ScriptedJointCoordinationModel.close

    def close(model):
        disposed.append(model)
        original_close(model)

    monkeypatch.setattr(ScriptedJointCoordinationModel, "close", close)
    try:
        _step(source, 0)
        checkpoint = source.snapshot()
        with pytest.raises(ValueError, match="owner_rejected"):
            _restore_admitted(checkpoint, coordination_policy_authorizer=lambda *_: False)
        assert len(disposed) == 1 and disposed[0]._closed
        assert not source.roster.agent("joint:director").model.closed
        _step(source, 0.5)
    finally:
        source.close()


def test_admitted_policy_does_not_grant_route_or_restored_inbox_consumption():
    source = _admitted_consumer(command_authorizer=lambda *_: True)
    child = None
    try:
        _step(source, 0)
        envelope, = source.route_intent(_intent(), clock_s=0.1)
        _step(source, 0.25)
        child = _restore_admitted(source.snapshot(), command_authorizer=lambda *_: False)
        assert child.pending_command_inboxes == {"air:lead": (envelope,)}
        held = _step(child, 0.5)["joint:director"]
        assert held.report.action_source == "held"
        assert child.command_rejections[-1].reason == "command_scope_rejected"
        with pytest.raises(ValueError, match="command edge"):
            child.route_intent(held.action, clock_s=0.5)
        assert source.pending_command_inboxes == {"air:lead": (envelope,)}
    finally:
        if child:
            child.close()
        source.close()


def test_admitted_director_bad_contract_closes_prepared_builtin_model(monkeypatch):
    from python.tasking_contracts.joint.coordination import ScriptedJointCoordinationModel

    graph = _graph()
    graph = replace(graph, nodes=tuple(replace(node, authority_scope="other") if node.domain == "joint" else node
                                       for node in graph.nodes))
    disposed = []
    close = ScriptedJointCoordinationModel.close

    def witness(model):
        disposed.append(model)
        close(model)

    monkeypatch.setattr(ScriptedJointCoordinationModel, "close", witness)
    with pytest.raises(ValueError, match="director_contract_mismatch"):
        ScriptedJointRuntimeConsumer(
            graph, registries={"joint": JOINT_SCRIPTED_MODEL_REGISTRY},
            coordination_policy_authorizer=lambda *_: True,
        )
    assert len(disposed) == 1 and disposed[0]._closed


def test_admitted_director_changed_held_output_fails_capture_without_authorizing_again():
    calls = []
    source = _admitted_consumer(coordination_policy_authorizer=lambda *_: calls.append(True) or True)
    try:
        _step(source, 0)
        director = source.roster.agent("joint:director")
        director._last_action = replace(director._last_action, target_node_ids=("foreign",))
        with pytest.raises(ValueError, match="intent_contract_mismatch"):
            source.snapshot()
        assert calls == [True]
    finally:
        source.close()


@pytest.mark.parametrize("change", [{"clock_s": 0.5}, {"observation_version": "later-poll"}])
@pytest.mark.parametrize("factory", [_consumer, _admitted_consumer])
def test_joint_held_intent_cannot_be_relabelled_with_a_later_poll(factory, change):
    source = factory()
    try:
        source.step(observations=_observations(), clock_s=0,
                    observation_versions={"joint:director": "actual-input"})
        held = source.step(observations=_observations(), clock_s=0.5,
                           observation_versions={"joint:director": "later-poll"})["joint:director"]
        assert held.report.action_source == "held"
        assert held.report.observation_version == "later-poll"
        assert held.report.decision_observation_version == held.action.observation_version == "actual-input"
        source.snapshot()
        agent = source.roster.agent("joint:director")
        agent._last_action = replace(agent._last_action, **change)
        with pytest.raises(ValueError, match="intent_decision_origin_mismatch"):
            source.snapshot()
    finally:
        source.close()
