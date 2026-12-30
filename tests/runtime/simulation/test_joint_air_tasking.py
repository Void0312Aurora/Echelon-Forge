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
from python.simulation.joint.air_task_replay import AirTaskReplayCheckpoint  # noqa: E402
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


def _handoff(runtime, agency, positions, **overrides):
    options = dict(task_graph=runtime._router.task_graph,
                   entity_key_by_node=dict(runtime._keys),
                   position_by_node={"pilot": positions["pilot"]},
                   authorize_continuation=lambda _tasks, _clock: True)
    options.update(overrides)
    return runtime.handoff(agency, **options)


def _facts(backend):
    facts = backend.facade.native_snapshot_facts(0)
    return tuple(getattr(facts, name) for name in (
        "step", "state_digest", "event_cursor", "rng_digest", "terminated", "episode_seed"))


@pytest.mark.parametrize("native_task", [0.2], indirect=True)
def test_published_navigation_actions_are_detached_across_handoff(native_task):
    import numpy as np

    backend, agency, positions, link, source = native_task
    accepted = _accept(link, source, deadline=2.0)
    first = source.step().decisions["pilot"]
    assert first.report.action_source == "decided"
    expected = first.action.tobytes()
    before = _facts(backend)
    first.action[0] = 0.5 if first.action[0] != 0.5 else -0.5
    assert first.action.tobytes() != expected
    assert _facts(backend) == before
    held = source.step().decisions["pilot"]
    assert held.report.action_source == "held"
    assert held.report.observation_version != first.report.observation_version
    assert held.report.decision_observation_version == first.report.observation_version
    assert held.report.decision_clock_s == first.report.clock_s < held.report.clock_s
    assert held.action.tobytes() == expected
    assert not np.shares_memory(first.action, held.action)
    assert not np.shares_memory(held.action, source._agents["pilot"]._last_action)
    held.action[1] = 0.5 if held.action[1] != 0.5 else -0.5
    destination = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    receiver = None
    try:
        receiver = _handoff(source, destination, positions)
        assert receiver.accepted_commands["pilot"] is accepted
        assert receiver.accepted_tasks["pilot"].valid_until_s == 2.0
        key = backend.entity_keys[0]
        publisher = AirAgencyReportSource(receiver, destination, source_position=positions["pilot"], entity_key=key)
        completed = receiver.step()
        resumed = completed.decisions["pilot"]
        execution = completed.execution_reports[key]
        emitted = publisher.emit(report_id="handoff:held", clock_s=execution.observation_clock_s,
                                 classification="public", confidence=1)
        assert emitted.payload["decision_observation_version"] == first.report.observation_version
        assert emitted.payload["observation_version"] == resumed.report.observation_version
        assert emitted.payload["decision_clock_s"] == first.report.clock_s
        assert first.report.clock_s < held.report.clock_s < execution.prior_clock_s < emitted.observation_clock_s
        assert resumed.report.action_source == "held"
        assert resumed.report.decision_index == first.report.decision_index
        assert resumed.action.tobytes() == expected
        resumed.action.fill(0.125)
        next_poll = receiver.step().decisions["pilot"]
        assert next_poll.report.action_source == "held"
        assert next_poll.action.tobytes() == expected
        assert not np.shares_memory(next_poll.action, receiver._agents["pilot"]._last_action)
    finally:
        if receiver is not None:
            receiver.close()
        destination.close()


@pytest.mark.parametrize("native_task", [0.0, 0.2], indirect=True)
def test_accepted_task_handoff_preserves_future_native_and_private_state(native_task):
    import numpy as np

    backend, agency, positions, link, source = native_task
    accepted = _accept(link, source, deadline=2.0)
    for _ in range(2):
        source.step()
    old_agent = source._agents["pilot"]
    scheduler = old_agent._capture_continuation_state()
    controller = old_agent.model.snapshot()._state
    old_action = old_agent._last_action
    held = old_action.copy()
    before = _facts(backend)
    restored_agency = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    receiver = None
    try:
        receiver = _handoff(source, restored_agency, positions)
        assert source._closed and source._report_epoch is None
        assert source.accepted_tasks == {} and source.execution_reports == {}
        assert receiver.backend is backend and _facts(backend) == before
        new_agent = receiver._agents["pilot"]
        assert new_agent is not old_agent and new_agent.model is not old_agent.model
        assert new_agent._capture_continuation_state() == scheduler
        assert new_agent.model.snapshot()._state == controller
        np.testing.assert_array_equal(new_agent._last_action, held)
        assert not np.shares_memory(new_agent._last_action, old_action)
        assert receiver._accepted_order == {("director", "pilot"): (0, accepted.sequence)}
        assert receiver.accepted_commands["pilot"] is accepted
        assert source.accepted_commands == {}
        with pytest.raises(RuntimeError, match="closed_or_incomplete"):
            source.step()
        # No old command grant is restored; accepted local work does not need it.
        assert not restored_agency.authorize_command("director", "pilot", 0.1, scope="platform_control")
        with pytest.raises(ValueError, match="duplicate_or_out_of_order"):
            receiver.accept(replace(accepted, expires_at_s=2))
        with pytest.raises(ValueError, match="Agency command scope rejected"):
            receiver.accept(replace(accepted, sequence=2, expires_at_s=2))
        for _ in range(4):
            result = receiver.step()
        assert result.decisions["pilot"].report.decision_index > scheduler.decision_index
        assert receiver.accepted_tasks["pilot"] is accepted.payload
        assert backend.snapshot().observations[0].sim_time > 0.1
    finally:
        if receiver is not None:
            receiver.close()
        restored_agency.close()


@pytest.mark.parametrize("native_task", [0.2], indirect=True)
def test_execution_handoff_native_future_matches_uninterrupted_run(native_task):
    backend, agency, positions, link, source = native_task
    _accept(link, source, deadline=2)
    for _ in range(3):
        source.step()
    # A fresh replay of the actual provider is the comparison, not captured
    # expected numbers or a second implementation of the control law.
    expected = []
    for _ in range(8):
        result = source.step()
        expected.append((_facts(backend), result.decisions["pilot"].action.tobytes(),
                         result.decisions["pilot"].report))
    graph = source._router.task_graph
    source.close()
    # Native completed-step sequence is monotonic across reset. Compare two
    # genuinely fresh native owners, not a rewound clock with a later cursor.
    replay_backend = _native_backend()
    replay_backend.reset()
    replay = AirAgencyTaskRuntime(
        replay_backend, agency, task_graph=graph, entity_key_by_node={"pilot": replay_backend.entity_keys[0]},
        position_by_node={"pilot": positions["pilot"]}, decision_period_s=0.2,
    )
    child_agency = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    receiver = None
    try:
        replay_link = ScriptedCommandLink(active_node_ids=("director", "pilot"),
                                          command_edges=(("director", "pilot"),))
        try:
            _accept(replay_link, replay, deadline=2)
        finally:
            replay_link.close()
        for _ in range(3):
            replay.step()
        receiver = _handoff(replay, child_agency, positions)
        for facts, action, report in expected:
            actual = receiver.step().decisions["pilot"]
            assert (_facts(replay_backend), actual.action.tobytes(), actual.report) == (facts, action, report)
    finally:
        replay.close()
        if receiver is not None:
            receiver.close()
        child_agency.close()
        replay_backend.close()


def test_disconnected_handoff_keeps_deadline_and_needs_fresh_command_rights_after_recovery(native_task):
    backend, agency, positions, link, source = native_task
    accepted = _accept(link, source, deadline=0.2)
    source.step()
    for position in positions.values():
        agency.set_endpoint_available(position, available=False, clock_s=0.05)
    child_agency = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    receiver = None
    try:
        receiver = _handoff(source, child_agency, positions)
        receiver.step()
        for position in positions.values():
            child_agency.set_endpoint_available(position, available=True, clock_s=0.1)
        replacement = replace(accepted, sequence=2, expires_at_s=1,
                              payload=AirNavigationTask("recovery", 90, 1500, 200, 2))
        with pytest.raises(ValueError, match="Agency command scope rejected"):
            receiver.accept(replacement)
        receiver.step()
        receiver.step()
        before = _facts(backend)
        with pytest.raises(ValueError, match="task.expired"):
            receiver.step()
        assert _facts(backend) == before
        child_agency.issue_command_grant(
            grant_id="fresh", grantor=child_agency.assignment_for_node("director").subject,
            source_position=positions["director"], target_position=positions["pilot"],
            scope="platform_control", clock_s=0.2, valid_until_s=2,
        )
        receiver.accept(replacement)
        assert receiver.step().tasks["pilot"].task_id == "recovery"
    finally:
        if receiver is not None:
            receiver.close()
        child_agency.close()


