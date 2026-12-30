from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
import gc
from types import SimpleNamespace
import weakref

import pytest

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path

ensure_repo_imports()

from python.simulation import create_scenario_backend  # noqa: E402
from python.simulation.air.scenario_runtime import AirFacadeScenarioRuntime  # noqa: E402
from python.simulation.joint.air_reporting import AirAgencyReportSource  # noqa: E402
from python.simulation.joint.facade import JointFacadeCommandRouter  # noqa: E402
from python.tasking_contracts.common.command_link import ScriptedCommandLink  # noqa: E402
from python.tasking_contracts.common.command_link import CommandLinkEnvelope  # noqa: E402
from python.tasking_contracts.joint.coordination import (  # noqa: E402
    SCRIPTED_JOINT_TASK_GRAPH_VERSION, ScriptedJointTaskGraph,
)
from python.tasking_contracts.joint.agency_lifecycle import (  # noqa: E402
    JointAgencyOwner, JointAssignment, JointEndpointRef, JointHostRef,
    JointInformationSourceRef, JointPositionRef, JointSubjectRef,
)
from python.tasking_contracts.joint.air_report_observation import (  # noqa: E402
    AIR_REPORT_RECORD_OUTPUT, AirReportObservationOwner, air_report_view,
)
from python.tasking_contracts.policy import (  # noqa: E402
    AgentBinding, PolicyDescriptor, PolicyRuntimeBinding,
)


DATABASE = resolve_repo_path("examples", "config", "database")
SCENARIO = resolve_repo_path(
    "scenarios", "air_combat", "air_combat_1v1_headon_sensor_smoke_v1.json"
)


def _agency():
    owner = JointAgencyOwner("joint-world:0")
    position = JointPositionRef("joint-world:0", "air:lead")
    subject = JointSubjectRef("joint-world:0", "pilot:lead", "inc:1")
    host = JointHostRef("joint-world:0", "air-host", "inc:1")
    endpoint = JointEndpointRef("joint-world:0", "air-endpoint", "inc:1")
    source = JointInformationSourceRef("joint-world:0", "air-source", "rev:1")
    owner.register_position(
        position=position, node_id="air:lead",
        assignment=JointAssignment(position, subject, host, endpoint, source, 1),
    )
    director = JointPositionRef("joint-world:0", "joint:director")
    commander = JointSubjectRef("joint-world:0", "commander", "inc:1")
    owner.register_position(
        position=director, node_id="joint:director",
        assignment=JointAssignment(
            director, commander, host, JointEndpointRef("joint-world:0", "director", "inc:1"),
            JointInformationSourceRef("joint-world:0", "director", "rev:1"), 1,
        ),
    )
    return owner, position, subject


def _graph():
    return ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "air.reporting",
        "task_group_id": 17, "coordination_mode": "support",
        "nodes": [dict(
            node_id=node, domain=domain, role_id=role, service_profile=domain,
            task_group_id=17, coordination_mode="support", authority_scope=scope, payload_ref=policy,
        ) for node, domain, role, scope, policy in (
            ("air:lead", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"),
            ("joint:director", "joint", "joint_coordination_director", "task_graph_coordination",
             "joint.coordination.task_graph_scripted"),
        )],
        "authority_edges": [dict(
            parent_node_id="joint:director", child_node_id="air:lead", relationship="commands",
        )],
    })


def _command_grant(owner, position, *, grant_id="native-command", scope="platform_control"):
    director = JointPositionRef("joint-world:0", "joint:director")
    return owner.issue_command_grant(
        grant_id=grant_id, grantor=owner.snapshot(director).assignment.subject,
        source_position=director, target_position=position, scope=scope,
        clock_s=0, valid_until_s=10,
    )


def _native_command(envelope):
    import ef_py
    command = ef_py.MissionCommand()
    command.active, command.command_code = True, 2
    command.cmd_heading_deg, command.cmd_altitude_m, command.cmd_speed_mps = 90, 1500, 180
    return command


