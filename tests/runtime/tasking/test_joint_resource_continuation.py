"""Non-built-in admitted Joint resource, private state and current receiver."""

from __future__ import annotations

from dataclasses import replace
import hashlib
import json

import numpy as np
import pytest

from python.composition.declarations import ContentPin
from python.tasking_contracts.common.decision_registry import PolicyRegistration, PolicyRegistry
from python.tasking_contracts.joint.coordination import (
    SCRIPTED_JOINT_TASK_GRAPH_VERSION, ScriptedJointCoordinationIntent, ScriptedJointTaskGraph,
)
from python.tasking_contracts.joint.policy import (
    JointCoordinationStateAdapter, bind_joint_coordination_resource,
    joint_coordination_policy_descriptor,
)
from python.tasking_contracts.joint.runtime import ScriptedJointRuntimeConsumer
from python.tasking_contracts.naval.execution import NAVAL_SCRIPTED_MODEL_REGISTRY
from python.tasking_contracts.policy import PolicyCheckpoint
from python.tasking_contracts.policy_checkpoint_resource import verify_checkpoint_resource


POLICY_ID = "test.joint.retained_director"
BODY = b'{"model":"test-joint-director","initial_count":4}'
CHECKPOINT = PolicyCheckpoint(
    "fixture://joint/director", hashlib.sha256(BODY).hexdigest(), POLICY_ID, "1",
    "joint.coordination.no_domain_fields", 1, 0, "joint.task_graph_coordination", 1, 0,
    "test.joint.resource_owner",
)
DESCRIPTOR = json.dumps(CHECKPOINT.as_dict()).encode()
PIN = ContentPin("raw-file-sha256.v1", hashlib.sha256(DESCRIPTOR).hexdigest())
POLICY = replace(joint_coordination_policy_descriptor(), policy_id=POLICY_ID, checkpoint=CHECKPOINT)


def _graph():
    return ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "resource-joint", "task_group_id": 7,
        "coordination_mode": "support", "nodes": [dict(
            node_id=node, domain=domain, role_id=role, service_profile=domain, task_group_id=7,
            coordination_mode="support", authority_scope=scope, payload_ref=policy,
        ) for node, domain, role, scope, policy in (
            ("director", "joint", "joint_coordination_director", "task_graph_coordination", POLICY_ID),
            ("screen", "naval", "naval_warfare_commander", "naval_station_command", "naval.station.screen_hold"),
        )], "authority_edges": [dict(parent_node_id="director", child_node_id="screen", relationship="commands")],
    })


class Director:
    """An arbitrary protocol model, not a ScriptedJointCoordinationModel subtype."""

    def __init__(self, count):
        self.count, self.graph, self.producer_id, self.closed = count, None, "director", False

    def reset(self, *, context):
        self.graph = context["task_graph"]
        self.producer_id = context["agent_id"]

    def decide(self, *, observation, context, dt):
        assert observation == ()
        self.count += 1
        return ScriptedJointCoordinationIntent(
            self.producer_id, self.graph.graph_id, self.graph.task_group_id, self.graph.coordination_mode,
            self.graph.command_target_ids(self.producer_id), context["clock_s"], context["observation_version"],
            "available", "task_graph_coordination",
        )

    def close(self):
        self.closed = True


def _capture(model):
    assert type(model) is Director and not model.closed
    return model.count, model.graph, model.producer_id


def _restore(model, state):
    model.count, model.graph, model.producer_id = state


ADAPTER = JointCoordinationStateAdapter(POLICY, _capture, _restore)


def _registry(authorize, models, *, body=BODY, descriptor=DESCRIPTOR, expected_pin=PIN, graph=None, policy=POLICY):
    graph = _graph() if graph is None else graph
    def factory(*, producer_id):
        resource = verify_checkpoint_resource(descriptor, body, expected_descriptor_pin=expected_pin,
                                              expected_metadata=policy.checkpoint)

        def load(payload):
            model = Director(json.loads(payload)["initial_count"])
            models.append(model)
            return model

        return bind_joint_coordination_resource(
            policy=policy, resource=resource, expected_descriptor_pin=expected_pin,
            owner_loader=load, graph=graph, producer_id=producer_id, action_authorizer=authorize,
        )
    return {"joint": PolicyRegistry((PolicyRegistration(
        POLICY_ID, "joint", ("joint_coordination_director",), factory,
    ),)), "naval": NAVAL_SCRIPTED_MODEL_REGISTRY}


