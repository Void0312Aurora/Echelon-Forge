"""Actual Joint Agency owner: independent position, assignment, host and succession."""

from __future__ import annotations

import copy
from dataclasses import replace
import gc
import pickle
import weakref

import numpy as np
import pytest

from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
from python.tasking_contracts.joint.agency_lifecycle import (
    JointAssignment,
    JointAgencyCheckpoint,
    JointAgencyOwner,
    JointCommandGrant,
    JointEndpointRef,
    JointHostRef,
    JointInformationSourceRef,
    JointInformationReport,
    JointPositionRef,
    JointSubjectRef,
    JointSuccessionGrant,
)
from python.tasking_contracts.joint.coordination import (
    JOINT_SCRIPTED_MODEL_REGISTRY,
    SCRIPTED_JOINT_TASK_GRAPH_VERSION,
    ScriptedJointCoordinationIntent,
    ScriptedJointAuthorityEdge,
    ScriptedJointTaskGraph,
)
from python.tasking_contracts.joint.runtime import ScriptedJointRuntimeConsumer
from python.tasking_contracts.joint.command_link import ScriptedJointCommandLink
from python.tasking_contracts.naval.execution import NAVAL_SCRIPTED_MODEL_REGISTRY


def _graph() -> ScriptedJointTaskGraph:
    return ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION,
        "graph_id": "agency.lifecycle.v1",
        "task_group_id": 17,
        "coordination_mode": "support",
        "nodes": [
            {"node_id": "joint:director", "domain": "joint", "role_id": "joint_coordination_director",
             "service_profile": "joint", "task_group_id": 17, "coordination_mode": "support",
             "authority_scope": "task_graph_coordination", "payload_ref": "joint.coordination.task_graph_scripted"},
            {"node_id": "air:lead", "domain": "air", "role_id": "autopilot_controller",
             "service_profile": "air", "task_group_id": 17, "coordination_mode": "support",
             "authority_scope": "platform_control", "payload_ref": "air.execution.phase_scripted"},
            {"node_id": "naval:screen", "domain": "naval", "role_id": "naval_warfare_commander",
             "service_profile": "naval", "task_group_id": 17, "coordination_mode": "support",
             "authority_scope": "naval_station_command", "payload_ref": "naval.station.screen_hold"},
        ],
        "authority_edges": [
            {"parent_node_id": "joint:director", "child_node_id": "air:lead", "relationship": "commands"},
            {"parent_node_id": "joint:director", "child_node_id": "naval:screen", "relationship": "supports",
             "supporting_node_id": "naval:screen", "supported_node_id": "air:lead"},
        ],
    })


def _refs(scope: str = "joint-world:0"):
    positions = {
        node: JointPositionRef(scope, node) for node in ("joint:director", "air:lead", "naval:screen")
    }
    subjects = {
        "director": JointSubjectRef(scope, "subject:director", "inc:1"),
        "air": JointSubjectRef(scope, "subject:air", "inc:1"),
        "air_successor": JointSubjectRef(scope, "subject:air-successor", "inc:1"),
        "naval": JointSubjectRef(scope, "subject:naval", "inc:1"),
    }
    hosts = {name: JointHostRef(scope, f"host:{name}", "inc:1") for name in ("director", "air", "naval")}
    endpoints = {name: JointEndpointRef(scope, f"endpoint:{name}", "inc:1") for name in ("director", "air", "naval")}
    sources = {name: JointInformationSourceRef(scope, f"source:{name}", "rev:1") for name in ("director", "air", "naval")}
    return positions, subjects, hosts, endpoints, sources


def _agency():
    positions, subjects, hosts, endpoints, sources = _refs()
    owner = JointAgencyOwner("joint-world:0")
    for node, key in (("joint:director", "director"), ("air:lead", "air"), ("naval:screen", "naval")):
        owner.register_position(
            position=positions[node], node_id=node,
            assignment=JointAssignment(
                positions[node], subjects[key], hosts[key], endpoints[key], sources[key], 1,
            ),
        )
    owner.allow_successor(positions["air:lead"], subjects["air_successor"])
    owner.issue_command_grant(
        grant_id="grant:director-air:1", grantor=subjects["director"],
        source_position=positions["joint:director"], target_position=positions["air:lead"],
        scope="platform_control", clock_s=0, valid_until_s=10,
    )
    return owner, positions, subjects, hosts, endpoints, sources


def _consumer(agency, *, graph=None):
    return ScriptedJointRuntimeConsumer(
        _graph() if graph is None else graph,
        registries={"air": AIR_SCRIPTED_MODEL_REGISTRY, "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
                    "joint": JOINT_SCRIPTED_MODEL_REGISTRY},
        factory_kwargs_by_node={"air:lead": {"action_dim": 4, "dt": 0.05}, "naval:screen": {"action_dim": 3}},
        agency_owner=agency,
    )


def _intent(target="air:lead"):
    return ScriptedJointCoordinationIntent(
        "joint:director", "agency.lifecycle.v1", 17, "support", (target,), 0, "v1", "available",
        "task_graph_coordination",
    )


def test_joint_agency_keeps_position_identity_across_rehost_and_retires_old_assignment():
    owner, positions, subjects, hosts, endpoints, sources = _agency()
    before = owner.snapshot(positions["air:lead"])
    updated = owner.rehost(
        positions["air:lead"], expected_assignment_revision=1,
        host=JointHostRef("joint-world:0", "host:air-moved", "inc:2"),
        endpoint=JointEndpointRef("joint-world:0", "endpoint:air-moved", "inc:2"),
        clock_s=2,
    )
    after = owner.snapshot(positions["air:lead"])
    assert after.position == before.position
    assert after.position_revision == before.position_revision
    assert updated.subject == subjects["air"]
    assert updated.revision == 2
    assert not owner.authorize_command("joint:director", "air:lead", 2)
    owner.issue_command_grant(
        grant_id="grant:director-air:rehosted", grantor=subjects["director"],
        source_position=positions["joint:director"], target_position=positions["air:lead"],
        scope="platform_control", clock_s=2, valid_until_s=10,
    )
    assert owner.authorize_command("joint:director", "air:lead", 2)
    owner.set_endpoint_available(positions["air:lead"], available=False, clock_s=3)
    assert not owner.authorize_command("joint:director", "air:lead", 3)
    owner.set_endpoint_available(positions["air:lead"], available=True, clock_s=4)
    assert owner.authorize_command("joint:director", "air:lead", 4)

    owner.retire_incumbent(positions["air:lead"], expected_assignment_revision=2, clock_s=5, reason="lost")
    assert owner.snapshot(positions["air:lead"]).assignment is None
    assert not owner.authorize_command("joint:director", "air:lead", 5)
    with pytest.raises(ValueError, match="stale or inactive"):
        owner.rehost(
            positions["air:lead"], expected_assignment_revision=2,
            host=hosts["air"], endpoint=endpoints["air"], clock_s=6,
        )


def test_joint_agency_succession_requires_eligibility_and_new_grant():
    owner, positions, subjects, hosts, endpoints, sources = _agency()
    owner.retire_incumbent(positions["air:lead"], expected_assignment_revision=1, clock_s=1, reason="unavailable")
    grant = owner.issue_succession_grant(
        positions["air:lead"], grant_id="succession:air:1", grantor=subjects["director"],
        successor=subjects["air_successor"], clock_s=2, valid_until_s=5, reason="authorized recovery",
    )
    assert isinstance(grant, JointSuccessionGrant)
    assignment = owner.accept_succession(
        grant, host=JointHostRef("joint-world:0", "host:air-successor", "inc:1"),
        endpoint=JointEndpointRef("joint-world:0", "endpoint:air-successor", "inc:1"),
        information_source=sources["air"], clock_s=3,
    )
    assert assignment.subject == subjects["air_successor"]
    assert owner.snapshot(positions["air:lead"]).position_revision == 3
    with pytest.raises(ValueError, match="stale or revoked"):
        owner.accept_succession(
            grant, host=hosts["air"], endpoint=endpoints["air"],
            information_source=sources["air"], clock_s=3,
        )
    owner.issue_command_grant(
        grant_id="grant:successor-air:1", grantor=subjects["director"],
        source_position=positions["joint:director"], target_position=positions["air:lead"],
        scope="platform_control", clock_s=3, valid_until_s=5,
    )
    assert owner.authorize_command("joint:director", "air:lead", 3)


