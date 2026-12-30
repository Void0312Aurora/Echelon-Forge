"""One actual non-engaging organization scene, deterministic host-input replay.

The host assembles existing owners; no test builder invents a completion,
delivery, sensor contact or successor. Human input means a recorded adapter,
not an authenticated person or a spectator interface.
"""

from __future__ import annotations

from dataclasses import replace
import json

import pytest

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path

ensure_repo_imports()

import ef_py  # noqa: E402

from python.simulation.facade_batch import FacadeBatchBackend  # noqa: E402
from python.simulation.joint.air_reporting import AirAgencyReportSource  # noqa: E402
from python.simulation.joint.air_task_replay import AirTaskReplayCheckpoint  # noqa: E402
from python.simulation.joint.air_tasking import AirAgencyTaskRuntime, AirNavigationTask  # noqa: E402
from python.simulation.joint.host_link import NativeHostRangeLink  # noqa: E402
from python.tasking_contracts.common.command_link import ScriptedCommandLink  # noqa: E402
from python.tasking_contracts.common.decision_runtime import (  # noqa: E402
    DecisionRuntimeAgent, DecisionRuntimeAgentSpec, DecisionRuntimeMemberReferenceError,
    DecisionRuntimeRoster,
)
from python.tasking_contracts.joint.agency_lifecycle import (  # noqa: E402
    JointAgencyOwner, JointAssignment, JointEndpointRef, JointHostRef,
    JointInformationSourceRef, JointPositionRef, JointSubjectRef,
)
from python.tasking_contracts.joint.air_report_observation import (  # noqa: E402
    AIR_REPORT_RECORD_OUTPUT, AirReportObservationOwner, air_report_view,
)
from python.tasking_contracts.joint.coordination import (  # noqa: E402
    SCRIPTED_JOINT_TASK_GRAPH_VERSION, ScriptedJointTaskGraph,
)
from python.tasking_contracts.policy import (  # noqa: E402
    ActionContract, AgentBinding, FieldSpec, ObservationContract, PolicyDescriptor,
    PolicyRuntimeBinding, admit_policy, project_policy_observation,
)


def _scripted_progress(observation):
    speed = 180.0 if observation[0] == 0 else 185.0
    return (90.0, 1200.0, speed, 270.0, 1200.0, 180.0)


# Independent host choices, not outputs copied from the live automation. Only
# these selected requests have a sample; a missing one has no automatic fallback.
_RECORDED_CHOICES = {
    0: (90.0, 1200.0, 180.0, 270.0, 1200.0, 180.0),
    1: (90.0, 1200.0, 185.0, 270.0, 1200.0, 180.0),
}


class _CommanderPolicy:
    def __init__(self, read_input):
        self.read_input, self.observed = read_input, []
        self.closed = False

    def reset(self, *, context):
        assert not self.closed and context["agent_id"] == "director"
        assert context["role_id"] == "navigation-commander"
        assert context["authority_scope"] == "platform_control"

    def decide(self, *, observation, context, dt):
        # Both techniques receive the same admitted progress/clock, never raw
        # native truth, report payloads, grants or spectator data.
        assert not self.closed and len(observation) == 2
        assert not {"world_truth_secret", "payload", "native_sensor_contacts", "position_m",
                    "admission", "grant", "observation_owner_source"} & set(context)
        assert context["observation_provenance"] == ("agent_observation:step_index",
                                                      "agent_observation:observation_clock_s")
        self.observed.append(tuple(observation))
        return self.read_input(observation)

    def close(self):
        assert not self.closed
        self.closed = True


def _commander_agent(mode, authorize, *, role_id="navigation-commander", on_input=None):
    """Independently negotiate the same slot. Static admission grants no live rights."""
    fields = (FieldSpec("step_index", "int64"), FieldSpec("observation_clock_s", "float64", unit="second"))
    output = ActionContract("joint.navigation_pair", 1, 0, 6, "platform_control")
    role = AgentBinding(role_id, frozenset({"agent_observation"}),
                        frozenset({output.interface_ref}), frozenset({output.authority_scope}))
    descriptor = PolicyDescriptor("recorded-commander" if mode == "recorded-input" else "scripted-commander", "1",
                                  ObservationContract("joint.navigation_progress", 1, 0, required=fields), output)
    admission = admit_policy(descriptor, role, field_catalogue={f.name: f for f in fields}, observation_version=(1, 0),
                             action_versions={output.interface_ref: (1, 0)}, action_dimensions={output.interface_ref: 6},
                             action_timings={output.interface_ref: "window"})
    choose = {"automated": _scripted_progress, "recorded-input": lambda progress: _RECORDED_CHOICES[progress[0]]}[mode]

    def read_input(observation):
        if on_input is not None:
            on_input()
        return choose(observation)

    model = _CommanderPolicy(read_input)
    binding = PolicyRuntimeBinding(descriptor, admission, model,
        bounds=((0, 360), (0, 5000), (1, 300)) * 2, timing="window", action_authorizer=authorize)
    spec = DecisionRuntimeAgentSpec("director", descriptor.policy_id, "joint", role.role_id,
                                    authority_scope=output.authority_scope)
    return DecisionRuntimeAgent(spec, binding), model