def _agency_router(backend, owner, position, *, builder=_native_command, authorizer=None):
    return JointFacadeCommandRouter(
        backend, entity_key_by_node={"air:lead": backend.entity_keys[0]},
        command_builder_by_node={"air:lead": builder}, task_graph=_graph(),
        agency_owner=owner, position_by_node={"air:lead": position},
        command_authorizer=authorizer,
    )


@pytest.mark.parametrize("invalid", ["missing", "extra", "wrong_node", "inactive", "coerced_key"])
def test_agency_native_router_requires_explicit_current_destination_selection(invalid):
    backend = create_scenario_backend(backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO)
    owner, position, _subject = _agency()
    try:
        backend.reset()
        key = backend.entity_keys[0]
        positions = {"air:lead": position}
        if invalid == "missing":
            positions = {}
        elif invalid == "extra":
            positions["extra"] = position
        elif invalid == "wrong_node":
            positions["air:lead"] = JointPositionRef("joint-world:0", "joint:director")
        elif invalid == "inactive":
            owner.set_endpoint_available(position, available=False, clock_s=0)
        else:
            key = (float(key[0]), key[1])
        with pytest.raises((ValueError, TypeError)):
            JointFacadeCommandRouter(
                backend, entity_key_by_node={"air:lead": key},
                command_builder_by_node={"air:lead": _native_command}, task_graph=_graph(),
                agency_owner=owner, position_by_node=positions,
            )
    finally:
        backend.close()
        owner.close()


def test_agency_native_router_requires_current_exact_scope_and_explicit_clock():
    backend = create_scenario_backend(backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO)
    owner, position, _subject = _agency()
    built = []

    def builder(envelope):
        built.append(envelope)
        return _native_command(envelope)

    try:
        backend.reset()
        router = _agency_router(backend, owner, position, builder=builder, authorizer=lambda *_: True)
        envelope = CommandLinkEnvelope(1, "joint:director", "air:lead", 0, 0, b"intent", 2)
        before = backend.read_command_chain()["mission_commands"][0].shared_core.command_code
        with pytest.raises(ValueError, match="current clock"):
            router.route((envelope,))
        _command_grant(owner, position, grant_id="unrelated", scope="execution_status")
        with pytest.raises(ValueError, match="Agency command scope rejected"):
            router.route((envelope,), clock_s=0)
        assert not built
        assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == before
        _command_grant(owner, position)
        assert router.route((envelope,), clock_s=0) == ("air:lead",)
        assert built == [envelope]
        assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == 2
    finally:
        backend.close()
        owner.close()