def _source(authorize=lambda *_: True):
    models = []
    source = ScriptedJointRuntimeConsumer(
        _graph(), registries=_registry(authorize, models), decision_period_s=1,
        coordination_policy_authorizer=authorize,
    )
    source.reset(episode_seed=19)
    return source, models


def _step(owner, clock):
    return owner.step(observations={"director": {}, "screen": None}, clock_s=clock)


def _child(checkpoint, authorize=lambda *_: True, *, models=None, **updates):
    models = [] if models is None else models
    options = dict(graph=_graph(), command_authorizer=None,
                   coordination_policy_authorizer=authorize,
                   coordination_authorization_context={"clock_s": 10},
                   coordination_state_adapter=ADAPTER, registries=_registry(authorize, models))
    options.update(updates)
    return ScriptedJointRuntimeConsumer.from_checkpoint(checkpoint, **options)


def test_independent_resource_model_continues_state_cadence_held_output_and_transport():
    source, models = _source()
    children = []
    try:
        action = _step(source, 0)["director"].action
        source.route_intent(action, clock_s=0.1, delay_s=0.1, ttl_s=5)
        _step(source, 0.25)
        source.route_intent(action, clock_s=0.25, delay_s=2, ttl_s=4, drop_prob=0.2)
        with pytest.raises((TypeError, ValueError), match="unsupported|director_contract"):
            source.snapshot()  # No guessed model codec.
        checkpoint = source.snapshot(coordination_state_adapter=ADAPTER)
        child_models = []
        children = [_child(checkpoint, models=child_models), _child(checkpoint, models=child_models)]
        assert len(child_models) == 2 and all(model is not models[0] for model in child_models)
        assert all(_capture(model) == _capture(models[0]) for model in child_models)
        for clock in (0.5, 1, 1.5, 2, 2.5):
            expected = _step(source, clock)
            for child in children:
                actual = _step(child, clock)
                assert actual["director"] == expected["director"]
                np.testing.assert_array_equal(actual["screen"].action, expected["screen"].action)
                assert actual["screen"].report == expected["screen"].report
                assert child.command_link.pending == source.command_link.pending
                assert child.pending_command_inboxes == source.pending_command_inboxes
        children[0].close()
        assert child_models[0].closed and not models[0].closed and not child_models[1].closed
    finally:
        for child in children:
            child.close()
        source.close()


