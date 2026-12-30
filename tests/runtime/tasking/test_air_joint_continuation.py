"""One actual native World continued with admitted Air and Joint owner history."""

from __future__ import annotations

import copy
from dataclasses import replace
import hashlib
import json
import pickle

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from python.rl.runtime import air_joint_continuation as owner  # noqa: E402
from python.rl.runtime import air_policy  # noqa: E402
from python.simulation.air.observation import build_air_scripted_observation  # noqa: E402
from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY  # noqa: E402
from python.tasking_contracts.common.decision_runtime import (  # noqa: E402
    DecisionRuntimeMemberReferenceError, DecisionRuntimeRoster,
)
from python.tasking_contracts.joint.agency_lifecycle import (  # noqa: E402
    JointAgencyOwner, JointAssignment, JointEndpointRef, JointHostRef,
    JointInformationSourceRef, JointPositionRef, JointSubjectRef,
)
from python.tasking_contracts.joint.coordination import (  # noqa: E402
    JOINT_SCRIPTED_MODEL_REGISTRY, SCRIPTED_JOINT_TASK_GRAPH_VERSION, ScriptedJointTaskGraph,
)
from python.tasking_contracts.joint.runtime import ScriptedJointRuntimeConsumer  # noqa: E402


def _graph():
    return ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "air-pair", "task_group_id": 1,
        "coordination_mode": "support", "nodes": [dict(
            node_id=node, domain=domain, role_id=role, service_profile=domain, task_group_id=1,
            coordination_mode="support", authority_scope=scope, payload_ref=policy,
        ) for node, domain, role, scope, policy in (
            ("joint:director", "joint", "joint_coordination_director", "task_graph_coordination",
             "joint.coordination.task_graph_scripted"),
            ("air:wing", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"),
        )], "authority_edges": [dict(
            parent_node_id="joint:director", child_node_id="air:wing", relationship="commands",
        )],
    })


def _agency():
    agency = JointAgencyOwner("air-pair")
    for node in _graph().active_node_ids():
        position = JointPositionRef("air-pair", node)
        agency.register_position(position=position, node_id=node, assignment=JointAssignment(
            position, JointSubjectRef("air-pair", node, "1"), JointHostRef("air-pair", node, "1"),
            JointEndpointRef("air-pair", node, "1"), JointInformationSourceRef("air-pair", node, "1"), 1,
        ))
    _grant(agency)
    return agency


def _grant(agency):
    agency.issue_command_grant(
        grant_id="wing-command", grantor=JointSubjectRef("air-pair", "joint:director", "1"),
        source_position=JointPositionRef("air-pair", "joint:director"),
        target_position=JointPositionRef("air-pair", "air:wing"), scope="platform_control",
        clock_s=0, valid_until_s=100,
    )