@pytest.mark.parametrize("revision", [True, 1.0, np.int64(1)])
def test_assignment_revision_requires_an_exact_integer_before_rehost_or_retirement(revision):
    owner, positions, _, hosts, endpoints, _ = _agency()
    position = positions["air:lead"]
    before, audit = owner.snapshot(position), owner.audit
    with pytest.raises(ValueError, match="stale or inactive"):
        owner.rehost(position, expected_assignment_revision=revision, host=hosts["air"],
                     endpoint=endpoints["air"], clock_s=1)
    with pytest.raises(ValueError, match="stale or inactive"):
        owner.retire_incumbent(position, expected_assignment_revision=revision, clock_s=1, reason="lost")
    assert owner.snapshot(position) == before and owner.audit == audit
    assert owner.authorize_command("joint:director", "air:lead", 1)


def _vacancy():
    owner, positions, subjects, hosts, endpoints, sources = _agency()
    position = positions["air:lead"]
    owner.retire_incumbent(position, expected_assignment_revision=1, clock_s=1, reason="lost")
    issue = dict(grant_id=" relief ", grantor=subjects["director"], successor=subjects["air_successor"],
                 clock_s=2, valid_until_s=5, reason="eligible replacement")
    selection = dict(host=hosts["air"], endpoint=endpoints["air"], information_source=sources["air"], clock_s=5)
    return owner, position, issue, selection


def _second_director_position(owner):
    assignment = owner.assignment_for_node("joint:director")
    other = JointPositionRef(owner.owner_scope, "other-office")
    owner.register_position(position=other, node_id="other:office", assignment=replace(assignment, position=other))
    return other


def test_second_post_retirement_preserves_queued_commands_and_only_removes_its_own_delegations():
    owner, positions, subjects, _, _, _, _, _ = _delegation_chain()
    other = _second_director_position(owner)
    root = owner.issue_command_grant(
        grant_id="other-root", grantor=subjects["director"], source_position=other,
        target_position=positions["air:lead"], scope="other_scope", clock_s=1, valid_until_s=8, delegation_depth=1,
    )
    owner.delegate_command_grant(
        root, grant_id="other-child", grantor=subjects["director"], delegate_position=positions["naval:screen"],
        clock_s=1, valid_until_s=7,
    )
    consumer = _consumer(owner)
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}})
        _step(consumer, 0)
        # Deliver between decisions: an arrival exactly at t=2 is consumed in that same step.
        _step(consumer, 1)
        queued, = consumer.route_intent(_intent(), clock_s=1, delay_s=0.75)
        assert owner.authorize_command("naval:screen", "air:lead", 1, scope="other_scope")
        owner.retire_incumbent(other, expected_assignment_revision=1, clock_s=1.5, reason="end second duty")
        assert owner.snapshot(other).assignment is None
        assert not owner.authorize_command("other:office", "air:lead", 1.75, scope="other_scope")
        assert not owner.authorize_command("naval:screen", "air:lead", 1.75, scope="other_scope")
        assert owner.authorize_command("naval:screen", "air:lead", 1.75, scope="platform_control")
        assert _step(consumer, 1.75)["air:lead"].report.action_source == "held"
        assert consumer.last_delivered_commands == (queued,)
        assert consumer.pending_command_inboxes == {"air:lead": (queued,)}
        assert _step(consumer, 2)["air:lead"].report.action_source == "decided"
        assert not consumer.pending_command_inboxes and not consumer.command_rejections
    finally:
        consumer.close()


def test_succession_uses_the_selected_post_not_another_job_of_the_same_grantor():
    owner, vacancy, issue, selection = _vacancy()
    first = owner.issue_succession_grant(vacancy, **issue)
    director = owner.assignment_for_node("joint:director").position
    assert first.grantor_position == director
    other = _second_director_position(owner)
    options = dict(issue, grant_id="other")
    before = owner.audit
    with pytest.raises(ValueError, match="ambiguous grantor"):
        owner.issue_succession_grant(vacancy, **options)
    with pytest.raises(ValueError, match="current incumbent"):
        owner.issue_succession_grant(vacancy, grantor_position=vacancy, **options)
    assert owner.audit == before
    second = owner.issue_succession_grant(vacancy, grantor_position=other, **options)
    assert owner.audit[-1].grantor_position == second.grantor_position == other
    owner.retire_incumbent(director, expected_assignment_revision=1, clock_s=3, reason="first duty ended")
    with pytest.raises(ValueError, match="stale or revoked"):
        owner.accept_succession(first, **selection)
    receiver = JointAgencyOwner.restore_continuation(owner.capture_continuation())
    assert receiver.audit == owner.audit
    with pytest.raises(ValueError, match="stale or revoked"):
        receiver.accept_succession(second, **selection)
    assert owner.accept_succession(second, **selection).subject == issue["successor"]
    assert owner.audit[-1].grantor_position == other


def test_information_rights_do_not_follow_a_grantor_between_positions():
    owner, positions, subjects, _, _, sources = _agency()
    args = dict(grantor=subjects["director"], source_position=positions["air:lead"],
                recipient_position=positions["naval:screen"], scope="track_report", classification_ceiling="restricted",
                clock_s=0, valid_until_s=8)
    first = owner.issue_information_grant(grant_id="before", **args)
    assert first.grantor_position == positions["joint:director"]
    other = _second_director_position(owner)
    with pytest.raises(ValueError, match="ambiguous grantor"):
        owner.issue_information_grant(grant_id="after", **args)
    with pytest.raises(ValueError, match="current incumbent"):
        owner.issue_information_grant(grant_id="after", grantor_position=positions["air:lead"], **args)
    with pytest.raises(ValueError, match="scope mismatch"):
        owner.issue_information_grant(grant_id="after", grantor_position=replace(other, owner_scope="other"), **args)
    second = owner.issue_information_grant(grant_id="after", grantor_position=other, **args)
    report = JointInformationReport(
        "two-posts", sources["air"], 1, 1, 1, "restricted", 0.8, {"sample": 1},
        provenance=("sensor:air",), source_position=positions["air:lead"],
    )
    admissions = [owner.admit_information_report(
        report, grant_id=grant.grant_id, recipient_position=positions["naval:screen"], scope="track_report", clock_s=2,
    ) for grant in (first, second)]
    owner.retire_incumbent(other, expected_assignment_revision=1, clock_s=3, reason="second duty ended")
    with pytest.raises(ValueError, match="missing or revoked"):
        owner.consume_information_admission(admissions[1], scope="track_report", clock_s=4)
    assert owner.consume_information_admission(admissions[0], scope="track_report", clock_s=4)["sample"] == 1
    owner.revoke_information_grant(first.grant_id, clock_s=5, reason="end distribution")
    assert owner.audit[-1].grantor_position == first.grantor_position


def test_succession_requires_exact_live_selection_even_across_identical_receiver_reissue():
    owner, position, issue, selection = _vacancy()
    original = owner.issue_succession_grant(position, **issue)
    receiver = JointAgencyOwner.restore_continuation(owner.capture_continuation())
    assert receiver.audit == owner.audit and receiver.audit[-1].grant_id == "relief"
    with pytest.raises(ValueError, match="stale or revoked"):
        receiver.accept_succession(original, **selection)
    local = receiver.issue_succession_grant(position, **issue)
    before, audit = receiver.snapshot(position), receiver.audit
    assert local.grant_id == "relief" and local.grantor == audit[-1].grantor
    with pytest.raises(ValueError, match="already active"):
        receiver.issue_succession_grant(position, **dict(issue, grant_id=local.grant_id))
    for detached in (original, replace(local)):
        assert detached == local and detached is not local
        for clock in (3, 6):  # Even the expiry path must select the actual grant first.
            with pytest.raises(ValueError, match="stale or revoked"):
                receiver.accept_succession(detached, **dict(selection, clock_s=clock))
        with pytest.raises(ValueError, match="stale or revoked"):
            receiver.revoke_succession_grant(detached, clock_s=3, reason="withdraw")
    with pytest.raises(TypeError, match="grant kind"):
        receiver.accept_succession({"grant_id": "relief"}, **selection)
    assert receiver.snapshot(position) == before and receiver.audit == audit
    installed = receiver.accept_succession(local, **selection)
    assert installed.revision == 2 and receiver.audit[-1].grant_id == "relief"
    assert receiver.audit[-1].clock_s == local.valid_until_s
    assert owner.snapshot(position) == before
    assert owner.accept_succession(original, **selection) == installed


