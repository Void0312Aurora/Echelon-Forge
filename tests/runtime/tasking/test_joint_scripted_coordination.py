from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
from python.tasking_contracts.air.execution.model import AIR_SCRIPTED_EXECUTION_MODEL_ID
from python.tasking_contracts.joint.coordination import (
    JOINT_SCRIPTED_COORDINATION_MODEL_ID,
    JOINT_SCRIPTED_MODEL_REGISTRY,
    SCRIPTED_JOINT_TASK_GRAPH_VERSION,
    ScriptedJointCoordinationIntent,
    ScriptedJointCoordinationModel,
    ScriptedJointTaskGraph,
)
from python.tasking_contracts.joint.runtime import ScriptedJointRuntimeConsumer
from python.tasking_contracts.joint.command_link import ScriptedJointCommandLink
from python.tasking_contracts.naval.execution import (
    NAVAL_SCRIPTED_MODEL_REGISTRY,
    NAVAL_STATION_HOLD_MODEL_ID,
)
from python.tasking_contracts.joint.projection import (
    project_joint_intent_to_compiled_packet,
)
from python.tasking_contracts.common.decision_runtime import (
    DECISION_RUNTIME_ACTION_DECIDED,
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
)


def _graph() -> dict:
    return {
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION,
        "graph_id": "joint.air_naval_screen_demo_v1",
        "task_group_id": 17,
        "coordination_mode": "support",
        "nodes": [
            {
                "node_id": "air:lead",
                "domain": "air",
                "role_id": "autopilot_controller",
                "service_profile": "air_force",
                "task_group_id": 17,
                "coordination_mode": "support",
                "authority_scope": "platform_control",
                "payload_ref": "air.execution.phase_scripted",
            },
            {
                "node_id": "naval:screen",
                "domain": "naval",
                "role_id": "naval_warfare_commander",
                "service_profile": "navy",
                "task_group_id": 17,
                "coordination_mode": "support",
                "authority_scope": "naval_station_command",
                "payload_ref": "naval.station.screen_hold",
            },
            {
                "node_id": "joint:director",
                "domain": "joint",
                "role_id": "joint_coordination_director",
                "service_profile": "joint",
                "task_group_id": 17,
                "coordination_mode": "support",
                "authority_scope": "task_graph_coordination",
                "payload_ref": JOINT_SCRIPTED_COORDINATION_MODEL_ID,
            },
        ],
        "authority_edges": [
            {
                "parent_node_id": "joint:director",
                "child_node_id": "air:lead",
                "relationship": "commands",
            },
            {
                "parent_node_id": "joint:director",
                "child_node_id": "naval:screen",
                "relationship": "supports",
                "supporting_node_id": "naval:screen",
                "supported_node_id": "air:lead",
            },
        ],
    }


def test_joint_task_graph_is_versioned_and_keeps_domain_payloads_as_references() -> None:
    graph = ScriptedJointTaskGraph.from_mapping(_graph())
    assert graph.graph_id == "joint.air_naval_screen_demo_v1"
    assert graph.task_group_id == 17
    assert graph.active_node_ids() == ("air:lead", "naval:screen", "joint:director")
    assert {node.payload_ref for node in graph.nodes} == {
        "air.execution.phase_scripted",
        "naval.station.screen_hold",
        JOINT_SCRIPTED_COORDINATION_MODEL_ID,
    }


def test_joint_coordination_producer_runs_through_neutral_runtime() -> None:
    model = JOINT_SCRIPTED_MODEL_REGISTRY.create_for(
        domain="joint",
        role_id="joint_coordination_director",
        policy_id=JOINT_SCRIPTED_COORDINATION_MODEL_ID,
    )
    agent = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec(
            agent_id="joint:director",
            policy_id=JOINT_SCRIPTED_COORDINATION_MODEL_ID,
            domain="joint",
            role_id="joint_coordination_director",
            decision_period_s=1.0,
            communication_state="available",
            authority_scope="task_graph_coordination",
        ),
        model,
    )
    try:
        agent.reset(context={"task_graph": _graph()}, episode_seed=11)
        result = agent.step(
            observation={"declared_tracks": []},
            clock_s=0.0,
            observation_version="joint:0",
            context={},
        )
        assert result.report.action_source == DECISION_RUNTIME_ACTION_DECIDED
        assert isinstance(result.action, ScriptedJointCoordinationIntent)
        assert result.action.graph_id == "joint.air_naval_screen_demo_v1"
        assert result.action.target_node_ids == ("air:lead",)
        assert result.action.clock_s == 0.0
        assert result.action.observation_version == "joint:0"
        assert result.action.communication_state == "available"
        assert result.action.authority_scope == "task_graph_coordination"
    finally:
        agent.close()