@pytest.mark.parametrize("change", ["reset", "native_reset", "facade_replaced", "rehost", "succession", "unavailable", "closed"])
@pytest.mark.parametrize("boundary", ["before_route", "builder", "authorizer"])
def test_agency_native_router_fences_owner_change_before_submission(change, boundary, monkeypatch):
    import ef_py
    backend = create_scenario_backend(backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO)
    owner, position, _subject = _agency()
    submitted, built = [], []
    mutate = None

    def change_owner():
        if change == "reset":
            backend.reset()
        elif change == "native_reset":
            request = ef_py.BatchResetRequest()
            request.seeds = [23]
            backend.facade.reset_batch(request)
        elif change == "facade_replaced":
            backend.facade = ef_py.RuntimeFacade(ef_py.RuntimeBatchConfig())
        elif change == "rehost":
            owner.rehost(position, expected_assignment_revision=1,
                         host=JointHostRef("joint-world:0", "replacement", "inc:2"),
                         endpoint=JointEndpointRef("joint-world:0", "replacement", "inc:2"), clock_s=0)
            _command_grant(owner, position, grant_id="replacement-grant")
        elif change == "succession":
            successor = JointSubjectRef("joint-world:0", "replacement", "inc:2")
            owner.allow_successor(position, successor)
            owner.retire_incumbent(position, expected_assignment_revision=1, clock_s=0, reason="replacement")
            director = owner.assignment_for_node("joint:director")
            grant = owner.issue_succession_grant(
                position, grant_id="succession", grantor=director.subject, successor=successor,
                clock_s=0, valid_until_s=10, reason="selected replacement",
            )
            owner.accept_succession(grant, host=director.host,
                                    endpoint=JointEndpointRef("joint-world:0", "replacement", "inc:2"),
                                    information_source=JointInformationSourceRef("joint-world:0", "replacement", "2"),
                                    clock_s=0)
            _command_grant(owner, position, grant_id="replacement-grant")
        elif change == "unavailable":
            owner.set_endpoint_available(position, available=False, clock_s=0)
        else:
            backend.close()

    def builder(envelope):
        built.append(envelope)
        if boundary == "builder":
            change_owner()
        return _native_command(envelope)

    def authorizer(*_args):
        nonlocal mutate
        if mutate is not None:
            action, mutate = mutate, None
            action()
        return True

    try:
        backend.reset()
        native_world = backend.facade.runtime_world_ref(backend.entity_keys[0][0])
        _command_grant(owner, position)
        router = _agency_router(backend, owner, position, builder=builder, authorizer=authorizer)
        native_submit = backend.submit_mission_commands

        def submit(assignments):
            submitted.append(assignments)
            native_submit(assignments)

        monkeypatch.setattr(backend, "submit_mission_commands", submit)
        if boundary == "before_route":
            change_owner()
        elif boundary == "authorizer":
            mutate = change_owner
        envelope = CommandLinkEnvelope(1, "joint:director", "air:lead", 0, 0, b"intent", 2)
        with pytest.raises((ValueError, RuntimeError)):
            router.route((envelope,), clock_s=0)
        assert not submitted
        assert len(built) == (1 if boundary == "builder" else 0)
        if change == "reset":
            # Entity ids may change or be reused across reset. Neither case
            # grants the old router access to a new World incarnation.
            assert not backend.facade.runtime_world_ref_is_current(native_world)
            fresh = _agency_router(backend, owner, position)
            assert fresh.route((envelope,), clock_s=0) == ("air:lead",)
            assert len(submitted) == 1
            assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == 2
        elif change in {"rehost", "succession"}:
            # Fresh current rights do not revive an old physical correspondence.
            assert owner.authorize_command("joint:director", "air:lead", 0, scope="platform_control")
            fresh = _agency_router(backend, owner, position)
            assert fresh.route((envelope,), clock_s=0) == ("air:lead",)
            assert len(submitted) == 1
            assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == 2
    finally:
        backend.close()
        owner.close()


def test_agency_native_router_rechecks_prior_destination_after_later_callback(monkeypatch):
    backend = create_scenario_backend(backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO)
    owner, position, _subject = _agency()
    graph = _graph()
    second = JointPositionRef("joint-world:0", "air:wing")
    first = owner.snapshot(position).assignment
    owner.register_position(position=second, node_id="air:wing", assignment=JointAssignment(
        second, JointSubjectRef("joint-world:0", "wing", "1"), first.host,
        JointEndpointRef("joint-world:0", "wing", "1"), first.information_source, 1,
    ))
    from dataclasses import replace as replace_value
    graph = replace_value(graph, nodes=graph.nodes + (replace_value(graph.nodes[0], node_id="air:wing"),),
                          authority_edges=graph.authority_edges + (
                              replace_value(graph.authority_edges[0], child_node_id="air:wing"),))
    submitted, calls = [], []

    def authorizer(_source, target, _payload, _now):
        calls.append(target)
        if calls == ["air:lead", "air:wing", "air:lead", "air:wing"]:
            owner.set_endpoint_available(position, available=False, clock_s=0)
        return True

    try:
        backend.reset()
        _command_grant(owner, position)
        _command_grant(owner, second, grant_id="wing-command")
        router = JointFacadeCommandRouter(
            backend, entity_key_by_node=dict(zip(("air:lead", "air:wing"), backend.entity_keys)),
            command_builder_by_node={"air:lead": _native_command, "air:wing": _native_command},
            task_graph=graph, agency_owner=owner, position_by_node={"air:lead": position, "air:wing": second},
            command_authorizer=authorizer,
        )
        monkeypatch.setattr(backend, "submit_mission_commands", lambda assignments: submitted.append(assignments))
        envelopes = tuple(CommandLinkEnvelope(index, "joint:director", node, 0, 0, b"intent", 2)
                          for index, node in enumerate(("air:lead", "air:wing"), 1))
        with pytest.raises(ValueError, match="(assignment changed|scope rejected)"):
            router.route(envelopes, clock_s=0)
        assert not submitted
    finally:
        backend.close()
        owner.close()