def test_succession_withdrawal_is_selective_and_same_time_reissue_never_revives_a_prior_choice():
    owner, position, issue, selection = _vacancy()
    first = owner.issue_succession_grant(position, **issue)
    other = owner.issue_succession_grant(position, **dict(issue, grant_id="other"))
    before, audit = owner.snapshot(position), owner.audit
    with pytest.raises(ValueError, match="precedes issue"):
        owner.revoke_succession_grant(first, clock_s=1, reason="early")
    with pytest.raises(ValueError, match="reason"):
        owner.revoke_succession_grant(first, clock_s=2, reason=" ")
    assert owner.audit == audit
    owner.revoke_succession_grant(first, clock_s=2, reason="withdraw")
    assert owner.snapshot(position) == before
    event = owner.audit[-1]
    assert (event.operation, event.grant_id, event.subject, event.grantor, event.reason) == (
        "revoke_succession_grant", first.grant_id, first.successor, first.grantor, "withdraw")
    fresh = owner.issue_succession_grant(position, **issue)
    assert fresh == first and fresh is not first
    with pytest.raises(ValueError, match="stale or revoked"):
        owner.accept_succession(first, **selection)
    with pytest.raises(ValueError, match="stale or revoked"):
        owner.revoke_succession_grant(first, clock_s=2, reason="wrong grant")
    owner.revoke_succession_grant(other, clock_s=2, reason="other withdrawn")
    assert owner.accept_succession(fresh, **selection).subject == fresh.successor
    assert owner.audit[-1].grant_id == fresh.grant_id
    assert not owner.authorize_command("joint:director", "air:lead", 5)


@pytest.mark.parametrize("key,wrong", [("host", "endpoint"), ("endpoint", "information_source"),
                                       ("information_source", "host")])
def test_role_specific_references_are_not_interchangeable_even_in_one_scope(key, wrong):
    owner, position, issue, selection = _vacancy()
    grant = owner.issue_succession_grant(position, **issue)
    invalid = dict(selection, **{key: selection[wrong]})
    before, audit = owner.snapshot(position), owner.audit
    with pytest.raises(TypeError, match="assignment reference kind"):
        owner.accept_succession(grant, **invalid)
    assert owner.snapshot(position) == before and owner.audit == audit
    current = owner.accept_succession(grant, **selection)
    before, audit = owner.snapshot(position), owner.audit
    with pytest.raises(TypeError, match="assignment reference kind"):
        owner.rehost(position, expected_assignment_revision=current.revision, **invalid)
    assert owner.snapshot(position) == before and owner.audit == audit


def test_invalid_grant_inputs_fail_before_hooks_can_mutate_current_selection():
    owner, position, issue, selection = _vacancy()
    grant = owner.issue_succession_grant(position, **issue)
    calls = []

    def revoke():
        calls.append("revoke")
        owner.revoke_succession_grant(grant, clock_s=3, reason="nested")

    class Clock(float):
        def __float__(self):
            revoke()
            return 3.0

    class Reason(str):
        def __str__(self):
            revoke()
            return "outer"

    before, audit = owner.snapshot(position), owner.audit
    with pytest.raises(ValueError, match="clock_s"):
        owner.accept_succession(grant, **dict(selection, clock_s=Clock(3)))
    with pytest.raises(TypeError, match="reason"):
        owner.revoke_succession_grant(grant, clock_s=3, reason=Reason("outer"))
    assert not calls and owner.audit == audit and owner.snapshot(position) == before
    assert owner.accept_succession(grant, **selection).revision == 2


def test_joint_runtime_rechecks_agency_owner_before_transport_publication():
    owner, positions, subjects, hosts, endpoints, sources = _agency()
    consumer = _consumer(owner)
    try:
        # Transport routing is independent of episode reset; Agency admission
        # is the gate for the actual command publication.
        consumer.reset(context_by_node={
            "air:lead": {
                "observation": {
                    "instruments": np.zeros(31, dtype=np.float32),
                    "mission": np.asarray([1.0, 90.0, 1000.0, 120.0], dtype=np.float32),
                },
                "phase_name": "stable_flight",
            },
        })
        routed = consumer.route_intent(_intent(), clock_s=0)
        assert len(routed) == 1
        owner.set_endpoint_available(positions["air:lead"], available=False, clock_s=1)
        with pytest.raises(ValueError, match="command edge"):
            consumer.route_intent(_intent(), clock_s=1)
        assert consumer.command_link.pending == (routed[0],)
    finally:
        consumer.close()


def test_joint_checkpoint_requires_independent_current_agency_owner_and_grants():
    owner, positions, subjects, _hosts, _endpoints, _sources = _agency()
    consumer = _consumer(owner)
    child = None
    try:
        observation = {
            "instruments": np.zeros(31, dtype=np.float32),
            "mission": np.asarray([1.0, 90.0, 1000.0, 120.0], dtype=np.float32),
        }
        consumer.reset(context_by_node={"air:lead": {"observation": observation}})
        consumer.route_intent(_intent(), clock_s=0, delay_s=1)
        checkpoint = consumer.snapshot()
        with pytest.raises(ValueError, match="current_agency_owner_required"):
            ScriptedJointRuntimeConsumer.from_checkpoint(
                checkpoint, graph=_graph(), command_authorizer=None,
            )
        with pytest.raises(ValueError, match="independent receiver"):
            ScriptedJointRuntimeConsumer.from_checkpoint(
                checkpoint, graph=_graph(), command_authorizer=None, agency_owner=owner,
            )
        receiver = JointAgencyOwner.restore_continuation(checkpoint.agency_history)
        # Historical organization carries no command authority. Restore neither
        # issues a grant nor submits held/queued outputs.
        assert not receiver.authorize_command("joint:director", "air:lead", 0)
        child = ScriptedJointRuntimeConsumer.from_checkpoint(
            checkpoint, graph=_graph(), command_authorizer=None, agency_owner=receiver,
        )
        assert child._agency_owner is receiver
        assert child.command_link.pending == consumer.command_link.pending
        with pytest.raises(ValueError, match="command edge"):
            child.route_intent(_intent(), clock_s=0)
        receiver.issue_command_grant(
            grant_id="receiver:fresh", grantor=subjects["director"],
            source_position=positions["joint:director"], target_position=positions["air:lead"],
            scope="platform_control", clock_s=0, valid_until_s=10,
        )
        owner.set_endpoint_available(positions["air:lead"], available=False, clock_s=1)
        assert not owner.authorize_command("joint:director", "air:lead", 1)
        assert receiver.authorize_command("joint:director", "air:lead", 1)
        child.route_intent(_intent(), clock_s=1)
    finally:
        if child is not None:
            child.close()
        consumer.close()


def test_joint_agency_information_grant_binds_source_and_recipient_epochs():
    owner, positions, subjects, _hosts, _endpoints, sources = _agency()
    grant = owner.issue_information_grant(
        grant_id="info:director-air:1", grantor=subjects["director"],
        source_position=positions["air:lead"], recipient_position=positions["naval:screen"],
        scope="track_report", classification_ceiling="restricted", clock_s=0, valid_until_s=5,
    )
    report = JointInformationReport(
        report_id="report:air:1", source=sources["air"], source_assignment_revision=1,
        source_position=positions["air:lead"],
        observation_clock_s=1, published_clock_s=1.1, classification="restricted", confidence=0.8,
        payload={"track_id": "track:7", "range_m": 12000}, provenance=("sensor:air",), valid_until_s=4,
    )
    admitted = owner.admit_information_report(
        report, grant_id=grant.grant_id, recipient_position=positions["naval:screen"],
        scope="track_report", clock_s=2,
    )
    assert admitted.report is report
    assert admitted.recipient_position == positions["naval:screen"]
    with pytest.raises(ValueError, match="classification"):
        owner.admit_information_report(
            JointInformationReport(
                "report:sensitive", sources["air"], 1, 1, 1.1, "sensitive", 1.0,
                {"track_id": "track:secret"}, valid_until_s=4, source_position=positions["air:lead"],
            ),
            grant_id=grant.grant_id, recipient_position=positions["naval:screen"],
            scope="track_report", clock_s=2,
        )
    owner.rehost(
        positions["naval:screen"], expected_assignment_revision=1,
        host=JointHostRef("joint-world:0", "host:naval-moved", "inc:2"),
        endpoint=JointEndpointRef("joint-world:0", "endpoint:naval-moved", "inc:2"), clock_s=2,
    )
    with pytest.raises(ValueError, match="stale or source-mismatched"):
        owner.admit_information_report(
            report, grant_id=grant.grant_id, recipient_position=positions["naval:screen"],
            scope="track_report", clock_s=2.5,
        )


def _observations():
    return {"joint:director": {}, "naval:screen": None, "air:lead": {
        "instruments": np.zeros(42, dtype=np.float32),
        "mission": np.asarray([1, 90, 1000, 120], dtype=np.float32),
    }}