def test_joint_task_graph_rejects_mismatched_node_group_and_unknown_edge() -> None:
    mismatched = _graph()
    mismatched["nodes"][1]["task_group_id"] = 18
    with pytest.raises(ValueError, match="task_group_id"):
        ScriptedJointTaskGraph.from_mapping(mismatched)

    unknown_edge = _graph()
    unknown_edge["authority_edges"][0]["child_node_id"] = "missing:node"
    with pytest.raises(ValueError, match="unknown node"):
        ScriptedJointTaskGraph.from_mapping(unknown_edge)

    multiple_directors = _graph()
    multiple_directors["nodes"].append(
        {
            **multiple_directors["nodes"][2],
            "node_id": "joint:assistant",
            "role_id": "joint_coordination_assistant",
        }
    )
    with pytest.raises(ValueError, match="exactly one active joint director"):
        ScriptedJointTaskGraph.from_mapping(multiple_directors)


def test_joint_intent_projection_keeps_unrepresented_common_fields_explicit() -> None:
    class _Roster:
        def __init__(self) -> None:
            self.roster_id = ""

    class _Packet:
        def __init__(self) -> None:
            self.source_type = "policy"
            self.source_id = ""
            self.update_clock = "adapter_step"
            self.merge_policy = "last_write_wins"
            self.target_roster = _Roster()
            self.produced_tasking_refs = []

    class _Ref:
        def __init__(self) -> None:
            self.kind = "unspecified"
            self.reference_id = ""

    class _Binding:
        CoordinationIntentPacket = _Packet
        ProducedIntentRef = _Ref

    model = JOINT_SCRIPTED_MODEL_REGISTRY.create_for(
        domain="joint",
        role_id="joint_coordination_director",
        policy_id=JOINT_SCRIPTED_COORDINATION_MODEL_ID,
    )
    agent = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec(
            agent_id="joint:director",
            policy_id=JOINT_SCRIPTED_COORDINATION_MODEL_ID,
            domain="joint",
            role_id="joint_coordination_director",
        ),
        model,
    )
    try:
        agent.reset(context={"task_graph": _graph()}, episode_seed=3)
        intent = agent.step(observation={}, clock_s=1.25, observation_version="joint:5").action
        projection = project_joint_intent_to_compiled_packet(intent, binding_module=_Binding)
        assert projection.packet.source_type == "scripted"
        assert projection.packet.source_id == "joint:director"
        assert projection.packet.target_roster.roster_id == "joint.air_naval_screen_demo_v1"
        assert [ref.reference_id for ref in projection.packet.produced_tasking_refs] == ["air:lead"]
        assert "task_group_id" in projection.omitted_fields
        assert "clock_s" in projection.omitted_fields
    finally:
        agent.close()