@pytest.mark.parametrize("visible", [
    ("step_index",), ("position_m", "observation_clock_s"), ("native_contact_count",),
    ("decision_clock_s", "prior_clock_s", "observation_clock_s"),
])
def test_native_air_step_report_admits_through_agency_and_survives_opaque_transport(visible):
    backend = create_scenario_backend(
        backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO,
    )
    runtime = AirFacadeScenarioRuntime(
        backend, mission_command_factory=lambda _key, _snapshot, index: backend.read_command_chain()["mission_commands"][index],
    )
    owner, position, _subject = _agency()
    director = JointPositionRef("joint-world:0", "joint:director")
    commander = owner.snapshot(director).assignment.subject
    link = ScriptedCommandLink(
        active_node_ids=("air:lead", "joint:director"), command_edges=(("joint:director", "air:lead"),),
        transport_edges=(("joint:director", "air:lead"), ("air:lead", "joint:director")),
    )
    policy_runtime = None
    try:
        runtime.reset(23)
        source = AirAgencyReportSource(
            runtime, owner, source_position=position, entity_key=runtime.current_snapshot.entity_keys[0],
        )
        owner.issue_command_grant(
            grant_id="command:director-air", grantor=commander, source_position=director,
            target_position=position, scope="platform_control", clock_s=0, valid_until_s=2,
        )

        def command_builder(envelope):
            import ef_py
            assert envelope.payload == b"hold-course"
            command = ef_py.MissionCommand()
            command.active, command.command_code = True, 2
            command.cmd_heading_deg, command.cmd_altitude_m, command.cmd_speed_mps = 90, 1500, 180
            return command

        queued = link.send(
            source_node_id="joint:director", target_node_id="air:lead", payload=b"hold-course", clock_s=0,
        )
        delivered, = link.deliver(clock_s=0)
        assert delivered is queued
        router = JointFacadeCommandRouter(
            backend, entity_key_by_node={"air:lead": runtime.current_snapshot.entity_keys[0]},
            command_builder_by_node={"air:lead": command_builder}, task_graph=_graph(),
            agency_owner=owner, position_by_node={"air:lead": position},
        )
        router.route((delivered,), clock_s=0)
        result = runtime.step()
        report = source.emit(
            report_id="report:air:completed:1", clock_s=1.0,
            classification="restricted", confidence=1.0,
        )
        assert report.payload["kind"] == "air.completed_step_status.v1"
        assert report.payload["step_index"] == 1
        assert report.payload["position_m"] == tuple(
            getattr(result.snapshot.observations[0], name) for name in ("x", "y", "z")
        )
        assert report.payload["position_m"] != report.payload["prior_position_m"]
        native_contacts = result.snapshot.observations[0].contacts
        assert len(report.payload["native_sensor_contacts"]) == len(native_contacts)
        if native_contacts:
            assert report.payload["native_sensor_contacts"][0]["entity_id"] == native_contacts[0].id
        assert report.payload["requested_command_code"] == result.decisions[result.snapshot.entity_keys[0]].mission_command.command_code
        link.send(source_node_id="air:lead", target_node_id="joint:director", payload=report,
                  clock_s=1, delay_s=0.1, ttl_s=1)
        transported, = link.deliver(clock_s=1.1)
        assert transported.payload is report
        with pytest.raises(ValueError, match="missing or revoked"):
            owner.admit_information_report(
                transported.payload, grant_id="no-rights", recipient_position=director,
                scope="execution_status", clock_s=1.1,
            )
        grant = owner.issue_information_grant(
            grant_id="grant:air:recipient", grantor=commander,
            source_position=position, recipient_position=director, scope="execution_status",
            classification_ceiling="restricted", clock_s=1.0, valid_until_s=2.0,
            view=air_report_view("status-reader", visible),
        )
        admitted = owner.admit_information_report(
            transported.payload, grant_id=grant.grant_id, recipient_position=director,
            scope="execution_status", clock_s=1.1,
        )
        with pytest.raises(ValueError, match="requires role view"):
            owner.consume_information_admission(admitted, scope="execution_status", clock_s=1.2)
        host = owner.issue_information_grant(
            grant_id="grant:air:host", grantor=commander,
            source_position=position, recipient_position=director, scope="execution_status",
            classification_ceiling="restricted", clock_s=1.1, valid_until_s=2.0,
        )
        whole = owner.admit_information_report(
            transported.payload, grant_id=host.grant_id, recipient_position=director,
            scope="execution_status", clock_s=1.2,
        )
        consumed = owner.consume_information_admission(whole, scope="execution_status", clock_s=1.2)
        assert consumed["step_index"] == 1
        with pytest.raises(TypeError):
            consumed["position_m"] = (0, 0, 0)
        binding = AgentBinding(
            "status-reader", frozenset({"agent_observation"}),
            frozenset({AIR_REPORT_RECORD_OUTPUT.interface_ref}),
            frozenset({AIR_REPORT_RECORD_OUTPUT.authority_scope}),
        )
        view = AirReportObservationOwner(
            owner, source_position=position, recipient_position=director,
            grant_id=grant.grant_id, scope="execution_status", binding=binding,
            fields=visible, clock=lambda: 1.2,
        )
        policy = PolicyDescriptor("native-status-recorder", "1", view.observation, AIR_REPORT_RECORD_OUTPUT)

        class Recorder:
            def __init__(self):
                self.records = []

            def reset(self, *, context):
                pass

            def decide(self, *, observation, context, dt):
                self.records.append((observation, context))
                return ()

            def close(self):
                pass

        recorder = Recorder()
        policy_runtime = PolicyRuntimeBinding(
            policy, view.admit(policy, binding), recorder, bounds=(), timing="window",
        )
        policy_runtime.reset(context={})
        assert policy_runtime.decide(observation=admitted, context={}, dt=0.1) == ()
        observed, context = recorder.records[-1]
        expected = {
            "step_index": 1,
            "native_contact_count": len(native_contacts),
            "position_m": tuple(getattr(result.snapshot.observations[0], name) for name in ("x", "y", "z")),
            "decision_clock_s": 0.0, "prior_clock_s": 0.0,
            "observation_clock_s": report.observation_clock_s,
        }
        assert observed == tuple(expected[name] for name in visible)
        assert report.payload["decision_observation_version"] == report.payload["observation_version"]
        assert "decision_observation_version" not in context["observation_owner_source"]
        assert "requested_command_code" not in context["observation_owner_source"]
        assert "payload" not in context["observation_owner_source"]
        owner.rehost(
            position, expected_assignment_revision=1,
            host=JointHostRef("joint-world:0", "air-host-2", "inc:2"),
            endpoint=JointEndpointRef("joint-world:0", "air-endpoint-2", "inc:2"), clock_s=1.3,
        )
        with pytest.raises(ValueError, match="stale or source-mismatched"):
            owner.consume_information_admission(admitted, scope="execution_status", clock_s=1.4)
        with pytest.raises(ValueError, match="assignment_changed"):
            policy_runtime.decide(observation=admitted, context={}, dt=0.1)
        assert len(recorder.records) == 1
    finally:
        if policy_runtime is not None:
            policy_runtime.close()
        runtime.close()
        owner.close()
        link.close()