def _step(consumer, clock):
    return consumer.step(
        observations=_observations(), clock_s=clock,
        context_by_node={"air:lead": {"phase_name": "stable_flight"}},
    )


@pytest.mark.parametrize("receiver_right", ["current", "missing", "wrong_scope"])
def test_agency_continuation_rechecks_delivered_inbox_and_preserves_future(receiver_right):
    owner, positions, subjects, *_ = _agency()
    consumer = _consumer(owner)
    child = None
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}})
        _step(consumer, 0)
        delivered = consumer.route_intent(_intent(), clock_s=0.1, ttl_s=5)[0]
        _step(consumer, 0.25)
        queued = consumer.route_intent(_intent(), clock_s=0.25, delay_s=1, ttl_s=5)[0]
        checkpoint = consumer.snapshot()
        receiver = JointAgencyOwner.restore_continuation(checkpoint.agency_history)
        if receiver_right != "missing":
            receiver.issue_command_grant(
                grant_id="receiver:command", grantor=subjects["director"],
                source_position=positions["joint:director"], target_position=positions["air:lead"],
                scope="platform_control" if receiver_right == "current" else "different_scope",
                clock_s=0, valid_until_s=10,
            )
        child = ScriptedJointRuntimeConsumer.from_checkpoint(
            checkpoint, graph=_graph(), command_authorizer=None, agency_owner=receiver,
        )
        assert child.pending_command_inboxes == {"air:lead": (delivered,)}
        assert child.command_link.pending == (queued,)
        for clock in (0.5, 1, 1.5, 2):
            expected, actual = _step(consumer, clock), _step(child, clock)
            if receiver_right == "current":
                for node in expected:
                    assert actual[node].report == expected[node].report
                    if node == "joint:director":
                        assert actual[node].action == expected[node].action
                    else:
                        np.testing.assert_array_equal(actual[node].action, expected[node].action)
                assert child.pending_command_inboxes == consumer.pending_command_inboxes
                assert child.command_link.receipts == consumer.command_link.receipts
            elif clock == 0.5:
                assert child.command_rejections[-1].envelope == delivered
                assert child.command_rejections[-1].reason == "command_scope_rejected"
                assert consumer.pending_command_inboxes == {"air:lead": (delivered,)}
        if receiver_right != "current":
            assert [item.envelope for item in child.command_rejections] == [delivered, queued]
    finally:
        if child:
            child.close()
        consumer.close()


@pytest.mark.parametrize("change", ["rehost", "endpoint", "closed", "future_state", "shallow_copy", "shared_position"])
def test_agency_receiver_mismatch_fails_before_model_construction(monkeypatch, change):
    from python.tasking_contracts.air.execution.model import AirScriptedExecutionModel

    owner, positions, *_ = _agency()
    consumer = _consumer(owner)
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}})
        checkpoint = consumer.snapshot()
        receiver = JointAgencyOwner.restore_continuation(checkpoint.agency_history)
        if change == "rehost":
            receiver.rehost(
                positions["air:lead"], expected_assignment_revision=1,
                host=JointHostRef("joint-world:0", "other-host", "inc:2"),
                endpoint=JointEndpointRef("joint-world:0", "other-endpoint", "inc:2"), clock_s=1,
            )
        elif change == "endpoint":
            receiver.set_endpoint_available(positions["air:lead"], available=False, clock_s=1)
        elif change == "closed":
            receiver.close()
        elif change == "future_state":
            receiver.future_state = []
        elif change == "shallow_copy":
            # Simulate a broken receiver sharing *all* owner fields; ordinary
            # Python copy is now fenced at the live owner itself.
            vars(receiver).update(vars(owner))
        else:
            receiver._positions[positions["air:lead"].position_id] = owner._positions[positions["air:lead"].position_id]

        def unexpected(*args, **kwargs):
            pytest.fail("incompatible Agency receiver reached model construction")

        monkeypatch.setattr(AirScriptedExecutionModel, "__init__", unexpected)
        with pytest.raises((TypeError, ValueError, RuntimeError), match="mismatch|closed|unsupported|shares source"):
            ScriptedJointRuntimeConsumer.from_checkpoint(
                checkpoint, graph=_graph(), command_authorizer=None, agency_owner=receiver,
            )
        assert owner.authorize_command("joint:director", "air:lead", 0)
    finally:
        consumer.close()


def test_live_agency_is_not_a_copy_or_serialization_path_for_current_rights():
    owner, positions, *_ = _agency()
    for operation in (copy.copy, copy.deepcopy, pickle.dumps):
        with pytest.raises(TypeError, match="live owner is not transferable"):
            operation(owner)
    receiver = JointAgencyOwner.restore_continuation(owner.capture_continuation())
    assert receiver.snapshot(positions["air:lead"]) == owner.snapshot(positions["air:lead"])
    assert not receiver.authorize_command("joint:director", "air:lead", 1)
    receiver.close()
    assert owner.authorize_command("joint:director", "air:lead", 1)


def test_agency_history_is_opaque_nonretaining_and_does_not_replay_any_grant():
    owner, positions, subjects, hosts, endpoints, sources = _agency()
    owner.issue_information_grant(
        grant_id="history:information", grantor=subjects["director"],
        source_position=positions["air:lead"], recipient_position=positions["naval:screen"],
        scope="track_report", classification_ceiling="restricted", clock_s=0, valid_until_s=5,
    )
    owner.retire_incumbent(positions["air:lead"], expected_assignment_revision=1, clock_s=1, reason="lost")
    historical_grant = owner.issue_succession_grant(
        positions["air:lead"], grant_id="history:succession", grantor=subjects["director"],
        successor=subjects["air_successor"], clock_s=1, valid_until_s=5, reason="recover",
    )
    checkpoint = owner.capture_continuation()
    before = owner.snapshot(positions["air:lead"])
    reference = weakref.ref(owner)
    owner.close()
    del owner
    gc.collect()
    assert reference() is None
    for operation in (copy.copy, copy.deepcopy, pickle.dumps):
        with pytest.raises(TypeError, match="process local"):
            operation(checkpoint)
    with pytest.raises(TypeError, match="owner issued"):
        JointAgencyCheckpoint()
    with pytest.raises(AttributeError, match="immutable"):
        checkpoint._state = None
    restored = JointAgencyOwner.restore_continuation(checkpoint)
    assert restored.snapshot(positions["air:lead"]) == before
    with pytest.raises(ValueError, match="stale or revoked"):
        restored.accept_succession(
            historical_grant, host=hosts["air"], endpoint=endpoints["air"],
            information_source=sources["air"], clock_s=2,
        )
    fresh = restored.issue_succession_grant(
        positions["air:lead"], grant_id="receiver:succession", grantor=subjects["director"],
        successor=subjects["air_successor"], clock_s=2, valid_until_s=5, reason="selected again",
    )
    restored.accept_succession(
        fresh, host=hosts["air"], endpoint=endpoints["air"],
        information_source=sources["air"], clock_s=2,
    )
    assert not restored.authorize_command("joint:director", "air:lead", 2)


@pytest.mark.parametrize("change", [
    "source_rehost", "recipient_rehost", "source_retire", "grantor_retire", "unavailable",
    "revoked", "scope", "report_expired", "grant_expired", "closed",
])
def test_information_delivered_admission_is_not_a_consumption_lease(change):
    owner, positions, subjects, hosts, endpoints, sources = _agency()
    grant = owner.issue_information_grant(
        grant_id="info:live", grantor=subjects["director"],
        source_position=positions["air:lead"], recipient_position=positions["naval:screen"],
        scope="track_report", classification_ceiling="restricted", clock_s=0, valid_until_s=5,
    )
    original_payload = {"track_id": "track:7", "nested": {"range_m": 12000}}
    report = JointInformationReport(
        "report:live", sources["air"], 1, 0.5, 1, "restricted", 0.8,
        original_payload, valid_until_s=None if change == "grant_expired" else 4, source_position=positions["air:lead"],
    )
    link = ScriptedJointCommandLink(_graph(), transport_edges=(("air:lead", "naval:screen"),))
    try:
        # Information can use an explicitly selected non-command transport edge;
        # route existence itself has no bearing on the following admission.
        link.send(source_node_id="air:lead", target_node_id="naval:screen",
                  payload=report, clock_s=1, delay_s=1, ttl_s=4)
        delivered, = link.deliver(clock_s=2)
        admission = owner.admit_information_report(
            delivered.payload, grant_id=grant.grant_id,
            recipient_position=positions["naval:screen"], scope="track_report", clock_s=2,
        )
        original_payload["nested"]["range_m"] = -1
        view = owner.consume_information_admission(admission, scope="track_report", clock_s=2)
        assert view["nested"]["range_m"] == 12000
        with pytest.raises(TypeError):
            view["nested"]["range_m"] = 1
        scope, clock = "track_report", 3
        if change.endswith("rehost"):
            node = "air:lead" if change == "source_rehost" else "naval:screen"
            key = "air" if change == "source_rehost" else "naval"
            owner.rehost(positions[node], expected_assignment_revision=1,
                         host=hosts[key], endpoint=endpoints[key], clock_s=3)
        elif change.endswith("retire"):
            node = "air:lead" if change == "source_retire" else "joint:director"
            owner.retire_incumbent(positions[node], expected_assignment_revision=1, clock_s=3, reason="lost")
        elif change == "unavailable":
            owner.set_endpoint_available(positions["air:lead"], available=False, clock_s=3)
        elif change == "revoked":
            owner.revoke_information_grant(grant.grant_id, clock_s=3, reason="withdrawn")
        elif change == "scope":
            scope = "command_report"
        elif change.endswith("expired"):
            clock = 4.1 if change == "report_expired" else 5.1
        else:
            owner.close()
        with pytest.raises((ValueError, RuntimeError)):
            owner.consume_information_admission(admission, scope=scope, clock_s=clock)
        assert link.counts["delivered"] == 1
    finally:
        link.close()