@pytest.mark.parametrize("failure", ["deny", "raise", "same_owner", "selection", "rehost",
                                      "custom_model", "custom_runtime", "order", "acceptance", "expired", "cancel"])
def test_failed_task_handoff_preserves_original_executor(native_task, failure):
    backend, agency, positions, link, source = native_task
    _accept(link, source, deadline=0.05 if failure == "expired" else 2)
    source.step()
    candidate = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    args = {}
    if failure == "deny":
        args["authorize_continuation"] = lambda *_: False
    elif failure == "raise":
        def fail(*_):
            raise RuntimeError("admission failed")
        args["authorize_continuation"] = fail
    elif failure == "selection":
        args["entity_key_by_node"] = {"pilot": (0, backend.entity_keys[0][1] + 1)}
    elif failure == "rehost":
        candidate.rehost(positions["pilot"], expected_assignment_revision=1,
                         host=JointHostRef("native-air", "new", "2"),
                         endpoint=JointEndpointRef("native-air", "new", "2"), clock_s=0.05)
    elif failure == "custom_model":
        source._agents["pilot"].model.custom_state = 1
    elif failure == "custom_runtime":
        source.custom_state = 1
    elif failure == "order":
        source._accepted_order[("director", "pilot")] = (0, True)
    elif failure == "acceptance":
        source._accepted_commands["pilot"] = replace(source._accepted_commands["pilot"], sequence=99)
    elif failure == "cancel":
        source.cancel("pilot")
    before, tasks, reports = _facts(backend), source.accepted_tasks, source.execution_reports
    try:
        with pytest.raises((ValueError, RuntimeError, TypeError)):
            _handoff(source, agency if failure == "same_owner" else candidate, positions, **args)
        assert not source._closed and not source._operation_active
        assert _facts(backend) == before and source.accepted_tasks == tasks
        assert source.execution_reports is reports
        if failure not in {"expired", "cancel"}:
            assert source.step().snapshot.observations[0].sim_time > 0.05
    finally:
        candidate.close()


@pytest.mark.parametrize("changed", ["native", "private", "assignment"])
def test_handoff_rechecks_native_and_private_owners_after_admission_and_cleans_prepared_models(native_task, monkeypatch, changed):
    from python.tasking_contracts.air.execution import AirScriptedExecutionModel

    backend, agency, positions, link, source = native_task
    _accept(link, source, deadline=2)
    source.step()
    child = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    retired = []
    close = AirScriptedExecutionModel.close

    def observe_close(model):
        retired.append(model)
        close(model)

    monkeypatch.setattr(AirScriptedExecutionModel, "close", observe_close)

    def reenter(_tasks, _clock):
        with pytest.raises(RuntimeError, match="operation_in_progress"):
            source.step()
        with pytest.raises(RuntimeError, match="operation_in_progress"):
            source.cancel("pilot")
        with pytest.raises(RuntimeError, match="operation_in_progress"):
            _handoff(source, child, positions)
        with pytest.raises(RuntimeError, match="operation_in_progress"):
            source.close()
        # An external direct owner mutation is not rolled back. It must prevent
        # publication even when it leaves the task's checked scalar fields equal.
        if changed == "native":
            backend.facade.step_batch()
        elif changed == "private":
            source._agents["pilot"].model.stable_ctrl._alt_int += 0.1
        else:
            child.rehost(positions["pilot"], expected_assignment_revision=1,
                         host=JointHostRef("native-air", "new", "2"),
                         endpoint=JointEndpointRef("native-air", "new", "2"), clock_s=0.05)
        return True

    try:
        with pytest.raises((ValueError, RuntimeError), match="changed_during_preparation|organization mismatch"):
            _handoff(source, child, positions, authorize_continuation=reenter)
        assert not source._closed and source._agents["pilot"].model not in retired
        assert len(retired) == 1 and retired[0]._closed
    finally:
        child.close()


def test_task_handoff_retires_report_source_and_requires_new_completed_step(native_task):
    backend, agency, positions, link, source = native_task
    _accept(link, source, deadline=2)
    reports = AirAgencyReportSource(source, agency, source_position=positions["pilot"],
                                   entity_key=backend.entity_keys[0])
    source.step()
    now = backend.snapshot().observations[0].sim_time
    historical = reports.emit(report_id="before", clock_s=now, classification="public", confidence=1)
    child = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    receiver = None
    try:
        receiver = _handoff(source, child, positions)
        with pytest.raises(RuntimeError, match="closed_or_incomplete"):
            reports.emit(report_id="stale", clock_s=now, classification="public", confidence=1)
        fresh = AirAgencyReportSource(receiver, child, source_position=positions["pilot"],
                                     entity_key=backend.entity_keys[0])
        with pytest.raises(ValueError, match="no_completed_step"):
            fresh.emit(report_id="not-new", clock_s=now, classification="public", confidence=1)
        receiver.step()
        now = backend.snapshot().observations[0].sim_time
        after = fresh.emit(report_id="after", clock_s=now, classification="public", confidence=1)
        assert after.payload["step_index"] == historical.payload["step_index"] + 1
        assert historical.payload["step_index"] == 1
    finally:
        if receiver is not None:
            receiver.close()
        child.close()


@pytest.fixture
def replay_prefix(native_task, monkeypatch):
    """Replay only the actual facade inputs. No second Policy supplies receiver state."""
    backend, agency, positions, link, source = native_task
    tape = []
    submit, advance = backend.submit_mission_commands, backend.step

    def record_command(values):
        submit(values)
        tape.append(("submit_mission_commands", dict(values)))

    def record_action(values):
        result = advance(values)
        tape.append(("step", dict(values)))
        return result

    with monkeypatch.context() as hooks:
        hooks.setattr(backend, "submit_mission_commands", record_command)
        hooks.setattr(backend, "step", record_action)
        accepted = _accept(link, source, deadline=0.4)
        source.step()
        source.step()
    assert [method for method, _ in tape] == ["submit_mission_commands", "step", "step"]
    expected = _facts(backend)
    agency.set_endpoint_available(positions["pilot"], available=False, clock_s=0.1)
    history = AirTaskReplayCheckpoint(source)
    selection = dict(task_graph=source._router.task_graph, entity_key_by_node=dict(source._keys),
                     position_by_node={"pilot": positions["pilot"]}, authorize_continuation=lambda *_: True)
    destinations = []

    def replay():
        target = _native_backend()
        owner = JointAgencyOwner.restore_continuation(history.organization)
        destinations.append((target, owner))
        target.reset()
        for method, values in tape:
            getattr(target, method)(values)
        assert _facts(target) == expected
        assert target.facade.runtime_world_ref(0) != source._worlds[0]
        return target, owner

    try:
        yield history, selection, replay, accepted
    finally:
        history.close()
        for target, owner in destinations:
            target.close()
            owner.close()


@pytest.mark.parametrize("native_task", [0.0, 0.2], indirect=True)
def test_task_replay_resumes_only_local_history_on_independent_native_worlds(native_task, replay_prefix):
    import numpy as np

    backend, agency, positions, link, source = native_task
    history, selection, replay, accepted = replay_prefix
    before = _facts(backend)
    expected = []
    for _ in range(6):
        step = source.step()
        pilot = step.decisions["pilot"]
        expected.append((_facts(backend), pilot.report, pilot.action.tobytes(), step.execution_reports))
    with pytest.raises(ValueError, match="task.expired"):
        source.step()
    source.close()
    link.close()
    agency.close()
    backend.close()
    children = []
    try:
        for _ in range(2):
            target, owner = replay()
            votes = []

            def authorize(tasks, now):
                assert tasks == {"pilot": accepted.payload} and now > accepted.expires_at_s
                with pytest.raises(TypeError):
                    tasks["pilot"] = None
                votes.append(now)
                return True

            child = history.resume(target, owner, **dict(selection, authorize_continuation=authorize))
            children.append((child, owner))
            assert len(votes) == 1 and _facts(target) == before
            assert child.accepted_commands["pilot"] == accepted
            assert child.accepted_commands["pilot"] is not accepted
            assert child.execution_reports == {}
            with pytest.raises(ValueError, match="world_already_published"):
                history.resume(target, owner, **selection)
        first, second = (item[0] for item in children)
        assert first.accepted_commands["pilot"] is not second.accepted_commands["pilot"]
        assert not np.shares_memory(first._agents["pilot"]._last_action, second._agents["pilot"]._last_action)
        history.close()
        for child, owner in children:
            with pytest.raises(ValueError, match="duplicate_or_out_of_order"):
                child.accept(replace(accepted, expires_at_s=2))
            for facts, report, action, reports in expected:
                result = child.step()
                decision = result.decisions["pilot"]
                assert (_facts(child.backend), decision.report, decision.action.tobytes()) == (facts, report, action)
                assert result.execution_reports == reports
            frozen = _facts(child.backend)
            with pytest.raises(ValueError, match="task.expired"):
                child.step()
            assert _facts(child.backend) == frozen
            owner.set_endpoint_available(positions["pilot"], available=True, clock_s=0.4)
            incoming = replace(accepted, sequence=2, expires_at_s=2,
                               payload=AirNavigationTask("fresh", 65, 1500, 210, 2))
            with pytest.raises(ValueError, match="replacement_selection_changed"):
                child.accept(incoming, replace_command=accepted)
            with pytest.raises(ValueError, match="Agency command scope rejected"):
                child.accept(incoming)
            owner.issue_command_grant(
                grant_id="destination", grantor=owner.assignment_for_node("director").subject,
                source_position=positions["director"], target_position=positions["pilot"],
                scope="platform_control", clock_s=0.4, valid_until_s=2,
            )
            child.accept(incoming, replace_command=child.accepted_commands["pilot"])
            assert child.step().tasks["pilot"].task_id == "fresh"
    finally:
        for child, _ in children:
            child.close()


