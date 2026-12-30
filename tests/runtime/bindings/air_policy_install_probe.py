"""Exercise exact installed Air resource bytes through their real native consumer.

Invoke with an independently installed production wheel, from outside its source
tree, after installing the existing NumPy/Gymnasium optional dependencies.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import zipfile


def main(wheel: Path) -> None:
    import ef_py
    from python.rl.runtime import air_policy as owner
    from python.rl.runtime.air_continuation import (
        capture_air_policy_checkpoint, restore_air_policy_checkpoint,
    )
    from python.simulation.air.observation import build_air_scripted_observation
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeRoster
    from python.tasking_contracts.policy_checkpoint_resource import PolicyCheckpointLoadError

    assert sys.flags.isolated, "invoke with python -I"
    root = Path(owner.__file__).resolve().parents[3]
    assert root.is_relative_to(Path(sys.prefix).resolve()), root
    assert not Path.cwd().resolve().is_relative_to(root)
    assert Path(ef_py.__file__).resolve().is_relative_to(root)
    assert not hasattr(ef_py, "SimulationKernel")
    assert not hasattr(ef_py, "WorldBatchRuntime")
    with zipfile.ZipFile(wheel) as archive:
        for path in (owner.AIR_EXECUTION_ARTIFACT, owner.AIR_EXECUTION_DESCRIPTOR):
            assert path.resolve().is_relative_to(root)
            assert archive.read(path.relative_to(root).as_posix()) == path.read_bytes()

    facade = ef_py.RuntimeFacade(1)
    assert facade.load_database(str(root / "examples/config/database"))
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = [23], [0.05]
    spawn = ef_py.WorldSpawnRequest()
    spawn.world_index, spawn.type_name, spawn.entity_name = 0, "F-16C_Block50", "Pilot"
    spawn.side, spawn.z, spawn.vy = ef_py.Side.Blue, 1200, 220
    setup.spawn_requests = [spawn]
    entity_id, = facade.apply_world_setup(setup).entity_ids
    ref = ef_py.WorldEntityRef()
    ref.world_index, ref.entity_id = 0, entity_id

    def observe():
        return build_air_scripted_observation(
            facade.get_agent_observations_batch([ref])[0],
            facade.get_instrument_states_batch([ref])[0],
        )

    def create(**updates):
        options = dict(
            policy_id=owner.AIR_EXECUTION_CHECKPOINT.policy_id,
            artifact=owner.AIR_EXECUTION_ARTIFACT.read_bytes(),
            action_authorizer=lambda *_: True,
            instrument_state=lambda: facade.get_instrument_states_batch([ref])[0],
        )
        options.update(updates)
        return owner.create_air_execution_policy_agent(**options)

    agent = create(decision_period_s=0.2)
    roster = DecisionRuntimeRoster([agent])
    child = None
    try:
        assert agent.model.checkpoint_resource_pin == owner.AIR_EXECUTION_DESCRIPTOR_PIN
        agent.reset(context={"observation": observe(), "phase_name": "stable_flight"}, episode_seed=23)
        # Both independently selected files are needed; changed bytes cannot
        # select another profile or damage an already loaded private controller.
        for bad, error_type, code in (
            ({"descriptor": owner.AIR_EXECUTION_DESCRIPTOR.read_bytes() + b" "},
             ValueError, "policy.checkpoint_static_descriptor_pin_mismatch"),
            ({"artifact": owner.AIR_EXECUTION_ARTIFACT.read_bytes() + b" "},
             PolicyCheckpointLoadError, "policy.checkpoint_artifact_digest_mismatch"),
        ):
            try:
                rejected = create(**bad)
            except error_type as exc:
                assert str(exc).partition(":")[0] == code, str(exc)
            else:
                rejected.close()
                raise AssertionError("installed Air owner admitted changed resource bytes")
        for tick in range(4):
            observation = observe()
            action = agent.step(
                observation={name: observation[name].tolist() for name in ("instruments", "mission")},
                clock_s=tick * 0.05, context={"phase_name": "stable_flight"},
            ).action
            assignment = ef_py.WorldPilotActionAssignment()
            assignment.world_index, assignment.entity_id, assignment.action = 0, entity_id, action
            facade.set_pilot_actions_batch([assignment])
            facade.step_batch()
        assert facade.native_snapshot_facts().step == 4
        # Continue real installed private controllers, scheduler cadence and
        # detached held output through a separately admitted fresh binding.
        checkpoint = capture_air_policy_checkpoint(roster, roster.capture_member(agent.spec.agent_id))
        child = restore_air_policy_checkpoint(
            checkpoint, artifact=owner.AIR_EXECUTION_ARTIFACT.read_bytes(),
            descriptor=owner.AIR_EXECUTION_DESCRIPTOR.read_bytes(),
            action_authorizer=lambda *_: True,
            instrument_state=lambda: facade.get_instrument_states_batch([ref])[0],
            authorization_context={"clock_s": facade.get_agent_observations_batch([ref])[0].sim_time},
        )
        for tick in range(4, 10):
            observation = observe()
            options = dict(
                observation={name: observation[name].tolist() for name in ("instruments", "mission")},
                clock_s=tick * 0.05, context={"phase_name": "stable_flight"},
            )
            first, second = agent.step(**options), child.step(**options)
            assert first.report == second.report
            assert first.action is not second.action
            assert {name: getattr(first.action, name) for name in dir(first.action) if not name.startswith("_")} == {
                name: getattr(second.action, name) for name in dir(second.action) if not name.startswith("_")
            }
    finally:
        if child is not None:
            child.close()
        roster.close()
    # The separately selected observation publisher uses the existing built-in
    # native closure, not the external F-16 catalog loaded above.
    observed = ef_py.RuntimeFacade(1)
    builtin = ef_py.BatchWorldSetupRequest()
    spawn = ef_py.WorldSpawnRequest()
    spawn.type_name, spawn.entity_name, spawn.z = "Aircraft", "Observed", 2000.0
    builtin.spawn_requests = [spawn]
    ref = ef_py.WorldEntityRef()
    ref.entity_id, = observed.apply_world_setup(builtin).entity_ids
    request = ef_py.ObservationBatchRequest()
    request.refs = [ref]
    publication = observed.publish_observation_packet(request)
    assert publication.packet.agent_observations[0].z == 2000.0
    assert observed.observation_publication_is_current(publication)
    next_publication = observed.publish_observation_packet(request)
    assert next_publication.binding_generation == publication.binding_generation
    assert next_publication.publication_index == publication.publication_index + 1
    assert not observed.observation_publication_is_current(publication)
    from python.experiment.numeric_observation_adapter import read_agent_observation_packet
    from python.experiment.runtime_facade_observation import RuntimeFacadeAgentObservationProvider

    def publication_request(refs, **flags):
        selected = ef_py.ObservationBatchRequest()
        selected.refs = refs
        selected.include_agent_observations = flags["include_agent_observations"]
        selected.include_instrument_states = flags["include_instrument_states"]
        return selected

    provider = RuntimeFacadeAgentObservationProvider(
        observed, lambda _handle, _agent: ref, ("pilot",),
        publication_request_factory=publication_request,
    )
    numeric = read_agent_observation_packet(
        provider.observation_packet_reader(), ref, agent_id="pilot", fields=("z",),
    )
    assert numeric.values.tolist() == [2000.0]
    assert numeric.packet_id.startswith("obs:binding:")
    assert numeric.observation_version.endswith(":native_step:0")
    observed.step_batch()
    assert not observed.observation_publication_is_current(next_publication)
    _exercise_installed_joint_continuation(agency_enabled=False)
    _exercise_installed_joint_continuation(agency_enabled=True)
    _exercise_installed_air_joint_continuation()
    _exercise_installed_air_report(root)
    _exercise_installed_host_link(root)
    _exercise_native_host_loss(root)
    assert not any(name.partition(".")[0] in {"torch", "stable_baselines3", "tests", "tools"}
                   for name in sys.modules)
    print("Installed Air pins, continuation, native advance, observation publication, Joint/Agency and composed native/Air/Joint continuation, bounded delegation, current native command routing, disconnected accepted navigation task, fresh navigation World with queue and inbox, native host-range link/rehost/source lineage, real native host loss with task/report fences, completed-step report and current role-limited Policy observation passed")


def _select_local_execution_links(facade, entity_keys):
    """Choose immediate local execution explicitly, before issuing any task."""
    import ef_py

    # The built-in Aircraft already has a delayed native link. is_agent only
    # supplies a link for units without one; enqueue is not activation.
    local_links = []
    for world_index, entity_id in entity_keys:
        assignment = ef_py.WorldCommandLinkAssignment()
        assignment.world_index, assignment.entity_id = world_index, entity_id
        assignment.latency_s, assignment.drop_probability = 0, 0
        local_links.append(assignment)
    facade.set_command_links_batch(local_links)


def _exercise_native_host_loss(root, *, seed=20260516):
    """Real maintained launch/effects deletion, not a synthetic health override.

    This generic Aircraft surrogate proves engineering lifecycle isolation only,
    not calibrated combat lethality. Native damage owns deletion; Agency facts
    remain unchanged until an explicit host decision. No automatic task handoff.
    """
    import ef_py
    from python.simulation.facade_batch import FacadeBatchBackend
    from python.simulation.joint.air_reporting import AirAgencyReportSource
    from python.simulation.joint.air_tasking import AirAgencyTaskRuntime, AirNavigationTask
    from python.simulation.joint.host_link import NativeHostRangeLink
    from python.tasking_contracts.common.command_link import ScriptedCommandLink
    from python.tasking_contracts.joint.agency_lifecycle import (
        JointAgencyOwner, JointAssignment, JointEndpointRef, JointHostRef,
        JointInformationSourceRef, JointPositionRef, JointSubjectRef,
    )
    from python.tasking_contracts.joint.coordination import (
        SCRIPTED_JOINT_TASK_GRAPH_VERSION, ScriptedJointTaskGraph,
    )

    def setup(seeds):
        request = ef_py.BatchWorldSetupRequest()
        request.seeds, request.time_steps = list(seeds), [0.05]
        spawns = []
        for name, kind, side, y, vy, heading in (
            ("shooter", "F-16C_Block50", ef_py.Side.Blue, 0, 230, 0),
            ("host", "Aircraft", ef_py.Side.Red, 12000, -160, 180),
        ):
            spawn = ef_py.WorldSpawnRequest()
            spawn.world_index, spawn.type_name, spawn.entity_name = 0, kind, name
            spawn.side, spawn.y, spawn.z = side, y, 7000
            spawn.vy, spawn.heading = vy, heading
            spawn.ammo_override_enabled = True
            spawn.max_missiles = spawn.missiles_remaining = 4
            spawn.weapon_cooldown_override_enabled = True
            spawn.weapon_cooldown_s, spawn.weapon_last_fire_time = 0.75, -1
            spawns.append(spawn)
        request.spawn_requests = spawns
        return request

    backend = FacadeBatchBackend(database_path=str(root / "examples/config/database"), setup_factory=setup)
    agency = JointAgencyOwner("native-loss")
    positions = {node: JointPositionRef("native-loss", node) for node in ("director", "shooter", "pilot")}
    for node, position in positions.items():
        agency.register_position(position=position, node_id=node, assignment=JointAssignment(
            position, JointSubjectRef("native-loss", node, "1"), JointHostRef("native-loss", node, "1"),
            JointEndpointRef("native-loss", node, "1"), JointInformationSourceRef("native-loss", node, "1"), 1,
        ))
    graph = ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "host-loss-navigation", "task_group_id": 1,
        "coordination_mode": "support", "nodes": [dict(
            node_id=node, domain=domain, role_id=role, service_profile=domain, task_group_id=1,
            coordination_mode="support", authority_scope=scope, payload_ref=policy,
        ) for node, domain, role, scope, policy in (
            ("director", "joint", "joint_coordination_director", "task_graph_coordination", "joint.coordination.task_graph_scripted"),
            ("shooter", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"),
            ("pilot", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"),
        )], "authority_edges": [dict(parent_node_id="director", child_node_id=node, relationship="commands")
                                 for node in ("shooter", "pilot")],
    })
    link = ScriptedCommandLink(active_node_ids=positions, command_edges=(("director", "shooter"), ("director", "pilot")),
                               transport_edges=(("director", "shooter"), ("director", "pilot"), ("pilot", "director")))
    runtime = bound = None
    try:
        backend.seed(seed)
        initial = backend.reset()
        shooter, pilot = initial.entity_keys
        _select_local_execution_links(backend.facade, initial.entity_keys)
        selected = dict(zip(("shooter", "pilot"), initial.entity_keys))
        for node in selected:
            agency.issue_command_grant(grant_id=node, grantor=agency.assignment_for_node("director").subject,
                source_position=positions["director"], target_position=positions[node], scope="platform_control",
                clock_s=0, valid_until_s=100)
        runtime = AirAgencyTaskRuntime(backend, agency, task_graph=graph, entity_key_by_node=selected,
                                      position_by_node={node: positions[node] for node in selected})
        bound = NativeHostRangeLink(backend, agency, link,
            entity_key_by_node={"director": shooter, "pilot": pilot},
            position_by_node={node: positions[node] for node in ("director", "pilot")},
            max_range_m_by_edge={("director", "pilot"): 20000, ("pilot", "director"): 20000})
        assert all(row.available for row in bound.refresh())
        accepted = {}
        for node, heading in (("shooter", 0), ("pilot", 180)):
            task = AirNavigationTask(node, heading, 7000, 230 if node == "shooter" else 160, 100)
            link.send(source_node_id="director", target_node_id=node, payload=task, clock_s=0)
            envelope, = link.deliver(clock_s=0)
            runtime.accept(envelope)
            accepted[node] = task
        source = AirAgencyReportSource(runtime, agency, source_position=positions["pilot"], entity_key=pilot)
        runtime.step()
        historical = source.emit(report_id="prior-live", clock_s=runtime.current_snapshot.observations[0].sim_time,
                                 classification="public", confidence=1)
        assignments = {node: agency.snapshot(position) for node, position in positions.items()}
        command = ef_py.MissionCommand()
        command.active, command.command_code, command.authorization_to_fire = True, 2, True
        command.assigned_target_id = command.assigned_target_track_id = pilot[1]
        command.engagement_authority_holder_id = shooter[1]
        backend.submit_mission_commands({shooter: command})
        fire = ef_py.PilotAction()
        fire.active, fire.throttle, fire.master_arm, fire.fire_weapon = True, 1, True, True
        # Select the actual installed authored loadout, without scanning ambient
        # paths or inventing a second production catalog interpreter.
        import json
        definition = json.loads((root / "examples/config/database/aircraft/units/f16c_block50.json").read_text())
        fire.weapon_select_id = min(int(key) for key, stores in definition["default_loadout"].items()
                                   if "AIM-120C-7" in (stores if isinstance(stores, list) else [stores]))
        hold = ef_py.PilotAction()
        hold.active, hold.throttle = True, 1
        backend.step({shooter: fire, pilot: hold})
        launched = backend.export_engagement_events(entity_keys=(shooter,))
        assert any(row.accepted and row.selected_munition == "AIM-120C-7" for row in launched.launch_events)
        pending = link.send(source_node_id="pilot", target_node_id="director", payload=historical,
                            clock_s=backend.snapshot().observations[0].sim_time, delay_s=100)
        destroyed = None
        for _ in range(600):
            current = backend.step({shooter: hold, pilot: hold})
            packet = backend.export_engagement_events(entity_keys=(shooter,))
            destroyed = next((row for row in packet.damage_reports if row.destroyed and row.target.entity_id == pilot[1]), None)
            if destroyed is not None:
                break
        assert destroyed is not None and destroyed.hp_delta < 0
        live, lost = current.observations
        assert live.health > 0 and lost.health == 0 and live.sim_time == lost.sim_time > 0.1
        assert (lost.x, lost.y, lost.z) == (0, 0, 0)
        assert not any(row.available for row in bound.refresh())
        assert link.pending == () and link.receipts[-1].outcome == "cancelled"
        assert pending.sequence == link.receipts[-1].sequence
        before = backend.facade.native_snapshot_facts(0)
        for operation in (lambda: source.emit(report_id="after-loss", clock_s=live.sim_time, classification="public", confidence=1),
                          lambda: runtime.accept(envelope), runtime.step):
            try:
                operation()
            except ValueError as exc:
                assert "native_host_lost" in str(exc), exc
            else:
                raise AssertionError("dead native host crossed the task/report gate")
        after = backend.facade.native_snapshot_facts(0)
        assert before.state_digest == after.state_digest and before.step == after.step
        assert runtime.accepted_tasks == accepted and runtime.execution_reports == {}
        assert historical.payload["step_index"] == 1
        assert {node: agency.snapshot(position) for node, position in positions.items()} == assignments
        assert agency.authorize_command("director", "pilot", live.sim_time, scope="platform_control")
        return dict(report_id=destroyed.report_id, hp_delta=destroyed.hp_delta, loss_time=live.sim_time,
                    pending_cancelled=pending.sequence, native_step=before.step)
    finally:
        if bound is not None:
            bound.close()
        if runtime is not None:
            runtime.close()
        link.close()
        agency.close()
        backend.close()


def _exercise_installed_agency_router(runtime, agency, positions):
    """Installed current grants/assignment/World checks precede real native submit."""
    import ef_py
    from python.simulation.joint.facade import JointFacadeCommandRouter
    from python.tasking_contracts.common.command_link import CommandLinkEnvelope
    from python.tasking_contracts.joint.agency_lifecycle import JointEndpointRef, JointHostRef
    from python.tasking_contracts.joint.coordination import (
        SCRIPTED_JOINT_TASK_GRAPH_VERSION, ScriptedJointTaskGraph,
    )

    backend = runtime.backend
    graph = ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "installed.native-command",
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
    built = []

    def command(envelope):
        built.append(envelope)
        value = ef_py.MissionCommand()
        value.active, value.command_code = True, 2
        value.cmd_heading_deg, value.cmd_altitude_m, value.cmd_speed_mps = 90, 1500, 180
        return value

    def router():
        return JointFacadeCommandRouter(
            backend, entity_key_by_node={"air:lead": backend.entity_keys[0]},
            command_builder_by_node={"air:lead": command}, task_graph=graph,
            agency_owner=agency, position_by_node={"air:lead": positions["air:lead"]},
        )

    def grant(name):
        return agency.issue_command_grant(
            grant_id=name, grantor=agency.snapshot(positions["joint:director"]).assignment.subject,
            source_position=positions["joint:director"], target_position=positions["air:lead"],
            scope="platform_control", clock_s=0, valid_until_s=10,
        )

    envelope = CommandLinkEnvelope(1, "joint:director", "air:lead", 0, 0, b"installed-intent", 2)

    def rejected(selected):
        count = len(built)
        before = backend.read_command_chain()["mission_commands"][0].shared_core.command_code
        try:
            selected.route((envelope,), clock_s=0)
        except (ValueError, RuntimeError):
            pass
        else:
            raise AssertionError("installed router admitted stale World/assignment or absent rights")
        assert len(built) == count
        assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == before

    selected = router()
    rejected(selected)
    grant("installed:native:original")
    assert selected.route((envelope,), clock_s=0) == ("air:lead",)
    assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == 2
    old_assignment = agency.snapshot(positions["air:lead"]).assignment
    agency.rehost(
        positions["air:lead"], expected_assignment_revision=old_assignment.revision,
        host=JointHostRef(agency.owner_scope, "explicit-replacement", "inc:2"),
        endpoint=JointEndpointRef(agency.owner_scope, "explicit-replacement", "inc:2"), clock_s=0,
    )
    grant("installed:native:replacement")
    rejected(selected)
    selected = router()
    assert selected.route((envelope,), clock_s=0) == ("air:lead",)
    world = backend.facade.runtime_world_ref(backend.entity_keys[0][0])
    runtime.reset(23)
    assert not backend.facade.runtime_world_ref_is_current(world)
    rejected(selected)
    assert router().route((envelope,), clock_s=0) == ("air:lead",)
    _exercise_installed_navigation_history(agency, positions, graph)
    _exercise_installed_accepted_task(backend, agency, positions, graph)
    runtime.reset(23)


def _exercise_installed_navigation_history(agency, positions, graph):
    """Restore a built-in World, in-flight status and unconsumed replacement together."""
    from contextlib import ExitStack

    import ef_py
    from python.simulation.facade_batch import FacadeBatchBackend
    from python.simulation.joint.air_reporting import AirAgencyReportSource
    from python.simulation.joint.air_task_replay import AirTaskReplayCheckpoint
    from python.simulation.joint.air_tasking import AirAgencyTaskRuntime, AirNavigationTask
    from python.tasking_contracts.common.command_link import ScriptedCommandLink
    from python.tasking_contracts.joint.agency_lifecycle import JointAgencyOwner

    lead, director = "air:lead", "joint:director"
    topology = dict(active_node_ids=(lead, director), command_edges=((director, lead),),
                    transport_edges=((director, lead), (lead, director)))
    selection = dict(task_graph=graph, position_by_node={lead: positions[lead]})
    facade = ef_py.RuntimeFacade(1)
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = [23], [0.05]
    spawn = ef_py.WorldSpawnRequest()
    spawn.type_name, spawn.entity_name, spawn.z, spawn.vy = "Aircraft", "Restored", 1200, 220
    spawn.side, spawn.is_agent = ef_py.Side.Blue, True
    setup.spawn_requests = [spawn]
    entity, = facade.apply_world_setup(setup).entity_ids
    # Configure only the original World. Both restores must keep this setting;
    # the separate Python transport still delays the historical report.
    _select_local_execution_links(facade, ((0, entity),))
    snapshot = facade.capture_single_world(facade.native_snapshot_expectation(0), [entity])
    with ExitStack() as cleanup:
        backend = FacadeBatchBackend.restore_single_world(snapshot)
        cleanup.callback(backend.close)
        link = ScriptedCommandLink(**topology)
        cleanup.callback(link.close)
        source = AirAgencyTaskRuntime(backend, agency, **selection, command_link=link,
                                      entity_key_by_node={lead: backend.entity_keys[0]})
        cleanup.callback(source.close)
        publisher = AirAgencyReportSource(source, agency, source_position=positions[lead],
                                           entity_key=backend.entity_keys[0])
        task = AirNavigationTask("installed-hold", 75, 1350, 180, 1)
        link.send(source_node_id=director, target_node_id=lead, clock_s=0, payload=task)
        first, = source.poll_transport()
        source.accept(first)
        now = source.step().snapshot.observations[0].sim_time
        report = publisher.emit(report_id="installed-history", clock_s=now, classification="restricted", confidence=1)
        link.send(source_node_id=lead, target_node_id=director, clock_s=now, delay_s=now, payload=report)
        replacement = AirNavigationTask("installed-turn", 110, 1350, 180, 1)
        link.send(source_node_id=director, target_node_id=lead, clock_s=now, payload=replacement)
        waiting, = source.poll_transport()
        assert waiting.payload == replacement and tuple(item.payload for item in link.pending) == (report,)
        history = AirTaskReplayCheckpoint(source, include_world=True)
        cleanup.callback(history.close)
        expected = backend.capture_single_world()
        source.close()
        link.close()
        backend.close()
        owner = JointAgencyOwner.restore_continuation(history.organization)
        cleanup.callback(owner.close)
        child = history.restore(owner, **selection, slot_by_node={lead: 0}, link_options=topology,
            authorize_continuation=lambda tasks, clock: tasks == {lead: task} and clock == now)
        cleanup.callback(child.backend.close)
        cleanup.callback(child.command_link.close)
        cleanup.callback(child.close)
        history.close()
        assert child.backend.capture_single_world().same_state_as(expected)
        local, = child.delivered_messages
        assert local == waiting and local is not waiting and not child.poll_transport()
        try:
            child.accept(local)
        except ValueError as error:
            assert "Agency command scope rejected" in str(error)
        else:
            raise AssertionError("restored transport carried command authority")
        assert child.delivered_messages == (local,)
        grantor = owner.assignment_for_node(director).subject
        owner.issue_command_grant(grant_id="turn", grantor=grantor, source_position=positions[director],
            target_position=positions[lead], scope="platform_control", clock_s=now, valid_until_s=1)
        child.accept(local)
        result = child.step()
        assert result.tasks[lead] == replacement
        assert result.execution_reports[child.entity_key_by_node[lead]].task_id == replacement.task_id
        clock = result.snapshot.observations[0].sim_time
        historical, = child.poll_transport()
        assert historical.payload == report
        assert historical.payload.source_position == positions[lead]
        owner.issue_information_grant(grant_id="status", grantor=grantor, source_position=positions[lead],
            recipient_position=positions[director], scope="status", classification_ceiling="restricted",
            clock_s=clock, valid_until_s=1)
        receipt = child.admit_delivered_report(historical, grant_id="status", scope="status")
        assert owner.consume_information_admission(receipt, scope="status", clock_s=clock)["task_id"] == task.task_id
        assert not child.delivered_messages


def _exercise_installed_accepted_task(backend, agency, positions, graph):
    from python.simulation.joint.air_tasking import AirAgencyTaskRuntime, AirNavigationTask
    from python.tasking_contracts.common.command_link import ScriptedCommandLink
    from python.tasking_contracts.joint.agency_lifecycle import JointAgencyOwner

    link = ScriptedCommandLink(
        active_node_ids=("joint:director", "air:lead"),
        command_edges=(("joint:director", "air:lead"),),
    )
    task_runtime = AirAgencyTaskRuntime(
        backend, agency, task_graph=graph, entity_key_by_node={"air:lead": backend.entity_keys[0]},
        position_by_node={"air:lead": positions["air:lead"]},
    )
    receiver_agency = None
    try:
        task = AirNavigationTask("installed-course", 80, 1400, 190, 0.1)
        link.send(source_node_id="joint:director", target_node_id="air:lead", payload=task, clock_s=0, ttl_s=0.01)
        delivered, = link.deliver(clock_s=0)
        task_runtime.accept(delivered)
        before = backend.snapshot().observations[0]
        link.set_edge_available("joint:director", "air:lead", available=False, clock_s=0)
        agency.set_endpoint_available(positions["air:lead"], available=False, clock_s=0)
        agency.revoke_command_grant("installed:native:replacement", clock_s=0, reason="withdraw command authority")
        task_runtime.step()
        receiver_agency = JointAgencyOwner.restore_continuation(agency.capture_continuation())
        original = task_runtime
        task_runtime = task_runtime.handoff(receiver_agency, task_graph=graph,
            entity_key_by_node={"air:lead": backend.entity_keys[0]},
            position_by_node={"air:lead": positions["air:lead"]},
            authorize_continuation=lambda tasks, clock: tasks == {"air:lead": task} and clock > 0)
        assert original._closed and not receiver_agency.authorize_command(
            "joint:director", "air:lead", backend.snapshot().observations[0].sim_time, scope="platform_control")
        result = task_runtime.step()
        after = result.snapshot.observations[0]
        assert after.sim_time >= 0.1
        assert (after.x, after.y, after.z) != (before.x, before.y, before.z)
        assert result.tasks["air:lead"] is task
        assert result.decisions["air:lead"].report.action_source == "decided"
        try:
            task_runtime.step()
        except ValueError as error:
            assert "task.expired" in str(error)
        else:
            raise AssertionError("installed accepted task survived its exclusive deadline")
        assert backend.snapshot().observations[0].sim_time == after.sim_time
    finally:
        task_runtime.close()
        if receiver_agency is not None:
            receiver_agency.close()
        link.close()
        agency.set_endpoint_available(positions["air:lead"], available=True, clock_s=0.1)


def _exercise_installed_air_report(root):
    """Actual installed native execution -> immutable report -> current access."""
    import ef_py
    from python.simulation.air.scenario_runtime import AirFacadeScenarioRuntime
    from python.simulation.facade_batch import FacadeBatchBackend
    from python.simulation.joint.air_reporting import AirAgencyReportSource
    from python.tasking_contracts.common.command_link import ScriptedCommandLink
    from python.tasking_contracts.joint.agency_lifecycle import (
        JointAgencyOwner, JointAssignment, JointEndpointRef, JointHostRef,
        JointInformationSourceRef, JointPositionRef, JointSubjectRef,
    )
    from python.tasking_contracts.joint.air_report_observation import (
        AIR_REPORT_RECORD_OUTPUT, AirReportObservationOwner, air_report_view,
    )
    from python.tasking_contracts.policy import AgentBinding, PolicyDescriptor, PolicyRuntimeBinding

    def setup(seeds):
        request = ef_py.BatchWorldSetupRequest()
        request.seeds, request.time_steps = list(seeds), [0.05]
        spawn = ef_py.WorldSpawnRequest()
        spawn.type_name, spawn.entity_name, spawn.z, spawn.vy = "F-16C_Block50", "ReportPilot", 1200, 220
        spawn.side, spawn.is_agent = ef_py.Side.Blue, True
        request.spawn_requests = [spawn]
        return request

    backend = FacadeBatchBackend(database_path=str(root / "examples/config/database"), setup_factory=setup)
    runtime = AirFacadeScenarioRuntime(backend)
    agency = JointAgencyOwner("installed:report-world")
    positions, subjects = {}, {}
    for node in ("air:lead", "joint:director"):
        positions[node] = JointPositionRef(agency.owner_scope, node)
        subjects[node] = JointSubjectRef(agency.owner_scope, node, "inc:1")
        agency.register_position(
            position=positions[node], node_id=node, assignment=JointAssignment(
                positions[node], subjects[node], JointHostRef(agency.owner_scope, node, "inc:1"),
                JointEndpointRef(agency.owner_scope, node, "inc:1"),
                JointInformationSourceRef(agency.owner_scope, node, "rev:1"), 1,
            ),
        )
    link = ScriptedCommandLink(
        active_node_ids=("air:lead", "joint:director"), command_edges=(),
        transport_edges=(("air:lead", "joint:director"),),
    )
    policy_runtime = None
    try:
        runtime.reset(23)
        _exercise_installed_agency_router(runtime, agency, positions)
        key, = backend.entity_keys
        selected = AirAgencyReportSource(runtime, agency, source_position=positions["air:lead"], entity_key=key)
        result = runtime.step()
        native = result.snapshot.observations[0]
        now = float(native.sim_time)
        report = selected.emit(report_id="installed:air:1", clock_s=now, classification="restricted", confidence=0.8)
        assert report.source_position == positions["air:lead"]
        assert report.payload["position_m"] == (native.x, native.y, native.z)
        assert report.observation_clock_s == now and 0 < now < 0.1
        assert report.payload["position_m"] != report.payload["prior_position_m"]
        link.send(source_node_id="air:lead", target_node_id="joint:director", payload=report, clock_s=now)
        delivered, = link.deliver(clock_s=now)

        def issue_view(fields):
            return agency.issue_information_grant(
                grant_id="installed:air:status", grantor=subjects["joint:director"],
                source_position=positions["air:lead"], recipient_position=positions["joint:director"],
                scope="execution_status", classification_ceiling="restricted", clock_s=now, valid_until_s=1,
                view=air_report_view("installed-status-reader", fields),
            )

        grant = issue_view(("step_index", "position_m"))
        admission = agency.admit_information_report(
            delivered.payload, grant_id=grant.grant_id, recipient_position=positions["joint:director"],
            scope="execution_status", clock_s=now,
        )
        try:
            agency.consume_information_admission(admission, scope="execution_status", clock_s=now)
        except ValueError as error:
            assert "requires role view" in str(error)
        else:
            raise AssertionError("installed view grant exposed whole report")
        binding = AgentBinding(
            "installed-status-reader", frozenset({"agent_observation"}),
            frozenset({AIR_REPORT_RECORD_OUTPUT.interface_ref}),
            frozenset({AIR_REPORT_RECORD_OUTPUT.authority_scope}),
        )
        view = AirReportObservationOwner(
            agency, source_position=positions["air:lead"], recipient_position=positions["joint:director"],
            grant_id=grant.grant_id, scope="execution_status", binding=binding,
            fields=("step_index", "position_m"), clock=lambda: now,
        )
        policy = PolicyDescriptor("installed-report-recorder", "1", view.observation, AIR_REPORT_RECORD_OUTPUT)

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
        assert policy_runtime.decide(observation=admission, context={}, dt=now) == ()
        assert recorder.records[-1][0] == (1, (native.x, native.y, native.z))
        assert "requested_command_code" not in repr(recorder.records[-1][1])
        assert "payload" not in recorder.records[-1][1]["observation_owner_source"]
        agency.revoke_information_grant(grant.grant_id, clock_s=now, reason="reduce fields")
        narrowed = issue_view(("step_index",))
        try:
            policy_runtime.decide(observation=admission, context={}, dt=now)
        except ValueError as error:
            assert "fields exceed grant" in str(error)
        else:
            raise AssertionError("installed Policy widened the replacement grant")
        agency.require_information_view(admission, scope="execution_status", clock_s=now,
                                        source_position=positions["air:lead"], view=narrowed.view)
        agency.revoke_information_grant(grant.grant_id, clock_s=now, reason="withdrawn")
        try:
            agency.consume_information_admission(admission, scope="execution_status", clock_s=now)
        except ValueError as error:
            assert "revoked" in str(error)
        else:
            raise AssertionError("installed completed-step report bypassed current grant")
        try:
            policy_runtime.decide(observation=admission, context={}, dt=now)
        except ValueError as error:
            assert "revoked" in str(error)
        else:
            raise AssertionError("installed Policy observation bypassed revoked information grant")
        assert len(recorder.records) == 1
        runtime.reset(23)
        runtime.step()
        try:
            selected.emit(report_id="old-episode", clock_s=now, classification="public", confidence=1)
        except ValueError as error:
            assert "episode_changed" in str(error)
        else:
            raise AssertionError("installed report source survived episode replacement")
    finally:
        if policy_runtime is not None:
            policy_runtime.close()
        runtime.close()
        agency.close()
        link.close()


def _exercise_installed_host_link(root):
    """Use installed native motion and report owners, never source test helpers."""
    import ef_py
    from python.simulation.facade_batch import FacadeBatchBackend
    from python.simulation.air.scenario_runtime import AirFacadeScenarioRuntime
    from python.simulation.joint.air_reporting import AirAgencyReportSource
    from python.simulation.joint.host_link import NativeHostRangeLink
    from python.tasking_contracts.common.command_link import ScriptedCommandLink
    from python.tasking_contracts.joint.agency_lifecycle import (
        JointAgencyOwner, JointAssignment, JointEndpointRef, JointHostRef,
        JointInformationSourceRef, JointPositionRef, JointSubjectRef,
    )

    def setup(seeds):
        request = ef_py.BatchWorldSetupRequest()
        request.seeds, request.time_steps = list(seeds), [0.05]
        spawns = []
        for name, x, velocity, heading in (("hq", 0, -180, 270), ("pilot", 100, 180, 90)):
            spawn = ef_py.WorldSpawnRequest()
            spawn.type_name, spawn.entity_name = "F-16C_Block50", name
            spawn.side, spawn.x, spawn.z = ef_py.Side.Blue, x, 1200
            spawn.vx, spawn.heading = velocity, heading
            spawns.append(spawn)
        request.spawn_requests = spawns
        return request

    backend = FacadeBatchBackend(database_path=str(root / "examples/config/database"), setup_factory=setup)
    runtime = AirFacadeScenarioRuntime(backend)
    agency = JointAgencyOwner("installed:embodiment")
    positions = {node: JointPositionRef(agency.owner_scope, node) for node in ("hq", "pilot")}
    for node, position in positions.items():
        agency.register_position(position=position, node_id=node, assignment=JointAssignment(
            position, JointSubjectRef(agency.owner_scope, node, "1"), JointHostRef(agency.owner_scope, node, "1"),
            JointEndpointRef(agency.owner_scope, node, "1"), JointInformationSourceRef(agency.owner_scope, node, "1"), 1,
        ))
    link = ScriptedCommandLink(active_node_ids=positions, command_edges=(("hq", "pilot"),),
                              transport_edges=(("hq", "pilot"), ("pilot", "hq")))
    try:
        runtime.reset(29)
        bound = NativeHostRangeLink(backend, agency, link,
            entity_key_by_node=dict(zip(("hq", "pilot"), backend.entity_keys)), position_by_node=positions,
            max_range_m_by_edge={("hq", "pilot"): 130, ("pilot", "hq"): 130})
        assert all(row.available for row in bound.refresh())
        prior_link = link.snapshot()._state
        try:
            link.set_edge_available("hq", "pilot", available=False, clock_s=0)
        except ValueError as error:
            assert "edge_writer_overlap" in str(error)
        else:
            raise AssertionError("installed direct writer bypassed host availability scope")
        assert link.snapshot()._state == prior_link
        source = AirAgencyReportSource(runtime, agency, source_position=positions["pilot"], entity_key=backend.entity_keys[1])
        subject = agency.snapshot(positions["hq"]).assignment.subject
        agency.issue_information_grant(grant_id="status", grantor=subject,
            source_position=positions["pilot"], recipient_position=positions["hq"], scope="execution_status",
            classification_ceiling="restricted", clock_s=0, valid_until_s=1)
        first = runtime.step()
        now = first.snapshot.observations[0].sim_time
        assert all(row.available for row in bound.refresh())
        report = source.emit(report_id="prior", clock_s=now, classification="public", confidence=1)
        link.send(source_node_id="pilot", target_node_id="hq", payload=report, clock_s=now)
        delivered, = link.deliver(clock_s=now)
        admission = agency.admit_information_report(delivered.payload, grant_id="status",
            recipient_position=positions["hq"], scope="execution_status", clock_s=now)
        link.send(source_node_id="pilot", target_node_id="hq", payload=report, clock_s=now, delay_s=0.5)
        second = runtime.step()
        now = second.snapshot.observations[0].sim_time
        assert not any(row.available for row in bound.refresh())
        assert link.pending == () and link.receipts[-1].outcome == "cancelled"
        assert agency.consume_information_admission(admission, scope="execution_status", clock_s=now) == report.payload
        assert not agency.authorize_command("hq", "pilot", now, scope="platform_control")
        agency.rehost(positions["pilot"], expected_assignment_revision=1,
            host=JointHostRef(agency.owner_scope, "shared", "2"), endpoint=JointEndpointRef(agency.owner_scope, "replacement", "2"),
            information_source=JointInformationSourceRef(agency.owner_scope, "replacement-source", "2"), clock_s=now)
        for operation, code in (
            (bound.refresh, "assignment_changed"),
            (lambda: source.emit(report_id="mislabel", clock_s=now, classification="public", confidence=1), "assignment_changed"),
            (lambda: agency.consume_information_admission(admission, scope="execution_status", clock_s=now), "stale or source-mismatched"),
        ):
            try:
                operation()
            except ValueError as error:
                assert code in str(error)
            else:
                raise AssertionError("installed host/rehost boundary admitted stale binding")
        bound.close()
        key = backend.entity_keys[0]
        fresh = NativeHostRangeLink(backend, agency, link,
            entity_key_by_node={node: key for node in positions}, position_by_node=positions,
            max_range_m_by_edge={("pilot", "hq"): 130})
        assert fresh.refresh()[0].available
        fresh_source = AirAgencyReportSource(runtime, agency, source_position=positions["pilot"], entity_key=key)
        result = runtime.step()
        fresh.refresh()
        now = result.snapshot.observations[0].sim_time
        updated = fresh_source.emit(report_id="new", clock_s=now, classification="public", confidence=1)
        assert updated.source != report.source and updated.source_assignment_revision == 2
        assert updated.payload["position_m"] == tuple(getattr(result.snapshot.observations[0], field) for field in ("x", "y", "z"))
        world = backend.facade.runtime_world_ref(0)
        runtime.reset(29)
        assert not backend.facade.runtime_world_ref_is_current(world)
        try:
            fresh.refresh()
        except ValueError as error:
            assert "native_world_changed" in str(error)
        else:
            raise AssertionError("installed host binding survived native reset")
    finally:
        runtime.close()
        agency.close()
        link.close()


def _exercise_installed_joint_continuation(*, agency_enabled):
    """Exercise installed concrete codecs, not copied source-tree test helpers."""
    import numpy as np
    from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
    from python.tasking_contracts.joint.coordination import (
        JOINT_SCRIPTED_MODEL_REGISTRY, SCRIPTED_JOINT_TASK_GRAPH_VERSION, ScriptedJointTaskGraph,
    )
    from python.tasking_contracts.joint.runtime import ScriptedJointRuntimeConsumer
    from python.tasking_contracts.joint.agency_lifecycle import (
        JointAgencyOwner, JointAssignment, JointEndpointRef, JointHostRef,
        JointInformationReport, JointInformationSourceRef, JointPositionRef, JointSubjectRef,
    )
    from python.tasking_contracts.naval.execution import NAVAL_SCRIPTED_MODEL_REGISTRY

    from dataclasses import replace

    graph = ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "installed.joint.continuation",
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
        "authority_edges": [dict(parent_node_id="joint:director", child_node_id="air:lead", relationship="commands")],
    })
    # Both ingress paths must enforce v1 before any receiver creates an agent.
    for change in ({"version": "scripted_joint_task_graph.v2"}, {"task_group_id": 17.5},
                   {"nodes": graph.nodes[1:]}):
        try:
            replace(graph, **change)
        except ValueError:
            pass
        else:
            raise AssertionError("installed Joint selection accepted an incompatible replacement")
    observations = {"joint:director": {}, "naval:screen": None, "air:lead": {
        "instruments": np.zeros(42, dtype=np.float32),
        "mission": np.asarray([1, 90, 1000, 120], dtype=np.float32),
    }}
    agency, positions, subjects, sources = None, {}, {}, {}
    if agency_enabled:
        scope = "installed:agency"
        agency = JointAgencyOwner(scope)
        for node in graph.active_node_ids():
            positions[node] = JointPositionRef(scope, node)
            subjects[node] = JointSubjectRef(scope, node, "inc:1")
            sources[node] = JointInformationSourceRef(scope, node, "rev:1")
            agency.register_position(position=positions[node], node_id=node, assignment=JointAssignment(
                positions[node], subjects[node], JointHostRef(scope, node, "inc:1"),
                JointEndpointRef(scope, node, "inc:1"), sources[node], 1,
            ))
        agency.issue_command_grant(
            grant_id="installed:command", grantor=subjects["joint:director"],
            source_position=positions["joint:director"], target_position=positions["air:lead"],
            scope="platform_control", clock_s=0, valid_until_s=5,
        )
    source = ScriptedJointRuntimeConsumer(
        graph, registries={"air": AIR_SCRIPTED_MODEL_REGISTRY, "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
                           "joint": JOINT_SCRIPTED_MODEL_REGISTRY},
        factory_kwargs_by_node={"air:lead": {"action_dim": 17}},
        agency_owner=agency,
    )
    child = None
    try:
        source.reset(context_by_node={"air:lead": {"observation": observations["air:lead"]}}, episode_seed=43)
        intent = source.step(observations=observations, clock_s=0)["joint:director"].action
        delivered = source.route_intent(intent, clock_s=0.1, ttl_s=2)[0]
        source.step(observations=observations, clock_s=0.25)
        queued = source.route_intent(intent, clock_s=0.25, delay_s=1, ttl_s=3)[0]
        checkpoint = source.snapshot()
        receiver = None
        if agency_enabled:
            try:
                ScriptedJointRuntimeConsumer.from_checkpoint(checkpoint, graph=graph, command_authorizer=None)
            except ValueError as exc:
                assert "current_agency_owner_required" in str(exc)
            else:
                raise AssertionError("installed Agency history downgraded to static authority")
            receiver = JointAgencyOwner.restore_continuation(checkpoint.agency_history)
            assert not receiver.authorize_command("joint:director", "air:lead", 0.25)
            receiver_command = receiver.issue_command_grant(
                grant_id="installed:receiver:command", grantor=subjects["joint:director"],
                source_position=positions["joint:director"], target_position=positions["air:lead"],
                scope="platform_control", clock_s=0.25, valid_until_s=5, delegation_depth=1,
            )
        child = ScriptedJointRuntimeConsumer.from_checkpoint(
            checkpoint, graph=graph, command_authorizer=None, agency_owner=receiver,
        )
        assert child.pending_command_inboxes == {"air:lead": (delivered,)}
        assert child.command_link.pending == (queued,)
        for clock in (0.5, 1, 1.5, 2):
            expected = source.step(observations=observations, clock_s=clock)
            actual = child.step(observations=observations, clock_s=clock)
            for node in expected:
                assert actual[node].report == expected[node].report
                if node == "joint:director":
                    assert actual[node].action == expected[node].action
                else:
                    assert actual[node].action is not expected[node].action
                    np.testing.assert_array_equal(actual[node].action, expected[node].action)
            assert child.pending_command_inboxes == source.pending_command_inboxes
            assert child.command_link.receipts == source.command_link.receipts
        if agency_enabled:
            delegated = receiver.delegate_command_grant(
                receiver_command, grant_id="installed:delegated", grantor=subjects["joint:director"],
                delegate_position=positions["naval:screen"], clock_s=2, valid_until_s=4,
            )
            assert delegated.parent_grant is receiver_command
            assert delegated.delegation_depth == 0
            assert receiver.authorize_command("naval:screen", "air:lead", 2, scope="platform_control")
            assert not receiver.authorize_command("naval:screen", "air:lead", 2, scope="unrelated")
            historical = JointAgencyOwner.restore_continuation(receiver.capture_continuation())
            assert not historical.authorize_command("naval:screen", "air:lead", 2)
            historical.close()
            receiver.revoke_command_grant(receiver_command.grant_id, clock_s=2, reason="withdraw parent")
            assert not receiver.authorize_command("naval:screen", "air:lead", 2)
            assert not receiver.authorize_command("joint:director", "air:lead", 2)
            grant = receiver.issue_information_grant(
                grant_id="installed:receiver:information", grantor=subjects["joint:director"],
                source_position=positions["air:lead"], recipient_position=positions["naval:screen"],
                scope="track_report", classification_ceiling="restricted", clock_s=2, valid_until_s=5,
            )
            report = JointInformationReport(
                "installed:report", sources["air:lead"], 1, 2, 2, "public", 0.8, {"status": "observed"},
                source_position=positions["air:lead"],
            )
            admitted = receiver.admit_information_report(
                report, grant_id=grant.grant_id, recipient_position=positions["naval:screen"],
                scope="track_report", clock_s=2,
            )
            assert receiver.consume_information_admission(admitted, scope="track_report", clock_s=2) == report.payload
            receiver.revoke_information_grant(grant.grant_id, clock_s=2, reason="withdrawn")
            try:
                receiver.consume_information_admission(admitted, scope="track_report", clock_s=2)
            except ValueError as exc:
                assert "revoked" in str(exc)
            else:
                raise AssertionError("installed information admission acted as a lasting access lease")
            # Reconstruct a vacant position. Identical current grants on two
            # independent receivers must remain separate live selections.
            position = positions["air:lead"]
            previous = receiver.snapshot(position).assignment
            successor = JointSubjectRef(scope, "relief", "inc:1")
            receiver.allow_successor(position, successor)
            receiver.retire_incumbent(position, expected_assignment_revision=previous.revision,
                                      clock_s=2, reason="unavailable")
            options = dict(grant_id=" installed:relief ", grantor=subjects["joint:director"], successor=successor,
                           clock_s=2, valid_until_s=3, reason="selected relief")
            issued = receiver.issue_succession_grant(position, **options)
            independent = JointAgencyOwner.restore_continuation(receiver.capture_continuation())
            try:
                choice = independent.issue_succession_grant(position, **options)
                independent.revoke_succession_grant(choice, clock_s=2, reason="withdrawn")
                current = independent.issue_succession_grant(position, **options)
                assert issued == choice == current and current.grant_id == "installed:relief"
                selection = dict(host=previous.host, endpoint=previous.endpoint,
                                 information_source=previous.information_source, clock_s=3)
                for stale in (issued, choice):
                    try:
                        independent.accept_succession(stale, **selection)
                    except ValueError as exc:
                        assert "stale or revoked" in str(exc)
                    else:
                        raise AssertionError("installed succession reused a foreign or withdrawn grant")
                assert independent.accept_succession(current, **selection).revision == previous.revision + 1
                assert receiver.snapshot(position).assignment is None
                assert not independent.authorize_command("joint:director", "air:lead", 3)
            finally:
                independent.close()
    finally:
        if child is not None:
            child.close()
        source.close()


def _exercise_installed_air_joint_continuation():
    """Consume installed composition APIs, actual controllers and one native World."""
    import ef_py
    from python.rl.runtime import air_policy
    from python.rl.runtime.air_joint_continuation import AirJointRuntime, restore_air_joint_checkpoint
    from python.simulation.air.observation import build_air_scripted_observation
    from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
    from python.tasking_contracts.common.decision_runtime import DecisionRuntimeRoster
    from python.tasking_contracts.joint.coordination import (
        JOINT_SCRIPTED_MODEL_REGISTRY, SCRIPTED_JOINT_TASK_GRAPH_VERSION, ScriptedJointTaskGraph,
    )
    from python.tasking_contracts.joint.runtime import ScriptedJointRuntimeConsumer

    facade = ef_py.RuntimeFacade(1)
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds, setup.time_steps = [23], [0.05]
    spawns = []
    for index in range(2):
        spawn = ef_py.WorldSpawnRequest()
        spawn.world_index, spawn.type_name, spawn.entity_name = 0, "Aircraft", f"Installed:{index}"
        spawn.side, spawn.x, spawn.z, spawn.vy = ef_py.Side.Blue, index * 1000, 1200, 220
        spawns.append(spawn)
    setup.spawn_requests = spawns
    policy_id, joint_id = facade.apply_world_setup(setup).entity_ids
    native = facade.fork_native_branch(0, "a" * 64, 64)
    refs = []
    for entity_id in (policy_id, joint_id):
        ref = ef_py.WorldEntityRef()
        ref.world_index, ref.entity_id = 0, entity_id
        refs.append(ref)
    packet = native.read_observation_packet(refs)
    observations = tuple(build_air_scripted_observation(obs, instruments)
                         for obs, instruments in zip(packet.agent_observations, packet.instrument_states))
    artifact = air_policy.AIR_EXECUTION_ARTIFACT.read_bytes()
    descriptor = air_policy.AIR_EXECUTION_DESCRIPTOR.read_bytes()
    agent = air_policy.create_air_execution_policy_agent(
        policy_id=air_policy.AIR_EXECUTION_CHECKPOINT.policy_id, artifact=artifact, descriptor=descriptor,
        decision_period_s=0.2, action_authorizer=lambda *_: True,
        instrument_state=lambda: native.read_observation_packet(refs).instrument_states[0],
    )
    roster = DecisionRuntimeRoster([agent])
    roster.reset(context_by_agent={agent.spec.agent_id: {"observation": observations[0]}}, episode_seed=23)
    graph = ScriptedJointTaskGraph.from_mapping({
        "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION, "graph_id": "installed.air-pair",
        "task_group_id": 1, "coordination_mode": "support", "nodes": [dict(
            node_id=node, domain=domain, role_id=role, service_profile=domain, task_group_id=1,
            coordination_mode="support", authority_scope=scope, payload_ref=policy,
        ) for node, domain, role, scope, policy in (
            ("joint:director", "joint", "joint_coordination_director", "task_graph_coordination",
             "joint.coordination.task_graph_scripted"),
            ("air:wing", "air", "autopilot_controller", "platform_control", "air.execution.phase_scripted"),
        )], "authority_edges": [dict(parent_node_id="joint:director", child_node_id="air:wing", relationship="commands")],
    })
    joint = ScriptedJointRuntimeConsumer(
        graph, registries={"joint": JOINT_SCRIPTED_MODEL_REGISTRY, "air": AIR_SCRIPTED_MODEL_REGISTRY},
        factory_kwargs_by_node={"air:wing": {"action_dim": 4, "dt": 0.05}}, decision_period_s=0.2,
        command_authorizer=lambda *_: True,
    )
    joint.reset(context_by_node={"air:wing": {"observation": observations[1]}}, episode_seed=23)
    source = AirJointRuntime(
        native, roster, joint, policy_entity_id=policy_id, joint_entity_id=joint_id,
        joint_air_node_id="air:wing", authorize_native_actions=lambda *_: True,
    )
    child = history = None
    try:
        first_policy, first_joint, first_packet = source.step()
        intent = first_joint["joint:director"].action
        item = joint.route_intent(intent, clock_s=first_packet.source_time_s, ttl_s=2)[0]
        throttle = first_policy.action.throttle
        vector = first_joint["air:wing"].action.copy()
        first_policy.action.throttle = 0.13
        first_joint["air:wing"].action[0] = 0.61
        held_policy, held_joint, second_packet = source.step()
        assert held_policy.action.throttle == throttle
        assert held_joint["air:wing"].action.tolist() == vector.tolist()
        queued = joint.route_intent(intent, clock_s=second_packet.source_time_s, delay_s=0.2, ttl_s=2)[0]
        history = source.checkpoint()
        child = restore_air_joint_checkpoint(
            history, artifact=artifact, descriptor=descriptor, graph=graph,
            action_authorizer=lambda *_: True, command_authorizer=lambda *_: True,
            authorize_native_actions=lambda *_: True, authorization_context={"clock_s": 10.0},
        )
        assert child.joint.pending_command_inboxes == {"air:wing": (item,)}
        assert child.joint.command_link.pending == (queued,)
        assert child.native.runtime_world_ref() != source.native.runtime_world_ref()
        for _ in range(10):
            expected_policy, expected_joint, _ = source.step()
            actual_policy, actual_joint, _ = child.step()
            assert actual_policy.report == expected_policy.report
            assert actual_joint["air:wing"].report == expected_joint["air:wing"].report
            assert actual_joint["air:wing"].action.tolist() == expected_joint["air:wing"].action.tolist()
            first, second = source.native.snapshot_facts(), child.native.snapshot_facts()
            assert (first.step, first.state_digest, first.rng_digest, first.event_cursor) == (
                second.step, second.state_digest, second.rng_digest, second.event_cursor,
            )
            assert child.joint.command_link.receipts == source.joint.command_link.receipts
            assert child.joint.pending_command_inboxes == source.joint.pending_command_inboxes
        source.close()
        history.close()
        assert child.step()[2].source_time_s > 0.6
    finally:
        if child is not None:
            child.close()
        if history is not None:
            history.close()
        source.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    main(parser.parse_args().wheel.resolve(strict=True))