@pytest.mark.parametrize("operation", ["rehost", "endpoint", "retire"])
def test_agency_invalid_clock_fails_before_organization_or_audit_changes(operation):
    owner, positions, _subjects, hosts, endpoints, _sources = _agency()
    before, audit = owner.snapshot(positions["air:lead"]), owner.audit
    with pytest.raises(ValueError, match="finite"):
        if operation == "rehost":
            owner.rehost(positions["air:lead"], expected_assignment_revision=1,
                         host=hosts["air"], endpoint=endpoints["air"], clock_s=float("nan"))
        elif operation == "endpoint":
            owner.set_endpoint_available(positions["air:lead"], available=False, clock_s=float("nan"))
        else:
            owner.retire_incumbent(positions["air:lead"], expected_assignment_revision=1,
                                   reason="lost", clock_s=float("nan"))
    assert owner.snapshot(positions["air:lead"]) == before
    assert owner.audit == audit
    assert owner.authorize_command("joint:director", "air:lead", 0)


def test_report_checkpoint_preserves_detached_nested_mapping_and_current_rights():
    owner, positions, subjects, _, _, sources = _agency()
    original = {"contacts": [{"id": 7, "position": [1.0, 2.0]}], "visible": True}
    report = JointInformationReport("r:1", sources["air"], 1, 0, 0, "restricted", 1, original,
                                    source_position=positions["air:lead"])
    route = ("air:lead", "naval:screen")
    link = ScriptedJointCommandLink(_graph(), transport_edges=(route,))
    target = ScriptedJointCommandLink(_graph(), transport_edges=(route,))
    try:
        link.send(source_node_id=route[0], target_node_id=route[1], payload=report, clock_s=0, delay_s=1)
        saved = link.snapshot()
        original["contacts"][0]["position"][1] = -1
        link.close()
        target.restore(saved)
        delivered, = target.deliver(clock_s=1)
        received = delivered.payload
        assert tuple(received.payload) == ("contacts", "visible")
        assert received.payload == {"visible": True, "contacts": ({"position": (1.0, 2.0), "id": 7},)}
        with pytest.raises(TypeError):
            received.payload["contacts"][0]["id"] = 8
        selection = dict(grant_id="view", recipient_position=positions[route[1]], scope="status", clock_s=1)
        with pytest.raises(ValueError, match="missing or revoked"):
            owner.admit_information_report(received, **selection)
        owner.issue_information_grant(grantor=subjects["director"], source_position=positions[route[0]],
                                     classification_ceiling="restricted", valid_until_s=2, **selection)
        admitted = owner.admit_information_report(received, **selection)
        assert owner.consume_information_admission(admitted, scope="status", clock_s=1) == report.payload
        owner.revoke_information_grant("view", clock_s=1, reason="end of selection")
        with pytest.raises(ValueError, match="missing or revoked"):
            owner.consume_information_admission(admitted, scope="status", clock_s=1)
    finally:
        link.close()
        target.close()
        owner.close()


def test_source_succession_never_reuses_report_epoch_even_after_vacant_continuation():
    owner, positions, subjects, hosts, endpoints, sources = _agency()
    old_report = JointInformationReport(
        "report:prior-incumbent", sources["air"], 1, 0, 0, "public", 0.9, {"status": "prior"},
        source_position=positions["air:lead"],
    )
    owner.retire_incumbent(positions["air:lead"], expected_assignment_revision=1, clock_s=1, reason="lost")
    receiver = JointAgencyOwner.restore_continuation(owner.capture_continuation())
    assert receiver.snapshot(positions["air:lead"]).last_assignment_revision == 1
    grant = receiver.issue_succession_grant(
        positions["air:lead"], grant_id="receiver:succession", grantor=subjects["director"],
        successor=subjects["air_successor"], clock_s=1, valid_until_s=5, reason="recover",
    )
    before = receiver.snapshot(positions["air:lead"])
    with pytest.raises(ValueError, match="not yet valid"):
        receiver.accept_succession(grant, host=hosts["air"], endpoint=endpoints["air"],
                                   information_source=sources["air"], clock_s=0)
    assert receiver.snapshot(positions["air:lead"]) == before
    successor = receiver.accept_succession(
        grant, host=hosts["air"], endpoint=endpoints["air"], information_source=sources["air"], clock_s=2,
    )
    assert successor.revision == 2
    information = receiver.issue_information_grant(
        grant_id="receiver:information", grantor=subjects["director"],
        source_position=positions["air:lead"], recipient_position=positions["naval:screen"],
        scope="track_report", classification_ceiling="restricted", clock_s=2, valid_until_s=5,
    )
    with pytest.raises(ValueError, match="stale or source-mismatched"):
        receiver.admit_information_report(
            old_report, grant_id=information.grant_id, recipient_position=positions["naval:screen"],
            scope="track_report", clock_s=2,
        )
    new_report = replace(old_report, report_id="report:successor", source_assignment_revision=2,
                         observation_clock_s=2, published_clock_s=2)
    admission = receiver.admit_information_report(
        new_report, grant_id=information.grant_id, recipient_position=positions["naval:screen"],
        scope="track_report", clock_s=2,
    )
    assert receiver.consume_information_admission(admission, scope="track_report", clock_s=2) == new_report.payload


def test_active_information_and_command_grants_are_not_restored_with_history():
    owner, positions, subjects, *_rest, sources = _agency()
    information = owner.issue_information_grant(
        grant_id="history:information", grantor=subjects["director"],
        source_position=positions["air:lead"], recipient_position=positions["naval:screen"],
        scope="track_report", classification_ceiling="restricted", clock_s=0, valid_until_s=5,
    )
    report = JointInformationReport("report:history", sources["air"], 1, 0, 0, "public", 1.0, {},
                                    source_position=positions["air:lead"])
    checkpoint = owner.capture_continuation()
    restored = JointAgencyOwner.restore_continuation(checkpoint)
    assert owner.authorize_command("joint:director", "air:lead", 0)
    assert not restored.authorize_command("joint:director", "air:lead", 0)
    with pytest.raises(ValueError, match="missing or revoked"):
        restored.admit_information_report(
            report, grant_id=information.grant_id, recipient_position=positions["naval:screen"],
            scope="track_report", clock_s=0,
        )
    assert owner.admit_information_report(
        report, grant_id=information.grant_id, recipient_position=positions["naval:screen"],
        scope="track_report", clock_s=0,
    ).report is report