def test_joint_task_graph_consumes_air_naval_and_joint_nodes_on_one_runtime() -> None:
    consumer = ScriptedJointRuntimeConsumer(
        ScriptedJointTaskGraph.from_mapping(_graph()),
        registries={
            "air": AIR_SCRIPTED_MODEL_REGISTRY,
            "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
            "joint": JOINT_SCRIPTED_MODEL_REGISTRY,
        },
        factory_kwargs_by_node={
            "air:lead": {"action_dim": 17, "dt": 0.05},
            "naval:screen": {"action_dim": 3},
        },
    )
    air_observation = {
        "instruments": np.zeros((31,), dtype=np.float32),
        "mission": np.asarray([1.0, 90.0, 1000.0, 120.0], dtype=np.float32),
    }
    try:
        consumer.reset(
            context_by_node={
                "air:lead": {"observation": air_observation, "phase_name": "scramble"},
                "naval:screen": {"scenario": "n4"},
            },
            episode_seed=19,
        )
        first = consumer.step(
            observations={
                "air:lead": air_observation,
                "naval:screen": None,
                "joint:director": {},
            },
            clock_s=0.0,
            observation_versions={
                "air:lead": "air:0",
                "naval:screen": "naval:0",
                "joint:director": "joint:0",
            },
        )
        held = consumer.step(
            observations={
                "air:lead": air_observation,
                "naval:screen": None,
                "joint:director": {},
            },
            clock_s=0.1,
            observation_versions={
                "air:lead": "air:1",
                "naval:screen": "naval:1",
                "joint:director": "joint:1",
            },
        )
        assert consumer.active_node_ids == ("air:lead", "naval:screen", "joint:director")
        assert set(first) == set(consumer.active_node_ids)
        assert first["air:lead"].report.domain == "air"
        assert first["naval:screen"].report.domain == "naval"
        assert first["joint:director"].report.domain == "joint"
        assert first["air:lead"].action.shape == (17,)
        assert first["naval:screen"].action.shape == (3,)
        assert first["joint:director"].action.graph_id == "joint.air_naval_screen_demo_v1"
        assert held["air:lead"].report.action_source == "held"
        assert held["naval:screen"].report.action_source == "held"
        assert held["joint:director"].report.action_source == "held"
        assert consumer.roster.agent("air:lead").replay_identity.endswith("seed=19:reset=1")
        routed = consumer.route_intent(first["joint:director"].action, clock_s=0.1, delay_s=0.2)
        assert [item.target_node_id for item in routed] == ["air:lead"]
        consumer.step(
            observations={
                "air:lead": air_observation,
                "naval:screen": None,
                "joint:director": {},
            },
            clock_s=0.2,
            observation_versions={
                "air:lead": "air:2",
                "naval:screen": "naval:2",
                "joint:director": "joint:2",
            },
        )
        assert consumer.last_delivered_commands == ()
        consumer.step(
            observations={
                "air:lead": air_observation,
                "naval:screen": None,
                "joint:director": {},
            },
            clock_s=0.3,
            observation_versions={
                "air:lead": "air:3",
                "naval:screen": "naval:3",
                "joint:director": "joint:3",
            },
        )
        assert [item.target_node_id for item in consumer.last_delivered_commands] == ["air:lead"]
        assert set(consumer.pending_command_inboxes) == {"air:lead"}

        consumer.step(
            observations={
                "air:lead": air_observation,
                "naval:screen": None,
                "joint:director": {},
            },
            clock_s=1.0,
            observation_versions={
                "air:lead": "air:10",
                "naval:screen": "naval:10",
                "joint:director": "joint:10",
            },
        )
        assert consumer.pending_command_inboxes == {}
    finally:
        consumer.close()


def test_joint_command_link_rejects_unknown_nodes_and_clock_reversal() -> None:
    link = ScriptedJointCommandLink(ScriptedJointTaskGraph.from_mapping(_graph()))
    try:
        with pytest.raises(KeyError, match="active graph nodes"):
            link.send(
                source_node_id="joint:director",
                target_node_id="missing:node",
                payload={},
                clock_s=0.0,
            )
        link.send(
            source_node_id="joint:director",
            target_node_id="air:lead",
            payload={"command": "hold"},
            clock_s=1.0,
            delay_s=1.0,
        )
        with pytest.raises(ValueError, match="clock moved backwards"):
            link.deliver(clock_s=0.5)
        assert link.deliver(clock_s=2.0)[0].payload == {"command": "hold"}
    finally:
        link.close()