@pytest.mark.parametrize("failure", ["deny", "raise", "native", "reset", "assignment", "history", "held"])
def test_task_replay_rechecks_admission_closes_models_and_keeps_source(native_task, replay_prefix, monkeypatch, failure):
    from python.tasking_contracts.air.execution import AirScriptedExecutionModel

    backend, _agency, positions, _link, source = native_task
    history, selection, replay, _accepted = replay_prefix
    target, owner = replay()
    before = _facts(backend)
    prepared, closed = [], []
    prepare, close = AirAgencyTaskRuntime._prepare_receiver, AirScriptedExecutionModel.close

    def observe(*args, **kwargs):
        prepared.append(prepare(*args, **kwargs))
        return prepared[-1]

    def retire(model):
        closed.append(model)
        close(model)

    def admission(_tasks, now):
        with pytest.raises(RuntimeError, match="replay_preparation_in_progress"):
            history.resume(target, owner, **selection)
        if failure == "raise":
            raise RuntimeError("external admission failure")
        if failure == "native":
            target.facade.step_batch()
        elif failure == "reset":
            target.reset()
        elif failure == "assignment":
            owner.rehost(positions["pilot"], expected_assignment_revision=1,
                         host=JointHostRef("native-air", "changed", "2"),
                         endpoint=JointEndpointRef("native-air", "changed", "2"), clock_s=now)
        elif failure == "history":
            history.close()
        elif failure == "held":
            prepared[0]._agents["pilot"]._last_action.fill(0.125)
        return failure != "deny"

    with monkeypatch.context() as hooks:
        hooks.setattr(AirAgencyTaskRuntime, "_prepare_receiver", staticmethod(observe))
        hooks.setattr(AirScriptedExecutionModel, "close", retire)
        with pytest.raises((ValueError, RuntimeError), match=(
                "continuation_not_authorized|external admission failure|native_advanced_outside_executor|"
                "native_owner_changed|native_world_changed|organization mismatch|replay_checkpoint_closed|"
                "replay_boundary_mismatch")):
            history.resume(target, owner, **dict(selection, authorize_continuation=admission))
    assert len(prepared) == len(closed) == 1 and prepared[0]._closed and closed[0]._closed
    assert not source._closed and _facts(backend) == before
    if failure == "history":
        with pytest.raises(RuntimeError, match="replay_checkpoint_closed"):
            history.resume(target, owner, **selection)
    else:
        target, owner = replay()
        child = history.resume(target, owner, **selection)
        try:
            child.step()
            source.step()
            assert _facts(target) == _facts(backend)
        finally:
            child.close()


def test_task_replay_rejects_wrong_selection_and_mixed_clocks_before_admission(native_task, replay_prefix):
    import copy
    import pickle

    backend, agency, _positions, _link, source = native_task
    history, selection, replay, _accepted = replay_prefix
    target, owner = replay()
    for clone in (copy.copy, copy.deepcopy, pickle.dumps):
        with pytest.raises(TypeError, match="process_local_checkpoint"):
            clone(history)
    votes = []
    selection["authorize_continuation"] = lambda *_: votes.append(True) or True
    with pytest.raises(ValueError, match="independent_replayed_world"):
        history.resume(backend, owner, **selection)
    with pytest.raises(ValueError, match="independent receiver"):
        history.resume(target, agency, **selection)
    with pytest.raises(ValueError, match="selection_mismatch"):
        history.resume(target, owner, **dict(selection, entity_key_by_node={"pilot": (0, 1)}))
    target.facade.step_batch()
    with pytest.raises(ValueError, match="replay_boundary_mismatch"):
        history.resume(target, owner, **selection)
    assert not votes
    backend.facade.step_batch()
    with pytest.raises(ValueError, match="native_advanced_outside_executor"):
        AirTaskReplayCheckpoint(source)
    assert not source._operation_active
    with pytest.raises(ValueError, match="native_advanced_outside_executor"):
        source.step()


@pytest.fixture
def retained_navigation(tmp_path):
    from tests.runtime.bindings.test_unit_catalog_admission import _catalog, _setup

    request, _ = _catalog(tmp_path, [{"name": "SelectedAircraft", "type": "Aircraft"}])
    backend = FacadeBatchBackend(catalog_request=request, setup_factory=lambda _: _setup(1))
    # Exercise a noninitial World generation and a consumed, not a reopenable,
    # Content source. The receiver must never run the spawn recipe again.
    backend.reset()
    (tmp_path / "selected.json").write_text("withdrawn after admission")
    yield from _navigation_runtime(backend, 0.2)


def _restore_selection(runtime, positions):
    return dict(task_graph=runtime._router.task_graph, slot_by_node={"pilot": 0},
                position_by_node={"pilot": positions["pilot"]}, authorize_continuation=lambda *_: True)


def _change_wind(backend):
    import ef_py
    from tests.runtime.bindings.test_wind_field import _parameters

    facade = backend.facade
    before = facade.read_wind_field(0, 1000.0)
    writer = facade.bind_wind_field_writer("test.navigation.wind", before)
    assert facade.commit_wind_field(_parameters(), writer) == ef_py.WindFieldAdmission.Admitted
    assert not facade.wind_field_readout_is_current(before)