def test_agency_receiver_is_rechecked_after_model_preparation_and_never_closed_by_failure(monkeypatch):
    from python.tasking_contracts.air.execution.model import AirScriptedExecutionModel

    owner, positions, *_ = _agency()
    consumer, child = _consumer(owner), None
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}})
        _step(consumer, 0)
        checkpoint = consumer.snapshot()
        receiver = JointAgencyOwner.restore_continuation(checkpoint.agency_history)
        disposed = []
        original_restore, original_close = AirScriptedExecutionModel.restore, AirScriptedExecutionModel.close

        def mutate_receiver(self, history):
            original_restore(self, history)
            receiver.set_endpoint_available(positions["air:lead"], available=False, clock_s=0)

        def witness_close(self):
            disposed.append(self)
            original_close(self)

        monkeypatch.setattr(AirScriptedExecutionModel, "restore", mutate_receiver)
        monkeypatch.setattr(AirScriptedExecutionModel, "close", witness_close)
        with pytest.raises(ValueError, match="organization mismatch"):
            child = ScriptedJointRuntimeConsumer.from_checkpoint(
                checkpoint, graph=_graph(), command_authorizer=None, agency_owner=receiver,
            )
        assert child is None
        assert len(disposed) == 1 and disposed[0]._closed
        assert receiver.snapshot(positions["air:lead"]).endpoint_available is False
        assert owner.authorize_command("joint:director", "air:lead", 0)
        assert _step(consumer, 0.5)["air:lead"].report.action_source == "held"
    finally:
        consumer.close()


def test_canonical_grant_ids_preserve_the_original_window_and_make_revocation_unambiguous():
    owner, positions, subjects, _, endpoints, sources = _agency()
    position, recipient = positions["air:lead"], positions["naval:screen"]
    issue = dict(grantor=subjects["director"], source_position=position, recipient_position=recipient,
                 scope=" status ", classification_ceiling="public", clock_s=2, valid_until_s=5)
    grant = owner.issue_information_grant(grant_id=" status ", **issue)
    assert grant.grant_id == grant.scope == "status"
    for name in ("status", " status "):
        with pytest.raises(ValueError, match="already active"):
            owner.issue_information_grant(grant_id=name, **dict(issue, valid_until_s=8))
    report = JointInformationReport("historic", sources["air"], 1, 0, 1, "public", 1, {"step": 1},
                                    source_position=position)
    for invalid in (dict(source_position=None), dict(source_position=endpoints["air"]),
                    dict(source=endpoints["air"]), dict(source_position=JointPositionRef("other", "air:lead")),
                    dict(source_assignment_revision=True), dict(confidence=True)):
        with pytest.raises((ValueError, TypeError)):
            replace(report, **invalid)
    audit = owner.audit
    with pytest.raises(ValueError, match="precedes issue"):
        owner.revoke_information_grant(grant.grant_id, clock_s=1, reason="early")
    assert owner.audit == audit
    for name in ("status", " status "):
        admitted = owner.admit_information_report(report, grant_id=name, recipient_position=recipient,
                                                  scope="status", clock_s=2)
        assert admitted.grant_id == grant.grant_id and admitted.report is report
        assert owner.consume_information_admission(admitted, clock_s=5, scope="status")["step"] == 1
        with pytest.raises(ValueError, match="expired"):
            owner.consume_information_admission(admitted, clock_s=6, scope="status")
    owner.revoke_information_grant(" status ", clock_s=6, reason="end")
    assert owner.audit[-1].grant_id == "status"
    with pytest.raises(ValueError, match="missing or revoked"):
        owner.consume_information_admission(admitted, clock_s=6, scope="status")


def test_command_root_rejects_wrong_current_holder_before_reserving_id_or_removing_descendants():
    owner, positions, subjects, *_ = _agency()
    issue = dict(grant_id=" root ", source_position=positions["joint:director"], target_position=positions["air:lead"],
                 scope="alternate", clock_s=2, valid_until_s=6, delegation_depth=1)
    with pytest.raises(ValueError, match="current source holder"):
        owner.issue_command_grant(grantor=subjects["naval"], **issue)
    root = owner.issue_command_grant(grantor=subjects["director"], **issue)
    owner.delegate_command_grant(root, grant_id="child", grantor=subjects["director"],
                                 delegate_position=positions["naval:screen"], clock_s=2, valid_until_s=4)
    before = owner.audit
    with pytest.raises(ValueError, match="precedes issue"):
        owner.revoke_command_grant(" root ", clock_s=1, reason="early")
    assert owner.audit == before
    assert owner.authorize_command("naval:screen", "air:lead", 3, scope=" alternate ")
    owner.revoke_command_grant(" root ", clock_s=3, reason="withdraw")
    assert owner.audit[-1].grant_id == root.grant_id == "root"
    assert not owner.authorize_command("naval:screen", "air:lead", 3, scope="alternate")
    assert owner.authorize_command("joint:director", "air:lead", 3, scope="platform_control")


def test_information_admission_rejects_mutable_report_impostor():
    from types import SimpleNamespace

    owner, positions, subjects, *_rest, sources = _agency()
    owner.issue_information_grant(
        grant_id="information:typed", grantor=subjects["director"],
        source_position=positions["air:lead"], recipient_position=positions["naval:screen"],
        scope="track_report", classification_ceiling="restricted", clock_s=0, valid_until_s=5,
    )
    report = SimpleNamespace(
        source=sources["air"], source_assignment_revision=1, published_clock_s=0,
        valid_until_s=None, classification="public", payload={"mutable": []},
    )
    with pytest.raises(TypeError, match="report kind"):
        owner.admit_information_report(
            report, grant_id="information:typed", recipient_position=positions["naval:screen"],
            scope="track_report", clock_s=0,
        )


def test_continuation_does_not_share_one_agency_receiver_across_live_joint_branches():
    owner, *_ = _agency()
    source = _consumer(owner)
    child = None
    try:
        source.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}})
        checkpoint = source.snapshot()
        receiver = JointAgencyOwner.restore_continuation(checkpoint.agency_history)
        child = ScriptedJointRuntimeConsumer.from_checkpoint(
            checkpoint, graph=_graph(), command_authorizer=None, agency_owner=receiver,
        )
        with pytest.raises(TypeError, match="shared agency owner"):
            ScriptedJointRuntimeConsumer.from_checkpoint(
                checkpoint, graph=_graph(), command_authorizer=None, agency_owner=receiver,
            )
        child.close()
        child = ScriptedJointRuntimeConsumer.from_checkpoint(
            checkpoint, graph=_graph(), command_authorizer=None, agency_owner=receiver,
        )
        child.snapshot()
    finally:
        if child:
            child.close()
        source.close()


def _delegation_chain():
    owner, positions, subjects, hosts, endpoints, sources = _agency()
    root = owner.issue_command_grant(
        grant_id="delegation:root", grantor=subjects["director"],
        source_position=positions["joint:director"], target_position=positions["air:lead"],
        scope="platform_control", clock_s=0, valid_until_s=10, delegation_depth=2,
    )
    delegated = owner.delegate_command_grant(
        root, grant_id="delegation:naval", grantor=subjects["director"],
        delegate_position=positions["naval:screen"], clock_s=1, valid_until_s=8,
        delegation_depth=1,
    )
    return owner, positions, subjects, hosts, endpoints, sources, root, delegated


def test_command_delegation_keeps_exact_scope_target_and_explicit_depth():
    owner, positions, subjects, hosts, endpoints, sources, root, delegated = _delegation_chain()
    assert delegated.parent_grant is root
    assert delegated.target_position == root.target_position
    assert delegated.scope == root.scope
    assert delegated.grantor == subjects["director"]
    assert delegated.delegation_depth == 1
    assert owner.authorize_command("naval:screen", "air:lead", 1, scope="platform_control")
    assert not owner.authorize_command("naval:screen", "air:lead", 1, scope="naval_station_command")
    assert not owner.authorize_command("naval:screen", "joint:director", 1)
    leaf_position = JointPositionRef(owner.owner_scope, "relief")
    owner.register_position(
        position=leaf_position, node_id="air:relief",
        assignment=JointAssignment(
            leaf_position, subjects["air_successor"], hosts["air"], endpoints["air"], sources["air"], 1,
        ),
    )
    leaf = owner.delegate_command_grant(
        delegated, grant_id="delegation:leaf", grantor=subjects["naval"],
        delegate_position=leaf_position, clock_s=2, valid_until_s=6,
    )
    assert leaf.parent_grant is delegated and leaf.delegation_depth == 0
    assert owner.authorize_command("air:relief", "air:lead", 6)
    assert not owner.authorize_command("air:relief", "air:lead", 6.01)
    reserve = JointPositionRef(owner.owner_scope, "reserve")
    owner.register_position(
        position=reserve, node_id="air:reserve",
        assignment=JointAssignment(
            reserve, subjects["air_successor"], hosts["air"], endpoints["air"], sources["air"], 1,
        ),
    )
    with pytest.raises(ValueError, match="exceeds parent"):
        owner.delegate_command_grant(
            leaf, grant_id="delegation:too-deep", grantor=subjects["air_successor"],
            delegate_position=reserve, clock_s=3, valid_until_s=4,
        )
    owner.revoke_command_grant(delegated.grant_id, clock_s=3, reason="withdraw intermediate")
    assert not owner.authorize_command("air:relief", "air:lead", 3)
    assert not owner.authorize_command("naval:screen", "air:lead", 3)
    assert owner.authorize_command("joint:director", "air:lead", 3)


