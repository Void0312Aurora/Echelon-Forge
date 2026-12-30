"""Native embodiment, direct transport and accepted-task continuity together."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from types import SimpleNamespace

import pytest

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path

ensure_repo_imports()

import ef_py  # noqa: E402

from python.simulation.facade_batch import FacadeBatchBackend  # noqa: E402
from python.simulation.air.scenario_runtime import AirFacadeScenarioRuntime  # noqa: E402
from python.simulation.joint.air_reporting import AirAgencyReportSource  # noqa: E402
from python.simulation.joint.air_tasking import AirAgencyTaskRuntime, AirNavigationTask  # noqa: E402
from python.simulation.joint.host_link import NativeHostRangeLink  # noqa: E402
from python.tasking_contracts.common.command_link import ScriptedCommandLink  # noqa: E402
from python.tasking_contracts.joint.agency_lifecycle import (  # noqa: E402
    JointAgencyOwner, JointAssignment, JointEndpointRef, JointHostRef,
    JointInformationSourceRef, JointPositionRef, JointSubjectRef,
)
from python.tasking_contracts.joint.coordination import (  # noqa: E402
    SCRIPTED_JOINT_TASK_GRAPH_VERSION, ScriptedJointTaskGraph,
)


def _setup(seeds):
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = list(seeds), [0.05]
    spawns = []
    for name, x, velocity, heading in (("headquarters", 0, -180, 270), ("subordinate", 100, 180, 90)):
        spawn = ef_py.WorldSpawnRequest()
        spawn.world_index, spawn.type_name, spawn.entity_name = 0, "F-16C_Block50", name
        spawn.side, spawn.x, spawn.z = ef_py.Side.Blue, x, 1200
        spawn.vx, spawn.heading = velocity, heading
        spawns.append(spawn)
    setup.spawn_requests = spawns
    return setup


@pytest.fixture
def embodied():
    backend = FacadeBatchBackend(
        database_path=resolve_repo_path("examples", "config", "database"), setup_factory=_setup,
    )
    agency = JointAgencyOwner("embodiment")
    positions = {node: JointPositionRef("embodiment", node) for node in ("director", "hq-flight", "pilot", "reserve")}
    for node, position in positions.items():
        agency.register_position(position=position, node_id=node, assignment=JointAssignment(
            position, JointSubjectRef("embodiment", node, "1"), JointHostRef("embodiment", node, "1"),
            JointEndpointRef("embodiment", node, "1"), JointInformationSourceRef("embodiment", node, "1"), 1,
        ))
    link = ScriptedCommandLink(
        active_node_ids=positions, command_edges=(("director", "pilot"), ("director", "hq-flight")),
        transport_edges=(("director", "pilot"), ("pilot", "director"), ("director", "hq-flight"), ("reserve", "pilot")),
    )
    try:
        backend.reset()
        yield backend, agency, positions, link
    finally:
        backend.close()
        agency.close()
        link.close()


def _bind(embodied, *, ceiling=101, reverse=True):
    backend, agency, positions, link = embodied
    edges = {("director", "pilot"): ceiling}
    if reverse:
        edges[("pilot", "director")] = ceiling
    return NativeHostRangeLink(
        backend, agency, link,
        entity_key_by_node=dict(zip(("director", "pilot"), backend.entity_keys)),
        position_by_node={node: positions[node] for node in ("director", "pilot")},
        max_range_m_by_edge=edges,
    )


def _move(backend):
    actions = {}
    for key in backend.entity_keys:
        action = ef_py.PilotAction()
        action.active, action.throttle = True, 0.6
        actions[key] = action
    return backend.step(actions)


def test_native_movement_cancels_only_selected_edges_and_changes_no_agency_rights(embodied):
    backend, agency, positions, link = embodied
    bound = _bind(embodied)
    before = agency.snapshot(positions["director"])
    first, reverse = bound.refresh()
    assert first.distance_m == reverse.distance_m == 100
    assert first.available and first.clock_s == 0
    with pytest.raises(FrozenInstanceError):
        first.available = False
    lost = link.send(source_node_id="director", target_node_id="pilot", payload=b"later", clock_s=0, delay_s=1)
    unrelated = link.send(source_node_id="reserve", target_node_id="pilot", payload=b"independent", clock_s=0, delay_s=1)
    _move(backend)
    current, _ = bound.refresh()
    assert current.clock_s == pytest.approx(0.05)
    assert current.distance_m > 101 and not current.available
    assert link.pending == (unrelated,)
    assert link.receipts[-1].sequence == lost.sequence and link.receipts[-1].outcome == "cancelled"
    with pytest.raises(ValueError, match="unavailable"):
        link.require_route("director", "pilot")
    assert agency.snapshot(positions["director"]) == before
    assert not agency.authorize_command("director", "pilot", current.clock_s, scope="platform_control")


def test_native_hop_availability_cancels_explicit_relay_without_fallback_or_new_rights(embodied):
    backend, agency, positions, _direct = embodied
    hops = (("director", "reserve"), ("reserve", "pilot"))
    link = ScriptedCommandLink(
        active_node_ids=positions, command_edges=(("director", "pilot"),), transport_edges=hops,
        transport_routes={("director", "pilot"): ("director", "reserve", "pilot")},
    )
    first_key, second_key = backend.entity_keys
    bound = NativeHostRangeLink(
        backend, agency, link,
        entity_key_by_node={"director": first_key, "reserve": second_key, "pilot": second_key},
        position_by_node={node: positions[node] for node in ("director", "reserve", "pilot")},
        max_range_m_by_edge={hops[0]: 101, hops[1]: 1},
    )
    try:
        prior = {node: agency.snapshot(position) for node, position in positions.items()}
        assert all(row.available for row in bound.refresh())
        lost = link.send(source_node_id="director", target_node_id="pilot", payload=b"later", clock_s=0, delay_s=1)
        sibling = link.send(source_node_id="reserve", target_node_id="pilot", payload=b"local", clock_s=0, delay_s=1)
        _move(backend)
        first, last = bound.refresh()
        assert not first.available and last.available and first.distance_m > 101
        assert link.pending == (sibling,)
        assert link.receipts[-1].sequence == lost.sequence and link.receipts[-1].outcome == "cancelled"
        with pytest.raises(ValueError, match="unavailable"):
            link.require_route("director", "pilot")
        assert {node: agency.snapshot(position) for node, position in positions.items()} == prior
        assert not agency.authorize_command("reserve", "pilot", first.clock_s, scope="platform_control")
        assert link.deliver(clock_s=1) == (sibling,)
    finally:
        bound.close()
        link.close()


def test_real_host_binding_reserves_edges_and_close_releases_without_recovery(embodied):
    _backend, _agency, _positions, link = embodied
    bound = _bind(embodied, ceiling=50)
    assert not any(row.available for row in bound.refresh())
    before = link.snapshot()._state
    with pytest.raises(ValueError, match="edge_writer_overlap"):
        _bind(embodied, ceiling=1000)
    with pytest.raises(ValueError, match="edge_writer_overlap"):
        link.set_edge_available("director", "pilot", available=True, clock_s=0)
    assert link.snapshot()._state == before
    bound.close()
    bound.close()
    with pytest.raises(ValueError, match="unavailable"):
        link.require_route("director", "pilot")
    replacement = _bind(embodied, ceiling=100)
    assert all(row.available for row in replacement.refresh())
    assert link.deliver(clock_s=0) == ()
    replacement.close()


@pytest.mark.parametrize("transition", ["reset", "restore"])
def test_transport_replacement_requires_fresh_host_writer_without_partial_update(embodied, transition):
    _backend, _agency, _positions, link = embodied
    bound = _bind(embodied, ceiling=50)
    checkpoint = link.snapshot()
    if transition == "reset":
        link.reset()
    else:
        link.restore(checkpoint)
    before = link.snapshot()._state
    with pytest.raises(ValueError, match="edge_writer_not_current"):
        bound.refresh()
    assert link.snapshot()._state == before
    fresh = _bind(embodied, ceiling=100)
    bound.close()  # Stale close must not release the current binding.
    with pytest.raises(ValueError, match="edge_writer_overlap"):
        _bind(embodied)
    assert all(row.available for row in fresh.refresh())
    fresh.close()


def test_native_motion_changes_local_sensor_contact_and_independent_link_reachability():
    def setup(seeds):
        request = ef_py.BatchWorldSetupRequest()
        request.seeds, request.time_steps = list(seeds), [0.05]
        spawns = []
        for name, side, x, velocity, heading in (
            ("observer", ef_py.Side.Blue, 0, 180, 90),
            ("target", ef_py.Side.Red, 8_000, -180, -90),
        ):
            spawn = ef_py.WorldSpawnRequest()
            spawn.world_index, spawn.type_name, spawn.entity_name = 0, "F-16C_Block50", name
            spawn.side, spawn.x, spawn.y, spawn.z = side, x, 0, 1200
            spawn.vx, spawn.heading = velocity, heading
            spawns.append(spawn)
        request.spawn_requests = spawns
        return request

    backend = FacadeBatchBackend(
        database_path=resolve_repo_path("examples", "config", "database"), setup_factory=setup,
    )
    agency = JointAgencyOwner("native-local-sensing")
    observer = JointPositionRef("native-local-sensing", "observer")
    target = JointPositionRef("native-local-sensing", "target")
    for position, node in ((observer, "observer"), (target, "target")):
        agency.register_position(position=position, node_id=node, assignment=JointAssignment(
            position, JointSubjectRef("native-local-sensing", node, "1"),
            JointHostRef("native-local-sensing", node, "1"),
            JointEndpointRef("native-local-sensing", node, "1"),
            JointInformationSourceRef("native-local-sensing", node, "1"), 1,
        ))
    link = ScriptedCommandLink(
        active_node_ids=("observer", "target"), command_edges=(),
        transport_edges=(("observer", "target"),),
    )
    try:
        initial = backend.reset()
        observer_key, target_key = initial.entity_keys
        assert not any(contact.id == target_key[1] for contact in initial.observations[0].contacts)
        bound = NativeHostRangeLink(
            backend, agency, link,
            entity_key_by_node={"observer": observer_key, "target": target_key},
            position_by_node={"observer": observer, "target": target},
            max_range_m_by_edge={("observer", "target"): 7_750},
        )
        first, = bound.refresh()
        assert first.distance_m == 8_000 and not first.available

        acquired = None
        for _ in range(80):
            current = _move(backend)
            first, = bound.refresh()
            if any(contact.id == target_key[1] for contact in current.observations[0].contacts):
                acquired = current
            if acquired is not None and first.available:
                break
        assert acquired is not None, f"native sensor did not acquire the moving target: distance={first.distance_m}, observer_x={current.observations[0].x}, target_x={current.observations[1].x}, contacts={[contact.id for contact in current.observations[0].contacts]}"
        assert first.available and first.distance_m <= 7_750
        assert acquired.observations[0].sim_time > 0
    finally:
        backend.close()
        agency.close()
        link.close()


def test_endpoint_outage_and_recovery_keep_geometry_and_require_fresh_delivery(embodied):
    backend, agency, positions, link = embodied
    bound = _bind(embodied, ceiling=100)
    assert all(row.available for row in bound.refresh())  # inclusive range boundary
    link.send(source_node_id="director", target_node_id="pilot", payload=b"cancel", clock_s=0, delay_s=1)
    agency.set_endpoint_available(positions["director"], available=False, clock_s=0)
    assert not any(row.available for row in bound.refresh())
    assert link.pending == ()
    agency.set_endpoint_available(positions["director"], available=True, clock_s=0)
    assert all(row.available for row in bound.refresh())
    assert link.deliver(clock_s=0) == ()
    fresh = link.send(source_node_id="director", target_node_id="pilot", payload=b"fresh", clock_s=0)
    assert link.deliver(clock_s=0) == (fresh,)
    bound.close()
    with pytest.raises(RuntimeError, match="closed"):
        bound.refresh()
    assert backend.snapshot().observations[0].sim_time == 0
    assert agency.snapshot(positions["director"]).endpoint_available
    link.require_route("director", "pilot")


@pytest.mark.parametrize("change", ["reset", "native_reset", "facade_replaced", "rehost", "retire", "agency_close", "backend_close", "link_close"])
def test_changed_owner_fences_before_any_transport_update(embodied, change):
    backend, agency, positions, link = embodied
    bound = _bind(embodied)
    bound.refresh()
    pending = link.send(source_node_id="director", target_node_id="pilot", payload=b"pending", clock_s=0, delay_s=1)
    if change == "reset":
        backend.reset()
    elif change == "native_reset":
        request = ef_py.BatchResetRequest()
        request.seeds = [31]
        backend.facade.reset_batch(request)
    elif change == "facade_replaced":
        backend.facade = ef_py.RuntimeFacade(1)
    elif change == "rehost":
        agency.rehost(positions["director"], expected_assignment_revision=1,
                      host=JointHostRef("embodiment", "second", "1"), endpoint=JointEndpointRef("embodiment", "second", "1"), clock_s=0)
    elif change == "retire":
        agency.retire_incumbent(positions["director"], expected_assignment_revision=1, clock_s=0, reason="lost")
    else:
        {"agency_close": agency, "backend_close": backend, "link_close": link}[change].close()
    receipts = link.receipts
    with pytest.raises((ValueError, RuntimeError)):
        bound.refresh()
    assert link.receipts == receipts
    if change != "link_close":
        assert link.pending == (pending,)


def test_rehost_needs_explicit_new_native_selection_without_renewing_old_traffic(embodied):
    backend, agency, positions, link = embodied
    old = _bind(embodied, ceiling=50)
    assert not any(row.available for row in old.refresh())
    previous = agency.snapshot(positions["director"]).assignment
    agency.rehost(positions["director"], expected_assignment_revision=1,
                  host=JointHostRef("embodiment", "subordinate-shared-host", "1"),
                  endpoint=JointEndpointRef("embodiment", "replacement", "1"), clock_s=0)
    with pytest.raises(ValueError, match="assignment_changed"):
        old.refresh()
    old.close()
    # The host, not a string match, explicitly selects the new physical entity.
    shared = backend.entity_keys[1]
    fresh = NativeHostRangeLink(backend, agency, link,
        entity_key_by_node={"director": shared, "pilot": shared},
        position_by_node={node: positions[node] for node in ("director", "pilot")},
        max_range_m_by_edge={("director", "pilot"): 50})
    reading, = fresh.refresh()
    assert reading.available and reading.distance_m == 0
    assert agency.snapshot(positions["director"]).assignment.subject == previous.subject
    assert link.deliver(clock_s=0) == ()
    assert not agency.authorize_command("director", "pilot", 0, scope="platform_control")


@pytest.mark.parametrize("ceiling", [0, -1, True, float("nan"), float("inf")])
def test_bad_range_selection_has_no_transport_side_effects(embodied, ceiling):
    _backend, _agency, _positions, link = embodied
    with pytest.raises(ValueError, match="positive_finite_range"):
        _bind(embodied, ceiling=ceiling)
    assert link.counts == {} and link.pending == ()


def test_asymmetric_ranges_remain_direct_and_do_not_create_other_routes(embodied):
    backend, agency, positions, link = embodied
    bound = NativeHostRangeLink(backend, agency, link,
        entity_key_by_node=dict(zip(("director", "pilot"), backend.entity_keys)),
        position_by_node={node: positions[node] for node in ("director", "pilot")},
        max_range_m_by_edge={("director", "pilot"): 100, ("pilot", "director"): 99})
    forward, reverse = bound.refresh()
    assert forward.available and not reverse.available
    link.require_route("director", "pilot")
    with pytest.raises(ValueError, match="unavailable"):
        link.require_route("pilot", "director")
    with pytest.raises(ValueError, match="undeclared"):
        link.require_route("pilot", "reserve")


@pytest.mark.parametrize("invalid", ["position", "key", "unused", "undeclared", "self_edge", "empty"])
def test_bad_native_association_and_topology_do_not_publish_availability(embodied, invalid):
    backend, agency, positions, link = embodied
    keys = dict(zip(("director", "pilot"), backend.entity_keys))
    selected = {node: positions[node] for node in keys}
    ranges = {("director", "pilot"): 101}
    if invalid == "position":
        selected["pilot"] = positions["reserve"]
    elif invalid == "key":
        keys["pilot"] = (0.0, backend.entity_keys[1][1])
    elif invalid == "unused":
        keys["reserve"], selected["reserve"] = backend.entity_keys[0], positions["reserve"]
    elif invalid == "undeclared":
        keys["reserve"], selected["reserve"] = keys.pop("pilot"), selected.pop("pilot")
        ranges = {("director", "reserve"): 101}
    elif invalid == "self_edge":
        ranges = {("director", "director"): 101}
    else:
        ranges = {}
    with pytest.raises(ValueError):
        NativeHostRangeLink(backend, agency, link, entity_key_by_node=keys,
                           position_by_node=selected, max_range_m_by_edge=ranges)
    assert link.pending == link.receipts == () and link.counts == {}
    link.require_route("director", "pilot")


def test_host_selection_rejects_different_native_world_frames(embodied):
    _backend, agency, positions, link = embodied

    def setup(seeds):
        request = _setup(seeds)
        request.spawn_requests[1].world_index = 1
        return request

    backend = FacadeBatchBackend(database_path=resolve_repo_path("examples", "config", "database"),
                                 setup_factory=setup, world_count=2)
    try:
        backend.reset()
        with pytest.raises(ValueError, match="one_native_world"):
            NativeHostRangeLink(backend, agency, link,
                entity_key_by_node=dict(zip(("director", "pilot"), backend.entity_keys)),
                position_by_node={node: positions[node] for node in ("director", "pilot")},
                max_range_m_by_edge={("director", "pilot"): 101})
        assert link.pending == link.receipts == ()
    finally:
        backend.close()


def test_real_native_destruction_cancels_links_and_fences_task_execution_and_reports():
    from pathlib import Path
    from tests.runtime.bindings.air_policy_install_probe import _exercise_native_host_loss

    root = Path(resolve_repo_path("examples")).parent
    first = _exercise_native_host_loss(root)
    assert _exercise_native_host_loss(root) == first
    assert first["hp_delta"] < 0 and first["native_step"] > 1


@pytest.mark.parametrize("fault", ["dead", "nonfinite", "mismatched_id", "mismatched_clock"])
def test_observation_gate_stages_before_any_edge_update(embodied, monkeypatch, fault):
    # Fault injection tests the adapter gate only; native movement is separately
    # exercised without mocks. It does not claim a native damage/termination test.
    backend, _agency, _positions, link = embodied
    bound = _bind(embodied)
    bound.refresh()
    snapshot = backend.snapshot()
    rows = [SimpleNamespace(**{field: getattr(row, field) for field in
            ("id", "x", "y", "z", "sim_time", "health")}) for row in snapshot.observations]
    pending = link.send(source_node_id="director", target_node_id="pilot", payload=b"later", clock_s=0, delay_s=1)
    if fault == "dead":
        rows[1].health = 0
    elif fault == "nonfinite":
        rows[1].x = float("nan")
    elif fault == "mismatched_id":
        rows[1].id += 1
    else:
        rows[1].sim_time += 1
    monkeypatch.setattr(backend, "snapshot", lambda: SimpleNamespace(entity_keys=snapshot.entity_keys, observations=rows))
    if fault == "dead":
        assert not any(row.available for row in bound.refresh())
        assert link.pending == () and link.receipts[-1].outcome == "cancelled"
    else:
        with pytest.raises(ValueError, match="invalid_native_observation|synchronized_native_clock"):
            bound.refresh()
        assert link.pending == (pending,)
        link.require_route("director", "pilot")


def test_moved_report_path_and_rehost_require_new_completed_source_lineage(embodied):
    backend, agency, positions, link = embodied
    runtime = AirFacadeScenarioRuntime(backend)
    try:
        runtime.reset(23)
        bound = _bind(embodied, ceiling=130)
        bound.refresh()
        subject = agency.snapshot(positions["director"]).assignment.subject
        source = AirAgencyReportSource(runtime, agency, source_position=positions["pilot"],
                                      entity_key=backend.entity_keys[1])
        old_grant = agency.issue_information_grant(grant_id="prior-status", grantor=subject,
            source_position=positions["pilot"], recipient_position=positions["director"],
            scope="execution_status", classification_ceiling="restricted", clock_s=0, valid_until_s=1)
        first = runtime.step()
        assert all(row.available for row in bound.refresh())
        now = first.snapshot.observations[0].sim_time
        report = source.emit(report_id="prior-source", clock_s=now, classification="public", confidence=1)
        assert report.payload["position_m"] == tuple(getattr(first.snapshot.observations[1], field) for field in ("x", "y", "z"))
        link.send(source_node_id="pilot", target_node_id="director", payload=report, clock_s=now)
        delivered, = link.deliver(clock_s=now)
        prior = agency.admit_information_report(delivered.payload, grant_id=old_grant.grant_id,
            recipient_position=positions["director"], scope="execution_status", clock_s=now)
        link.send(source_node_id="pilot", target_node_id="director", payload=report, clock_s=now, delay_s=0.5)
        second = runtime.step()
        now = second.snapshot.observations[0].sim_time
        assert not any(row.available for row in bound.refresh())
        assert link.pending == () and link.receipts[-1].outcome == "cancelled"
        with pytest.raises(ValueError, match="unavailable"):
            link.send(source_node_id="pilot", target_node_id="director", payload=report, clock_s=now)
        # A detached historical admission is not evidence of present connectivity.
        assert agency.consume_information_admission(prior, scope="execution_status", clock_s=now) == report.payload
        agency.rehost(positions["pilot"], expected_assignment_revision=1,
            host=JointHostRef("embodiment", "shared-hq", "2"), endpoint=JointEndpointRef("embodiment", "replacement", "2"),
            information_source=JointInformationSourceRef("embodiment", "replacement-source", "2"), clock_s=now)
        with pytest.raises(ValueError, match="assignment_changed"):
            source.emit(report_id="mislabel", clock_s=now, classification="public", confidence=1)
        with pytest.raises(ValueError, match="stale or source-mismatched"):
            agency.consume_information_admission(prior, scope="execution_status", clock_s=now)
        with pytest.raises(ValueError, match="assignment_changed"):
            bound.refresh()
        bound.close()
        shared = backend.entity_keys[0]
        replacement_link = NativeHostRangeLink(backend, agency, link,
            entity_key_by_node={"director": shared, "pilot": shared},
            position_by_node={node: positions[node] for node in ("director", "pilot")},
            max_range_m_by_edge={("pilot", "director"): 130})
        replacement_link.refresh()
        replacement_source = AirAgencyReportSource(runtime, agency, source_position=positions["pilot"], entity_key=shared)
        with pytest.raises(ValueError, match="no_completed_step_after_selection"):
            replacement_source.emit(report_id="premature", clock_s=now, classification="public", confidence=1)
        next_step = runtime.step()
        replacement_link.refresh()
        now = next_step.snapshot.observations[0].sim_time
        replacement = replacement_source.emit(report_id="new-source", clock_s=now, classification="public", confidence=1)
        assert replacement.source != report.source and replacement.source_assignment_revision == 2
        assert report.source_assignment_revision == 1 and report.payload["step_index"] == 1
        assert replacement.payload["position_m"] == tuple(getattr(next_step.snapshot.observations[0], field) for field in ("x", "y", "z"))
        link.send(source_node_id="pilot", target_node_id="director", payload=replacement, clock_s=now)
        delivered, = link.deliver(clock_s=now)
        new_grant = agency.issue_information_grant(grant_id="new-status", grantor=subject,
            source_position=positions["pilot"], recipient_position=positions["director"],
            scope="execution_status", classification_ceiling="restricted", clock_s=now, valid_until_s=1)
        admitted = agency.admit_information_report(delivered.payload, grant_id=new_grant.grant_id,
            recipient_position=positions["director"], scope="execution_status", clock_s=now)
        assert agency.consume_information_admission(admitted, scope="execution_status", clock_s=now) == replacement.payload
    finally:
        runtime.close()


def test_native_departure_and_commander_succession_do_not_delete_subordinate_task(embodied):
    backend, agency, positions, link = embodied
    nodes = (("director", "joint", "joint_coordination_director", "task_graph_coordination", "joint.coordination.task_graph_scripted"),
             ("hq-flight", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"),
             ("pilot", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"))
    graph = ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "embodied-departure", "task_group_id": 1,
        "coordination_mode": "support", "nodes": [dict(
            node_id=node, domain=domain, role_id=role, service_profile=domain, task_group_id=1,
            coordination_mode="support", authority_scope=scope, payload_ref=policy,
        ) for node, domain, role, scope, policy in nodes],
        "authority_edges": [dict(parent_node_id="director", child_node_id=node, relationship="commands")
                            for node in ("hq-flight", "pilot")],
    })
    keys = dict(zip(("hq-flight", "pilot"), backend.entity_keys))
    runtime = AirAgencyTaskRuntime(backend, agency, task_graph=graph, entity_key_by_node=keys,
                                  position_by_node={node: positions[node] for node in keys})
    try:
        commander = agency.snapshot(positions["director"]).assignment
        prior = agency.snapshot(positions["pilot"])
        bound = _bind(embodied)
        bound.refresh()
        for node, heading in (("hq-flight", 270), ("pilot", 90)):
            agency.issue_command_grant(grant_id=node, grantor=commander.subject,
                source_position=positions["director"], target_position=positions[node],
                scope="platform_control", clock_s=0, valid_until_s=0.1)
            sent = link.send(source_node_id="director", target_node_id=node,
                             payload=AirNavigationTask(node, heading, 1200, 180, 2), clock_s=0)
            delivered, = link.deliver(clock_s=0)
            assert delivered is sent
            runtime.accept(delivered)
        first = runtime.step()
        assert not any(row.available for row in bound.refresh())
        successor = agency.snapshot(positions["reserve"]).assignment.subject
        agency.allow_successor(positions["director"], successor)
        agency.retire_incumbent(positions["director"], expected_assignment_revision=1, clock_s=0.05, reason="lost")
        grant = agency.issue_succession_grant(positions["director"], grant_id="new-incumbent",
            grantor=successor, successor=successor, clock_s=0.05, valid_until_s=1, reason="selected")
        replacement = agency.accept_succession(grant, host=commander.host, endpoint=commander.endpoint,
                                               information_source=commander.information_source, clock_s=0.05)
        assert replacement.subject != commander.subject
        with pytest.raises(ValueError, match="assignment_changed"):
            bound.refresh()
        for _ in range(4):
            current = runtime.step()
        assert current.snapshot.observations[0].sim_time > 0.1
        assert current.decisions["pilot"].report.action_source == "decided"
        assert current.snapshot.observations[1].x != first.snapshot.observations[1].x
        assert agency.snapshot(positions["pilot"]) == prior
        assert runtime.accepted_tasks["pilot"].task_id == "pilot"
        assert not agency.authorize_command("director", "pilot", 0.25, scope="platform_control")
        assert "pilot" in graph.active_node_ids()
    finally:
        runtime.close()