def test_native_sensor_contacts_flow_to_selected_agency_role_field():
    import ef_py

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

    backend = create_scenario_backend(
        backend_id="facade_batch", database_path=DATABASE, setup_factory=setup,
    )
    runtime = AirFacadeScenarioRuntime(backend)
    owner, position, _subject = _agency()
    director = JointPositionRef("joint-world:0", "joint:director")
    policy_runtime = None
    try:
        runtime.reset(42)
        source = AirAgencyReportSource(runtime, owner, source_position=position,
                                       entity_key=runtime.current_snapshot.entity_keys[0])
        result = None
        contacts = ()
        for _ in range(80):
            result = runtime.step()
            contacts = result.snapshot.observations[0].contacts
            if contacts:
                break
        assert contacts, "native sensor did not publish a contact in the bounded approach"
        report = source.emit(report_id="report:native-contact:1", clock_s=10,
                             classification="restricted", confidence=1)
        rows = report.payload["native_sensor_contacts"]
        assert len(rows) == len(contacts)
        assert rows[0]["entity_id"] == contacts[0].id
        assert rows[0]["range"] == pytest.approx(contacts[0].range)

        commander = owner.snapshot(director).assignment.subject
        grant = owner.issue_information_grant(
            grant_id="grant:native-contact:count", grantor=commander,
            source_position=position, recipient_position=director, scope="execution_status",
            classification_ceiling="restricted", clock_s=10, valid_until_s=20,
            view=air_report_view("contact-count-reader", ("native_contact_count",)),
        )
        admitted = owner.admit_information_report(
            report, grant_id=grant.grant_id, recipient_position=director,
            scope="execution_status", clock_s=10,
        )
        binding = AgentBinding(
            "contact-count-reader", frozenset({"agent_observation"}),
            frozenset({AIR_REPORT_RECORD_OUTPUT.interface_ref}),
            frozenset({AIR_REPORT_RECORD_OUTPUT.authority_scope}),
        )
        view = AirReportObservationOwner(
            owner, source_position=position, recipient_position=director,
            grant_id=grant.grant_id, scope="execution_status", binding=binding,
            fields=("native_contact_count",), clock=lambda: 10,
        )
        policy = PolicyDescriptor("native-contact-count-recorder", "1", view.observation,
                                  AIR_REPORT_RECORD_OUTPUT)

        class Recorder:
            def __init__(self):
                self.observations = []

            def reset(self, *, context):
                pass

            def decide(self, *, observation, context, dt):
                self.observations.append((observation, context))
                return ()

            def close(self):
                pass

        recorder = Recorder()
        policy_runtime = PolicyRuntimeBinding(
            policy, view.admit(policy, binding), recorder, bounds=(), timing="window",
        )
        policy_runtime.reset(context={})
        policy_runtime.decide(observation=admitted, context={}, dt=0.05)
        observed, context = recorder.observations[-1]
        assert observed == (len(contacts),)
        assert "native_sensor_contacts" not in context["observation_owner_source"]
    finally:
        if policy_runtime is not None:
            policy_runtime.close()
        runtime.close()
        owner.close()