@pytest.mark.parametrize("options", [
    {"delegation_depth": -1}, {"delegation_depth": True}, {"delegation_depth": 0.5},
    {"delegation_depth": 2}, {"valid_until_s": None}, {"valid_until_s": 11},
    {"valid_until_s": 0}, {"clock_s": 11}, {"clock_s": -1},
])
def test_command_delegation_rejection_never_publishes_partial_grant(options):
    owner, positions, subjects, *_rest, root, _delegated = _delegation_chain()
    arguments = dict(
        grant_id="delegation:reusable-after-rejection", grantor=subjects["director"],
        delegate_position=positions["naval:screen"], clock_s=2, valid_until_s=5,
    )
    arguments.update(options)
    with pytest.raises((TypeError, ValueError)):
        owner.delegate_command_grant(root, **arguments)
    # A corrected call with exactly the same identity succeeds, so the rejected
    # operation neither reserved an id nor replaced an existing current grant.
    corrected = owner.delegate_command_grant(
        root, grant_id=arguments["grant_id"], grantor=subjects["director"],
        delegate_position=positions["naval:screen"], clock_s=2, valid_until_s=5,
    )
    assert corrected.scope == "platform_control"
    assert owner.authorize_command("joint:director", "air:lead", 2)


@pytest.mark.parametrize("parent_kind", ["copy", "foreign", "mapping"])
def test_command_delegation_requires_current_owner_issued_parent(parent_kind):
    owner, positions, subjects, *_rest, root, _delegated = _delegation_chain()
    if parent_kind == "copy":
        parent = replace(root)
        assert parent == root and parent is not root
    elif parent_kind == "foreign":
        *_, parent, _ = _delegation_chain()
        assert parent == root and parent is not root
    else:
        parent = {"grant_id": root.grant_id}
    with pytest.raises(ValueError, match="stale or revoked"):
        owner.delegate_command_grant(
            parent, grant_id="delegation:impostor", grantor=subjects["director"],
            delegate_position=positions["naval:screen"], clock_s=2, valid_until_s=5,
        )


@pytest.mark.parametrize("change", ["grantor", "source", "target", "ancestor"])
def test_command_delegation_rejects_nonholder_and_repeated_positions(change):
    owner, positions, subjects, *_rest, root, delegated = _delegation_chain()
    parent = delegated if change == "ancestor" else root
    grantor = subjects["naval"] if change == "ancestor" else subjects["director"]
    destination = positions["naval:screen"]
    if change == "grantor":
        grantor = subjects["air"]
    elif change == "source":
        destination = root.source_position
    elif change in {"target", "ancestor"}:
        destination = root.target_position if change == "target" else root.source_position
    with pytest.raises(ValueError, match="current holder|repeats a position"):
        owner.delegate_command_grant(
            parent, grant_id="delegation:cycle", grantor=grantor,
            delegate_position=destination, clock_s=2, valid_until_s=5,
        )


@pytest.mark.parametrize("changed_position", ["joint:director", "air:lead", "naval:screen"])
@pytest.mark.parametrize("change", ["unavailable", "rehost", "retire"])
def test_command_delegation_rechecks_all_assignment_and_endpoint_lifetimes(change, changed_position):
    owner, positions, _subjects, hosts, endpoints, *_ = _delegation_chain()
    position = positions[changed_position]
    assert owner.authorize_command("naval:screen", "air:lead", 2)
    if change == "unavailable":
        owner.set_endpoint_available(position, available=False, clock_s=2)
    elif change == "rehost":
        owner.rehost(
            position, expected_assignment_revision=1,
            host=hosts["air"], endpoint=endpoints["air"], clock_s=2,
        )
    else:
        owner.retire_incumbent(position, expected_assignment_revision=1, clock_s=2, reason="lost")
    assert not owner.authorize_command("naval:screen", "air:lead", 2)
    if change == "unavailable":
        owner.set_endpoint_available(position, available=True, clock_s=3)
        assert owner.authorize_command("naval:screen", "air:lead", 3)


def test_command_revocation_retires_descendants_and_parent_id_reuse_does_not_revive_them():
    owner, positions, subjects, *_rest, root, delegated = _delegation_chain()
    owner.revoke_command_grant(root.grant_id, clock_s=2, reason="authority withdrawn")
    assert not owner.authorize_command("naval:screen", "air:lead", 2)
    fresh = owner.issue_command_grant(
        grant_id=root.grant_id, grantor=subjects["director"],
        source_position=positions["joint:director"], target_position=positions["air:lead"],
        scope=root.scope, clock_s=2, valid_until_s=10, delegation_depth=2,
    )
    assert not owner.authorize_command("naval:screen", "air:lead", 3)
    assert owner.authorize_command("joint:director", "air:lead", 3)
    with pytest.raises(ValueError, match="stale or revoked"):
        owner.delegate_command_grant(
            root, grant_id="delegation:old-parent", grantor=subjects["director"],
            delegate_position=positions["naval:screen"], clock_s=3, valid_until_s=5,
        )
    replacement = owner.delegate_command_grant(
        fresh, grant_id=delegated.grant_id, grantor=subjects["director"],
        delegate_position=positions["naval:screen"], clock_s=3, valid_until_s=5,
    )
    assert replacement.parent_grant is fresh
    owner.revoke_command_grant(replacement.grant_id, clock_s=3, reason="delegate withdrawn")
    assert owner.authorize_command("joint:director", "air:lead", 3)
    assert owner.audit[-1].operation == "revoke_command_grant"


def test_command_delegation_is_not_restored_as_authority():
    owner, positions, subjects, *_rest, root, delegated = _delegation_chain()
    history = owner.capture_continuation()
    receiver = JointAgencyOwner.restore_continuation(history)
    assert not receiver.authorize_command("naval:screen", "air:lead", 2)
    with pytest.raises(ValueError, match="stale or revoked"):
        receiver.delegate_command_grant(
            delegated, grant_id="receiver:stale", grantor=subjects["naval"],
            delegate_position=positions["joint:director"], clock_s=2, valid_until_s=5,
        )
    fresh = receiver.issue_command_grant(
        grant_id=root.grant_id, grantor=subjects["director"],
        source_position=positions["joint:director"], target_position=positions["air:lead"],
        scope=root.scope, clock_s=0, valid_until_s=10, delegation_depth=1,
    )
    receiver.delegate_command_grant(
        fresh, grant_id=delegated.grant_id, grantor=subjects["director"],
        delegate_position=positions["naval:screen"], clock_s=1, valid_until_s=8,
    )
    owner.revoke_command_grant(root.grant_id, clock_s=2, reason="source changed")
    assert receiver.authorize_command("naval:screen", "air:lead", 2)


@pytest.mark.parametrize("revoked", [False, True])
def test_joint_transport_consumes_delegated_authority_without_inventing_graph_edges(revoked):
    owner, positions, subjects, *_rest, root, _delegated = _delegation_chain()
    intent = replace(_intent(), producer_id="naval:screen")
    consumer = _consumer(owner)
    try:
        with pytest.raises(ValueError, match="command edge"):
            consumer.route_intent(intent, clock_s=2)
        assert consumer.command_link.pending == ()
    finally:
        consumer.close()
    graph = _graph()
    graph = replace(graph, authority_edges=graph.authority_edges + (
        ScriptedJointAuthorityEdge("naval:screen", "air:lead", "commands"),
    ))
    consumer = _consumer(owner, graph=graph)
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}})
        envelope, = consumer.route_intent(intent, clock_s=2, delay_s=1)
        if revoked:
            owner.revoke_command_grant(root.grant_id, clock_s=2.5, reason="before consumption")
        _step(consumer, 3)
        assert consumer.last_delivered_commands == (envelope,)
        if revoked:
            assert consumer.command_rejections[-1].envelope == envelope
            assert consumer.command_rejections[-1].reason == "command_scope_rejected"
        else:
            assert consumer.command_rejections == ()
        assert consumer.pending_command_inboxes == {}
    finally:
        consumer.close()