def test_task_checkpoint_restores_without_input_prefix_and_preserves_deadline(retained_navigation, tmp_path):
    import numpy as np

    backend, agency, positions, link, source = retained_navigation
    accepted = _accept(link, source, deadline=0.4)
    source.step()
    source.step()
    old_world = backend.facade.runtime_world_ref(0)
    source_key = source.entity_key_by_node["pilot"]
    options = _restore_selection(source, positions)
    agency.set_endpoint_available(positions["pilot"], available=False, clock_s=0.1)
    history = AirTaskReplayCheckpoint(source, include_world=True)
    start = backend.capture_single_world()
    expected = []
    for _ in range(6):
        step = source.step()
        expected.append((backend.capture_single_world(), step.decisions["pilot"], step.execution_reports[source_key]))
    assert {item[1].report.action_source for item in expected} == {"held", "decided"}
    with pytest.raises(ValueError, match="task.expired"):
        source.step()
    source.close()
    agency.close()
    link.close()
    backend.close()
    (tmp_path / "manifest.json").write_text("withdrawn after capture")
    children, owners = [], []
    try:
        for _ in range(2):
            owner = JointAgencyOwner.restore_continuation(history.organization)
            owners.append(owner)
            child = history.restore(owner, **options)
            children.append(child)
            assert not child.backend.facade.runtime_world_ref_is_current(old_world)
            assert start.same_state_as(child.backend.capture_single_world())
            assert child.accepted_commands["pilot"] == accepted
            assert child.accepted_commands["pilot"] is not accepted
            assert not child.execution_reports
            with pytest.raises(RuntimeError, match="no setup recipe"):
                child.backend.reset()
            with pytest.raises(RuntimeError, match="no setup recipe"):
                child.backend.seed(1)
            assert start.same_state_as(child.backend.capture_single_world())
        first, second = children
        assert not first.backend.facade.runtime_world_ref_is_current(second.backend.facade.runtime_world_ref(0))
        assert not np.shares_memory(first._agents["pilot"]._last_action, second._agents["pilot"]._last_action)
        history.close()
        for child, owner in zip(children, owners):
            key = child.entity_key_by_node["pilot"]
            assert key == child.backend.entity_keys[0]
            with pytest.raises(TypeError):
                child.entity_key_by_node["pilot"] = source_key
            with pytest.raises(ValueError, match="duplicate_or_out_of_order"):
                child.accept(replace(accepted, expires_at_s=2))
            assert not owner.snapshot(positions["pilot"]).endpoint_available
            for index, (world, decision, report) in enumerate(expected):
                if index == 1:
                    now = child.current_snapshot.observations[0].sim_time
                    owner.set_endpoint_available(positions["pilot"], available=True, clock_s=now)
                    publisher = AirAgencyReportSource(child, owner, source_position=positions["pilot"], entity_key=key)
                    with pytest.raises(ValueError, match="no_completed_step"):
                        publisher.emit(report_id="past", clock_s=now, classification="public", confidence=1)
                actual = child.step()
                assert actual.decisions["pilot"].report == decision.report
                assert actual.decisions["pilot"].action.tobytes() == decision.action.tobytes()
                assert actual.execution_reports[key] == replace(report, entity_key=key)
                assert world.same_state_as(child.backend.capture_single_world())
                if index == 1:
                    current = publisher.emit(report_id="fresh", clock_s=report.observation_clock_s,
                                             classification="public", confidence=1)
                    assert current.payload["entity_key"] == key and current.payload["step_index"] == 4
            with pytest.raises(ValueError, match="task.expired"):
                child.step()
            assert expected[-1][0].same_state_as(child.backend.capture_single_world())
            replacement = replace(accepted, sequence=2, expires_at_s=2,
                                  payload=AirNavigationTask("new", 85, 1400, 190, 2))
            with pytest.raises(ValueError, match="replacement_selection_changed"):
                child.accept(replacement, replace_command=accepted)
            with pytest.raises(ValueError, match="Agency command scope rejected"):
                child.accept(replacement)
            owner.issue_command_grant(
                grant_id="destination", grantor=owner.assignment_for_node("director").subject,
                source_position=positions["director"], target_position=positions["pilot"],
                scope="platform_control", clock_s=0.4, valid_until_s=2,
            )
            child.accept(replacement, replace_command=child.accepted_commands["pilot"])
            assert child.step().tasks["pilot"] == replacement.payload
            if child is first:
                assert start.same_state_as(second.backend.capture_single_world())
    finally:
        history.close()
        for child in children:
            child.close()
            child.backend.close()
        for owner in owners:
            owner.close()


@pytest.mark.parametrize("failure", ["wind", "deny", "history", "held", "agency"])
def test_task_checkpoint_rechecks_admission_and_disposes_unpublished_world(retained_navigation, failure, monkeypatch):
    backend, _agency, positions, link, source = retained_navigation
    _accept(link, source)
    source.step()
    before = backend.capture_single_world()
    history = AirTaskReplayCheckpoint(source, include_world=True)
    destination = JointAgencyOwner.restore_continuation(history.organization)
    options = _restore_selection(source, positions)
    prepared = []
    prepare = AirAgencyTaskRuntime._prepare_receiver

    def observe(*args, **kwargs):
        prepared.append(prepare(*args, **kwargs))
        return prepared[-1]

    def vote(tasks, now):
        assert tasks == source.accepted_tasks and now == source.current_snapshot.observations[0].sim_time
        with pytest.raises(RuntimeError, match="replay_preparation_in_progress"):
            history.restore(destination, **options)
        if failure == "wind":
            target = prepared[0].backend
            facts = _facts(target)
            _change_wind(target)
            assert _facts(target) == facts
        elif failure == "history":
            history.close()
        elif failure == "held":
            prepared[0]._agents["pilot"]._last_action.fill(0.125)
        elif failure == "agency":
            destination.rehost(positions["pilot"], expected_assignment_revision=1,
                               host=JointHostRef("native-air", "new", "2"),
                               endpoint=JointEndpointRef("native-air", "new", "2"), clock_s=now)
        return failure != "deny"

    errors = {"wind": "replay_native_history_mismatch", "deny": "continuation_not_authorized",
              "history": "replay_checkpoint_closed", "held": "replay_boundary_mismatch",
              "agency": "organization mismatch"}
    try:
        with monkeypatch.context() as hooks:
            hooks.setattr(AirAgencyTaskRuntime, "_prepare_receiver", staticmethod(observe))
            with pytest.raises((ValueError, RuntimeError), match=errors[failure]):
                history.restore(destination, **dict(options, authorize_continuation=vote))
        failed, = prepared
        assert failed._closed and failed._agents["pilot"].model._closed and failed.backend._closed
        assert before.same_state_as(backend.capture_single_world())
        if failure not in ("history", "agency"):
            retry = history.restore(destination, **options)
            try:
                retry.step()
                source.step()
                assert backend.capture_single_world().same_state_as(retry.backend.capture_single_world())
            finally:
                retry.close()
                retry.backend.close()
    finally:
        destination.close()
        history.close()


def test_task_checkpoint_strict_replay_rejects_changed_settings_before_vote(retained_navigation):
    backend, agency, positions, link, source = retained_navigation
    _accept(link, source)
    source.step()
    history = AirTaskReplayCheckpoint(source, include_world=True)
    owner = JointAgencyOwner.restore_continuation(history.organization)
    target = FacadeBatchBackend.restore_single_world(backend.capture_single_world())
    options = _restore_selection(source, positions)
    votes = []
    options["authorize_continuation"] = lambda *_: votes.append(True) or True
    try:
        for slot in (False, 1, -1, 0.0):
            with pytest.raises(ValueError, match="replay_slot_mismatch"):
                history.restore(owner, **dict(options, slot_by_node={"pilot": slot}))
        with pytest.raises(ValueError, match="independent receiver"):
            history.restore(agency, **options)
        _change_wind(target)
        assert _facts(target) == _facts(backend)
        options.pop("slot_by_node")
        with pytest.raises(ValueError, match="replay_native_history_mismatch"):
            history.resume(target, owner, entity_key_by_node={"pilot": target.entity_keys[0]}, **options)
        assert not votes and not target._closed
    finally:
        target.close()
        owner.close()
        history.close()


def test_task_checkpoint_never_silently_downgrades_legacy_catalog(native_task):
    backend, _agency, positions, link, source = native_task
    _accept(link, source)
    source.step()
    before = _facts(backend)
    with pytest.raises(RuntimeError, match="built-in or retained"):
        AirTaskReplayCheckpoint(source, include_world=True)
    assert _facts(backend) == before and not source._operation_active
    history = AirTaskReplayCheckpoint(source)
    owner = JointAgencyOwner.restore_continuation(history.organization)
    try:
        with pytest.raises(ValueError, match="native_checkpoint_required"):
            history.restore(owner, **_restore_selection(source, positions))
        source.step()
    finally:
        history.close()
        owner.close()


def _transport_options():
    return dict(active_node_ids=("director", "relay", "pilot"), command_edges=(("director", "pilot"),),
                transport_edges=(("director", "relay"), ("relay", "pilot"), ("pilot", "director")),
                transport_routes={("director", "pilot"): ("director", "relay", "pilot")})


def _queue_task(link, name, clock, **options):
    return link.send(source_node_id="director", target_node_id="pilot", clock_s=clock,
                     payload=AirNavigationTask(name, 75, 1400, 185, 2), **options)


@pytest.fixture
def linked_navigation(retained_navigation):
    backend, agency, positions, _direct, old = retained_navigation
    options = _restore_selection(old, positions)
    old.close()
    link = ScriptedCommandLink(**_transport_options(), seed=17)
    source = AirAgencyTaskRuntime(backend, agency, task_graph=options["task_graph"],
        entity_key_by_node={"pilot": backend.entity_keys[0]}, position_by_node=options["position_by_node"],
        decision_period_s=0.2, command_link=link)
    try:
        publisher = AirAgencyReportSource(source, agency, source_position=positions["pilot"],
                                          entity_key=backend.entity_keys[0])
        sent = _queue_task(link, "original", 0, ttl_s=0.01)
        with pytest.raises(ValueError, match="current_delivery_required"):
            source.accept(sent)
        initial, = source.poll_transport()
        assert initial == sent and initial is not sent
        source.accept(initial)
        assert not source.delivered_messages
        start = source.current_snapshot.observations[0].sim_time
        source.step()
        now = source.current_snapshot.observations[0].sim_time
        # Use the actual native observation interval, not the decimal setup
        # literal. Delivery and expiry must coincide exactly at step two.
        tick = now - start
        assert start == 0 and tick > 0
        report = publisher.emit(report_id="historical", clock_s=now, classification="restricted", confidence=1)
        _queue_task(link, "inbox", now, ttl_s=0.5)
        _queue_task(link, "expires-in-inbox", now, ttl_s=tick)
        assert len(source.poll_transport()) == 2
        _queue_task(link, "late", now, delay_s=3 * tick)
        _queue_task(link, "expires-in-transit", now, delay_s=tick, ttl_s=tick)
        link.send(source_node_id="pilot", target_node_id="director", payload=report, clock_s=now, delay_s=tick)
        _queue_task(link, "same-time", now, delay_s=tick)
        _queue_task(link, "dropped", now, drop_prob=1)
        yield source, agency, positions, dict(options, link_options=_transport_options())
    finally:
        source.close()
        link.close()