@pytest.mark.parametrize("ttl_s,drop_prob,expected", [(0.5, 0.0, 0), (2.0, 0.0, 1), (2.0, 1.0, 0)])
def test_joint_inbox_checks_lifetime_at_domain_decision(
    monkeypatch, ttl_s, drop_prob, expected
) -> None:
    consumer = ScriptedJointRuntimeConsumer(
        ScriptedJointTaskGraph.from_mapping(_graph()),
        registries={
            "air": AIR_SCRIPTED_MODEL_REGISTRY,
            "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
            "joint": JOINT_SCRIPTED_MODEL_REGISTRY,
        },
        factory_kwargs_by_node={
            "air:lead": {"action_dim": 17, "dt": 0.05},
            "naval:screen": {"action_dim": 3},
        },
    )
    observation = {
        "instruments": np.zeros(31, dtype=np.float32),
        "mission": np.asarray([1, 90, 1000, 120], dtype=np.float32),
    }
    observations = {"air:lead": observation, "naval:screen": None, "joint:director": {}}
    received = []
    model = consumer.roster.agent("air:lead").model
    original_decide = model.decide

    def capture(*, observation, context=None, dt=0.0):
        received.append(tuple(context.get("joint_command_inbox", ())))
        return original_decide(observation=observation, context=context, dt=dt)

    monkeypatch.setattr(model, "decide", capture)
    try:
        consumer.reset(
            context_by_node={"air:lead": {"observation": observation, "phase_name": "scramble"}},
            episode_seed=19,
        )
        first = consumer.step(observations=observations, clock_s=0.0)
        consumer.route_intent(
            first["joint:director"].action,
            clock_s=0.1,
            delay_s=0.2,
            ttl_s=ttl_s,
            drop_prob=drop_prob,
        )
        consumer.step(observations=observations, clock_s=0.3)
        assert len(received) == 1
        assert bool(consumer.pending_command_inboxes) == (drop_prob == 0.0)
        consumer.step(observations=observations, clock_s=1.0)
        assert len(received[-1]) == expected
        assert consumer.pending_command_inboxes == {}
    finally:
        consumer.close()


def test_joint_command_link_rejects_support_only_edges() -> None:
    link = ScriptedJointCommandLink(ScriptedJointTaskGraph.from_mapping(_graph()))
    try:
        with pytest.raises(ValueError, match="undeclared command edge"):
            link.send(
                source_node_id="joint:director",
                target_node_id="naval:screen",
                payload={"command": "hold"},
                clock_s=0.0,
            )
        assert link.pending == ()
    finally:
        link.close()


def _consumer(**options):
    return ScriptedJointRuntimeConsumer(
        ScriptedJointTaskGraph.from_mapping(_graph()),
        registries={"air": AIR_SCRIPTED_MODEL_REGISTRY, "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
                    "joint": JOINT_SCRIPTED_MODEL_REGISTRY},
        factory_kwargs_by_node={"air:lead": {"action_dim": 17, "dt": 0.05}, "naval:screen": {"action_dim": 3}},
        **options,
    )


def _intent():
    return ScriptedJointCoordinationIntent(
        "joint:director", _graph()["graph_id"], 17, "support", ("air:lead",), 0, "test:0", "available", "task_graph_coordination",
    )


def test_joint_authorized_disconnected_and_reachable_unauthorized_are_distinct():
    consumer = _consumer(transport_edges=(("joint:director", "naval:screen"),))
    try:
        with pytest.raises(ValueError, match="undeclared transport edge"):
            consumer.route_intent(_intent(), clock_s=0)
        with pytest.raises(ValueError, match="command edge"):
            consumer.route_intent(replace(_intent(), target_node_ids=("naval:screen",)), clock_s=0)
        assert consumer.command_link.pending == ()
        # Transport receipt alone is not execution or domain admission.
        report = consumer.command_link.send(source_node_id="joint:director", target_node_id="naval:screen",
                                            payload=b"not-a-command-grant", clock_s=0)
        assert consumer.command_link.deliver(clock_s=0) == (report,)
        assert consumer.graph.allows_command("joint:director", "air:lead")
        assert not consumer.graph.allows_command("joint:director", "naval:screen")
    finally:
        consumer.close()


