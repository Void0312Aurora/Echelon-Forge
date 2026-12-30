from __future__ import annotations

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py
import numpy as np
import pytest

from python.runtime_bootstrap import resolve_repo_path
from python.simulation.facade_batch import FacadeBatchBackend
from python.simulation.joint.facade import JointFacadeCommandRouter, JointFacadeReportRouter
from python.tasking_contracts.air.execution.model import AIR_SCRIPTED_EXECUTION_MODEL_ID
from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
from python.tasking_contracts.joint.coordination import (
    JOINT_SCRIPTED_MODEL_REGISTRY,
    SCRIPTED_JOINT_TASK_GRAPH_VERSION,
    ScriptedJointCoordinationIntent,
    ScriptedJointTaskGraph,
)
from python.tasking_contracts.joint.runtime import ScriptedJointRuntimeConsumer
from python.tasking_contracts.naval.execution import (
    NAVAL_SCRIPTED_MODEL_REGISTRY,
    NAVAL_STATION_HOLD_MODEL_ID,
)


DATABASE = resolve_repo_path("examples", "config", "database")


def _graph() -> ScriptedJointTaskGraph:
    return ScriptedJointTaskGraph.from_mapping(
        {
            "version": SCRIPTED_JOINT_TASK_GRAPH_VERSION,
            "graph_id": "joint.facade_air_naval_command_v1",
            "task_group_id": 3,
            "coordination_mode": "support",
            "nodes": [
                {
                    "node_id": "air:lead",
                    "domain": "air",
                    "role_id": "autopilot_controller",
                    "service_profile": "air_force",
                    "task_group_id": 3,
                    "coordination_mode": "support",
                    "authority_scope": "platform_control",
                    "payload_ref": AIR_SCRIPTED_EXECUTION_MODEL_ID,
                },
                {
                    "node_id": "naval:screen",
                    "domain": "naval",
                    "role_id": "naval_warfare_commander",
                    "service_profile": "navy",
                    "task_group_id": 3,
                    "coordination_mode": "support",
                    "authority_scope": "naval_station_command",
                    "payload_ref": NAVAL_STATION_HOLD_MODEL_ID,
                },
                {
                    "node_id": "joint:director",
                    "domain": "joint",
                    "role_id": "joint_coordination_director",
                    "service_profile": "joint",
                    "task_group_id": 3,
                    "coordination_mode": "support",
                    "authority_scope": "task_graph_coordination",
                    "payload_ref": "joint.coordination.task_graph_scripted",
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
                },
            ],
        }
    )


def _setup(seeds: tuple[int, ...]) -> ef_py.BatchWorldSetupRequest:
    request = ef_py.BatchWorldSetupRequest()
    request.seeds = list(seeds)
    request.time_steps = [0.05]
    air = ef_py.WorldSpawnRequest()
    air.world_index = 0
    air.side = ef_py.Side.Blue
    air.type_name = "F-16C_Block50"
    air.entity_name = "JointAirLead"
    air.is_agent = True
    air.x = 0.0
    air.y = 0.0
    air.z = 1200.0
    air.heading = 90.0
    air.vx = 180.0
    naval = ef_py.WorldSpawnRequest()
    naval.world_index = 0
    naval.side = ef_py.Side.Blue
    naval.type_name = "DDG-51_Flight_I_ASW_Helo_MVP"
    naval.entity_name = "JointNavalScreen"
    naval.is_agent = True
    naval.x = -1400.0
    naval.y = 0.0
    naval.z = 0.0
    naval.heading = 90.0
    naval.vx = 10.29
    request.spawn_requests = [air, naval]
    return request


def _air_command(envelope):
    del envelope
    command = ef_py.MissionCommand()
    command.active = True
    command.command_code = 2
    command.cmd_heading_deg = 90.0
    command.cmd_altitude_m = 1500.0
    command.cmd_speed_mps = 180.0
    return command


def _naval_command(envelope):
    del envelope
    command = ef_py.MissionCommand()
    command.active = True
    command.command_code = 32
    command.cmd_heading_deg = 90.0
    command.cmd_speed_mps = 10.29
    command.reference_entity_id = 1
    command.station_radius_m = 14000.0
    command.station_bearing_deg = 45.0
    return command