def _grant_navigation(owner, positions, now):
    owner.issue_command_grant(grant_id="fresh-navigation", grantor=owner.assignment_for_node("director").subject,
        source_position=positions["director"], target_position=positions["pilot"], scope="platform_control",
        clock_s=now, valid_until_s=2)


def _grant_status(owner, positions, now, *, delivery_owner=None):
    owner.issue_information_grant(grant_id="status", delivery_owner=delivery_owner, grantor=owner.assignment_for_node("director").subject,
        source_position=positions["pilot"], recipient_position=positions["director"], scope="execution_status",
        classification_ceiling="restricted", clock_s=now, valid_until_s=2)


@pytest.mark.parametrize("revision", [False, True, 0, -1, 1.0, None, "1"])
def test_navigation_issuer_revision_requires_exact_positive_integer(revision):
    with pytest.raises(ValueError, match="positive_source_assignment_revision_required"):
        AirNavigationTask("invalid", 75, 1400, 185, 2, source_assignment_revision=revision)


@pytest.mark.parametrize("restored", [False, True])
@pytest.mark.parametrize("transition", ["rehost", "succession"])
def test_linked_navigation_prior_issuer_backlog_never_borrows_new_grant(linked_navigation, transition, restored):
    from contextlib import ExitStack

    source, agency, positions, options = linked_navigation
    now = source.current_snapshot.observations[0].sim_time
    position = positions["director"]
    first = agency.assignment_for_node("director")
    assert agency.authorize_command("director", "pilot", now, scope="platform_control")
    # The fixture has both inbox and in-flight commands issued at this very
    # clock. A time comparison would either accept both epochs or lose both.
    assert source.delivered_messages[0].issued_clock_s == now
    host = JointHostRef(agency.owner_scope, "new-host", "2")
    endpoint = JointEndpointRef(agency.owner_scope, "new-endpoint", "2")
    if transition == "rehost":
        agency.rehost(position, expected_assignment_revision=first.revision,
                      host=host, endpoint=endpoint, clock_s=now)
    else:
        reserve = JointPositionRef(agency.owner_scope, "reserve")
        successor = JointSubjectRef(agency.owner_scope, "reserve", "1")
        agency.register_position(position=reserve, node_id="reserve", assignment=JointAssignment(
            reserve, successor, JointHostRef(agency.owner_scope, "reserve", "1"),
            JointEndpointRef(agency.owner_scope, "reserve", "1"),
            JointInformationSourceRef(agency.owner_scope, "reserve", "1"), 1))
        agency.allow_successor(position, successor)
        agency.retire_incumbent(position, expected_assignment_revision=first.revision,
                               clock_s=now, reason="selected change")
        assert agency.snapshot(position).assignment is None
        grant = agency.issue_succession_grant(position, grant_id="successor", grantor=successor,
            successor=successor, clock_s=now, valid_until_s=now + 1, reason="eligible replacement")
        agency.accept_succession(grant, host=host, endpoint=endpoint,
            information_source=JointInformationSourceRef(agency.owner_scope, "replacement", "2"), clock_s=now)
    current = agency.assignment_for_node("director")
    assert current.position == position and current.revision == first.revision + 1
    assert (current.subject == first.subject) == (transition == "rehost")
    assert not agency.authorize_command("director", "pilot", now, scope="platform_control")
    _grant_navigation(agency, positions, now)
    fresh = AirNavigationTask("current", 105, 1300, 175, 2, source_assignment_revision=current.revision)
    source.command_link.send(source_node_id="director", target_node_id="pilot", payload=fresh, clock_s=now)
    with ExitStack() as cleanup:
        runtime = source
        if restored:
            history = AirTaskReplayCheckpoint(source, include_world=True)
            cleanup.callback(history.close)
            owner = JointAgencyOwner.restore_continuation(history.organization)
            cleanup.callback(owner.close)
            runtime = history.restore(owner, **options)
            cleanup.callback(runtime.backend.close)
            cleanup.callback(runtime.command_link.close)
            cleanup.callback(runtime.close)
            assert owner.assignment_for_node("director") == current
            assert not owner.authorize_command("director", "pilot", now, scope="platform_control")
            _grant_navigation(owner, positions, now)
            history.close()
        old = runtime.delivered_messages[0]
        new, = runtime.poll_transport()
        assert new.issued_clock_s == old.issued_clock_s and new.payload == fresh

        def expect_stale(item):
            before = runtime.backend.capture_single_world()
            waiting, accepted = runtime.delivered_messages, runtime.accepted_commands["pilot"]
            assert item.sequence > accepted.sequence and item.payload.valid_until_s > now
            with pytest.raises(ValueError, match="source_assignment_changed"):
                runtime.accept(item)
            assert runtime.delivered_messages == waiting and runtime.accepted_commands["pilot"] is accepted
            assert before.same_state_as(runtime.backend.capture_single_world())
            runtime.discard_delivery(item)

        expect_stale(old)
        assert runtime.step().tasks["pilot"].task_id == "original"
        report, in_flight = runtime.poll_transport()
        assert report.payload.report_id == "historical" and in_flight.payload.task_id == "same-time"
        expect_stale(in_flight)
        runtime.accept(new)
        assert runtime.step().tasks["pilot"] == fresh
        assert report in runtime.delivered_messages
        if restored:
            assert source.accepted_tasks["pilot"].task_id == "original"
            assert source.delivered_messages[0] == old and source.delivered_messages[0] is not old


def test_linked_report_position_must_agree_with_route_even_when_source_and_epoch_match(linked_navigation):
    source, agency, positions, _ = linked_navigation
    pilot = agency.assignment_for_node("pilot")
    other = JointPositionRef(agency.owner_scope, "other")
    agency.register_position(position=other, node_id="other", assignment=replace(pilot, position=other))
    now = source.step().snapshot.observations[0].sim_time
    actual, incoming = source.poll_transport()
    assert actual.payload.source_position == pilot.position
    # The same sensor can serve two positions. The second position's report
    # is valid in its own right but arrived over the first one's route.
    different = replace(actual.payload, source_position=other, report_id="other:status")
    source.command_link.send(source_node_id="pilot", target_node_id="director", payload=different, clock_s=now)
    misrouted, = source.poll_transport()
    _grant_status(agency, positions, now)
    agency.issue_information_grant(grant_id="other", grantor=agency.assignment_for_node("director").subject,
        source_position=other, recipient_position=positions["director"], scope="execution_status",
        classification_ceiling="restricted", clock_s=now, valid_until_s=2)
    before = source.delivered_messages
    for grant_id in ("status", "other"):
        with pytest.raises(ValueError, match="source position mismatch"):
            source.admit_delivered_report(misrouted, grant_id=grant_id, scope="execution_status")
        assert source.delivered_messages == before
    admitted = source.admit_delivered_report(actual, grant_id=" status ", scope="execution_status")
    assert admitted.report is actual.payload and admitted.grant_id == "status"
    assert misrouted in source.delivered_messages and incoming in source.delivered_messages
    source.discard_delivery(misrouted)
    assert agency.consume_information_admission(admitted, clock_s=now, scope="execution_status")["step_index"] == 1