def test_air_report_source_rejects_reset_and_stale_assignment_without_relabeling():
    backend = create_scenario_backend(
        backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO,
    )
    runtime = AirFacadeScenarioRuntime(backend)
    owner, position, _subject = _agency()
    try:
        runtime.reset(23)
        source = AirAgencyReportSource(
            runtime, owner, source_position=position, entity_key=runtime.current_snapshot.entity_keys[0],
        )
        runtime.reset(24)
        runtime.step()
        with pytest.raises(ValueError, match="episode_changed"):
            source.emit(report_id="report:stale", clock_s=1.0, classification="public", confidence=1.0)
    finally:
        runtime.close()
        owner.close()


@pytest.mark.parametrize("change", ["rehost", "retire", "unavailable", "closed", "native_reset", "backend_closed"])
def test_report_source_never_relabels_completed_values_after_owner_change(change):
    backend = create_scenario_backend(backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO)
    runtime, (owner, position, _subject) = AirFacadeScenarioRuntime(backend), _agency()
    try:
        runtime.reset(23)
        source = AirAgencyReportSource(
            runtime, owner, source_position=position, entity_key=runtime.current_snapshot.entity_keys[0],
        )
        runtime.step()
        if change == "rehost":
            owner.rehost(position, expected_assignment_revision=1,
                         host=JointHostRef("joint-world:0", "new", "inc:2"),
                         endpoint=JointEndpointRef("joint-world:0", "new", "inc:2"), clock_s=1)
        elif change == "retire":
            owner.retire_incumbent(position, expected_assignment_revision=1, clock_s=1, reason="lost")
        elif change == "unavailable":
            owner.set_endpoint_available(position, available=False, clock_s=1)
        elif change == "closed":
            owner.close()
        elif change == "native_reset":
            import ef_py
            request = ef_py.BatchResetRequest()
            request.seeds = [23]
            backend.facade.reset_batch(request)
        else:
            backend.close()
        with pytest.raises((ValueError, RuntimeError)):
            source.emit(report_id="old", clock_s=1, classification="public", confidence=1)
    finally:
        runtime.close()
        owner.close()