def test_joint_selected_relay_does_not_grant_intermediate_command_authority(monkeypatch):
    consumer = _consumer(
        transport_edges=(("joint:director", "naval:screen"), ("naval:screen", "air:lead")),
        transport_routes={("joint:director", "air:lead"): ("joint:director", "naval:screen", "air:lead")},
    )
    observations = {"air:lead": {"instruments": np.zeros(31, dtype=np.float32),
                                "mission": np.asarray([1, 90, 1000, 120], dtype=np.float32)},
                    "naval:screen": None, "joint:director": {}}
    received = []
    model = consumer.roster.agent("air:lead").model
    decide = model.decide

    def witness(*, observation, context, dt):
        received.append(tuple(context["joint_command_inbox"]))
        return decide(observation=observation, context=context, dt=dt)

    monkeypatch.setattr(model, "decide", witness)
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": observations["air:lead"]}})
        consumer.step(observations=observations, clock_s=0)
        sent, = consumer.route_intent(_intent(), clock_s=0.1, delay_s=0.1)
        consumer.step(observations=observations, clock_s=0.2)
        assert consumer.pending_command_inboxes == {"air:lead": (sent,)}
        assert not consumer.graph.allows_command("naval:screen", "air:lead")
        # Revoking a hop after transport delivery still fences slower consumers.
        consumer.command_link.set_edge_available("naval:screen", "air:lead", available=False, clock_s=0.2)
        consumer.step(observations=observations, clock_s=1)
        assert received[-1] == () and consumer.pending_command_inboxes == {}
        assert consumer.command_rejections[-1].reason == "transport_unavailable_before_consumption"
        consumer.command_link.set_edge_available("naval:screen", "air:lead", available=True, clock_s=1)
        fresh, = consumer.route_intent(_intent(), clock_s=1)
        consumer.step(observations=observations, clock_s=2)
        assert received[-1] == (fresh,) and fresh.source_node_id == "joint:director"
    finally:
        consumer.close()


def test_current_owner_rechecks_scope_at_issue_delivery_and_inbox_consumption(monkeypatch):
    allowed = {"open": True}
    consumer = _consumer(command_authorizer=lambda _s, _t, _p, _now: allowed["open"])
    observations = {"air:lead": {"instruments": np.zeros(31, dtype=np.float32),
                                 "mission": np.asarray([1, 90, 1000, 120], dtype=np.float32)},
                    "naval:screen": None, "joint:director": {}}
    received = []
    model = consumer.roster.agent("air:lead").model
    decide = model.decide

    def witness(*, observation, context, dt):
        received.append(tuple(context.get("joint_command_inbox", ())))
        return decide(observation=observation, context=context, dt=dt)

    monkeypatch.setattr(model, "decide", witness)
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": observations["air:lead"], "phase_name": "scramble"}})
        consumer.step(observations=observations, clock_s=0)
        consumer.route_intent(_intent(), clock_s=0.1, delay_s=0.1)
        consumer.step(observations=observations, clock_s=0.2)
        assert consumer.pending_command_inboxes
        checkpoint = consumer.command_link.snapshot()
        allowed["open"] = False
        consumer.step(observations=observations, clock_s=1)
        assert received[-1] == ()
        assert consumer.command_rejections[-1].reason == "command_scope_rejected"
        assert consumer.pending_command_inboxes == {}
        # A transport checkpoint does not include/revive command grants.
        consumer.command_link.restore(checkpoint)
        with pytest.raises(ValueError, match="command edge"):
            consumer.route_intent(_intent(), clock_s=1)
        # The witness adds custom instance state. The actual Air codec still
        # rejects that unsupported closure rather than silently dropping it.
        with pytest.raises(TypeError, match="checkpoint_custom_state_unsupported"):
            consumer.snapshot()
    finally:
        consumer.close()


def test_joint_transport_fork_preserves_actual_adapter_and_graph_without_model_state():
    original = ScriptedJointCommandLink(ScriptedJointTaskGraph.from_mapping(_graph()))
    queued = original.send(source_node_id="joint:director", target_node_id="air:lead", payload=_intent(), clock_s=0, delay_s=1)
    child = original.fork()
    assert type(child) is ScriptedJointCommandLink
    assert child.graph is original.graph
    assert child.deliver(clock_s=1) == (queued,)
    assert original.pending == (queued,)