def test_joint_graph_routes_opaque_intent_to_air_and_naval_facade_commands() -> None:
    backend = FacadeBatchBackend(database_path=DATABASE, setup_factory=_setup)
    consumer = ScriptedJointRuntimeConsumer(
        _graph(),
        registries={
            "air": AIR_SCRIPTED_MODEL_REGISTRY,
            "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
            "joint": JOINT_SCRIPTED_MODEL_REGISTRY,
        },
        factory_kwargs_by_node={"air:lead": {"action_dim": 17, "dt": 0.05}, "naval:screen": {"action_dim": 3}},
    )
    try:
        snapshot = backend.reset()
        air_key, naval_key = snapshot.entity_keys
        air_observation = {
            "instruments": np.zeros((31,), dtype=np.float32),
            "mission": np.asarray([1.0, 90.0, 1000.0, 120.0], dtype=np.float32),
        }
        consumer.reset(
            context_by_node={
                "air:lead": {"observation": air_observation, "phase_name": "scramble"},
                "naval:screen": {"scenario": "n4"},
            },
            episode_seed=31,
        )
        first = consumer.step(
            observations={"air:lead": air_observation, "naval:screen": None, "joint:director": {}},
            clock_s=0.0,
        )
        consumer.route_intent(first["joint:director"].action, clock_s=0.0)
        consumer.step(
            observations={"air:lead": air_observation, "naval:screen": None, "joint:director": {}},
            clock_s=0.05,
        )
        router = JointFacadeCommandRouter(
            backend,
            entity_key_by_node={"air:lead": air_key, "naval:screen": naval_key},
            command_builder_by_node={"air:lead": _air_command, "naval:screen": _naval_command},
            task_graph=_graph(),
            ignored_node_ids=("joint:director",),
        )
        assert router.route(consumer.last_delivered_commands[:1]) == ("air:lead",)
        chain = backend.read_command_chain()
        assert chain["mission_commands"][0].shared_core.command_code == 2
        assert router.route(consumer.last_delivered_commands[1:2]) == ()

        def _report(envelope):
            report = ef_py.PilotReport()
            report.active = True
            report.sender_id = int(air_key[1] if envelope.target_node_id == "air:lead" else naval_key[1])
            return report

        report_router = JointFacadeReportRouter(
            backend,
            entity_key_by_node={"air:lead": air_key, "naval:screen": naval_key},
            report_builder_by_node={"air:lead": _report, "naval:screen": _report},
            ignored_node_ids=("joint:director",),
        )
        assert report_router.route(consumer.last_delivered_commands) == ("air:lead",)
        chain = backend.read_command_chain()
        assert chain["pilot_reports"][0].shared_core.active is True
    finally:
        consumer.close()
        backend.close()


def test_joint_facade_rechecks_current_command_scope_before_actual_native_submission():
    from python.tasking_contracts.common.command_link import ScriptedCommandLink

    backend = FacadeBatchBackend(database_path=DATABASE, setup_factory=_setup)
    grant = {"open": True}
    built = []

    def builder(envelope):
        built.append(envelope)
        return _air_command(envelope)

    try:
        snapshot = backend.reset()
        key = snapshot.entity_keys[0]
        link = ScriptedCommandLink(active_node_ids=("joint:director", "air:lead"),
                                   command_edges=(("joint:director", "air:lead"),))
        queued = link.send(source_node_id="joint:director", target_node_id="air:lead", payload=b"intent",
                           clock_s=0, delay_s=0.2, ttl_s=1)
        router = JointFacadeCommandRouter(
            backend, entity_key_by_node={"air:lead": key}, command_builder_by_node={"air:lead": builder},
            task_graph=_graph(), command_authorizer=lambda _s, _t, _p, _now: grant["open"],
        )
        before = backend.read_command_chain()["mission_commands"][0].shared_core.command_code
        for now, error in ((None, "current clock"), (0.1, "not yet due"), (1, "expired")):
            with pytest.raises(ValueError, match=error):
                router.route((queued,), clock_s=now)
        delivered = link.deliver(clock_s=0.2)
        grant["open"] = False
        with pytest.raises(ValueError, match="scope rejected"):
            router.route(delivered, clock_s=0.2)
        assert not built
        assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == before
        grant["open"] = True
        assert router.route(delivered, clock_s=0.2) == ("air:lead",)
        assert built == [queued]
        assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == 2
    finally:
        backend.close()