def test_command_grants_default_to_non_delegable_and_reject_invalid_depth():
    owner, positions, subjects, *_ = _agency()
    parent = owner.issue_command_grant(
        grant_id="non-delegable", grantor=subjects["director"],
        source_position=positions["joint:director"], target_position=positions["air:lead"],
        scope="platform_control", clock_s=0, valid_until_s=None,
    )
    assert isinstance(parent, JointCommandGrant) and parent.delegation_depth == 0
    with pytest.raises(ValueError, match="exceeds parent"):
        owner.delegate_command_grant(
            parent, grant_id="not-implicit", grantor=subjects["director"],
            delegate_position=positions["naval:screen"], clock_s=1, valid_until_s=None,
        )
    for depth in (-1, True, 1.5):
        with pytest.raises(ValueError, match="non-negative integer"):
            owner.issue_command_grant(
                grant_id="invalid-depth", grantor=subjects["director"],
                source_position=positions["joint:director"], target_position=positions["air:lead"],
                scope="platform_control", clock_s=0, valid_until_s=10, delegation_depth=depth,
            )


def test_command_grant_identity_is_canonical_and_duplicate_admission_preserves_parent():
    owner, positions, subjects, *_rest, root, delegated = _delegation_chain()
    for grant_id in (root.grant_id, " " + root.grant_id + " "):
        with pytest.raises(ValueError, match="already active"):
            owner.issue_command_grant(
                grant_id=grant_id, grantor=subjects["director"],
                source_position=positions["joint:director"], target_position=positions["air:lead"],
                scope="another_scope", clock_s=0, valid_until_s=10,
            )
    with pytest.raises(ValueError, match="already active"):
        owner.delegate_command_grant(
            root, grant_id=" " + delegated.grant_id + " ", grantor=subjects["director"],
            delegate_position=positions["naval:screen"], clock_s=2, valid_until_s=5,
        )
    assert owner.authorize_command("naval:screen", "air:lead", 3)
    assert not owner.authorize_command("joint:director", "air:lead", 3, scope="another_scope")
    owner.revoke_command_grant(root.grant_id, clock_s=3, reason="test")
    assert not owner.authorize_command("naval:screen", "air:lead", 3)


@pytest.mark.parametrize("available", [False, True])
def test_command_delegation_needs_current_delegate_and_has_no_owner_retention(available):
    owner, positions, subjects, *_rest, root, _ = _delegation_chain()
    if not available:
        owner.set_endpoint_available(positions["naval:screen"], available=False, clock_s=2)
    else:
        owner.retire_incumbent(positions["naval:screen"], expected_assignment_revision=1,
                               clock_s=2, reason="retired")
    with pytest.raises(ValueError, match="inactive or unavailable"):
        owner.delegate_command_grant(
            root, grant_id="unavailable", grantor=subjects["director"],
            delegate_position=positions["naval:screen"], clock_s=2, valid_until_s=5,
        )
    weak = weakref.ref(owner)
    del owner
    gc.collect()
    assert weak() is None
    assert root.target_position == positions["air:lead"]


def test_command_delegation_observes_issue_window_and_unbounded_parent():
    owner, positions, subjects, *_ = _agency()
    root = owner.issue_command_grant(
        grant_id="unbounded", grantor=subjects["director"],
        source_position=positions["joint:director"], target_position=positions["air:lead"],
        scope="platform_control", clock_s=1, valid_until_s=None, delegation_depth=1,
    )
    with pytest.raises(ValueError, match="stale or revoked"):
        owner.delegate_command_grant(
            root, grant_id="before-issue", grantor=subjects["director"],
            delegate_position=positions["naval:screen"], clock_s=0, valid_until_s=None,
        )
    child = owner.delegate_command_grant(
        root, grant_id="unbounded:child", grantor=subjects["director"],
        delegate_position=positions["naval:screen"], clock_s=2, valid_until_s=None,
    )
    assert child.valid_until_s is None
    assert not owner.authorize_command("naval:screen", "air:lead", 1)
    assert owner.authorize_command("naval:screen", "air:lead", 2)
    assert owner.authorize_command("naval:screen", "air:lead", 100)


def test_command_revocation_does_not_remove_siblings_or_independent_grants():
    owner, positions, subjects, *_rest, root, delegated = _delegation_chain()
    sibling = owner.delegate_command_grant(
        root, grant_id="delegation:sibling", grantor=subjects["director"],
        delegate_position=positions["naval:screen"], clock_s=2, valid_until_s=7,
    )
    owner.revoke_command_grant(delegated.grant_id, clock_s=2, reason="one child only")
    assert owner.authorize_command("naval:screen", "air:lead", 2)
    owner.revoke_command_grant(sibling.grant_id, clock_s=3, reason="other child")
    assert not owner.authorize_command("naval:screen", "air:lead", 3)
    owner.revoke_command_grant(root.grant_id, clock_s=3, reason="parent")
    # The fixture's separately issued direct grant survives the entire tree.
    assert owner.authorize_command("joint:director", "air:lead", 3)


def test_command_precedence_is_not_support_or_endpoint_topology():
    graph = _graph()
    back = ScriptedJointAuthorityEdge("air:lead", "joint:director", "commands")
    with pytest.raises(ValueError, match="command precedence"):
        replace(graph, authority_edges=(*graph.authority_edges, back))
    with pytest.raises(ValueError, match="duplicate command"):
        replace(graph, authority_edges=(*graph.authority_edges, graph.authority_edges[0]))
    reciprocal = replace(graph, authority_edges=(*graph.authority_edges, replace(back, relationship="supports")))
    assert not reciprocal.allows_command("air:lead", "joint:director")
    owner, positions, *_ = _agency()
    owner.set_endpoint_available(positions["air:lead"], available=False, clock_s=1)
    assert owner.has_command_authority("joint:director", "air:lead", 1, scope="platform_control")
    assert not owner.authorize_command("joint:director", "air:lead", 1, scope="platform_control")
    assert not owner.has_command_authority("joint:director", "air:lead", 11, scope="platform_control")


def test_same_id_reissue_does_not_relabel_queue_inbox_or_withdrawn_history():
    owner, positions, subjects, *_ = _agency()
    consumer = _consumer(owner)
    child = None
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}})
        _step(consumer, 0)
        held, = consumer.route_intent(_intent(), clock_s=0.1)
        queued, = consumer.route_intent(_intent(), clock_s=0.1, delay_s=0.6)
        _step(consumer, 0.2)
        assert consumer.pending_command_inboxes["air:lead"] == (held,)
        owner.revoke_command_grant("grant:director-air:1", clock_s=0.2, reason="withdraw")

        def issue(receiver):
            receiver.issue_command_grant(
                grant_id="grant:director-air:1", grantor=subjects["director"],
                source_position=positions["joint:director"], target_position=positions["air:lead"],
                scope="platform_control", clock_s=0, valid_until_s=10,
            )

        issue(owner)
        fresh, = consumer.route_intent(_intent(), clock_s=0.2, delay_s=0.5)
        history = consumer.snapshot()
        receiver = JointAgencyOwner.restore_continuation(history.agency_history)
        issue(receiver)
        child = ScriptedJointRuntimeConsumer.from_checkpoint(
            history, graph=_graph(), command_authorizer=None, agency_owner=receiver,
        )
        for runtime in (consumer, child):
            _step(runtime, 0.75)
            assert [row.envelope for row in runtime.command_rejections] == [held, queued]
            assert runtime.pending_command_inboxes == {"air:lead": (fresh,)}
            _step(runtime, 1.0)
            assert not runtime.pending_command_inboxes and not runtime._command_selections
    finally:
        if child is not None:
            child.close()
        consumer.close()


@pytest.mark.parametrize("reverse", [False, True])
def test_competing_sources_are_not_arbitrated_by_arrival_order(reverse):
    owner, positions, subjects, *_ = _agency()
    graph = _graph()
    graph = replace(graph, authority_edges=(*graph.authority_edges,
                    ScriptedJointAuthorityEdge("naval:screen", "air:lead", "commands")))
    owner.issue_command_grant(
        grant_id="second-source", grantor=subjects["naval"], source_position=positions["naval:screen"],
        target_position=positions["air:lead"], scope="platform_control", clock_s=0, valid_until_s=10,
    )
    consumer = _consumer(owner, graph=graph)
    try:
        consumer.reset(context_by_node={"air:lead": {"observation": _observations()["air:lead"]}})
        _step(consumer, 0)
        inputs = [_intent(), replace(_intent(), producer_id="naval:screen")]
        if reverse:
            inputs.reverse()
        messages = tuple(consumer.route_intent(intent, clock_s=0.1)[0] for intent in inputs)
        _step(consumer, 0.2)
        assert consumer.last_delivered_commands == messages
        assert not consumer.pending_command_inboxes
        assert [row.reason for row in consumer.command_rejections] == ["command_source_conflict"] * 2
    finally:
        consumer.close()