class _StatusRecorder:
    def __init__(self):
        self.observed = []

    def reset(self, *, context):
        pass

    def decide(self, *, observation, context, dt):
        facts = context["observation_owner_source"]
        assert not {"payload", "position_m", "native_sensor_contacts", "grant"} & set(facts)
        self.observed.append(observation)
        return ()

    def close(self):
        pass


def _setup(seeds, *, type_name="F-16C_Block50"):
    request = ef_py.BatchWorldSetupRequest()
    request.seeds, request.time_steps = list(seeds), [0.05]
    spawns = []
    for name, side, x, velocity, heading in (
        ("alpha", ef_py.Side.Blue, 0, 180, 90),
        ("beta", ef_py.Side.Red, 8_000, -180, 270),
    ):
        spawn = ef_py.WorldSpawnRequest()
        spawn.world_index, spawn.type_name, spawn.entity_name = 0, type_name, name
        spawn.side, spawn.x, spawn.z = side, x, 1200
        spawn.vx, spawn.heading = velocity, heading
        spawns.append(spawn)
    request.spawn_requests = spawns
    return request


def _graph():
    return ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "organization-navigation",
        "task_group_id": 1, "coordination_mode": "support",
        "nodes": [dict(node_id=node, domain=domain, role_id=role, service_profile=domain,
                       task_group_id=1, coordination_mode="support", authority_scope=scope, payload_ref=policy)
                  for node, domain, role, scope, policy in (
                      ("director", "joint", "joint_coordination_director", "task_graph_coordination",
                       "joint.coordination.task_graph_scripted"),
                      ("alpha", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"),
                      ("beta", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"))],
        "authority_edges": [dict(parent_node_id="director", child_node_id=node, relationship="commands")
                            for node in ("alpha", "beta")],
    })


def _organization():
    agency = JointAgencyOwner("organization-scene")
    positions = {node: JointPositionRef(agency.owner_scope, node) for node in ("director", "alpha", "beta", "reserve")}
    for node, position in positions.items():
        agency.register_position(position=position, node_id=node, assignment=JointAssignment(
            position, JointSubjectRef(agency.owner_scope, node, "1"), JointHostRef(agency.owner_scope, node, "1"),
            JointEndpointRef(agency.owner_scope, node, "1"), JointInformationSourceRef(agency.owner_scope, node, "1"), 1))
    return agency, positions


def _run_scene(mode, *, withdraw=None):
    agency, positions = _organization()
    graph = _graph()
    edges = (("director", "alpha"), ("director", "beta"), ("alpha", "director"), ("beta", "director"))
    link = ScriptedCommandLink(active_node_ids=positions, command_edges=edges[:2], transport_edges=edges, seed=23)
    backend = FacadeBatchBackend(database_path=resolve_repo_path("examples", "config", "database"), setup_factory=_setup)
    runtime = bound = None
    retired_agencies = []
    bindings = []
    trace = []
    try:
        backend.seed(23)
        initial = backend.reset()
        keys = dict(zip(("alpha", "beta"), initial.entity_keys))
        selected = agency.snapshot(positions["director"])
        subordinates = {node: agency.snapshot(positions[node]) for node in keys}
        assert not initial.observations[0].contacts
        runtime = AirAgencyTaskRuntime(backend, agency, task_graph=graph, entity_key_by_node=keys, command_link=link,
                                      position_by_node={node: positions[node] for node in keys})
        with pytest.raises(ValueError, match="report_source_selection_mismatch"):
            AirAgencyReportSource(runtime, agency, source_position=positions["alpha"], entity_key=keys["beta"])
        sources = {node: AirAgencyReportSource(runtime, agency, source_position=positions[node], entity_key=key)
                   for node, key in keys.items()}

        def bind_ranges():
            return NativeHostRangeLink(backend, agency, link,
                entity_key_by_node={"director": keys["alpha"], **keys}, position_by_node={n: positions[n] for n in ("director", *keys)},
                max_range_m_by_edge={edges[0]: 10_000, edges[1]: 10_000, edges[2]: 10_000, edges[3]: 7_750})

        bound = bind_ranges()
        assert [row.available for row in bound.refresh()] == [True, True, True, False]
        candidate = AirNavigationTask("not-authorized", 90, 1200, 180, 10)
        link.send(source_node_id="director", target_node_id="alpha", payload=candidate, clock_s=0)
        denied, = runtime.poll_transport()
        with pytest.raises(ValueError, match="Agency command scope rejected"):
            runtime.accept(denied)
        assert runtime.delivered_messages == (denied,)
        runtime.discard_delivery(denied)
        assert runtime.accepted_tasks == {} and backend.snapshot().observations[0].sim_time == 0

        def grants(prefix, now):
            commander = agency.snapshot(positions["director"]).assignment.subject
            for node in keys:
                agency.issue_command_grant(grant_id=f"{prefix}:{node}", grantor=commander,
                    source_position=positions["director"], target_position=positions[node], scope="platform_control",
                    clock_s=now, valid_until_s=now + 0.1)

        grants("initial", 0)
        assert all(agency.authorize_command("director", node, 0, scope="platform_control") for node in keys)

        now = 0.0
        current_input = None

        def authorize_commander(_action, context, _dt):
            # The host's intermediate numeric projection is not a read lease.
            # Recheck the same selection after the commander callback too.
            if current_input is not None:
                project_policy_observation(record_spec, record_binding.admission, current_input, optional_defaults={})
            return (context["clock_s"] == now and agency.snapshot(positions["director"]) == selected and all(
                graph.allows_command("director", node)
                and agency.authorize_command("director", node, now, scope="platform_control") for node in keys))

        original, model = _commander_agent(mode, authorize_commander)
        commanders = DecisionRuntimeRoster([original])
        bindings.append(commanders)
        commanders.reset(episode_seed=23)
        member = commanders.capture_member("director")
        bootstrap = {"step_index": 0, "observation_clock_s": 0.0, "world_truth_secret": 999}
        command = commanders.agent(member).step(observation=bootstrap, clock_s=0).action
        for index, node in enumerate(keys):
            task = AirNavigationTask(f"initial:{node}", *command[index * 3:index * 3 + 3], 10,
                                     source_assignment_revision=selected.assignment.revision)
            envelope = link.send(source_node_id="director", target_node_id=node, payload=task, clock_s=0, ttl_s=0.01)
            trace.append(("issue", node, envelope.sequence, task.heading_deg))
        assert runtime.accepted_tasks == {} and len(link.pending) == 2
        with pytest.raises(ValueError, match="current_delivery_required"):
            runtime.accept(envelope)  # send receipt, not a delivered inbox selection
        for delivered in runtime.poll_transport():
            node = delivered.target_node_id
            runtime.accept(delivered)
            # Actual receiver rejects a repeated application before another
            # native command submission; transport receipt is not execution.
            with pytest.raises(ValueError, match="duplicate_or_out_of_order"):
                runtime.accept(delivered)
            trace.append(("delivery", node, delivered.sequence))
        for core in backend.read_command_chain()["mission_commands"]:
            assert core.shared_core.active and not core.shared_core.authorization_to_fire
        for source in sources.values():
            with pytest.raises(ValueError, match="no_completed_step"):
                source.emit(report_id="premature", clock_s=0, classification="public", confidence=1)
        link.send(source_node_id="director", target_node_id="alpha", payload=candidate, clock_s=0, delay_s=1, ttl_s=0.01)
        link.send(source_node_id="director", target_node_id="beta", payload=candidate, clock_s=0, drop_prob=1)
        step = runtime.step()
        now = step.snapshot.observations[0].sim_time
        assert runtime.poll_transport() == () and link.counts["expired"] == link.counts["dropped"] == 1
        trace.append(("execution", now, tuple(r.task_id for r in step.execution_reports.values())))
        report = sources["alpha"].emit(report_id="alpha:1", clock_s=now, classification="restricted", confidence=1)
        link.send(source_node_id="alpha", target_node_id="director", payload=report, clock_s=now)
        transported, = runtime.poll_transport()
        assert transported.payload is report and report.observation_clock_s == now
        assert report.source_position == positions["alpha"]
        assert report.provenance == ("python.simulation.joint.air_tasking", "facade_batch.completed_step")
        with pytest.raises(ValueError, match="missing or revoked"):
            runtime.admit_delivered_report(transported, grant_id="reachable-without-rights", scope="execution_status")
        assert runtime.delivered_messages == (transported,)
        def grant_progress(fields):
            return agency.issue_information_grant(
                grant_id="alpha-status", grantor=selected.assignment.subject,
                source_position=positions["alpha"], recipient_position=positions["director"], scope="execution_status",
                classification_ceiling="restricted", clock_s=now, valid_until_s=10,
                view=air_report_view("commander-progress", fields), delivery_owner=runtime,
            )

        info = grant_progress(("step_index", "observation_clock_s"))
        admitted = runtime.admit_delivered_report(transported, grant_id=info.grant_id, scope="execution_status")
        assert not runtime.delivered_messages and admitted.report is report
        recorder = _StatusRecorder()
        record_role = AgentBinding("commander-progress", frozenset({"agent_observation"}),
                                  frozenset({AIR_REPORT_RECORD_OUTPUT.interface_ref}), frozenset({AIR_REPORT_RECORD_OUTPUT.authority_scope}))
        view = AirReportObservationOwner(agency, source_position=positions["alpha"], recipient_position=positions["director"],
            grant_id=info.grant_id, scope="execution_status", binding=record_role,
            fields=("step_index", "observation_clock_s"), clock=lambda: now)
        record_spec = PolicyDescriptor("commander-progress", "1", view.observation, AIR_REPORT_RECORD_OUTPUT)
        record_binding = PolicyRuntimeBinding(record_spec, view.admit(record_spec, record_role), recorder, bounds=(), timing="window")
        bindings.append(record_binding)
        record_binding.reset(context={})

        def decide_from_progress(expected, receipt):
            # Each dispatch goes through the inert role view again. In particular
            # no new member sees a predecessor's cached projection on failure.
            nonlocal current_input
            commanders.agent(expected)
            record_binding.decide(observation=receipt, context={}, dt=0.05)
            progress = dict(zip(("step_index", "observation_clock_s"), recorder.observed[-1]))
            current_input = receipt
            try:
                return commanders.agent(expected).step(observation=progress, clock_s=now)
            finally:
                current_input = None

        # A structurally identical local receipt, even one that names this
        # runtime explicitly, does not prove it crossed the selected inbox.
        assert info.requires_delivery
        with pytest.raises(ValueError, match="selected delivery owner"):
            agency.admit_information_report(report, grant_id=info.grant_id, recipient_position=positions["director"],
                                            scope="execution_status", clock_s=now)
        local = agency.admit_information_report(report, grant_id=info.grant_id, recipient_position=positions["director"],
                                                scope="execution_status", clock_s=now, delivery_owner=runtime)
        assert local == admitted and local is not admitted
        for unissued in (local, replace(admitted), replace(admitted, report=replace(report))):
            with pytest.raises(ValueError, match="delivery not confirmed"):
                decide_from_progress(member, unissued)
        assert not recorder.observed
        prior = decide_from_progress(member, admitted)
        assert recorder.observed == [(1, now)]
        assert prior.action[2] != command[2] and prior.report.decision_index == 2
        trace.append(("information", report.source_position.position_id, report.source.source_id,
                      report.source_assignment_revision, recorder.observed[-1],
                      report.published_clock_s, link.receipts[-1].clock_s, report.confidence, report.provenance))
        alternate_mode = "automated" if mode == "recorded-input" else "recorded-input"

        def withdraw_during_input():
            if withdraw in {"information", "narrowed"}:
                agency.revoke_information_grant(info.grant_id, clock_s=now, reason="withdrawn during input")
                if withdraw == "narrowed":
                    grant_progress(("step_index",))
            elif withdraw == "command":
                agency.revoke_command_grant("initial:alpha", clock_s=now, reason="withdrawn during input")

        next_agent, alternate = _commander_agent(alternate_mode, authorize_commander, on_input=withdraw_during_input)
        audit, traffic, tasks = agency.audit, (link.pending, link.receipts, link.counts), runtime.accepted_commands
        wrong, wrong_model = _commander_agent(alternate_mode, authorize_commander, role_id="other-commander")
        try:
            with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_replacement_incompatible"):
                commanders.replace_member(member, wrong)
            assert commanders.agent(member) is original and not model.closed and not wrong_model.observed
        finally:
            wrong.close()
        commanders.replace_member(member, next_agent)
        assert model.closed and original.status == "closed" and not alternate.observed
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
            decide_from_progress(member, admitted)
        with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
            commanders.capture_member("director")
        assert recorder.observed == [(1, now)] and next_agent.status == "ready"
        next_agent.reset(episode_seed=23)
        current = commanders.capture_member("director")
        if withdraw is not None:
            before = backend.facade.native_snapshot_facts(0)
            error = "owner_rejected" if withdraw == "command" else "owner_validation_failed"
            with pytest.raises(ValueError, match=error) as rejected:
                decide_from_progress(current, admitted)
            if withdraw == "information":
                assert "missing or revoked" in str(rejected.value.__cause__)
            elif withdraw == "narrowed":
                assert "fields exceed grant" in str(rejected.value.__cause__)
                agency.require_information_view(admitted, clock_s=now, scope="execution_status",
                    source_position=positions["alpha"], view=air_report_view("commander-progress", ("step_index",)))
            else:
                agency.require_information_view(admitted, clock_s=now, scope="execution_status",
                    source_position=positions["alpha"], view=info.view)
            assert agency.authorize_command("director", "alpha", now, scope="platform_control") == (withdraw != "command")
            assert agency.authorize_command("director", "beta", now, scope="platform_control")
            assert next_agent.status == "ready" and alternate.observed == [(1, now)]
            with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
                commanders.agent(current)
            assert agency.snapshot(positions["director"]) == selected
            assert (link.pending, link.receipts, link.counts) == traffic and runtime.accepted_commands == tasks
            unchanged = backend.facade.native_snapshot_facts(0)
            assert (unchanged.step, unchanged.state_digest) == (before.step, before.state_digest)
            return alternate_mode
        after = decide_from_progress(current, admitted)
        assert after.report.action_source == "decided" and after.report.decision_index == 1
        assert after.report.dt_s == 0 and after.report.clock_s == prior.report.clock_s == now
        assert after.report.policy_id != prior.report.policy_id
        assert after.report.role_id == prior.report.role_id and after.report.agent_id == prior.report.agent_id
        assert alternate.observed == [model.observed[-1]] and after.action == prior.action
        assert agency.snapshot(positions["director"]) == selected and agency.audit == audit
        assert all(agency.authorize_command("director", node, now, scope="platform_control") for node in keys)
        assert (link.pending, link.receipts, link.counts) == traffic and runtime.accepted_commands == tasks
        trace.append(("policy-parity", selected.position.position_id, alternate.observed[-1], after.action))
        # The new implementation actually directs a subordinate, not just a
        # shadow comparison. Issue and acceptance still require transport.
        followup = AirNavigationTask("relief:alpha", *after.action[:3], 10,
                                     source_assignment_revision=selected.assignment.revision)
        link.send(source_node_id="director", target_node_id="alpha", payload=followup, clock_s=now)
        assert runtime.accepted_commands == tasks
        delivered, = runtime.poll_transport()
        runtime.accept(delivered)
        assert runtime.accepted_commands["beta"] is tasks["beta"]
        assert runtime.accepted_commands["alpha"] is delivered and delivered.payload is followup
        trace.append(("policy-takeover", after.report.role_id, after.report.decision_index,
                      delivered.sequence, followup.task_id))
        # Declaring more fields in the same connected role is not a grant.
        widened = PolicyDescriptor("widened-progress", "1", ObservationContract(
            view.observation.view_ref, 1, 0, required=(*view.observation.required,
                FieldSpec("position_m", "float64", shape=(3,), unit="metre", frame="world")),
            requires_owner_input=True), AIR_REPORT_RECORD_OUTPUT)
        with pytest.raises(ValueError, match="unsupported_policy_contract"):
            view.admit(widened, record_role)
        # An independently constructed, statically compatible wider view also
        # needs current distribution rights for every requested field.
        geometry = AirReportObservationOwner(
            agency, source_position=positions["alpha"], recipient_position=positions["director"],
            grant_id=info.grant_id, scope="execution_status", binding=record_role,
            fields=("step_index", "observation_clock_s", "position_m"), clock=lambda: now,
        )
        wider_policy = geometry.admit(widened, record_role)
        assert wider_policy.admitted
        with pytest.raises(ValueError, match="fields exceed grant") as denied:
            project_policy_observation(widened, wider_policy, admitted, optional_defaults={})
        trace.append(("role-view", info.view.role_id, info.view.view_id, info.view.schema_version,
                      info.view.fields, str(denied.value)))
        with pytest.raises(TypeError, match="requires_information_admission"):
            decide_from_progress(current, dict(report.payload))
        with pytest.raises(ValueError, match="selected_recipient_or_grant_mismatch"):
            decide_from_progress(current, replace(admitted, recipient_position=positions["reserve"]))
        assert recorder.observed == [(1, now), (1, now)]
        # Endpoint outage is distinct from authority expiry and physical loss.
        link.send(source_node_id="alpha", target_node_id="director", payload=report, clock_s=now, delay_s=1)
        assert len(link.pending) == 1
        agency.set_endpoint_available(positions["director"], available=False, clock_s=now)
        assert not any(row.available for row in bound.refresh())
        with pytest.raises(ValueError, match="assignment_changed_or_unavailable"):
            decide_from_progress(current, admitted)
        assert len(alternate.observed) == 1 and len(recorder.observed) == 2
        assert not link.pending and link.counts["cancelled"] == 1
        assert graph.command_target_ids("director") == ("alpha", "beta")
        trace.append(("link-loss", now, tuple(sorted(link.counts.items()))))
        old_tasks = runtime.accepted_tasks
        for _ in range(4):
            step = runtime.step()
        now = step.snapshot.observations[0].sim_time
        assert now > 0.1 and runtime.accepted_tasks == old_tasks
        assert step.decisions["alpha"].report.action_source == "decided"
        assert step.execution_reports[keys["alpha"]].task_id == followup.task_id
        assert all(agency.snapshot(positions[n]) == subordinates[n] for n in keys)
        assert not agency.authorize_command("director", "alpha", now, scope="platform_control")
        agency.set_endpoint_available(positions["director"], available=True, clock_s=now)
        bound.refresh()
        assert runtime.poll_transport() == ()  # recovery does not retransmit
        with pytest.raises(ValueError, match="owner_rejected"):
            decide_from_progress(current, admitted)
        assert not link.pending and next_agent.status == "ready"
        next_agent.reset(episode_seed=23)
        current = commanders.capture_member("director")
        trace.append(("prior-task", now, step.decisions["alpha"].report.decision_index))
        acquired = False
        for _ in range(80):
            step = runtime.step()
            readings = bound.refresh()
            acquired = bool(step.snapshot.observations[0].contacts)
            if acquired and readings[-1].available:
                break
        assert acquired and readings[-1].available and readings[-1].distance_m <= 7_750
        assert step.snapshot.observations[0].x != initial.observations[0].x
        now = step.snapshot.observations[0].sim_time
        trace.append(("embodiment", now, readings[-1].distance_m, len(step.snapshot.observations[0].contacts)))
        sensed_report = sources["alpha"].emit(report_id="alpha:sensed", clock_s=now, classification="restricted", confidence=1)
        assert sensed_report.payload["native_sensor_contacts"]
        link.send(source_node_id="alpha", target_node_id="director", payload=sensed_report, clock_s=now)
        sensed_delivery, = runtime.poll_transport()
        sensed_admission = runtime.admit_delivered_report(sensed_delivery, grant_id=info.grant_id, scope="execution_status")
        record_binding.decide(observation=sensed_admission, context={}, dt=0.05)
        assert recorder.observed[-1] == (step.execution_reports[keys["alpha"]].step_index, now)
        assert all(len(observation) == 2 for observation in recorder.observed)
        trace.append(("rights-limited", recorder.observed[-1], tuple(f.name for f in view.observation.required)))
        # A real authorized send remains unconsumed until after succession.
        # Neither TTL, sender ordering nor continuing rights alone can distinguish it.
        grants("outgoing", now)
        prior_command = AirNavigationTask("outgoing:alpha", 65, 1300, 175, now + 1,
                                           source_assignment_revision=selected.assignment.revision)
        link.send(source_node_id="director", target_node_id="alpha", payload=prior_command, clock_s=now, ttl_s=1)
        outgoing, = runtime.poll_transport()
        successor = agency.snapshot(positions["reserve"]).assignment.subject
        agency.allow_successor(positions["director"], successor)
        agency.retire_incumbent(positions["director"], expected_assignment_revision=1, clock_s=now, reason="selected incumbent unavailable")
        assert agency.snapshot(positions["director"]).assignment is None
        step = runtime.step()  # commander loss does not erase the two valid tasks
        now = step.snapshot.observations[0].sim_time
        appointment = dict(grant_id="commander-successor", grantor=successor, successor=successor,
                           clock_s=now, valid_until_s=now + 1, reason="explicit selected eligible transition")
        withdrawn = agency.issue_succession_grant(positions["director"], **appointment)
        agency.revoke_succession_grant(withdrawn, clock_s=now, reason="reconfirm before transition")
        grant = agency.issue_succession_grant(positions["director"], **appointment)
        assert grant == withdrawn and grant is not withdrawn
        selection = dict(host=JointHostRef(agency.owner_scope, "new-headquarters", "2"),
            endpoint=JointEndpointRef(agency.owner_scope, "new-endpoint", "2"),
            information_source=JointInformationSourceRef(agency.owner_scope, "new-source", "2"), clock_s=now)
        with pytest.raises(ValueError, match="stale or revoked"):
            agency.accept_succession(withdrawn, **selection)
        assert agency.snapshot(positions["director"]).assignment is None
        assert runtime.accepted_tasks == old_tasks and runtime.delivered_messages == (outgoing,)
        replacement = agency.accept_succession(grant, **selection)
        events = tuple(event.operation for event in agency.audit if event.grant_id == grant.grant_id)
        assert events == ("issue_succession_grant", "revoke_succession_grant", "issue_succession_grant", "succession")
        assert replacement.position == selected.position and replacement.revision == 2
        assert replacement.subject != selected.assignment.subject
        assert all(agency.snapshot(positions[n]) == subordinates[n] for n in keys)
        with pytest.raises(ValueError, match="assignment_changed"):
            bound.refresh()
        with pytest.raises(ValueError, match="missing or revoked"):
            agency.consume_information_admission(admitted, scope="execution_status", clock_s=now)
        grants("successor", now)
        old_reads = len(alternate.observed)
        with pytest.raises(ValueError, match="assignment_changed"):
            decide_from_progress(current, admitted)
        assert len(alternate.observed) == old_reads
        # Even an input with no report data cannot use the successor's grant.
        with pytest.raises(ValueError, match="owner_rejected"):
            commanders.agent(current).step(observation=bootstrap, clock_s=now)
        bound.close()
        bound = bind_ranges()  # host explicitly binds the new assignment; no discovery
        bound.refresh()
        assert agency.authorize_command("director", "alpha", now, scope="platform_control")
        assert outgoing.expires_at_s > now and outgoing.sequence > runtime.accepted_commands["alpha"].sequence
        with pytest.raises(ValueError, match="source_assignment_changed"):
            runtime.accept(outgoing)
        assert runtime.accepted_tasks == old_tasks
        assert runtime.delivered_messages == (outgoing,)
        runtime.discard_delivery(outgoing)
        fresh_task = AirNavigationTask("successor:alpha", 90, 1200, 180, now + 1,
                                       source_assignment_revision=replacement.revision)
        link.send(source_node_id="director", target_node_id="alpha", payload=fresh_task, clock_s=now)
        new_delivery, = runtime.poll_transport()
        runtime.accept(new_delivery)
        assert runtime.accepted_tasks["alpha"] is fresh_task
        trace.append(("succession", replacement.position.position_id, replacement.revision, now, grant.grant_id, events))
        # Transfer the actual complete accepted population, without resetting
        # native execution or reviving the successor's command/information grants.
        # Earlier report/role bindings remain bound to the retired executor.
        receiver_agency = JointAgencyOwner.restore_continuation(agency.capture_continuation())
        retired_agencies.append(receiver_agency)
        previous = runtime
        tasks_before = runtime.accepted_tasks
        runtime = runtime.handoff(receiver_agency, task_graph=graph, entity_key_by_node=keys,
            position_by_node={node: positions[node] for node in keys},
            authorize_continuation=lambda tasks, clock: tasks == tasks_before and clock == now)
        retired_agencies[-1] = agency
        agency = receiver_agency
        assert previous._closed and runtime.accepted_tasks == tasks_before
        assert runtime.command_link is link and not runtime.delivered_messages
        assert not agency.authorize_command("director", "alpha", now, scope="platform_control")
        with pytest.raises(RuntimeError, match="closed_or_incomplete"):
            sources["alpha"].emit(report_id="retired", clock_s=now, classification="public", confidence=1)
        bound.close()
        continued_source = AirAgencyReportSource(runtime, agency, source_position=positions["alpha"],
                                                entity_key=keys["alpha"])
        trace.append(("task-handoff", tuple(sorted(runtime.accepted_tasks)), now))
        step = runtime.step()
        continued = continued_source.emit(report_id="continued", clock_s=step.snapshot.observations[0].sim_time,
                                          classification="public", confidence=1)
        assert continued.payload["task_id"] == fresh_task.task_id
        assert continued.payload["step_index"] == step.execution_reports[keys["alpha"]].step_index
        trace.append(("final", tuple((r.sim_time, r.x, r.y, r.z, r.health) for r in step.snapshot.observations),
                      tuple(sorted(link.counts.items()))))
        return trace
    finally:
        for binding in bindings:
            binding.close()
        if bound is not None:
            bound.close()
        if runtime is not None:
            runtime.close()
        backend.close()
        link.close()
        agency.close()
        for retired in retired_agencies:
            retired.close()


def test_organization_scene_replays_through_recorded_and_automated_policy_contracts(tmp_path):
    automatic = _run_scene("automated")
    replay = _run_scene("automated")
    operator = _run_scene("recorded-input")
    assert automatic == replay == operator
    assert {event[0] for event in automatic} == {
        "issue", "delivery", "execution", "information", "policy-parity", "policy-takeover", "role-view", "link-loss",
        "prior-task", "embodiment", "rights-limited", "succession", "task-handoff", "final",
    }
    (tmp_path / "organization-trace.json").write_text(json.dumps(automatic, indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize("withdraw", ["command", "information", "narrowed"])
@pytest.mark.parametrize("initial, replacement", [("recorded-input", "automated"), ("automated", "recorded-input")])
def test_organization_replacement_callback_loses_only_withdrawn_right_before_issue(initial, replacement, withdraw):
    assert _run_scene(initial, withdraw=withdraw) == replacement


def test_task_checkpoint_remaps_ordered_pair_across_two_restores(tmp_path):
    from contextlib import ExitStack
    from tests.runtime.bindings.test_unit_catalog_admission import _catalog

    # Deliberately make graph order, provider order and actual allocation differ.
    # Both commands have identical native fields: command readback alone would
    # accept a world with alpha and beta interchanged.
    request, _ = _catalog(tmp_path, [{"name": "SelectedAircraft", "type": "Aircraft"}])
    slots = {"alpha": 1, "beta": 0}
    graph = _graph()
    with ExitStack() as cleanup:
        agency, positions = _organization()
        cleanup.callback(agency.close)
        link = ScriptedCommandLink(active_node_ids=positions, command_edges=tuple(("director", n) for n in slots))
        cleanup.callback(link.close)
        backend = FacadeBatchBackend(catalog_request=request, controlled_spawn_indices=(1, 0),
            setup_factory=lambda seeds: _setup(seeds, type_name="SelectedAircraft"))
        cleanup.callback(backend.close)
        backend.reset()
        backend.reset()  # force noninitial Flecs generations before capture
        keys = {node: backend.entity_keys[slot] for node, slot in slots.items()}
        selection = dict(task_graph=graph, position_by_node={node: positions[node] for node in slots})
        source = AirAgencyTaskRuntime(backend, agency, entity_key_by_node=keys, decision_period_s=0.1, **selection)
        cleanup.callback(source.close)
        for node in slots:
            agency.issue_command_grant(grant_id=node, grantor=agency.assignment_for_node("director").subject,
                source_position=positions["director"], target_position=positions[node], scope="platform_control",
                clock_s=0, valid_until_s=2)
            link.send(source_node_id="director", target_node_id=node, clock_s=0,
                      payload=AirNavigationTask(f"hold:{node}", 90, 1200, 180, 2))
        for command in link.deliver(clock_s=0):
            source.accept(command)
        source.step()
        history = AirTaskReplayCheckpoint(source, include_world=True)
        cleanup.callback(history.close)
        owner = JointAgencyOwner.restore_continuation(history.organization)
        cleanup.callback(owner.close)
        votes = []
        selection["authorize_continuation"] = lambda tasks, now: votes.append(now) or tasks == source.accepted_tasks
        with pytest.raises(ValueError, match="replay_slot_mismatch"):
            history.restore(owner, slot_by_node={"alpha": 0, "beta": 1}, **selection)
        swapped = backend.facade.capture_single_world(backend.facade.native_snapshot_expectation(0),
                                                       [key[1] for key in reversed(backend.entity_keys)])
        other = FacadeBatchBackend.restore_single_world(swapped)
        cleanup.callback(other.close)
        assert other.facade.native_snapshot_facts(0).state_digest == backend.facade.native_snapshot_facts(0).state_digest
        assert not swapped.same_state_as(backend.capture_single_world())
        assert [o.x for o in other.snapshot().observations] == [o.x for o in reversed(backend.snapshot().observations)]
        with pytest.raises(ValueError, match="replay_native_history_mismatch"):
            history.resume(other, owner, entity_key_by_node={n: other.entity_keys[i] for n, i in slots.items()},
                           **selection)
        assert not votes
        for generation in range(2):
            child = history.restore(owner, slot_by_node=slots, **selection)
            cleanup.callback(child.backend.close)
            cleanup.callback(child.close)
            history.close()
            assert len(votes) == generation + 1
            assert child.entity_key_by_node == {n: child.backend.entity_keys[i] for n, i in slots.items()}
            assert set(child.backend.entity_keys).isdisjoint(keys.values())
            for node in slots:
                assert not owner.authorize_command("director", node, votes[-1], scope="platform_control")
            expected, actual = source.step(), child.step()
            assert backend.capture_single_world().same_state_as(child.backend.capture_single_world())
            for node, key in child.entity_key_by_node.items():
                assert actual.decisions[node].action.tobytes() == expected.decisions[node].action.tobytes()
                assert actual.execution_reports[key] == replace(expected.execution_reports[keys[node]], entity_key=key)
                assert actual.execution_reports[key].task_id == f"hold:{node}"
            if generation == 0:
                history = AirTaskReplayCheckpoint(child, include_world=True)
                cleanup.callback(history.close)
                child.close()
                child.backend.close()
                owner.close()
                owner = JointAgencyOwner.restore_continuation(history.organization)
                cleanup.callback(owner.close)


def test_whole_batch_replays_two_worlds_accepted_tasks_queue_and_held_outputs(tmp_path):
    from contextlib import ExitStack
    from tests.runtime.bindings.test_unit_catalog_admission import _catalog

    def setup(seeds):
        request = _setup(seeds, type_name="SelectedAircraft")
        request.time_steps = [0.05, 0.05]
        spawns = list(request.spawn_requests)
        spawns[1].world_index = 1
        request.spawn_requests = spawns
        return request

    manifest, _ = _catalog(tmp_path, [{"name": "SelectedAircraft", "type": "Aircraft"}])
    with ExitStack() as cleanup:
        agency, positions = _organization()
        cleanup.callback(agency.close)
        graph = _graph()
        slots = {"alpha": 1, "beta": 0}
        options = dict(active_node_ids=tuple(positions), command_edges=tuple(("director", n) for n in slots))
        link = ScriptedCommandLink(**options, seed=23)
        cleanup.callback(link.close)
        backend = FacadeBatchBackend(world_count=2, worker_threads=2, catalog_request=manifest,
                                     controlled_spawn_indices=(1, 0), setup_factory=setup)
        cleanup.callback(backend.close)
        backend.seed(91)
        backend.reset()
        backend.reset()
        assert [w for w, _ in backend.entity_keys] == [1, 0]
        (tmp_path / "selected.json").unlink()
        keys = {node: backend.entity_keys[slot] for node, slot in slots.items()}
        targets = {node: positions[node] for node in slots}
        source = AirAgencyTaskRuntime(backend, agency, task_graph=graph, entity_key_by_node=keys,
                                      position_by_node=targets, decision_period_s=0.2, command_link=link)
        cleanup.callback(source.close)
        for node in slots:
            agency.issue_command_grant(grant_id=node, grantor=agency.assignment_for_node("director").subject,
                source_position=positions["director"], target_position=positions[node], scope="platform_control",
                clock_s=0, valid_until_s=2)
            link.send(source_node_id="director", target_node_id=node, clock_s=0,
                      payload=AirNavigationTask(f"hold:{node}", 90, 1200, 180, 2))
        for item in source.poll_transport():
            source.accept(item)
        source.step()
        clock = source.step().snapshot.observations[0].sim_time
        link.send(source_node_id="director", target_node_id="alpha", clock_s=clock,
                  payload=AirNavigationTask("queued", 70, 1200, 160, 2), delay_s=0.075)
        link.send(source_node_id="director", target_node_id="beta", clock_s=clock,
                  payload=AirNavigationTask("arrived", 120, 1500, 190, 2))
        arrived, = source.poll_transport()
        with pytest.raises(ValueError, match="replay_single_world_required"):
            AirTaskReplayCheckpoint(source)
        with pytest.raises(ValueError, match="single World"):
            backend.capture_single_world()
        history = AirTaskReplayCheckpoint(source, include_world=True)
        cleanup.callback(history.close)
        checkpoint = backend.capture_world_batch()
        assert checkpoint.world_count == 2
        with pytest.raises(ValueError, match="single World"):
            FacadeBatchBackend.restore_single_world(checkpoint)
        restore = dict(task_graph=graph, slot_by_node=slots, position_by_node=targets, link_options=options)
        refused = JointAgencyOwner.restore_continuation(history.organization)
        cleanup.callback(refused.close)
        with pytest.raises(ValueError, match="continuation_not_authorized"):
            history.restore(refused, **restore, authorize_continuation=lambda *_: False)
        assert backend.capture_world_batch().same_state_as(checkpoint)
        expected = []
        for _ in range(6):
            step = source.step()
            delivery = source.poll_transport()
            expected.append((step, delivery, backend.capture_world_batch()))
        source.close()
        backend.close()
        for _ in range(2):
            owner = JointAgencyOwner.restore_continuation(history.organization)
            cleanup.callback(owner.close)
            child = history.restore(owner, **restore, authorize_continuation=lambda tasks, now: now == clock)
            cleanup.callback(child.backend.close)
            cleanup.callback(child.command_link.close)
            cleanup.callback(child.close)
            assert checkpoint.same_state_as(child.backend.capture_world_batch())
            assert [w for w, _ in child.backend.entity_keys] == [1, 0]
            assert child.delivered_messages == (arrived,) and child.delivered_messages[0] is not arrived
            with pytest.raises(RuntimeError, match="no setup recipe"):
                child.backend.reset()
            sources = set()
            for previous, deliveries, state in expected:
                current = child.step()
                assert child.poll_transport() == deliveries
                assert state.same_state_as(child.backend.capture_world_batch())
                for node, key in child.entity_key_by_node.items():
                    sources.add(current.decisions[node].report.action_source)
                    assert current.decisions[node].report == previous.decisions[node].report
                    assert current.decisions[node].action.tobytes() == previous.decisions[node].action.tobytes()
                    assert current.execution_reports[key] == replace(previous.execution_reports[keys[node]], entity_key=key)
                    assert not owner.authorize_command("director", node, clock, scope="platform_control")
            assert sources == {"held", "decided"}
            assert any(item.payload.task_id == "queued" for item in child.delivered_messages)