def test_external_joint_resource_continues_with_native_world_and_independent_air_owner():
    from python.runtime_bootstrap import ensure_repo_imports
    ensure_repo_imports()
    import ef_py
    from python.rl.runtime import air_joint_continuation as owner
    from python.rl.runtime import air_policy
    from python.simulation.air.observation import build_air_scripted_observation
    from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeRoster

    graph = replace(_graph(), nodes=(_graph().nodes[0], replace(
        _graph().nodes[1], domain="air", role_id="autopilot_controller", service_profile="air",
        authority_scope="platform_control", payload_ref="air.execution.phase_scripted",
    )))
    facade = ef_py.RuntimeFacade(1)
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = [19], [0.05]
    spawns = []
    for index in range(2):
        item = ef_py.WorldSpawnRequest()
        item.world_index, item.entity_name, item.type_name = 0, f"Pilot:{index}", "Aircraft"
        item.side, item.x, item.z, item.vy = ef_py.Side.Blue, index * 1000, 1200, 220
        spawns.append(item)
    setup.spawn_requests = spawns
    policy_id, joint_id = facade.apply_world_setup(setup).entity_ids
    native = facade.fork_native_branch(0, "a" * 64, 128)
    refs = []
    for entity_id in (policy_id, joint_id):
        ref = ef_py.WorldEntityRef()
        ref.world_index, ref.entity_id = 0, entity_id
        refs.append(ref)

    def packet():
        return native.read_observation_packet(refs)

    first = packet()
    obs = [build_air_scripted_observation(o, i) for o, i in zip(first.agent_observations, first.instrument_states)]
    agent = air_policy.create_air_execution_policy_agent(
        policy_id=air_policy.AIR_EXECUTION_CHECKPOINT.policy_id,
        artifact=air_policy.AIR_EXECUTION_ARTIFACT.read_bytes(),
        descriptor=air_policy.AIR_EXECUTION_DESCRIPTOR.read_bytes(),
        action_authorizer=lambda *_: True, instrument_state=lambda: packet().instrument_states[0],
    )
    roster = DecisionRuntimeRoster([agent])
    roster.reset(context_by_agent={agent.spec.agent_id: {"observation": obs[0]}}, episode_seed=19)
    models = []
    authorize = lambda *_: True
    registries = _registry(authorize, models, graph=graph)
    registries["air"] = AIR_SCRIPTED_MODEL_REGISTRY
    joint = ScriptedJointRuntimeConsumer(
        graph, registries=registries, factory_kwargs_by_node={"screen": {"action_dim": 4, "dt": 0.05}},
        coordination_policy_authorizer=authorize, decision_period_s=0.1,
    )
    joint.reset(context_by_node={"screen": {"observation": obs[1]}}, episode_seed=19)
    source = owner.AirJointRuntime(native, roster, joint, policy_entity_id=policy_id,
        joint_entity_id=joint_id, joint_air_node_id="screen", authorize_native_actions=lambda *_: True)
    child = checkpoint = None
    try:
        _, results, packet_after = source.step()
        before = native.snapshot_facts().state_digest

        def capture_with_traffic(model):
            # A trusted private-model adapter must be observational. The
            # runtime is already capturing and cannot recursively step or fork.
            with pytest.raises(RuntimeError, match="idle_healthy_owner_required"):
                source.step()
            with pytest.raises(RuntimeError, match="idle_healthy_owner_required"):
                source.checkpoint(coordination_state_adapter=ADAPTER)
            joint.route_intent(results["director"].action, clock_s=packet_after.source_time_s, delay_s=0.1)
            return _capture(model)

        with pytest.raises(RuntimeError, match="source_changed_during_capture"):
            source.checkpoint(coordination_state_adapter=replace(ADAPTER, capture=capture_with_traffic))
        assert native.snapshot_facts().state_digest == before
        assert len(joint.command_link.pending) == 1  # no rollback of external traffic
        checkpoint = source.checkpoint(coordination_state_adapter=ADAPTER)
        receiver_models = []
        receiver_authorize = lambda *_: True
        receiver_registries = _registry(receiver_authorize, receiver_models, graph=graph)
        receiver_registries["air"] = AIR_SCRIPTED_MODEL_REGISTRY
        child = owner.restore_air_joint_checkpoint(
            checkpoint, artifact=air_policy.AIR_EXECUTION_ARTIFACT.read_bytes(),
            descriptor=air_policy.AIR_EXECUTION_DESCRIPTOR.read_bytes(), graph=graph,
            action_authorizer=lambda *_: True, command_authorizer=None,
            authorize_native_actions=lambda *_: True, authorization_context={"clock_s": 10},
            coordination_policy_authorizer=receiver_authorize,
            coordination_authorization_context={"clock_s": 10},
            coordination_state_adapter=ADAPTER, joint_registries=receiver_registries,
        )
        assert receiver_models[0] is not models[0]
        for _ in range(3):
            source.step()
            child.step()
            assert child.native.snapshot_facts().state_digest == source.native.snapshot_facts().state_digest
            assert _capture(receiver_models[0]) == _capture(models[0])
    finally:
        if child:
            child.close()
        if checkpoint:
            checkpoint.close()
        source.close()


def test_receiver_uses_fresh_authorizer_and_closes_private_model_after_denial():
    calls = []
    source, models = _source(lambda *_: calls.append("source") or True)
    prepared = []
    try:
        _step(source, 0)
        checkpoint = source.snapshot(coordination_state_adapter=ADAPTER)
        with pytest.raises(ValueError, match="owner_rejected"):
            _child(checkpoint, authorize=lambda *_: False, models=prepared)
        assert len(prepared) == 1 and prepared[0].closed
        assert not models[0].closed and calls == ["source"]
        _step(source, 1)
        assert calls == ["source", "source"]
    finally:
        source.close()