def test_joint_facade_builder_cannot_publish_after_owner_revocation():
    from python.tasking_contracts.common.command_link import CommandLinkEnvelope

    backend = FacadeBatchBackend(database_path=DATABASE, setup_factory=_setup)
    grant = {"open": True}

    def builder(envelope):
        grant["open"] = False
        return _air_command(envelope)

    try:
        snapshot = backend.reset()
        router = JointFacadeCommandRouter(
            backend, entity_key_by_node={"air:lead": snapshot.entity_keys[0]},
            command_builder_by_node={"air:lead": builder}, task_graph=_graph(),
            command_authorizer=lambda _s, _t, _p, _now: grant["open"],
        )
        before = backend.read_command_chain()["mission_commands"][0].shared_core.command_code
        envelope = CommandLinkEnvelope(1, "joint:director", "air:lead", 0, 0, b"intent", 1)
        with pytest.raises(ValueError, match="scope rejected"):
            router.route((envelope,), clock_s=0)
        assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == before
    finally:
        backend.close()


def test_fractional_link_due_boundary_routes_to_actual_native_owner():
    from python.tasking_contracts.common.command_link import ScriptedCommandLink

    backend = FacadeBatchBackend(database_path=DATABASE, setup_factory=_setup)
    try:
        snapshot = backend.reset()
        link = ScriptedCommandLink(active_node_ids=("joint:director", "air:lead"),
                                  command_edges=(("joint:director", "air:lead"),))
        envelope = link.send(source_node_id="joint:director", target_node_id="air:lead", payload=b"intent",
                             clock_s=0.1, delay_s=0.2, ttl_s=1)
        router = JointFacadeCommandRouter(
            backend, entity_key_by_node={"air:lead": snapshot.entity_keys[0]},
            command_builder_by_node={"air:lead": _air_command}, task_graph=_graph(),
            command_authorizer=lambda *_: True,
        )
        with pytest.raises(ValueError, match="not yet due"):
            router.route((envelope,), clock_s=0.3 - 1e-10)
        assert link.deliver(clock_s=0.3 - 1e-10) == ()
        delivered = link.deliver(clock_s=0.3)
        assert delivered == (envelope,)
        assert router.route(delivered, clock_s=0.3) == ("air:lead",)
        assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == 2
        with pytest.raises(ValueError, match="expired"):
            router.route(delivered, clock_s=1.1)
    finally:
        backend.close()


def test_native_command_router_rejects_relabelled_intents_before_any_grant_or_builder():
    from dataclasses import replace
    from python.tasking_contracts.joint.command_link import ScriptedJointCommandLink

    graph = _graph()
    backend = FacadeBatchBackend(database_path=DATABASE, setup_factory=_setup)
    link = ScriptedJointCommandLink(graph)
    calls = []
    try:
        key = backend.reset().entity_keys[0]
        router = JointFacadeCommandRouter(
            backend, entity_key_by_node={"air:lead": key}, task_graph=graph,
            command_builder_by_node={"air:lead": lambda item: calls.append("builder") or _air_command(item)},
            command_authorizer=lambda *_: calls.append("grant") or True,
        )
        intent = ScriptedJointCoordinationIntent(
            "joint:director", graph.graph_id, graph.task_group_id, graph.coordination_mode,
            ("air:lead",), 0, "decision:0", "available", "task_graph_coordination",
        )
        before = backend.read_command_chain()["mission_commands"][0].shared_core.command_code
        for wrong in (replace(intent, task_group_id=4), replace(intent, coordination_mode="other"),
                      replace(intent, target_node_ids=("naval:screen",)), replace(intent, producer_id="air:lead"),
                      replace(intent, clock_s=0.2)):
            link.send(source_node_id="joint:director", target_node_id="air:lead", payload=wrong, clock_s=0, delay_s=1)
        for item in link.deliver(clock_s=1):
            with pytest.raises(ValueError, match="mismatched coordination intent"):
                router.route((item,), clock_s=1)
        assert calls == []
        assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == before
        link.send(source_node_id="joint:director", target_node_id="air:lead", payload=intent, clock_s=1)
        assert router.route(link.deliver(clock_s=1), clock_s=1) == ("air:lead",)
        assert "builder" in calls and "grant" in calls
        assert backend.read_command_chain()["mission_commands"][0].shared_core.command_code == 2
    finally:
        link.close()
        backend.close()