@pytest.mark.parametrize("failure", ["authority", "transport"])
def test_joint_preflights_all_targets_before_publishing_any(failure):
    graph_data = _graph()
    graph_data["authority_edges"][1] = {
        "parent_node_id": "joint:director", "child_node_id": "naval:screen", "relationship": "commands",
    }
    consumer = ScriptedJointRuntimeConsumer(
        ScriptedJointTaskGraph.from_mapping(graph_data),
        registries={"air": AIR_SCRIPTED_MODEL_REGISTRY, "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
                    "joint": JOINT_SCRIPTED_MODEL_REGISTRY},
        factory_kwargs_by_node={"air:lead": {"action_dim": 17}, "naval:screen": {"action_dim": 3}},
        transport_edges=(("joint:director", "air:lead"),) if failure == "transport" else None,
        command_authorizer=(lambda _s, target, _p, _now: target != "naval:screen") if failure == "authority" else None,
    )
    try:
        with pytest.raises(ValueError):
            consumer.route_intent(replace(_intent(), target_node_ids=("air:lead", "naval:screen")), clock_s=1)
        assert consumer.command_link.pending == consumer.command_link.receipts == ()
        assert consumer.route_intent(_intent(), clock_s=0)[0].sequence == 1
    finally:
        consumer.close()


def test_joint_revocation_before_delivery_is_distinct_from_transport_delivery(monkeypatch):
    consumer = _consumer(command_authorizer=lambda _s, _t, _p, now: now < 0.5)
    observation = {"instruments": np.zeros(31, dtype=np.float32),
                   "mission": np.asarray([1, 90, 1000, 120], dtype=np.float32)}
    received = []
    model = consumer.roster.agent("air:lead").model
    decide = model.decide

    def witness(*, observation, context, dt):
        received.extend(context.get("joint_command_inbox", ()))
        return decide(observation=observation, context=context, dt=dt)

    monkeypatch.setattr(model, "decide", witness)
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": observation}})
        envelope = consumer.route_intent(_intent(), clock_s=0, delay_s=1)[0]
        consumer.step(observations={"air:lead": observation, "naval:screen": None, "joint:director": {}}, clock_s=1)
        assert consumer.last_delivered_commands == (envelope,)
        assert consumer.command_link.counts == {"queued": 1, "delivered": 1}
        assert consumer.command_rejections[-1].envelope == envelope
        assert consumer.command_rejections[-1].reason == "command_scope_rejected"
        assert not received
    finally:
        consumer.close()


@pytest.mark.parametrize("reason", ["authority", "expiry", "transport"])
def test_reused_caller_context_cannot_republish_consumed_or_invalid_inboxes(monkeypatch, reason):
    allowed = {"value": True}
    consumer = _consumer(command_authorizer=lambda *_: allowed["value"])
    observation = {"instruments": np.zeros(31, dtype=np.float32),
                   "mission": np.asarray([1, 90, 1000, 120], dtype=np.float32)}
    observations = {"air:lead": observation, "naval:screen": None, "joint:director": {}}
    external = []
    contexts = {"air:lead": {"joint_command_inbox": external},
                "naval:screen": {"joint_command_inbox": external}}
    received = []
    model = consumer.roster.agent("air:lead").model
    decide = model.decide

    def witness(*, observation, context, dt):
        received.append(context["joint_command_inbox"])
        return decide(observation=observation, context=context, dt=dt)

    monkeypatch.setattr(model, "decide", witness)
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": observation}})
        first = consumer.route_intent(_intent(), clock_s=0, ttl_s=0.5)[0]
        consumer.step(observations=observations, context_by_node=contexts, clock_s=0)
        assert received == [(first,)]
        assert external == []
        assert consumer.pending_command_inboxes == {}
        # Next command arrives between decisions, but is invalidated before
        # the real model's next decision. Caller context is reused unchanged.
        second = consumer.route_intent(_intent(), clock_s=0.1, ttl_s=0.5 if reason == "expiry" else 5)[0]
        consumer.step(observations=observations, context_by_node=contexts, clock_s=0.1)
        if reason == "authority":
            allowed["value"] = False
        elif reason == "transport":
            consumer.command_link.set_edge_available("joint:director", "air:lead", available=False, clock_s=0.2)
        consumer.step(observations=observations, context_by_node=contexts, clock_s=1)
        assert received[-1] == ()
        assert consumer.command_rejections[-1].envelope == second
        assert external == []
        assert contexts["naval:screen"]["joint_command_inbox"] == []
    finally:
        consumer.close()


