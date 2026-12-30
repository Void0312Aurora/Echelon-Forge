"""Actual accepted-task execution, independent of later command-link delivery."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from types import SimpleNamespace

import pytest

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path

ensure_repo_imports()

from python.simulation import create_scenario_backend  # noqa: E402
from python.simulation.facade_batch import FacadeBatchBackend  # noqa: E402
from python.simulation.joint.air_tasking import AirAgencyTaskRuntime, AirNavigationTask  # noqa: E402
from python.simulation.joint.air_reporting import AirAgencyReportSource  # noqa: E402
from python.tasking_contracts.common.command_link import ScriptedCommandLink  # noqa: E402
from python.tasking_contracts.joint.agency_lifecycle import (  # noqa: E402
    JointAgencyOwner, JointAssignment, JointEndpointRef, JointHostRef,
    JointInformationSourceRef, JointPositionRef, JointSubjectRef,
)
from python.tasking_contracts.joint.coordination import (  # noqa: E402
    SCRIPTED_JOINT_TASK_GRAPH_VERSION, ScriptedJointTaskGraph,
)


def _native_backend():
    return create_scenario_backend(
        backend_id="facade_batch", database_path=resolve_repo_path("examples", "config", "database"),
        scenario_path=resolve_repo_path("scenarios", "air_combat", "air_combat_1v1_headon_sensor_smoke_v1.json"),
        controlled_spawn_indices=(0,),
    )


@pytest.fixture
def native_task(request):
    yield from _navigation_runtime(_native_backend(), getattr(request, "param", 0.0))


def _navigation_runtime(backend, period):
    agency = JointAgencyOwner("native-air")
    positions = {node: JointPositionRef("native-air", node) for node in ("director", "pilot")}
    for node, position in positions.items():
        agency.register_position(position=position, node_id=node, assignment=JointAssignment(
            position, JointSubjectRef("native-air", node, "1"), JointHostRef("native-air", node, "1"),
            JointEndpointRef("native-air", node, "1"), JointInformationSourceRef("native-air", node, "1"), 1,
        ))
    graph = ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "air-navigation", "task_group_id": 1,
        "coordination_mode": "support", "nodes": [dict(
            node_id=node, domain=domain, role_id=role, service_profile=domain, task_group_id=1,
            coordination_mode="support", authority_scope=scope, payload_ref=policy,
        ) for node, domain, role, scope, policy in (
            ("director", "joint", "joint_coordination_director", "task_graph_coordination", "joint.coordination.task_graph_scripted"),
            ("pilot", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"),
        )], "authority_edges": [dict(parent_node_id="director", child_node_id="pilot", relationship="commands")],
    })
    link = ScriptedCommandLink(active_node_ids=("director", "pilot"), command_edges=(("director", "pilot"),))
    runtime = None
    try:
        backend.reset()
        agency.issue_command_grant(
            grant_id="navigation", grantor=agency.snapshot(positions["director"]).assignment.subject,
            source_position=positions["director"], target_position=positions["pilot"], scope="platform_control",
            clock_s=0, valid_until_s=0.1,
        )
        runtime = AirAgencyTaskRuntime(
            backend, agency, task_graph=graph, entity_key_by_node={"pilot": backend.entity_keys[0]},
            position_by_node={"pilot": positions["pilot"]},
            decision_period_s=period,
        )
        yield backend, agency, positions, link, runtime
    finally:
        if runtime is not None:
            runtime.close()
        backend.close()
        agency.close()
        link.close()


def _accept(link, runtime, *, deadline=1.0, ttl=0.01):
    task = AirNavigationTask("hold-course", 80.0, 1400.0, 190.0, deadline)
    sent = link.send(source_node_id="director", target_node_id="pilot", payload=task, clock_s=0, ttl_s=ttl)
    delivered, = link.deliver(clock_s=0)
    assert delivered is sent
    runtime.accept(delivered)
    return delivered


def test_native_prior_task_continues_after_link_endpoint_and_original_grant_loss(native_task):
    backend, agency, positions, link, runtime = native_task
    envelope = _accept(link, runtime)
    before = backend.snapshot().observations[0]
    assignment = agency.snapshot(positions["pilot"]).assignment
    link.set_edge_available("director", "pilot", available=False, clock_s=0)
    agency.set_endpoint_available(positions["pilot"], available=False, clock_s=0)
    agency.set_endpoint_available(positions["director"], available=False, clock_s=0)
    with pytest.raises(ValueError, match="transport"):
        link.send(source_node_id="director", target_node_id="pilot", payload=envelope.payload, clock_s=0)
    # This is native motion and fresh local model decisions, not merely a held
    # output or a transport receipt. Original delivery TTL and grant expire.
    for _ in range(5):
        result = runtime.step()
    after = result.snapshot.observations[0]
    assert after.sim_time > 0.1
    assert (after.x, after.y, after.z) != (before.x, before.y, before.z)
    assert result.tasks["pilot"] is envelope.payload
    assert result.decisions["pilot"].report.action_source == "decided"
    assert result.decisions["pilot"].report.decision_index == 5
    assert agency.snapshot(positions["pilot"]).assignment == assignment
    assert not agency.authorize_command("director", "pilot", after.sim_time, scope="platform_control")
    previous = runtime.accepted_tasks
    with pytest.raises((ValueError, RuntimeError)):
        runtime.accept(replace(envelope, expires_at_s=2))
    assert runtime.accepted_tasks == previous
    runtime.close()
    assert backend.snapshot().observations[0].sim_time == after.sim_time
    assert agency.snapshot(positions["pilot"]).assignment == assignment


def test_relay_delivers_ultimate_command_to_native_task_without_granting_forwarder(native_task):
    backend, agency, positions, _direct, runtime = native_task
    link = ScriptedCommandLink(
        active_node_ids=("director", "relay", "pilot"), command_edges=(("director", "pilot"),),
        transport_edges=(("director", "relay"), ("relay", "pilot")),
        transport_routes={("director", "pilot"): ("director", "relay", "pilot")},
    )
    try:
        task = AirNavigationTask("relayed-navigation", 80, 1400, 190, 1)
        # A forwarder can carry bytes but has neither a graph command edge nor
        # an Agency position/grant for this target. It is not the ultimate issuer.
        unentitled = link.send(source_node_id="relay", target_node_id="pilot", payload=task, clock_s=0)
        assert link.deliver(clock_s=0) == (unentitled,)
        with pytest.raises(ValueError, match="command edge"):
            runtime.accept(unentitled)
        assert runtime.accepted_tasks == {}
        sent = link.send(source_node_id="director", target_node_id="pilot", payload=task, clock_s=0, ttl_s=0.01)
        assert link.deliver(clock_s=0) == (sent,)
        runtime.accept(sent)
        assert runtime.accepted_commands == {"pilot": sent}
        prior = agency.snapshot(positions["pilot"])
        link.set_node_available("relay", available=False, clock_s=0)
        before = backend.snapshot().observations[0]
        result = runtime.step()
        after = result.snapshot.observations[0]
        assert after.sim_time > sent.expires_at_s
        assert (after.x, after.y, after.z) != (before.x, before.y, before.z)
        assert result.tasks["pilot"] is task and agency.snapshot(positions["pilot"]) == prior
    finally:
        link.close()


def test_successor_handoff_requires_new_assignment_grant_runtime_and_task(native_task):
    backend, agency, positions, old_link, old_runtime = native_task
    old_envelope = _accept(old_link, old_runtime, deadline=2.0)
    pilot_position = positions["pilot"]
    successor = JointSubjectRef("native-air", "pilot-successor", "1")
    agency.allow_successor(pilot_position, successor)
    agency.retire_incumbent(
        pilot_position, expected_assignment_revision=1, clock_s=0, reason="handoff",
    )
    before = backend.snapshot().observations[0].sim_time
    with pytest.raises(ValueError, match="target_assignment_changed"):
        old_runtime.step()
    assert backend.snapshot().observations[0].sim_time == before
    assert old_runtime.accepted_tasks["pilot"] is old_envelope.payload

    succession = agency.issue_succession_grant(
        pilot_position, grant_id="pilot-succession", grantor=agency.assignment_for_node("director").subject,
        successor=successor, clock_s=before, valid_until_s=before + 1, reason="explicit handoff",
    )
    agency.accept_succession(
        succession, host=JointHostRef("native-air", "pilot-host-2", "2"),
        endpoint=JointEndpointRef("native-air", "pilot-endpoint-2", "2"),
        information_source=JointInformationSourceRef("native-air", "pilot-source-2", "2"),
        clock_s=before,
    )

    director2 = JointPositionRef("native-air", "successor-director")
    director_subject = JointSubjectRef("native-air", "successor-director", "1")
    agency.register_position(position=director2, node_id="successor-director", assignment=JointAssignment(
        director2, director_subject, JointHostRef("native-air", "director-host-2", "2"),
        JointEndpointRef("native-air", "director-endpoint-2", "2"),
        JointInformationSourceRef("native-air", "director-source-2", "2"), 1,
    ))
    agency.issue_command_grant(
        grant_id="successor-navigation", grantor=director_subject, source_position=director2,
        target_position=pilot_position, scope="platform_control", clock_s=before,
        valid_until_s=before + 1,
    )
    graph = ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "successor-air-navigation",
        "task_group_id": 1, "coordination_mode": "support", "nodes": [dict(
            node_id=node, domain=domain, role_id=role, service_profile=domain, task_group_id=1,
            coordination_mode="support", authority_scope=scope, payload_ref=policy,
        ) for node, domain, role, scope, policy in (
            ("successor-director", "joint", "joint_coordination_director", "task_graph_coordination",
             "joint.coordination.task_graph_scripted"),
            ("pilot", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"),
        )], "authority_edges": [dict(parent_node_id="successor-director", child_node_id="pilot",
                                      relationship="commands")],
    })
    link = ScriptedCommandLink(
        active_node_ids=("successor-director", "pilot"),
        command_edges=(("successor-director", "pilot"),),
        transport_edges=(("successor-director", "pilot"),),
    )
    new_runtime = None
    try:
        new_runtime = AirAgencyTaskRuntime(
            backend, agency, task_graph=graph, entity_key_by_node={"pilot": backend.entity_keys[0]},
            position_by_node={"pilot": pilot_position},
        )
        assert new_runtime.accepted_tasks == {}
        replacement = AirNavigationTask("successor-course", 125, 1600, 205, before + 1)
        sent = link.send(
            source_node_id="successor-director", target_node_id="pilot", payload=replacement,
            clock_s=before,
        )
        delivered, = link.deliver(clock_s=before)
        assert delivered is sent
        new_runtime.accept(delivered)
        assert new_runtime.accepted_tasks["pilot"] is replacement
        assert new_runtime.accepted_tasks["pilot"] is not old_envelope.payload
        result = new_runtime.step()
        assert result.snapshot.observations[0].sim_time > before
    finally:
        if new_runtime is not None:
            new_runtime.close()
        link.close()


def test_native_task_deadline_is_exclusive_and_reconnect_does_not_renew(native_task):
    backend, _agency, _positions, link, runtime = native_task
    _accept(link, runtime, deadline=0.1)
    link.set_edge_available("director", "pilot", available=False, clock_s=0)
    runtime.step()
    runtime.step()
    now = backend.snapshot().observations[0].sim_time
    assert now >= 0.1
    link.set_edge_available("director", "pilot", available=True, clock_s=now)
    with pytest.raises(ValueError, match="task.expired"):
        runtime.step()
    assert backend.snapshot().observations[0].sim_time == now


@pytest.mark.parametrize("change", ["reset", "rehost", "retire", "succession", "cancel", "replace_command", "agency_close", "close"])
def test_native_prior_task_stops_on_owner_or_task_change_before_native_progress(native_task, change):
    import ef_py

    backend, agency, positions, link, runtime = native_task
    _accept(link, runtime)
    position = positions["pilot"]
    if change == "reset":
        backend.reset()
    elif change == "rehost":
        agency.rehost(position, expected_assignment_revision=1,
                      host=JointHostRef("native-air", "new", "2"), endpoint=JointEndpointRef("native-air", "new", "2"), clock_s=0)
    elif change in {"retire", "succession"}:
        successor = JointSubjectRef("native-air", "successor", "1")
        agency.allow_successor(position, successor)
        agency.retire_incumbent(position, expected_assignment_revision=1, clock_s=0, reason="lost")
        if change == "succession":
            grant = agency.issue_succession_grant(
                position, grant_id="replacement", grantor=agency.snapshot(positions["director"]).assignment.subject,
                successor=successor, clock_s=0, valid_until_s=1, reason="selected successor",
            )
            agency.accept_succession(grant, host=JointHostRef("native-air", "new", "2"),
                                    endpoint=JointEndpointRef("native-air", "new", "2"),
                                    information_source=JointInformationSourceRef("native-air", "new", "2"), clock_s=0)
    elif change == "cancel":
        runtime.cancel("pilot")
    elif change == "replace_command":
        backend.submit_mission_commands({backend.entity_keys[0]: ef_py.MissionCommand()})
    elif change == "agency_close":
        agency.close()
    else:
        runtime.close()
    before = backend.snapshot().observations[0].sim_time
    with pytest.raises((ValueError, RuntimeError)):
        runtime.step()
    assert backend.snapshot().observations[0].sim_time == before


@pytest.mark.parametrize("failure", ["missing_grant", "wrong_scope", "expired_task", "wrong_payload", "not_due", "expired_delivery", "future_issue"])
def test_rejected_new_task_does_not_replace_previously_accepted_task(native_task, failure):
    backend, agency, _positions, link, runtime = native_task
    accepted = _accept(link, runtime)
    candidate = replace(accepted, sequence=2, payload=AirNavigationTask("new", 0, 1500, 200, 1))
    if failure in {"missing_grant", "wrong_scope"}:
        agency.revoke_command_grant("navigation", clock_s=0, reason="revoked")
        if failure == "wrong_scope":
            agency.issue_command_grant(
                grant_id="unrelated", grantor=agency.assignment_for_node("director").subject,
                source_position=agency.assignment_for_node("director").position,
                target_position=agency.assignment_for_node("pilot").position,
                scope="information", clock_s=0, valid_until_s=1,
            )
    elif failure == "expired_task":
        runtime.step()
        candidate = replace(candidate, payload=replace(candidate.payload, valid_until_s=0.01), expires_at_s=1)
    elif failure == "wrong_payload":
        candidate = replace(candidate, payload=b"navigation")
    elif failure == "not_due":
        candidate = replace(candidate, deliver_at_s=0.5)
    elif failure == "future_issue":
        candidate = replace(candidate, issued_clock_s=0.5)
    else:
        candidate = replace(candidate, expires_at_s=0)
    before = backend.snapshot().observations[0].sim_time
    with pytest.raises((ValueError, RuntimeError, TypeError)):
        runtime.accept(candidate)
    assert runtime.accepted_tasks["pilot"] is accepted.payload
    assert backend.snapshot().observations[0].sim_time == before
    runtime.step()  # prior task does not depend on the old grant's continued life


def test_native_replacement_task_changes_navigation_without_sharing_task_mutability(native_task):
    backend, _agency, _positions, link, runtime = native_task
    original = _accept(link, runtime)
    replacement = AirNavigationTask("new-course", 130, 1700, 210, 2)
    link.send(source_node_id="director", target_node_id="pilot", payload=replacement, clock_s=0)
    delivered, = link.deliver(clock_s=0)
    runtime.accept(delivered)
    assert runtime.accepted_tasks["pilot"] is replacement
    assert original.payload.heading_deg == 80
    core = backend.read_command_chain()["mission_commands"][0].shared_core
    assert (core.cmd_heading_deg, core.cmd_altitude_m, core.cmd_speed_mps) == (130, 1700, 210)
    assert runtime.step().tasks["pilot"] is replacement


def test_incomplete_local_policy_step_is_terminal_without_native_progress(native_task, monkeypatch):
    backend, _agency, _positions, link, runtime = native_task
    _accept(link, runtime)

    def failed_step(**_kwargs):
        raise RuntimeError("injected local Policy failure")

    monkeypatch.setattr(runtime._agents["pilot"], "step", failed_step)
    with pytest.raises(RuntimeError, match="injected local Policy failure"):
        runtime.step()
    assert backend.snapshot().observations[0].sim_time == 0
    with pytest.raises(RuntimeError, match="closed_or_incomplete"):
        runtime.step()


def test_accepted_task_and_step_mappings_are_immutable(native_task):
    _backend, _agency, _positions, link, runtime = native_task
    envelope = _accept(link, runtime)
    with pytest.raises(FrozenInstanceError):
        envelope.payload.speed_mps = 0
    with pytest.raises(TypeError):
        runtime.accepted_tasks["pilot"] = envelope.payload
    result = runtime.step()
    with pytest.raises(TypeError):
        result.tasks["pilot"] = envelope.payload


def test_navigation_publisher_requires_the_executors_actual_agency_and_node(native_task):
    backend, agency, positions, link, runtime = native_task
    key = backend.entity_keys[0]
    other = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    try:
        assert other.snapshot(positions["pilot"]) == agency.snapshot(positions["pilot"])
        for owner, node in ((other, "pilot"), (agency, "director")):
            with pytest.raises(ValueError, match="report_source_selection_mismatch"):
                AirAgencyReportSource(runtime, owner, source_position=positions[node], entity_key=key)
        publisher = AirAgencyReportSource(runtime, agency, source_position=positions["pilot"], entity_key=key)
        _accept(link, runtime)
        now = runtime.step().snapshot.observations[0].sim_time
        report = publisher.emit(report_id="first", clock_s=now, classification="public", confidence=1)
        assert report.source_position == positions["pilot"] and report.payload["task_id"] == "hold-course"
    finally:
        other.close()


def test_accepted_navigation_reports_only_actual_completed_task_execution(native_task):
    backend, agency, positions, link, runtime = native_task
    key = backend.entity_keys[0]
    source = AirAgencyReportSource(runtime, agency, source_position=positions["pilot"], entity_key=key)
    _accept(link, runtime)
    with pytest.raises(ValueError, match="no_completed_step"):
        source.emit(report_id="not-executed", clock_s=0, classification="public", confidence=1)
    step = runtime.step()
    now = step.snapshot.observations[0].sim_time
    report = source.emit(report_id="navigation", clock_s=now, classification="public", confidence=1)
    exact = step.execution_reports[key]
    assert runtime.execution_reports[key] is exact
    assert exact.task_id == report.payload["task_id"] == "hold-course"
    assert exact.step_index == report.payload["step_index"] == 1
    assert report.provenance == ("python.simulation.joint.air_tasking", "facade_batch.completed_step")
    assert report.payload["position_m"] == tuple(getattr(step.snapshot.observations[0], axis) for axis in ("x", "y", "z"))
    assert report.payload["position_m"] != report.payload["prior_position_m"]
    with pytest.raises(TypeError):
        step.execution_reports[key] = exact
    with pytest.raises(FrozenInstanceError):
        exact.task_id = "other"
    with pytest.raises(ValueError, match="no_completed_step"):
        AirAgencyReportSource(runtime, agency, source_position=positions["pilot"], entity_key=key).emit(
            report_id="cannot-relabel", clock_s=now, classification="public", confidence=1)
    runtime.step()
    assert report.payload["step_index"] == 1
    assert runtime.execution_reports[key].step_index == 2
    runtime.close()
    assert runtime.execution_reports == {}
    with pytest.raises(RuntimeError, match="closed_or_incomplete"):
        source.emit(report_id="closed", clock_s=0.1, classification="public", confidence=1)


@pytest.mark.parametrize("failure", ["step", "no_advance", "roster", "cardinality", "wrong_entity", "nan"])
def test_incomplete_navigation_step_clears_report_and_fences_emission(native_task, monkeypatch, failure):
    backend, agency, positions, link, runtime = native_task
    key = backend.entity_keys[0]
    source = AirAgencyReportSource(runtime, agency, source_position=positions["pilot"], entity_key=key)
    _accept(link, runtime)
    historical = runtime.step().execution_reports[key]
    original = backend.step

    def broken(actions):
        if failure == "step":
            raise RuntimeError("injected native failure")
        if failure == "no_advance":
            return runtime.current_snapshot
        snapshot = original(actions)
        if failure == "roster":
            return replace(snapshot, entity_keys=((0, key[1] + 1),))
        if failure == "cardinality":
            return replace(snapshot, observations=())
        row = snapshot.observations[0]
        invalid = SimpleNamespace(**{field: getattr(row, field) for field in ("id", "sim_time", "x", "y", "z")})
        if failure == "wrong_entity":
            invalid.id += 1
        else:
            invalid.z = float("nan")
        return replace(snapshot, observations=(invalid,))

    monkeypatch.setattr(backend, "step", broken)
    with pytest.raises(RuntimeError):
        runtime.step()
    assert historical.step_index == 1
    assert runtime.execution_reports == {}
    with pytest.raises(RuntimeError, match="closed_or_incomplete"):
        source.emit(report_id="incomplete", clock_s=0.1, classification="public", confidence=1)
    with pytest.raises(RuntimeError, match="closed_or_incomplete"):
        runtime.step()


@pytest.mark.parametrize("field,value", [("speed_mps", 0), ("altitude_m", -1), ("heading_deg", float("nan")),
                                        ("valid_until_s", float("inf")), ("task_id", " "), ("speed_mps", True)])
def test_navigation_ingress_rejects_malformed_values(field, value):
    task = AirNavigationTask("hold", 0, 1000, 150, 1)
    with pytest.raises(ValueError):
        replace(task, **{field: value})


@pytest.mark.parametrize("health", [0, -1, float("nan"), float("inf"), True])
@pytest.mark.parametrize("operation", ["accept", "step", "report"])
def test_native_health_gate_precedes_task_replacement_decision_and_report(native_task, monkeypatch, health, operation):
    # Adapter-only malformed/lost input cases; real native deletion has its
    # separate maintained launch/effects composition in test_joint_host_link.
    backend, agency, positions, link, runtime = native_task
    source = AirAgencyReportSource(runtime, agency, source_position=positions["pilot"], entity_key=backend.entity_keys[0])
    envelope = _accept(link, runtime)
    runtime.step()
    snapshot = backend.snapshot()
    row = snapshot.observations[0]
    invalid = SimpleNamespace(**{field: getattr(row, field) for field in ("id", "sim_time", "x", "y", "z")}, health=health)
    monkeypatch.setattr(backend, "snapshot", lambda: replace(snapshot, observations=(invalid,)))
    before = runtime._agents["pilot"]._decision_index
    with pytest.raises(ValueError, match="native_host_lost|invalid_native_host_health"):
        if operation == "accept":
            runtime.accept(replace(envelope, expires_at_s=1))
        elif operation == "step":
            runtime.step()
        else:
            source.emit(report_id="lost", clock_s=0.05, classification="public", confidence=1)
    assert runtime.accepted_tasks["pilot"] is envelope.payload
    assert runtime._agents["pilot"]._decision_index == before
    assert backend.facade.native_snapshot_facts(0).step == 1


def test_host_lost_during_native_step_is_terminal_without_completed_report(native_task, monkeypatch):
    backend, agency, positions, link, runtime = native_task
    _accept(link, runtime)
    step = backend.step

    def lost(actions):
        snapshot = step(actions)
        row = snapshot.observations[0]
        invalid = SimpleNamespace(**{field: getattr(row, field) for field in ("id", "sim_time", "x", "y", "z")}, health=0)
        return replace(snapshot, observations=(invalid,))

    monkeypatch.setattr(backend, "step", lost)
    with pytest.raises(ValueError, match="native_host_lost"):
        runtime.step()
    assert runtime.execution_reports == {} and backend.facade.native_snapshot_facts(0).step == 1
    with pytest.raises(RuntimeError, match="closed_or_incomplete"):
        runtime.step()


@pytest.mark.parametrize("replay", ["same", "changed_payload", "lower", "bool", "float", "zero"])
def test_navigation_replay_is_rejected_before_native_submission(native_task, monkeypatch, replay):
    backend, _agency, _positions, link, runtime = native_task
    accepted = _accept(link, runtime)
    candidate = replace(accepted, sequence=2)
    runtime.accept(candidate)
    runtime.step()
    before = backend.facade.native_snapshot_facts(0)
    reports = runtime.execution_reports
    if replay == "same":
        replayed = candidate
    elif replay == "changed_payload":
        replayed = replace(candidate, payload=AirNavigationTask("not-new", 180, 1600, 200, 2))
    else:
        sequence = {"lower": 1, "bool": True, "float": 3.0, "zero": 0}[replay]
        replayed = replace(candidate, sequence=sequence)
    # Extend delivery validity only; task lifetime, ordering and rights are
    # separate gates. No replay may create another pending native command.
    replayed = replace(replayed, expires_at_s=1)

    def unexpected(_commands):
        pytest.fail("replayed navigation reached native submission")

    monkeypatch.setattr(backend, "submit_mission_commands", unexpected)
    with pytest.raises(ValueError, match="duplicate_or_out_of_order|positive_sequence"):
        runtime.accept(replayed)
    assert runtime.accepted_tasks["pilot"] is accepted.payload
    assert runtime.execution_reports is reports
    assert backend.facade.native_snapshot_facts(0).state_digest == before.state_digest
    assert backend.facade.native_snapshot_facts(0).step == before.step


def test_actual_delayed_backlog_cannot_replace_newer_accepted_navigation(native_task):
    backend, _agency, _positions, link, runtime = native_task
    _accept(link, runtime)
    delayed = AirNavigationTask("old-delayed", 15, 1400, 190, 2)
    newer = AirNavigationTask("newer", 120, 1500, 200, 2)
    old = link.send(source_node_id="director", target_node_id="pilot", payload=delayed,
                    clock_s=0, delay_s=0.05)
    new = link.send(source_node_id="director", target_node_id="pilot", payload=newer, clock_s=0)
    delivered, = link.deliver(clock_s=0)
    assert delivered is new and old.sequence < new.sequence
    runtime.accept(delivered)
    runtime.step()
    now = backend.snapshot().observations[0].sim_time
    backlog, = link.deliver(clock_s=now)
    assert backlog is old
    before = backend.facade.native_snapshot_facts(0)
    with pytest.raises(ValueError, match="duplicate_or_out_of_order"):
        runtime.accept(backlog)
    assert runtime.accepted_tasks["pilot"] is newer
    assert backend.facade.native_snapshot_facts(0).state_digest == before.state_digest
    assert runtime.step().tasks["pilot"] is newer


def test_rejected_candidate_does_not_consume_sequence_and_cancel_does_not_replay(native_task, monkeypatch):
    backend, agency, _positions, link, runtime = native_task
    original = _accept(link, runtime)
    candidate = replace(original, sequence=2, payload=AirNavigationTask("candidate", 90, 1400, 190, 2))
    submit = backend.submit_mission_commands

    def fail_before_publication(_commands):
        raise RuntimeError("injected prepublication rejection")

    monkeypatch.setattr(backend, "submit_mission_commands", fail_before_publication)
    with pytest.raises(RuntimeError, match="injected prepublication"):
        runtime.accept(candidate)
    assert runtime.accepted_tasks["pilot"] is original.payload
    monkeypatch.setattr(backend, "submit_mission_commands", submit)
    runtime.accept(candidate)  # explicit corrected retry of unaccepted sequence
    assert runtime.accepted_tasks["pilot"] is candidate.payload
    runtime.cancel("pilot")
    with pytest.raises(ValueError, match="duplicate_or_out_of_order"):
        runtime.accept(candidate)
    assert runtime.accepted_tasks == {}
    # Cancellation retains ordering history; it neither grants rights nor
    # prevents a new currently entitled order from the continuing sender.
    agency.revoke_command_grant("navigation", clock_s=0, reason="no replacement rights")
    newer = replace(candidate, sequence=3)
    with pytest.raises(ValueError, match="Agency command scope rejected"):
        runtime.accept(newer)
    assert runtime.accepted_tasks == {}


def test_navigation_order_rejects_regressing_issue_clock_even_with_new_sequence(native_task):
    backend, _agency, _positions, link, runtime = native_task
    original = _accept(link, runtime)
    runtime.step()
    now = backend.snapshot().observations[0].sim_time
    current = replace(original, sequence=2, issued_clock_s=now, deliver_at_s=now, expires_at_s=1)
    runtime.accept(current)
    with pytest.raises(ValueError, match="duplicate_or_out_of_order"):
        runtime.accept(replace(current, sequence=3, issued_clock_s=0))
    assert runtime.accepted_tasks["pilot"] is original.payload


@pytest.fixture
def competing_task(native_task):
    backend, agency, positions, link, runtime = native_task
    accepted = _accept(link, runtime)
    source = JointPositionRef("native-air", "other-director")
    subject = JointSubjectRef("native-air", "other-director", "1")
    agency.register_position(position=source, node_id="other-director", assignment=JointAssignment(
        source, subject, JointHostRef("native-air", "other-director", "1"),
        JointEndpointRef("native-air", "other-director", "1"),
        JointInformationSourceRef("native-air", "other-director", "1"), 1,
    ))
    graph = runtime._router.task_graph
    template = next(node for node in graph.nodes if node.node_id == "director")
    graph = replace(graph, nodes=graph.nodes + (replace(template, node_id="other-director", domain="air"),),
                    authority_edges=graph.authority_edges + (
                        replace(graph.authority_edges[0], parent_node_id="other-director"),))
    # Select the expanded static graph explicitly in a fresh adapter, not by
    # editing a live router. Independent streams need independent high-water marks.
    runtime.close()
    receiver = AirAgencyTaskRuntime(backend, agency, task_graph=graph,
                                   entity_key_by_node={"pilot": backend.entity_keys[0]},
                                   position_by_node={"pilot": positions["pilot"]})
    other_link = ScriptedCommandLink(active_node_ids=("other-director", "pilot"),
                                    command_edges=(("other-director", "pilot"),))
    try:
        sent = other_link.send(source_node_id="other-director", target_node_id="pilot",
                               payload=AirNavigationTask("other-edge", 110, 1500, 200, 2),
                               clock_s=0, ttl_s=1)
        other, = other_link.deliver(clock_s=0)
        assert other is sent
        receiver.accept(replace(accepted, sequence=50))
        yield backend, agency, positions, receiver, other, source, subject
    finally:
        receiver.close()
        other_link.close()


def _grant_competing_task(agency, positions, source, subject):
    agency.issue_command_grant(
        grant_id="other-navigation", grantor=subject, source_position=source,
        target_position=positions["pilot"], scope="platform_control", clock_s=0, valid_until_s=1,
    )


def test_navigation_order_is_edge_local_without_conferring_new_sender_rights(competing_task, monkeypatch):
    backend, agency, positions, receiver, other, source, subject = competing_task
    selected = receiver.accepted_commands["pilot"]
    submissions = []
    submit = backend.submit_mission_commands

    def observe(commands):
        submissions.append(commands)
        return submit(commands)

    monkeypatch.setattr(backend, "submit_mission_commands", observe)
    with pytest.raises(ValueError, match="competing_source_requires_explicit_replacement"):
        receiver.accept(other)
    with pytest.raises(ValueError, match="Agency command scope rejected"):
        receiver.accept(other, replace_command=selected)
    _grant_competing_task(agency, positions, source, subject)
    before = backend.facade.native_snapshot_facts(0)
    with pytest.raises(ValueError, match="competing_source_requires_explicit_replacement"):
        receiver.accept(other)
    # A detached equal envelope is historical data, not this receiver's
    # exact compare-and-replace selection. Neither rejection submits native.
    with pytest.raises(ValueError, match="replacement_selection_changed"):
        receiver.accept(other, replace_command=replace(selected))
    assert receiver.accepted_commands["pilot"] is selected
    assert backend.facade.native_snapshot_facts(0).state_digest == before.state_digest
    assert submissions == []
    receiver.accept(other, replace_command=selected)
    assert receiver.accepted_tasks["pilot"] is other.payload
    assert receiver.accepted_commands["pilot"] is other
    assert len(submissions) == 1
    with pytest.raises(TypeError):
        receiver.accepted_commands["pilot"] = selected
    # Old sender has no implicit priority either, even with its higher
    # edge-local sequence. The explicit current selection remains necessary.
    with pytest.raises(ValueError, match="competing_source_requires_explicit_replacement"):
        receiver.accept(replace(selected, sequence=51))
    with pytest.raises(ValueError, match="replacement_selection_changed"):
        receiver.accept(replace(selected, sequence=51), replace_command=selected)
    assert backend.snapshot().observations[0].sim_time == 0
    assert receiver.step().tasks["pilot"] is other.payload


def test_competing_replacement_selection_survives_execution_handoff_without_restoring_grants(competing_task):
    backend, agency, positions, source, other, director, subject = competing_task
    _grant_competing_task(agency, positions, director, subject)
    old = source.accepted_commands["pilot"]
    source.accept(other, replace_command=old)
    source.step()
    now = backend.snapshot().observations[0].sim_time
    child = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    receiver = None
    try:
        receiver = _handoff(source, child, positions)
        assert receiver.accepted_commands["pilot"] is other and source.accepted_commands == {}
        candidate = replace(old, sequence=51, deliver_at_s=now, expires_at_s=1)
        with pytest.raises(ValueError, match="competing_source_requires_explicit_replacement"):
            receiver.accept(candidate)
        with pytest.raises(ValueError, match="Agency command scope rejected"):
            receiver.accept(candidate, replace_command=other)
        child.issue_command_grant(
            grant_id="fresh-navigation", grantor=child.assignment_for_node("director").subject,
            source_position=positions["director"], target_position=positions["pilot"],
            scope="platform_control", clock_s=now, valid_until_s=1,
        )
        receiver.accept(candidate, replace_command=other)
        assert receiver.step().tasks["pilot"] is candidate.payload
    finally:
        if receiver is not None:
            receiver.close()
        child.close()


@pytest.mark.parametrize("release", ["expired", "cancelled"])
def test_competing_source_may_accept_new_task_after_prior_lifetime_ends(competing_task, release):
    backend, agency, positions, receiver, other, source, subject = competing_task
    _grant_competing_task(agency, positions, source, subject)
    old = receiver.accepted_commands["pilot"]
    if release == "cancelled":
        receiver.cancel("pilot")
        assert receiver.accepted_commands == {}
    else:
        old = replace(old, payload=replace(old.payload, valid_until_s=0.05), sequence=51)
        receiver.accept(old)
        receiver.step()
        assert backend.snapshot().observations[0].sim_time >= old.payload.valid_until_s
        with pytest.raises(ValueError, match="task.expired"):
            receiver.step()
    now = backend.snapshot().observations[0].sim_time
    other = replace(other, deliver_at_s=now, expires_at_s=1)
    receiver.accept(other)
    assert receiver.accepted_commands["pilot"] is other
    assert receiver.step().tasks["pilot"] is other.payload
    with pytest.raises(ValueError, match="duplicate_or_out_of_order"):
        receiver.accept(old, replace_command=other)


@pytest.mark.parametrize("failure", ["native", "revoked"])
def test_explicit_replacement_failure_retains_acceptance_and_allows_corrected_retry(competing_task, monkeypatch, failure):
    backend, agency, positions, receiver, other, source, subject = competing_task
    _grant_competing_task(agency, positions, source, subject)
    selected = receiver.accepted_commands["pilot"]
    facts, commands = _facts(backend), receiver.accepted_commands
    submit = backend.submit_mission_commands
    if failure == "native":
        def fail(_commands):
            raise RuntimeError("injected prepublication rejection")
        monkeypatch.setattr(backend, "submit_mission_commands", fail)
    else:
        agency.revoke_command_grant("other-navigation", clock_s=0, reason="withdraw incoming authority")
    with pytest.raises((ValueError, RuntimeError), match="prepublication|Agency command scope rejected"):
        receiver.accept(other, replace_command=selected)
    assert receiver.accepted_commands == commands and receiver.accepted_commands["pilot"] is selected
    assert receiver.accepted_tasks["pilot"] is selected.payload and _facts(backend) == facts
    if failure == "native":
        monkeypatch.setattr(backend, "submit_mission_commands", submit)
    else:
        _grant_competing_task(agency, positions, source, subject)
    receiver.accept(other, replace_command=selected)
    assert receiver.step().tasks["pilot"] is other.payload