def test_linked_navigation_reproduces_queue_inbox_native_future_and_current_rights(linked_navigation):
    from contextlib import ExitStack

    source, agency, positions, options = linked_navigation
    now = source.current_snapshot.observations[0].sim_time
    _grant_status(agency, positions, now)
    link = source.command_link
    original, expires = source.delivered_messages
    before = link.snapshot()._state
    history = AirTaskReplayCheckpoint(source, include_world=True)
    assert before == link.snapshot()._state and source.delivered_messages == (original, expires)
    with ExitStack() as cleanup:
        cleanup.callback(history.close)
        receivers = []
        for _ in range(2):
            owner = JointAgencyOwner.restore_continuation(history.organization)
            cleanup.callback(owner.close)
            child = history.restore(owner, **options)
            cleanup.callback(child.backend.close)
            cleanup.callback(child.command_link.close)
            cleanup.callback(child.close)
            assert child.command_link is not link and child.command_link.snapshot()._state == before
            assert child.delivered_messages == source.delivered_messages
            assert child.delivered_messages[0] is not original
            with pytest.raises(ValueError, match="current_delivery_required"):
                child.accept(original)
            with pytest.raises(ValueError, match="Agency command scope rejected"):
                child.accept(child.delivered_messages[0])
            assert child.delivered_messages == (original, expires)
            _grant_navigation(owner, positions, now)
            receivers.append((child, owner))
        history.close()
        assert receivers[0][0].command_link is not receivers[1][0].command_link
        with pytest.raises(ValueError, match="current_delivery_required"):
            receivers[0][0].accept(receivers[1][0].delivered_messages[0])
        traces = []
        for runtime, owner in [(source, agency), *receivers]:
            transport = runtime.command_link
            if runtime is source:
                _grant_navigation(owner, positions, now)
            command, expired = runtime.delivered_messages
            runtime.accept(command)
            assert runtime.accepted_tasks["pilot"].task_id == "inbox"
            assert runtime.delivered_messages == (expired,)
            runtime.step()
            clock = runtime.current_snapshot.observations[0].sim_time
            transit = next(item for item in transport.pending if item.sequence == 5)
            assert clock == expired.expires_at_s == transit.deliver_at_s == transit.expires_at_s
            with pytest.raises(ValueError, match="delivery_expired"):
                runtime.accept(expired)
            runtime.discard_delivery(expired)
            report, incoming = runtime.poll_transport()
            assert [report.sequence, incoming.sequence] == [6, 7]
            assert transport.counts == {"queued": 7, "dropped": 1, "delivered": 5, "expired": 1}
            assert report.payload.report_id == "historical"
            assert report.payload.source_position == positions["pilot"]
            assert report.payload.payload["entity_key"] == source.backend.entity_keys[0]
            assert report.payload.payload["step_index"] == 1
            if runtime is not source:
                with pytest.raises(ValueError, match="missing or revoked"):
                    runtime.admit_delivered_report(report, grant_id="status", scope="execution_status")
                assert report in runtime.delivered_messages
                _grant_status(owner, positions, clock)
            admitted = runtime.admit_delivered_report(report, grant_id="status", scope="execution_status")
            assert owner.consume_information_admission(admitted, clock_s=clock, scope="execution_status")["task_id"] == "original"
            with pytest.raises(ValueError, match="current_delivery_required"):
                runtime.admit_delivered_report(report, grant_id="status", scope="execution_status")
            runtime.accept(incoming)
            assert not runtime.delivered_messages and runtime.poll_transport() == ()
            for index in range(16):
                _queue_task(transport, f"draw-{index}", clock, delay_s=1, drop_prob=0.5)
            runtime.step()
            runtime.step()
            late, = runtime.poll_transport()
            assert late.payload.task_id == "late"
            with pytest.raises(ValueError, match="duplicate_or_out_of_order"):
                runtime.accept(late)
            runtime.discard_delivery(late)
            assert 1 < transport.counts["dropped"] < 17
            traces.append((runtime.backend.capture_single_world(), transport.snapshot()._state,
                           runtime.accepted_commands, runtime.step().decisions["pilot"].action.tobytes()))
        for world, *events in traces[1:]:
            assert world.same_state_as(traces[0][0]) and events == list(traces[0][1:])


def test_linked_navigation_restores_fresh_writer_and_preserves_outage_cancellation(linked_navigation):
    from python.simulation.joint.host_link import NativeHostRangeLink

    source, agency, positions, options = linked_navigation
    link = source.command_link
    edge = ("pilot", "director")
    now = source.current_snapshot.observations[0].sim_time
    old = link.bind_edge_availability_writer("source", (edge,))
    history = AirTaskReplayCheckpoint(source, include_world=True)
    owner = JointAgencyOwner.restore_continuation(history.organization)
    source.close()
    source.backend.close()
    agency.close()
    link.close()
    child = history.restore(owner, **options)
    restored = child.command_link
    try:
        with pytest.raises(ValueError, match="writer_not_current"):
            restored.commit_edge_availability(old, availability_by_edge={edge: True}, clock_s=now)
        bound = NativeHostRangeLink(child.backend, owner, restored,
            entity_key_by_node={n: child.entity_key_by_node["pilot"] for n in edge},
            position_by_node={n: positions[n] for n in edge}, max_range_m_by_edge={edge: 100})
        assert bound.refresh()[0].available
        owner.set_endpoint_available(positions["director"], available=False, clock_s=now)
        assert not bound.refresh()[0].available
        assert restored.counts["cancelled"] == 1 and restored.receipts[-1].sequence == 6
        restored.set_edge_available("relay", "pilot", available=False, clock_s=now)
        assert restored.counts["cancelled"] == 4 and not restored.pending
        with pytest.raises(ValueError, match="unavailable"):
            child.accept(child.delivered_messages[0])
        assert child.step().tasks["pilot"].task_id == "original"
        clock = child.current_snapshot.observations[0].sim_time
        owner.set_endpoint_available(positions["director"], available=True, clock_s=clock)
        reading, = bound.refresh()
        assert reading.available and reading.clock_s == clock
        restored.set_edge_available("relay", "pilot", available=True, clock_s=clock)
        assert not child.poll_transport() and restored.counts["cancelled"] == 4
        bound.close()
    finally:
        child.close()
        restored.close()
        child.backend.close()
        owner.close()
        history.close()


@pytest.mark.parametrize("failure", ["external-delivery", "reset", "equal-restore", "ahead", "custom", "payload"])
def test_linked_navigation_fences_incomplete_or_unsupported_transport_history(linked_navigation, failure):
    source, _agency, _positions, _options = linked_navigation
    link = source.command_link
    now = source.current_snapshot.observations[0].sim_time
    if failure == "external-delivery":
        _queue_task(link, "external", now)
        assert link.deliver(clock_s=now)
    elif failure == "reset":
        link.reset()
    elif failure == "equal-restore":
        link.restore(link.snapshot())
    elif failure == "ahead":
        _queue_task(link, "future", now + 1)
    elif failure == "custom":
        link.extra_decision_state = []
    elif failure == "payload":
        link.send(source_node_id="pilot", target_node_id="director", payload={"mutable": []}, clock_s=now)
    before = source.backend.capture_single_world()
    with pytest.raises((TypeError, RuntimeError), match="transport_changed|ahead_of_consumer|maintained_command_link|unsupported_transport_payload"):
        AirTaskReplayCheckpoint(source, include_world=True)
    assert before.same_state_as(source.backend.capture_single_world()) and not source._operation_active
    # Transport is not a continuing grant or a precondition for prior local work.
    assert source.step().tasks["pilot"].task_id == "original"


@pytest.mark.parametrize("change", ["missing", "route", "send", "restore", "writer", "deny"])
def test_linked_navigation_no_partial_publication_or_source_rewind(linked_navigation, change, monkeypatch):
    source, _agency, _positions, options = linked_navigation
    before = source.command_link.snapshot()._state
    history = AirTaskReplayCheckpoint(source, include_world=True)
    owner = JointAgencyOwner.restore_continuation(history.organization)
    prepared, votes, writers = [], [], []
    prepare = AirAgencyTaskRuntime._prepare_receiver

    def observe(*args, **kwargs):
        prepared.append(prepare(*args, **kwargs))
        return prepared[-1]

    def vote(_tasks, now):
        child = prepared[0]
        link = child.command_link
        votes.append(link)
        with pytest.raises(RuntimeError, match="operation_in_progress"):
            child.poll_transport()
        if change == "send":
            _queue_task(link, "unexpected-draw", now, drop_prob=1)
        elif change == "restore":
            link.restore(link.snapshot())
        elif change == "writer":
            writers.append(link.bind_edge_availability_writer("too-early", (("director", "relay"),)))
        return change != "deny"

    invalid = dict(options, authorize_continuation=vote)
    if change == "missing":
        invalid.pop("link_options")
    if change == "route":
        invalid["link_options"] = dict(options["link_options"], transport_routes={})
    try:
        with monkeypatch.context() as hooks:
            hooks.setattr(AirAgencyTaskRuntime, "_prepare_receiver", staticmethod(observe))
            with pytest.raises((ValueError, RuntimeError), match=("transport_profile_mismatch|owner_mismatch|"
                    "transport_history_mismatch|transport_changed|unpublished_transport_writer|not_authorized")):
                history.restore(owner, **invalid)
        assert all(candidate._closed and candidate.backend._closed for candidate in prepared)
        assert len(votes) == int(change not in ("missing", "route"))
        for candidate in votes:
            with pytest.raises(RuntimeError, match="closed"):
                candidate.snapshot()
        assert source.command_link.snapshot()._state == before
        retry = history.restore(owner, **options)
        try:
            assert retry.command_link.snapshot()._state == before and retry.delivered_messages == source.delivered_messages
        finally:
            retry.command_link.close()
            retry.close()
            retry.backend.close()
    finally:
        history.close()
        owner.close()