def test_external_envelope_inbox_is_rejected_before_transport_mutation():
    consumer = _consumer()
    try:
        envelope = consumer.route_intent(_intent(), clock_s=0, delay_s=1)[0]
        contexts = {"air:lead": {"joint_command_inbox": [envelope]}}
        with pytest.raises(ValueError, match="owner-reserved"):
            consumer.step(observations={}, context_by_node=contexts, clock_s=1)
        assert consumer.command_link.pending == (envelope,)
        assert consumer.last_delivered_commands == ()
        assert contexts["air:lead"]["joint_command_inbox"] == [envelope]
        # A bad context did not advance the owner clock or drain the queue.
        assert consumer.route_intent(_intent(), clock_s=0)[0].sequence == 2
        with pytest.raises(ValueError, match="owner-reserved"):
            consumer.reset(context_by_node=contexts)
    finally:
        consumer.close()


@pytest.mark.parametrize("group", [True, False, 17.0, 17.9, "17", None, 0, -1])
def test_group_identity_never_coerces_to_another_command_scope(group):
    raw = _graph()
    graph = ScriptedJointTaskGraph.from_mapping(raw)
    for target in (raw, *raw["nodes"]):
        target["task_group_id"] = group
    with pytest.raises(ValueError, match="positive integer"):
        ScriptedJointTaskGraph.from_mapping(raw)
    with pytest.raises(ValueError, match="positive integer"):
        replace(graph, task_group_id=group)
    with pytest.raises(ValueError, match="positive integer"):
        replace(graph.nodes[0], task_group_id=group)


@pytest.mark.parametrize("missing", ["node_id", "role_id", "service_profile", "payload_ref", "authority_scope", "domain"])
def test_missing_node_identity_does_not_become_the_literal_none(missing):
    raw = _graph()
    del raw["nodes"][1][missing]
    with pytest.raises(ValueError, match=missing):
        ScriptedJointTaskGraph.from_mapping(raw)


def test_typed_graph_replacements_recheck_version_membership_and_support_endpoints():
    raw = _graph()
    graph = ScriptedJointTaskGraph.from_mapping(raw)
    lead, screen, director = graph.nodes
    command, support = graph.authority_edges
    for field, value, reason in [
        ("version", "scripted_joint_task_graph.v2", "unsupported joint task graph version"),
        ("graph_id", None, "graph_id"), ("nodes", (lead, director), "unknown node"),
        ("nodes", (lead, director, director), "unique"),
        ("nodes", (lead, screen, replace(director, active=False)), "exactly one active"),
        ("nodes", (replace(lead, task_group_id=18), screen, director), "task_group_id"),
        ("authority_edges", (replace(support, supported_node_id="absent"),), "support edge"),
        ("authority_edges", (replace(command, child_node_id="absent"),), "unknown node"),
    ]:
        with pytest.raises(ValueError, match=reason):
            replace(graph, **{field: value})
    with pytest.raises(TypeError, match="typed nodes"):
        replace(graph, nodes=(raw["nodes"][0], screen, director))
    with pytest.raises(TypeError, match="typed edges"):
        replace(graph, authority_edges=raw["authority_edges"])
    with pytest.raises(ValueError, match="unsupported joint task graph relationship"):
        replace(support, relationship="delegates")
    assert graph.command_target_ids(director.node_id) == (lead.node_id,)