def _source(*, agency=None, catalog_root=None, admitted_director=False, joint_seed=23):
    facade = ef_py.RuntimeFacade(1)
    if catalog_root is not None:
        catalog_root.mkdir()
        body = json.dumps({"name": "SelectedAircraft", "type": "Aircraft"}).encode()
        (catalog_root / "aircraft.json").write_bytes(body)
        manifest = json.dumps(dict(schema_version="echelon_forge.unit_catalog.v1",
            catalog_id="air-pair.catalog", exact_version="1", members=[dict(path="aircraft.json",
                kind="unit_definitions", content_pin=dict(profile="raw-file-sha256.v1",
                    digest=hashlib.sha256(body).hexdigest()))])).encode()
        (catalog_root / "manifest.json").write_bytes(manifest)
        request = ef_py.UnitCatalogRequest()
        request.manifest_path = str(catalog_root / "manifest.json")
        request.catalog_id, request.exact_version = "air-pair.catalog", "1"
        pin = ef_py.ResourceContentPin()
        pin.profile, pin.digest = "raw-file-sha256.v1", hashlib.sha256(manifest).hexdigest()
        request.manifest_pin = pin
        assert facade.admit_unit_catalog(request).admitted()
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = [23], [0.05]
    spawns = []
    for index in range(2):
        spawn = ef_py.WorldSpawnRequest()
        spawn.world_index, spawn.type_name, spawn.entity_name = (
            0, "SelectedAircraft" if catalog_root is not None else "Aircraft", f"Pilot:{index}")
        spawn.side, spawn.x, spawn.z, spawn.vy = ef_py.Side.Blue, index * 1000, 1200, 220
        spawns.append(spawn)
    setup.spawn_requests = spawns
    policy_id, joint_id = facade.apply_world_setup(setup).entity_ids
    branch = facade.fork_native_branch(0, "a" * 64, 128)
    refs = []
    for entity_id in (policy_id, joint_id):
        ref = ef_py.WorldEntityRef()
        ref.world_index, ref.entity_id = 0, entity_id
        refs.append(ref)

    def packet():
        return branch.read_observation_packet(refs)

    native = packet()
    observations = tuple(build_air_scripted_observation(observation, instruments)
                         for observation, instruments in zip(native.agent_observations, native.instrument_states))
    agent = air_policy.create_air_execution_policy_agent(
        policy_id=air_policy.AIR_EXECUTION_CHECKPOINT.policy_id,
        artifact=air_policy.AIR_EXECUTION_ARTIFACT.read_bytes(),
        descriptor=air_policy.AIR_EXECUTION_DESCRIPTOR.read_bytes(), decision_period_s=0.2,
        action_authorizer=lambda *_: True, instrument_state=lambda: packet().instrument_states[0],
    )
    roster = DecisionRuntimeRoster([agent])
    roster.reset(context_by_agent={agent.spec.agent_id: {"observation": observations[0]}}, episode_seed=23)
    joint = ScriptedJointRuntimeConsumer(
        _graph(), registries={"joint": JOINT_SCRIPTED_MODEL_REGISTRY, "air": AIR_SCRIPTED_MODEL_REGISTRY},
        factory_kwargs_by_node={"air:wing": {"action_dim": 4, "dt": 0.05}}, decision_period_s=0.2,
        command_authorizer=lambda *_: True, agency_owner=agency,
        coordination_policy_authorizer=(lambda *_: True) if admitted_director else None,
    )
    joint.reset(context_by_node={"air:wing": {"observation": observations[1]}}, episode_seed=joint_seed)
    try:
        return owner.AirJointRuntime(
            branch, roster, joint, policy_entity_id=policy_id, joint_entity_id=joint_id,
            joint_air_node_id="air:wing", authorize_native_actions=lambda *_: True,
        )
    except BaseException:
        joint.close()
        roster.close()
        raise


def _restore(checkpoint, **updates):
    options = dict(
        artifact=air_policy.AIR_EXECUTION_ARTIFACT.read_bytes(),
        descriptor=air_policy.AIR_EXECUTION_DESCRIPTOR.read_bytes(), graph=_graph(),
        action_authorizer=lambda *_: True, command_authorizer=lambda *_: True,
        authorize_native_actions=lambda *_: True, authorization_context={"clock_s": 10.0},
    )
    options.update(updates)
    return owner.restore_air_joint_checkpoint(checkpoint, **options)


def _send(runtime, *, delay=0, ttl=3, drop=0):
    director = runtime.joint.roster.agent("joint:director")._last_action
    ref = ef_py.WorldEntityRef()
    ref.world_index, ref.entity_id = 0, runtime._selection.policy_entity_id
    return runtime.joint.route_intent(
        director, clock_s=runtime.native.read_observation_packet([ref]).source_time_s,
        delay_s=delay, ttl_s=ttl, drop_prob=drop,
    )[0]


def _facts(runtime):
    facts = runtime.native.snapshot_facts()
    return tuple(getattr(facts, name) for name in (
        "step", "state_digest", "event_cursor", "rng_digest", "terminated", "episode_seed",
    ))


def _values(dto):
    return {name: getattr(dto, name) for name in dir(dto) if not name.startswith("_")
            and type(getattr(dto, name)) in (int, float, str, bool)}