def test_linked_navigation_same_world_handoff_preserves_actual_link_and_inbox(linked_navigation, monkeypatch):
    source, agency, positions, _options = linked_navigation
    link, inbox = source.command_link, source.delivered_messages
    owner = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    prepared = []
    prepare = AirAgencyTaskRuntime._prepare_receiver

    def observe(*args, **kwargs):
        prepared.append(prepare(*args, **kwargs))
        return prepared[-1]

    try:
        def send_during_vote(_tasks, clock):
            for runtime in (source, prepared[-1]):
                with pytest.raises(RuntimeError, match="operation_in_progress"):
                    runtime.discard_delivery(inbox[0])
                with pytest.raises(RuntimeError, match="operation_in_progress"):
                    runtime.close()
            _queue_task(link, "host-send", clock, delay_s=1)
            return True

        with monkeypatch.context() as hooks:
            hooks.setattr(AirAgencyTaskRuntime, "_prepare_receiver", staticmethod(observe))
            with pytest.raises(ValueError, match="transport_history_mismatch"):
                _handoff(source, owner, positions, authorize_continuation=send_during_vote)
        assert prepared[0]._closed and not source._closed
        assert source.command_link is link and source.delivered_messages == inbox
        assert link.pending[-1].payload.task_id == "host-send"
        child = _handoff(source, owner, positions)
        try:
            assert child.command_link is link and source.command_link is None
            assert child.delivered_messages[0] is inbox[0]
            _grant_navigation(owner, positions, child.current_snapshot.observations[0].sim_time)
            child.accept(inbox[0])
            assert child.step().tasks["pilot"].task_id == "inbox"
        finally:
            child.close()
        assert link.pending[-1].payload.task_id == "host-send"
    finally:
        owner.close()


def test_linked_navigation_resumes_replayed_native_prefix_with_local_selections(native_task, monkeypatch):
    from contextlib import ExitStack

    backend, agency, positions, link, initial = native_task
    graph = initial._router.task_graph
    initial.close()
    topology = dict(active_node_ids=("director", "pilot"), command_edges=(("director", "pilot"),))
    selected = dict(task_graph=graph, position_by_node={"pilot": positions["pilot"]},
                    entity_key_by_node={"pilot": backend.entity_keys[0]})
    with ExitStack() as cleanup:
        source = AirAgencyTaskRuntime(backend, agency, **selected, command_link=link)
        cleanup.callback(source.close)
        target = _native_backend()
        cleanup.callback(target.close)
        target.reset()
        assert target.entity_keys == backend.entity_keys
        # Replay the actual native inputs, not task acceptance or transport.
        with monkeypatch.context() as hooks:
            for method in ("submit_mission_commands", "step"):
                def mirror(values, send=getattr(backend, method), replay=getattr(target, method)):
                    replay(values)
                    return send(values)
                hooks.setattr(backend, method, mirror)
            _queue_task(link, "first", 0)
            initial_command, = source.poll_transport()
            source.accept(initial_command)
            source.step()
        now = source.current_snapshot.observations[0].sim_time
        _queue_task(link, "waiting", now)
        waiting, = source.poll_transport()
        _queue_task(link, "pending", now, delay_s=now)
        expected = link.snapshot()._state
        history = AirTaskReplayCheckpoint(source)
        cleanup.callback(history.close)
        owner = JointAgencyOwner.restore_continuation(history.organization)
        cleanup.callback(owner.close)
        source.close()
        link.close()
        agency.close()
        backend.close()
        before = _facts(target)
        with pytest.raises(ValueError, match="continuation_not_authorized"):
            history.resume(target, owner, **selected, link_options=topology, authorize_continuation=lambda *_: False)
        assert _facts(target) == before
        child = history.resume(target, owner, **selected, link_options=topology, authorize_continuation=lambda *_: True)
        cleanup.callback(child.command_link.close)
        cleanup.callback(child.close)
        assert _facts(target) == before and child.command_link.snapshot()._state == expected
        local, = child.delivered_messages
        assert local == waiting and local is not waiting
        for other in (waiting, replace(local)):
            with pytest.raises(ValueError, match="current_delivery_required"):
                child.discard_delivery(other)
        child.cancel("pilot")
        assert not child.accepted_tasks and child.delivered_messages == (local,)
        _grant_navigation(owner, positions, now)
        child.accept(local)
        child.step()
        late, = child.poll_transport()
        assert late.payload.task_id == "pending"
        child.accept(late)
        assert not child.delivered_messages and child.step().tasks["pilot"].task_id == "pending"


@pytest.mark.parametrize("selection", ["scope", "grant_id"])
def test_linked_navigation_report_selection_does_not_run_caller_hooks_or_overwrite_inbox(linked_navigation, selection):
    source, agency, positions, _ = linked_navigation
    source.step()
    report, incoming = source.poll_transport()
    now = source.current_snapshot.observations[0].sim_time
    _grant_status(agency, positions, now)
    _queue_task(source.command_link, "new", now)
    before = source.delivered_messages
    calls = []

    class Reentrant(str):
        def __str__(self):
            calls.append(source.poll_transport())
            return super().__str__()

        def __hash__(self):
            calls.append(source.poll_transport())
            return super().__hash__()

    options = dict(grant_id="status", scope="execution_status")
    with pytest.raises(TypeError, match="exact_report_selection_required"):
        source.admit_delivered_report(report, **dict(options, **{selection: Reentrant(options[selection])}))
    with pytest.raises(TypeError, match="information_report_required"):
        source.admit_delivered_report(incoming, **options)
    assert not calls and source.delivered_messages == before
    source.admit_delivered_report(report, **options)
    fresh, = source.poll_transport()
    assert fresh.payload.task_id == "new"
    assert source.delivered_messages == tuple(x for x in before if x is not report) + (fresh,)


@pytest.mark.parametrize("change", ["consumed", "expired", "equal-restore", "closed"])
def test_linked_navigation_stale_cursor_stops_inbox_operations_not_local_work(linked_navigation, change):
    source, _agency, _positions, _ = linked_navigation
    link, before = source.command_link, source.delivered_messages
    clock = source.current_snapshot.observations[0].sim_time
    if change == "consumed":
        _queue_task(link, "removed", clock)
        assert link.deliver(clock_s=clock)
    elif change == "expired":
        _queue_task(link, "expired", clock, delay_s=1, ttl_s=clock / 2)
        source.step()
        assert not link.deliver(clock_s=clock * 1.5) and link.counts["expired"] == 1
    elif change == "equal-restore":
        link.restore(link.snapshot())
    else:
        link.close()
    facts = _facts(source.backend)
    for operation in (source.poll_transport, lambda: source.discard_delivery(before[0]),
                      lambda: source.accept(before[0]), lambda: AirTaskReplayCheckpoint(source)):
        with pytest.raises(RuntimeError, match="transport_changed_outside_executor|command link is closed"):
            operation()
        assert source.delivered_messages == before and _facts(source.backend) == facts
    assert source.step().tasks["pilot"].task_id == "original"