@pytest.mark.parametrize("failure", ["step", "no_advance", "roster", "cardinality", "wrong_entity", "nan", "terminal"])
def test_incomplete_native_step_emits_no_report_and_requires_reset(monkeypatch, failure):
    backend = create_scenario_backend(backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO)
    runtime, (owner, position, _subject) = AirFacadeScenarioRuntime(backend), _agency()
    try:
        runtime.reset(23)
        key = runtime.current_snapshot.entity_keys[0]
        source = AirAgencyReportSource(runtime, owner, source_position=position, entity_key=key)
        first = runtime.step().execution_reports[key]
        original = backend.step

        def broken(actions):
            if failure == "step":
                raise RuntimeError("test.step_failed")
            if failure == "no_advance":
                return runtime.current_snapshot
            snapshot = original(actions)
            if failure == "roster":
                return replace(snapshot, entity_keys=tuple(reversed(snapshot.entity_keys)))
            if failure == "cardinality":
                return replace(snapshot, observations=())
            if failure in {"wrong_entity", "nan"}:
                actual = snapshot.observations[0]
                invalid = SimpleNamespace(**{
                    name: getattr(actual, name) for name in ("id", "sim_time", "x", "y", "z")
                })
                if failure == "wrong_entity":
                    invalid.id = 999
                else:
                    invalid.x = float("nan")
                return replace(snapshot, observations=(invalid, *snapshot.observations[1:]))
            return snapshot

        monkeypatch.setattr(backend, "step", broken)
        if failure == "terminal":
            def failed_terminal():
                raise RuntimeError("test.terminal_failed")
            monkeypatch.setattr(runtime, "_evaluate_terminal", failed_terminal)
        with pytest.raises(RuntimeError):
            runtime.step()
        assert runtime.execution_reports == {}
        assert first.step_index == 1  # Already disclosed historical value is not rewritten.
        with pytest.raises(ValueError, match="no_completed_step"):
            source.emit(report_id="failed", clock_s=1, classification="public", confidence=1)
        with pytest.raises(RuntimeError, match="reset_required"):
            runtime.step()
    finally:
        runtime.close()
        owner.close()


def test_selected_source_requires_new_completed_step_and_keeps_no_owner_alive():
    backend = create_scenario_backend(backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO)
    runtime, (owner, position, _subject) = AirFacadeScenarioRuntime(backend), _agency()
    runtime.reset(23)
    key = runtime.current_snapshot.entity_keys[0]
    first = runtime.step().execution_reports[key]
    source = AirAgencyReportSource(runtime, owner, source_position=position, entity_key=key)
    with pytest.raises(ValueError, match="no_completed_step"):
        source.emit(report_id="earlier", clock_s=1, classification="public", confidence=1)
    with pytest.raises(FrozenInstanceError):
        first.step_index = 0
    runtime.step()
    report = source.emit(report_id="new", clock_s=1, classification="public", confidence=1)
    assert report.payload["step_index"] == 2
    native = runtime.current_snapshot.observations[0]
    before = report.payload["position_m"]
    with pytest.raises(AttributeError):
        native.x += 100
    runtime.step()
    assert report.payload["position_m"] == before
    assert report.payload["step_index"] == 2
    runtime_ref, agency_ref = weakref.ref(runtime), weakref.ref(owner)
    runtime.close()
    owner.close()
    del runtime, owner
    gc.collect()
    assert runtime_ref() is None and agency_ref() is None
    with pytest.raises(RuntimeError, match="source_owner_gone"):
        source.emit(report_id="gone", clock_s=1, classification="public", confidence=1)