@pytest.mark.parametrize("boundary", ["reset", "held", "decided"])
@pytest.mark.parametrize("selected_catalog", [False, True])
@pytest.mark.parametrize("admitted_director", [False, True])
def test_full_receiver_continues_native_private_models_outputs_rng_queue_and_inbox(boundary, selected_catalog, admitted_director, tmp_path):
    catalog_root = tmp_path / "catalog" if selected_catalog else None
    source = _source(catalog_root=catalog_root, admitted_director=admitted_director)
    if catalog_root is not None:
        (catalog_root / "manifest.json").unlink()
        (catalog_root / "aircraft.json").unlink()
    children, checkpoint = [], None
    try:
        if boundary != "reset":
            source.step()
            delivered = _send(source)
            source.step()
            assert source.joint.pending_command_inboxes == {"air:wing": (delivered,)}
            _send(source, delay=0.2)
            if boundary == "decided":
                for _ in range(4):
                    source.step()
        member = source.policy_roster.capture_member("air:execution")
        before = _facts(source)
        checkpoint = source.checkpoint()
        options = (dict(coordination_policy_authorizer=lambda *_: True,
                        coordination_authorization_context={"clock_s": 10.0}) if admitted_director else {})
        children = [_restore(checkpoint, **options), _restore(checkpoint, **options)]
        assert _facts(source) == before
        for child in children:
            assert _facts(child) == before
            assert child.native.runtime_world_ref() != source.native.runtime_world_ref()
            assert child.policy_roster.agent("air:execution").model._current_reset_epoch() is not member._epoch
            with pytest.raises(DecisionRuntimeMemberReferenceError):
                child.policy_roster.agent(member)
            assert child.joint.pending_command_inboxes == source.joint.pending_command_inboxes
            assert child.joint.command_link.pending == source.joint.command_link.pending
        for _ in range(16):
            expected_policy, expected_joint, expected_packet = source.step()
            for child in children:
                policy, joint, packet = child.step()
                assert policy.report == expected_policy.report
                assert _values(policy.action) == _values(expected_policy.action)
                for node in joint:
                    assert joint[node].report == expected_joint[node].report
                assert joint["joint:director"].action == expected_joint["joint:director"].action
                assert joint["air:wing"].action.tolist() == expected_joint["air:wing"].action.tolist()
                assert (child.policy_roster.agent("air:execution").model.model.snapshot()._state
                        == source.policy_roster.agent("air:execution").model.model.snapshot()._state)
                assert (child.joint.roster.agent("air:wing").model.snapshot()._state
                        == source.joint.roster.agent("air:wing").model.snapshot()._state)
                assert tuple(map(_values, packet.agent_observations)) == tuple(map(_values, expected_packet.agent_observations))
                assert tuple(map(_values, packet.instrument_states)) == tuple(map(_values, expected_packet.instrument_states))
                assert _facts(child) == _facts(source)
                assert child.joint.command_link.receipts == source.joint.command_link.receipts
                assert child.joint.command_link.counts == source.joint.command_link.counts
                assert child.joint.pending_command_inboxes == source.joint.pending_command_inboxes
            for runtime in (source, *children):
                _send(runtime, delay=0.1, ttl=0.4, drop=0.4)
        assert _facts(source) != before
        assert source.joint.command_link.counts["delivered"] > 0
        assert source.joint.command_link.counts["dropped"] > 0
        held = children[1].policy_roster.agent("air:execution")._last_action
        children[0].policy_roster.agent("air:execution")._last_action.stick_pitch = 0.75
        assert held.stick_pitch != 0.75
        retained = _facts(children[1])
        source.step()
        assert _facts(children[1]) == retained
    finally:
        for child in children:
            child.close()
        if checkpoint is not None:
            checkpoint.close()
        source.close()