@pytest.mark.parametrize("selection", ["adapter", "registry", "descriptor", "mutable", "restore"])
def test_receiver_requires_explicit_state_and_resource_selection(selection):
    source, models = _source()
    try:
        _step(source, 0)
        checkpoint = source.snapshot(coordination_state_adapter=ADAPTER)
        if selection == "mutable":
            bad = replace(ADAPTER, capture=lambda model: [model.count])
            with pytest.raises(TypeError, match="immutable"):
                source.snapshot(coordination_state_adapter=bad)
            return
        authorize = lambda *_: True
        updates = {
            "adapter": dict(coordination_state_adapter=None),
            "registry": dict(registries=None),
            "descriptor": dict(registries=_registry(authorize, [], descriptor=DESCRIPTOR + b" ")),
            "restore": dict(coordination_state_adapter=replace(ADAPTER, restore=lambda *_: None)),
        }
        with pytest.raises((TypeError, ValueError), match="required|mismatch|digest"):
            _child(checkpoint, authorize=authorize, **updates[selection])
        assert not models[0].closed
        source.snapshot(coordination_state_adapter=ADAPTER)
    finally:
        source.close()


@pytest.mark.parametrize("changed", ["descriptor", "body"])
def test_valid_new_resource_selection_does_not_replace_historical_exact_pins(changed):
    source, models = _source()
    prepared = []
    try:
        _step(source, 0)
        checkpoint = source.snapshot(coordination_state_adapter=ADAPTER)
        body = BODY if changed == "descriptor" else b'{"model":"test-joint-director","initial_count":8}'
        policy = replace(POLICY, checkpoint=replace(CHECKPOINT, artifact_sha256=hashlib.sha256(body).hexdigest()))
        descriptor = json.dumps(policy.checkpoint.as_dict(), indent=2).encode()
        pin = ContentPin("raw-file-sha256.v1", hashlib.sha256(descriptor).hexdigest())
        authorize = lambda *_: True
        with pytest.raises(ValueError, match="continuation_resource_mismatch|continuation_contract_mismatch"):
            _child(checkpoint, authorize=authorize, registries=_registry(authorize, prepared, body=body,
                descriptor=descriptor, expected_pin=pin, policy=policy))
        assert len(prepared) == 1 and prepared[0].closed
        assert not models[0].closed and models[0].count == 5
    finally:
        source.close()


@pytest.mark.parametrize("when", ["capture", "restore", "authorize"])
def test_model_state_hooks_recheck_endpoint_closure_before_publication(when):
    source, models = _source()
    prepared = []
    bindings = []
    try:
        _step(source, 0)
        checkpoint = source.snapshot(coordination_state_adapter=ADAPTER)
        if when == "capture":
            def capture(model):
                object.__setattr__(source.roster.agent("director").model._action_authorizer, "extra", True)
                return _capture(model)
            with pytest.raises(TypeError, match="unsupported"):
                source.snapshot(coordination_state_adapter=replace(ADAPTER, capture=capture))
            return

        def change_endpoint():
            object.__setattr__(bindings[0]._action_authorizer, "extra", True)

        def restore(model, state):
            _restore(model, state)
            if when == "restore":
                change_endpoint()

        def authorize(*_):
            if when == "authorize":
                change_endpoint()
            return True

        registry = _registry(authorize, prepared)
        factory = registry["joint"].get(POLICY_ID).factory

        def retain_binding(**kwargs):
            binding = factory(**kwargs)
            bindings.append(binding)
            return binding

        registry["joint"] = PolicyRegistry((PolicyRegistration(
            POLICY_ID, "joint", ("joint_coordination_director",), retain_binding,
        ),))
        with pytest.raises((TypeError, ValueError), match="unsupported|validation_failed"):
            _child(checkpoint, authorize=authorize, registries=registry,
                   coordination_state_adapter=replace(ADAPTER, restore=restore))
        assert len(prepared) == 1 and prepared[0].closed
        assert not models[0].closed
    finally:
        source.close()