def test_successor_reusing_source_requires_new_selection_and_new_native_execution():
    backend = create_scenario_backend(backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO)
    runtime, (owner, position, _subject) = AirFacadeScenarioRuntime(backend), _agency()
    try:
        runtime.reset(23)
        key = runtime.current_snapshot.entity_keys[0]
        old = AirAgencyReportSource(runtime, owner, source_position=position, entity_key=key)
        runtime.step()
        historical = old.emit(report_id="before", clock_s=1, classification="public", confidence=1)
        previous = owner.snapshot(position).assignment
        successor = JointSubjectRef(owner.owner_scope, "successor", "inc:1")
        owner.allow_successor(position, successor)
        owner.retire_incumbent(position, expected_assignment_revision=1, clock_s=1, reason="lost")
        director = owner.assignment_for_node("joint:director")
        grant = owner.issue_succession_grant(
            position, grant_id="succession:air", grantor=director.subject,
            successor=successor, clock_s=1, valid_until_s=2, reason="selected successor",
        )
        owner.accept_succession(
            grant, host=previous.host, endpoint=previous.endpoint,
            information_source=previous.information_source, clock_s=1,
        )
        with pytest.raises(ValueError, match="source_assignment_changed"):
            old.emit(report_id="relabelled", clock_s=1, classification="public", confidence=1)
        fresh = AirAgencyReportSource(runtime, owner, source_position=position, entity_key=key)
        with pytest.raises(ValueError, match="no_completed_step"):
            fresh.emit(report_id="earlier", clock_s=1, classification="public", confidence=1)
        runtime.step()
        report = fresh.emit(report_id="after", clock_s=1, classification="public", confidence=1)
        assert historical.source == report.source
        assert historical.source_assignment_revision == 1
        assert report.source_assignment_revision > historical.source_assignment_revision
        assert report.payload["step_index"] == 2
        info = owner.issue_information_grant(
            grant_id="after:information", grantor=director.subject, source_position=position,
            recipient_position=director.position, scope="execution_status",
            classification_ceiling="public", clock_s=1, valid_until_s=2,
        )
        with pytest.raises(ValueError, match="stale or source-mismatched"):
            owner.admit_information_report(
                historical, grant_id=info.grant_id, recipient_position=director.position,
                scope="execution_status", clock_s=1,
            )
        owner.admit_information_report(
            report, grant_id=info.grant_id, recipient_position=director.position,
            scope="execution_status", clock_s=1,
        )
    finally:
        runtime.close()
        owner.close()


@pytest.mark.parametrize("boundary", ["builder", "authorizer"])
def test_native_command_does_not_adopt_identical_grant_reissued_by_callback(boundary):
    backend = create_scenario_backend(backend_id="facade_batch", database_path=DATABASE, scenario_path=SCENARIO)
    owner, position, _ = _agency()
    try:
        backend.reset()
        original = _command_grant(owner, position)

        def renew(*args):
            owner.revoke_command_grant(original.grant_id, clock_s=0, reason="withdraw")
            replacement = _command_grant(owner, position)
            assert original == replacement and original is not replacement
            return True if boundary == "authorizer" else _native_command(args[0])

        router = _agency_router(backend, owner, position,
                                builder=renew if boundary == "builder" else _native_command,
                                authorizer=renew if boundary == "authorizer" else None)
        command = CommandLinkEnvelope(1, "joint:director", "air:lead", 0, 0, b"intent", 2)
        before = backend.read_command_chain()["mission_commands"][0].shared_core.command_code
        with pytest.raises(ValueError, match="Agency command scope rejected"):
            router.route((command,), clock_s=0)
        assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == before
        assert _agency_router(backend, owner, position).route((command,), clock_s=0) == ("air:lead",)
    finally:
        backend.close()
        owner.close()