@pytest.mark.parametrize("failure", ["artifact", "descriptor", "graph", "held_right", "history_closed", "post_joint"])
def test_receiver_preparation_failure_never_publishes_or_changes_source(failure, monkeypatch):
    source = _source()
    created = []
    try:
        source.step()
        checkpoint = source.checkpoint()
        before = _facts(source)
        factory = air_policy.create_air_execution_policy_agent

        def witness(**kwargs):
            result = factory(**kwargs)
            created.append(result)
            return result

        monkeypatch.setattr(air_policy, "create_air_execution_policy_agent", witness)
        changes = {
            "artifact": {"artifact": b"wrong artifact"},
            "descriptor": {"descriptor": b"{}"},
            "graph": {"graph": replace(_graph(), graph_id="other")},
            "held_right": {"action_authorizer": lambda *_: False},
        }
        if failure == "history_closed":
            def close_history(*_):
                checkpoint.close()
                return True
            options = {"action_authorizer": close_history}
        elif failure == "post_joint":
            capture = ScriptedJointRuntimeConsumer.snapshot

            def close_after_joint_preparation(receiver, **kwargs):
                result = capture(receiver, **kwargs)
                checkpoint.close()
                return result

            monkeypatch.setattr(ScriptedJointRuntimeConsumer, "snapshot", close_after_joint_preparation)
            options = {}
        else:
            options = changes[failure]
        with pytest.raises((ValueError, RuntimeError)):
            _restore(checkpoint, **options)
        assert all(agent.status == "closed" for agent in created)
        assert _facts(source) == before
        source.step()
        checkpoint.close()
    finally:
        source.close()


def test_history_outlives_source_and_never_renews_agency_or_action_rights():
    agency = _agency()
    source = _source(agency=agency)
    child = receiver = None
    try:
        source.step()
        delivered = _send(source)
        source.step()
        checkpoint = source.checkpoint()
        receiver = JointAgencyOwner.restore_continuation(checkpoint.agency_history)
        source.close()
        child = _restore(checkpoint, agency_owner=receiver)
        assert child.joint.pending_command_inboxes == {"air:wing": (delivered,)}
        child.step()
        assert child.joint.pending_command_inboxes == {}
        assert child.joint.command_rejections[-1].reason == "command_scope_rejected"
        with pytest.raises(ValueError, match="command edge"):
            _send(child)
        _grant(receiver)
        _send(child)
        checkpoint.close()
        child.step()  # Closing history does not retire published receivers.
        for operation in (copy.copy, copy.deepcopy, pickle.dumps):
            with pytest.raises(TypeError, match="process_local"):
                operation(checkpoint)
        with pytest.raises(RuntimeError, match="checkpoint_closed"):
            _restore(checkpoint)
    finally:
        if child is not None:
            child.close()
        if receiver is not None:
            receiver.close()
        source.close()
        agency.close()


def test_held_output_still_needs_current_native_endpoint_and_failure_fences_capture():
    source = _source()
    child = None
    try:
        source.step()
        checkpoint = source.checkpoint()
        child = _restore(checkpoint, authorize_native_actions=lambda *_: False)
        before = _facts(child)
        with pytest.raises(ValueError, match="not_authorized"):
            child.step()
        assert _facts(child) == before
        with pytest.raises(RuntimeError, match="healthy_owner"):
            child.checkpoint()
        checkpoint.close()
    finally:
        if child is not None:
            child.close()
        source.close()


def test_unsupported_pending_does_not_produce_history():
    source = _source()
    try:
        source.step()
        source.joint.command_link.send(
            source_node_id="joint:director", target_node_id="air:wing",
            payload={"mutable": []}, clock_s=0.05, delay_s=1,
        )
        before = _facts(source)
        with pytest.raises(TypeError, match="mutable_payload_unsupported"):
            source.checkpoint()
        assert _facts(source) == before
    finally:
        source.close()


def test_out_of_band_native_advance_does_not_publish_mixed_clock_history():
    source = _source()
    try:
        source.step()
        assert source.native.step_pilot_actions([])
        with pytest.raises(RuntimeError, match="changed_outside_runtime"):
            source.checkpoint()
        with pytest.raises(RuntimeError, match="changed_outside_runtime"):
            source.step()
    finally:
        source.close()