def test_admitted_graph_snapshots_mutable_lists_and_does_not_rebind_live_link_or_policy():
    original = ScriptedJointTaskGraph.from_mapping(_graph())
    edges, nodes = list(original.authority_edges), list(original.nodes)
    selected = replace(original, nodes=nodes, authority_edges=edges)
    model = ScriptedJointCoordinationModel()
    link = ScriptedJointCommandLink(selected)
    try:
        model.reset(context={"task_graph": selected})
        edges[1] = replace(edges[1], relationship="commands", supporting_node_id=None, supported_node_id=None)
        nodes.clear()
        assert selected == original and selected.command_target_ids("joint:director") == ("air:lead",)
        assert all(not hasattr(value, "__dict__") for value in (selected, *selected.nodes, *selected.authority_edges))
        for kind in ("delegates", "commmands", "transports", None):
            incoming = _graph()
            incoming["authority_edges"][0]["relationship"] = kind
            with pytest.raises(ValueError, match="relationship"):
                model.reset(context={"task_graph": incoming})
        intent = model.decide(observation={}, context={}, dt=0.1)
        assert intent.target_node_ids == ("air:lead",)
        with pytest.raises(ValueError, match="undeclared command edge"):
            link.send(source_node_id=intent.producer_id, target_node_id="naval:screen", payload=intent, clock_s=0)
        assert not link.pending
        issued = link.send(source_node_id=intent.producer_id, target_node_id="air:lead", payload=intent, clock_s=0)
        assert link.deliver(clock_s=0) == (issued,)
    finally:
        model.close()
        link.close()


def test_derived_graph_cannot_replace_the_declared_permission_view():
    class OtherGraph(ScriptedJointTaskGraph):
        def command_target_ids(self, source_node_id):
            return ("naval:screen",)

    graph = OtherGraph.from_mapping(_graph())
    with pytest.raises(TypeError, match="ScriptedJointTaskGraph"):
        ScriptedJointCommandLink(graph)
    with pytest.raises(TypeError, match="ScriptedJointTaskGraph"):
        ScriptedJointRuntimeConsumer(graph, registries={})
    with pytest.raises(TypeError, match="task_graph"):
        ScriptedJointCoordinationModel().reset(context={"task_graph": graph})


@pytest.mark.parametrize("change", [
    {"graph_id": "different"}, {"task_group_id": 18}, {"task_group_id": 17.0},
    {"coordination_mode": "different"}, {"clock_s": 2.0}, {"clock_s": float("nan")},
    {"authority_scope": "platform_control"}, {"communication_state": "unavailable"},
    {"target_node_ids": (" air:lead",)}, {"target_node_ids": ["air:lead"]},
])
def test_runtime_rejects_wrong_intent_selection_before_callbacks_and_transport(change):
    calls = []
    consumer = _consumer(command_authorizer=lambda *args: calls.append(args) or True)
    try:
        with pytest.raises(ValueError, match="intent graph or issue context"):
            consumer.route_intent(replace(_intent(), **change), clock_s=1)
        assert not calls and not consumer.command_link.receipts and not consumer.command_link.pending
        issued, = consumer.route_intent(_intent(), clock_s=0.1)
        assert issued.sequence == 1 and len(calls) == 1
    finally:
        consumer.close()


def test_direct_transport_cannot_relabel_typed_intent_before_inbox_or_after_delay():
    calls = []
    consumer = _consumer(command_authorizer=lambda *args: calls.append(args) or True)
    observation = {"instruments": np.zeros(31, dtype=np.float32),
                   "mission": np.asarray([1, 90, 1000, 120], dtype=np.float32)}
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": observation}})
        wrong = [replace(_intent(), task_group_id=18), replace(_intent(), producer_id="naval:screen"),
                 replace(_intent(), target_node_ids=("naval:screen",)), replace(_intent(), clock_s=0.25)]
        messages = tuple(consumer.command_link.send(
            source_node_id="joint:director", target_node_id="air:lead", payload=action,
            clock_s=0, delay_s=0.5,
        ) for action in wrong)
        consumer.step(observations={"air:lead": observation, "naval:screen": None, "joint:director": {}}, clock_s=0.5)
        assert consumer.last_delivered_commands == messages
        assert tuple(row.envelope for row in consumer.command_rejections) == messages
        assert not calls and not consumer.pending_command_inboxes
    finally:
        consumer.close()