@pytest.mark.parametrize("hop", [("director", "relay"), ("relay", "pilot")])
@pytest.mark.parametrize("first_right", ["command", "information"])
def test_linked_navigation_relay_recovery_separates_live_and_restored_rights(linked_navigation, hop, first_right):
    """A broken hop, usable return path and independently renewed rights at one boundary."""
    from contextlib import ExitStack

    source, agency, positions, options = linked_navigation
    link = source.command_link
    now = source.current_snapshot.observations[0].sim_time
    _grant_status(agency, positions, now)
    selection = dict(grant_id="status", scope="execution_status")
    edge = ("director", "pilot")
    organization = {node: agency.snapshot(position) for node, position in positions.items()}
    audit = agency.audit
    original, expiring = source.delivered_messages
    forward = tuple(item.sequence for item in link.pending if item.target_node_id == "pilot")
    reverse, = (item for item in link.pending if item.target_node_id == "director")
    assert len(forward) == 3 and agency.authorize_command(*edge, now, scope="platform_control")
    link.set_edge_available(*hop, available=False, clock_s=now)
    assert agency.authorize_command(*edge, now, scope="platform_control")
    assert agency.audit == audit and organization == {n: agency.snapshot(p) for n, p in positions.items()}
    assert link.pending == (reverse,)
    assert sorted(r.sequence for r in link.receipts if r.outcome == "cancelled") == sorted(forward)
    with pytest.raises(ValueError, match="transport edge is unavailable"):
        source.accept(original)
    assert source.delivered_messages == (original, expiring)

    with ExitStack() as cleanup:
        history = AirTaskReplayCheckpoint(source, include_world=True)
        cleanup.callback(history.close)
        owner = JointAgencyOwner.restore_continuation(history.organization)
        cleanup.callback(owner.close)
        child = history.restore(owner, **options)
        cleanup.callback(child.backend.close)
        cleanup.callback(child.command_link.close)
        cleanup.callback(child.close)
        history.close()
        restored = child.command_link
        local, stale = child.delivered_messages
        assert local == original and local is not original
        assert all(owner.assignment_for_node(n) == agency.assignment_for_node(n) for n in positions)
        assert not owner.authorize_command(*edge, now, scope="platform_control")
        with pytest.raises(ValueError, match="transport edge is unavailable"):
            child.accept(local)
        restored.set_edge_available(*hop, available=True, clock_s=now)
        restored.require_route(*edge)
        with pytest.raises(ValueError, match="Agency command scope rejected"):
            child.accept(local)
        assert child.delivered_messages == (local, stale)
        assert restored.pending == (reverse,) and restored.counts["cancelled"] == len(forward)

        # Same local work despite different forward connectivity and rights.
        prior, resumed = source.step(), child.step()
        assert prior.tasks == resumed.tasks and resumed.tasks["pilot"].task_id == "original"
        assert prior.decisions["pilot"].action.tobytes() == resumed.decisions["pilot"].action.tobytes()
        assert source.backend.capture_single_world().same_state_as(child.backend.capture_single_world())
        clock = resumed.snapshot.observations[0].sim_time
        live_report, = source.poll_transport()
        report, = child.poll_transport()
        assert live_report == report == reverse and report is not live_report
        live = source.admit_delivered_report(live_report, **selection)
        expected = agency.consume_information_admission(live, scope="execution_status", clock_s=clock)
        assert expected["task_id"] == "original" and expected["step_index"] == 1
        with pytest.raises(ValueError, match="missing or revoked"):
            child.admit_delivered_report(report, **selection)
        assert child.delivered_messages == (local, stale, report)

        # Exercise both admission orders: neither right implies the other.
        if first_right == "command":
            _grant_navigation(owner, positions, clock)
            child.accept(local)
            with pytest.raises(ValueError, match="missing or revoked"):
                child.admit_delivered_report(report, **selection)
            assert child.delivered_messages == (stale, report)
        _grant_status(owner, positions, clock)
        admitted = child.admit_delivered_report(report, **selection)
        assert owner.consume_information_admission(admitted, scope="execution_status", clock_s=clock) == expected
        if first_right == "information":
            with pytest.raises(ValueError, match="Agency command scope rejected"):
                child.accept(local)
            assert child.delivered_messages == (local, stale)
            _grant_navigation(owner, positions, clock)
            child.accept(local)
        with pytest.raises(ValueError, match="delivery_expired"):
            child.accept(stale)
        child.discard_delivery(stale)
        assert not child.delivered_messages and not child.poll_transport()
        assert child.step().tasks["pilot"].task_id == "inbox"
        # Renewing the child's rights does not recover the parent's route or
        # consume its outstanding entries. No cancelled send is replayed.
        with pytest.raises(ValueError, match="transport edge is unavailable"):
            link.require_route(*edge)
        assert source.delivered_messages == (original, expiring)
        assert source.accepted_tasks["pilot"].task_id == "original"
        assert link.pending == restored.pending == () and link.counts == restored.counts


@pytest.mark.parametrize("restore", [False, True])
def test_air_status_requires_real_emission_and_exact_historical_sequence(linked_navigation, restore):
    from contextlib import ExitStack

    source, agency, positions, options = linked_navigation
    clock = source.current_snapshot.observations[0].sim_time
    original, = (item for item in source.command_link.pending if item.target_node_id == "director")
    copied = replace(original.payload)
    assert copied == original.payload and copied is not original.payload
    source.command_link.send(source_node_id="pilot", target_node_id="director", payload=copied, clock_s=clock)
    copy_receipt, = source.poll_transport()
    with ExitStack() as cleanup:
        runtime, owner = source, agency
        if restore:
            history = AirTaskReplayCheckpoint(source, include_world=True)
            cleanup.callback(history.close)
            owner = JointAgencyOwner.restore_continuation(history.organization)
            cleanup.callback(owner.close)
            runtime = history.restore(owner, **options)
            cleanup.callback(runtime.backend.close)
            cleanup.callback(runtime.command_link.close)
            cleanup.callback(runtime.close)
            history.close()
        _grant_status(owner, positions, clock)
        chosen = dict(grant_id="status", scope="execution_status")
        before = runtime.delivered_messages
        candidate, = (item for item in before if item.sequence == copy_receipt.sequence)
        with pytest.raises(ValueError, match="report_not_emitted_by_selected_runtime"):
            runtime.admit_delivered_report(candidate, **chosen)
        assert before == runtime.delivered_messages
        runtime.step()
        delivery, = (item for item in runtime.poll_transport() if item.target_node_id == "director")
        assert runtime.admit_delivered_report(delivery, **chosen).report == original.payload
        if restore:
            # A receipt from the source does not license a new receiver-side send.
            runtime.command_link.send(source_node_id="pilot", target_node_id="director", payload=delivery.payload,
                                      clock_s=runtime.current_snapshot.observations[0].sim_time)
            replay, = runtime.poll_transport()
            with pytest.raises(ValueError, match="report_not_emitted_by_selected_runtime"):
                runtime.admit_delivered_report(replay, **chosen)


def test_air_report_transport_cannot_precede_declared_publication(linked_navigation):
    source, agency, positions, _ = linked_navigation
    publisher = AirAgencyReportSource(source, agency, source_position=positions["pilot"],
                                      entity_key=source.backend.entity_keys[0])
    now = source.step().snapshot.observations[0].sim_time
    source.poll_transport()
    _grant_status(agency, positions, now)
    report = publisher.emit(report_id="late-publication", clock_s=now + 0.001, classification="restricted", confidence=1)
    source.command_link.send(source_node_id="pilot", target_node_id="director", payload=report, clock_s=now)
    bad, = source.poll_transport()
    source.step()
    with pytest.raises(ValueError, match="transport_precedes_publication"):
        source.admit_delivered_report(bad, grant_id="status", scope="execution_status")
    assert bad in source.delivered_messages


def test_selected_delivery_receipts_do_not_cross_native_children_or_lie_about_time(linked_navigation):
    from contextlib import ExitStack
    import gc
    import weakref

    source, agency, positions, options = linked_navigation
    with ExitStack() as cleanup:
        history = AirTaskReplayCheckpoint(source, include_world=True)
        cleanup.callback(history.close)
        owner = JointAgencyOwner.restore_continuation(history.organization)
        cleanup.callback(owner.close)
        child = history.restore(owner, **options)
        cleanup.callback(child.backend.close)
        cleanup.callback(child.command_link.close)
        cleanup.callback(child.close)
        history.close()
        selected = dict(grant_id="status", scope="execution_status")
        results = []
        for runtime, organization in ((source, agency), (child, owner)):
            clock = runtime.step().snapshot.observations[0].sim_time
            delivery, = (entry for entry in runtime.poll_transport() if entry.target_node_id == "director")
            _grant_status(organization, positions, clock, delivery_owner=runtime)
            receipt = runtime.admit_delivered_report(delivery, **selected)
            results.append(receipt)
            assert organization.consume_information_admission(
                receipt, clock_s=clock, scope="execution_status")["task_id"] == "original"
            with pytest.raises(ValueError, match="delivery not confirmed"):
                organization.consume_information_admission(receipt, clock_s=clock + 0.01, scope="execution_status")
        parent, independent = results
        assert parent == independent and parent is not independent
        for organization, wrong in ((agency, independent), (owner, parent)):
            with pytest.raises(ValueError, match="delivery not confirmed"):
                organization.consume_information_admission(wrong, clock_s=clock, scope="execution_status")
        now = source.step().snapshot.observations[0].sim_time
        with pytest.raises(ValueError, match="delivery not confirmed"):
            agency.consume_information_admission(parent, scope="execution_status", clock_s=clock)
        assert agency.consume_information_admission(parent, scope="execution_status", clock_s=now)["step_index"] == 1
        child.close()
        with pytest.raises(ValueError, match="delivery not confirmed"):
            owner.consume_information_admission(independent, scope="execution_status", clock_s=clock)
        retained = weakref.ref(parent)
        del results, parent, wrong
        gc.collect()
        assert retained() is None