@pytest.mark.parametrize("change", [
    "policy_poll", "joint_poll", "director_decide", "policy_reset", "joint_reset",
    "link_reset", "link_restore", "future_send", "unclaimed_delivery", "policy_held", "joint_held",
])
def test_composed_boundary_fences_out_of_band_changes_before_capture_or_step(change):
    source = _source(admitted_director=True)
    try:
        _, _, packet = source.step()
        policy = source.policy_roster.agent("air:execution")
        wing = source.joint.roster.agent("air:wing")
        director = source.joint.roster.agent("joint:director")
        link = source.joint.command_link
        clock = packet.source_time_s
        if change == "policy_poll":
            policy.step(observation={}, clock_s=clock)  # held, same decision index
        elif change == "joint_poll":
            source.joint.step(observations={"joint:director": {}, "air:wing": {}}, clock_s=clock)
        elif change == "director_decide":
            director.step(observation={}, clock_s=0, force_decide=True)  # same clock, new decision
        elif change == "policy_reset":
            policy.reset(context={"observation": owner._observations(packet)[0]}, episode_seed=23)
        elif change == "joint_reset":
            source.joint.reset(context_by_node={"air:wing": {"observation": owner._observations(packet)[1]}},
                               episode_seed=23)
        elif change == "link_reset":
            link.reset(seed=23)
        elif change == "link_restore":
            link.restore(link.snapshot())
        elif change == "future_send":
            source.joint.route_intent(director._last_action, clock_s=clock + 10)
        elif change == "unclaimed_delivery":
            item = _send(source)
            assert link.deliver(clock_s=clock) == (item,)
        elif change == "policy_held":
            policy._last_action.stick_pitch = 0.61
        else:
            wing._last_action[0] = 0.61
        before = _facts(source)
        with pytest.raises(RuntimeError, match="air_joint.*outside_runtime"):
            source.checkpoint()
        with pytest.raises(RuntimeError, match="air_joint.*outside_runtime"):
            source.step()
        assert _facts(source) == before
    finally:
        source.close()


def test_composed_boundary_requires_a_common_episode_at_attachment():
    with pytest.raises(ValueError, match="air_joint.episode_seed_mismatch"):
        _source(joint_seed=24)


def test_director_callback_cannot_rewrite_first_air_decision_before_native_gate():
    source = _source(admitted_director=True)
    checkpoint = child = None
    votes = []
    try:
        checkpoint = source.checkpoint()

        def change_air(*_):
            child.policy_roster.agent("air:execution")._last_action.throttle = 0.61
            return True

        child = _restore(checkpoint, coordination_policy_authorizer=change_air,
                         coordination_authorization_context={"clock_s": 0.0},
                         authorize_native_actions=lambda *_: votes.append(True) or True)
        before = _facts(child)
        with pytest.raises(RuntimeError, match="policy_changed_during_preparation"):
            child.step()
        assert not votes
        assert _facts(child) == before == _facts(source)
    finally:
        if child is not None:
            child.close()
        if checkpoint is not None:
            checkpoint.close()
        source.close()


@pytest.mark.parametrize("target", [0, 1])
def test_composed_boundary_endpoint_is_a_vote_not_an_action_editor(target):
    source = _source()
    child = checkpoint = None
    try:
        source.step()
        checkpoint = source.checkpoint()

        def rewrite(actions, _clock):
            actions[target].stick_pitch = 0.61
            return True

        child = _restore(checkpoint, authorize_native_actions=rewrite)
        before = _facts(child)
        cache = child.policy_roster.agent("air:execution")._last_action
        previous = _values(cache)
        with pytest.raises(RuntimeError, match="air_joint.endpoint_action_changed"):
            child.step()
        assert _facts(child) == before
        assert _values(cache) == previous
        with pytest.raises(RuntimeError, match="healthy_owner"):
            child.checkpoint()
    finally:
        if child is not None:
            child.close()
        if checkpoint is not None:
            checkpoint.close()
        source.close()


def test_composed_boundary_return_values_and_endpoint_do_not_alias_held_outputs():
    source = _source()
    child = checkpoint = None
    retained = []
    try:
        checkpoint = source.checkpoint()
        child = _restore(checkpoint, authorize_native_actions=lambda actions, _: retained.extend(actions) or True)
        policy, joint, _ = child.step()
        source.step()
        retained[0].stick_pitch = 0.7
        retained[1].stick_pitch = 0.8
        policy.action.throttle = 0.13
        joint["air:wing"].action[0] = 0.61
        expected, joint_expected, _ = source.step()
        actual, joint_actual, _ = child.step()
        assert _values(actual.action) == _values(expected.action)
        assert joint_actual["air:wing"].action.tolist() == joint_expected["air:wing"].action.tolist()
        assert _facts(child) == _facts(source)
    finally:
        if child is not None:
            child.close()
        if checkpoint is not None:
            checkpoint.close()
        source.close()


@pytest.mark.parametrize("change", ["air_held", "wing_held", "transport"])
def test_receiver_rechecks_values_not_only_validity_after_preparation(change, monkeypatch):
    source = _source()
    checkpoint = None
    agents, consumers = [], []
    try:
        source.step()
        queued = _send(source, delay=0.2)
        checkpoint = source.checkpoint()
        before = _facts(source)
        create = air_policy.create_air_execution_policy_agent
        capture = ScriptedJointRuntimeConsumer.snapshot

        def observe_agent(**kwargs):
            agents.append(create(**kwargs))
            return agents[-1]

        def changed(receiver, **kwargs):
            consumers.append(receiver)
            if change == "air_held":
                agents[-1]._last_action.throttle = 0.61
            elif change == "wing_held":
                receiver.roster.agent("air:wing")._last_action[0] = 0.61
            else:
                receiver.command_link.set_node_available(
                    "air:wing", available=False, clock_s=queued.issued_clock_s,
                )
            return capture(receiver, **kwargs)

        with monkeypatch.context() as hooks:
            hooks.setattr(air_policy, "create_air_execution_policy_agent", observe_agent)
            hooks.setattr(ScriptedJointRuntimeConsumer, "snapshot", changed)
            with pytest.raises(RuntimeError, match="receiver_changed_during_preparation"):
                _restore(checkpoint)
        assert agents[-1].status == "closed" and consumers[-1]._closed
        assert _facts(source) == before
        retry = _restore(checkpoint)
        try:
            assert retry.joint.command_link.pending == source.joint.command_link.pending
            retry.step()
            source.step()
            assert _facts(retry) == _facts(source)
        finally:
            retry.close()
    finally:
        if checkpoint is not None:
            checkpoint.close()
        source.close()


def test_composed_boundary_allows_current_host_traffic_and_expires_inbox_after_restore():
    source = _source()
    checkpoint = child = None
    try:
        source.step()
        delivered = _send(source, ttl=0.04)
        source.step()
        assert source.joint.pending_command_inboxes == {"air:wing": (delivered,)}
        queued = _send(source, delay=1)
        link = source.joint.command_link
        link.set_node_available("air:wing", available=False, clock_s=queued.issued_clock_s)
        link.set_node_available("air:wing", available=True, clock_s=queued.issued_clock_s)
        assert link.counts["cancelled"] == 1
        _send(source, delay=1, ttl=0.04)
        checkpoint = source.checkpoint()
        child = _restore(checkpoint)
        for runtime in (source, child):
            runtime.step()
            assert runtime.joint.command_rejections[-1].reason == "expired_before_consumption"
            assert not runtime.joint.pending_command_inboxes
            runtime.step()
            assert runtime.joint.command_link.counts["expired"] == 1
        assert source.joint.command_link.receipts == child.joint.command_link.receipts
        assert _facts(source) == _facts(child)
    finally:
        if child is not None:
            child.close()
        if checkpoint is not None:
            checkpoint.close()
        source.close()


@pytest.mark.parametrize("mutation", ["policy_terminate", "joint_close", "native_step", "link_restore", "held_edit"])
def test_reentrant_endpoint_change_stops_native_submission_and_latches_failure(mutation):
    source = _source()
    child = None
    try:
        source.step()
        checkpoint = source.checkpoint()

        def mutate(*_):
            if mutation == "policy_terminate":
                child.policy_roster.agent("air:execution").terminate(reason="endpoint changed")
            elif mutation == "joint_close":
                child.joint.close()
            elif mutation == "link_restore":
                child.joint.command_link.restore(child.joint.command_link.snapshot())
            elif mutation == "held_edit":
                child.joint.roster.agent("air:wing")._last_action[0] = 0.61
            else:
                assert child.native.step_pilot_actions([])
            return True

        child = _restore(checkpoint, authorize_native_actions=mutate)
        before = _facts(child)
        with pytest.raises(RuntimeError, match="member_|changed_during_preparation"):
            child.step()
        assert _facts(child)[0] == before[0] + (1 if mutation == "native_step" else 0)
        with pytest.raises(RuntimeError, match="healthy_owner"):
            child.checkpoint()
        checkpoint.close()
    finally:
        if child is not None:
            child.close()
        source.close()
