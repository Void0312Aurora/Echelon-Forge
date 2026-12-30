"""Neutral scripted coordination producer for a declared cross-domain task graph.

This module owns only the common task-graph declaration and a small
coordination intent payload. Domain execution, geometry, sensors, weapons, and
effects remain outside the producer. The implementation is dependency-terminal
and does not import RL, NumPy, native bindings, or a simulation runtime.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any, Mapping

from python.composition.graph import DependencyEdge, order_dependencies

from ..common.decision_registry import (
    Policy,
    PolicyRegistration,
    PolicyRegistry,
)


SCRIPTED_JOINT_TASK_GRAPH_VERSION = "scripted_joint_task_graph.v1"
JOINT_SCRIPTED_COORDINATION_MODEL_ID = "joint.coordination.task_graph_scripted"


def _text(value: Any, *, field_name: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"joint task graph {field_name} must be non-empty text")
    return value.strip()


def _require_group_id(value: Any) -> None:
    # Avoid aliases such as True, 1.5, and "1" selecting group 1.
    if type(value) is not int or value <= 0:
        raise ValueError("joint task graph task_group_id must be a positive integer")


@dataclass(frozen=True, slots=True)
class ScriptedJointNodeSpec:
    """Common metadata for one domain-owned node in a joint task graph."""

    node_id: str
    domain: str
    role_id: str
    service_profile: str
    task_group_id: int
    coordination_mode: str
    authority_scope: str
    payload_ref: str
    active: bool = True

    def __post_init__(self) -> None:
        _require_group_id(self.task_group_id)
        if type(self.active) is not bool:
            raise TypeError("joint task graph active must be a boolean")
        for field in ("node_id", "domain", "role_id", "service_profile", "coordination_mode", "authority_scope", "payload_ref"):
            value = _text(getattr(self, field), field_name=field)
            object.__setattr__(self, field, value.lower() if field == "domain" else value)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> "ScriptedJointNodeSpec":
        if not isinstance(raw, Mapping):
            raise TypeError("joint task graph node must be a mapping")
        return cls(
            node_id=raw.get("node_id"), domain=raw.get("domain"), role_id=raw.get("role_id"),
            service_profile=raw.get("service_profile"), task_group_id=raw.get("task_group_id"),
            coordination_mode=raw.get("coordination_mode"), authority_scope=raw.get("authority_scope"),
            payload_ref=raw.get("payload_ref"), active=raw.get("active", True),
        )


@dataclass(frozen=True, slots=True)
class ScriptedJointAuthorityEdge:
    """Authority or support relationship between two declared graph nodes."""

    parent_node_id: str
    child_node_id: str
    relationship: str
    supporting_node_id: str | None = None
    supported_node_id: str | None = None

    def __post_init__(self) -> None:
        relation = _text(self.relationship, field_name="relationship").lower()
        if relation not in ("commands", "supports"):
            raise ValueError(f"unsupported joint task graph relationship: {relation!r}")
        object.__setattr__(self, "relationship", relation)
        for field in ("parent_node_id", "child_node_id", "supporting_node_id", "supported_node_id"):
            value = getattr(self, field)
            if value is None and field in ("supporting_node_id", "supported_node_id"):
                continue
            object.__setattr__(self, field, _text(value, field_name=field))

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> "ScriptedJointAuthorityEdge":
        if not isinstance(raw, Mapping):
            raise TypeError("joint task graph authority edge must be a mapping")
        return cls(
            parent_node_id=raw.get("parent_node_id"), child_node_id=raw.get("child_node_id"),
            relationship=raw.get("relationship"), supporting_node_id=raw.get("supporting_node_id"),
            supported_node_id=raw.get("supported_node_id"),
        )


@dataclass(frozen=True, slots=True)
class ScriptedJointTaskGraph:
    """Versioned common task graph; domain payloads remain referenced only."""

    version: str
    graph_id: str
    task_group_id: int
    coordination_mode: str
    nodes: tuple[ScriptedJointNodeSpec, ...]
    authority_edges: tuple[ScriptedJointAuthorityEdge, ...]

    def __post_init__(self) -> None:
        # Direct construction and dataclasses.replace must satisfy precisely the
        # same v1 contract as mapping input before any consumer derives authority.
        version = _text(self.version, field_name="version")
        if version != SCRIPTED_JOINT_TASK_GRAPH_VERSION:
            raise ValueError(f"unsupported joint task graph version: {version!r}")
        object.__setattr__(self, "version", version)
        _require_group_id(self.task_group_id)
        for field in ("graph_id", "coordination_mode"):
            object.__setattr__(self, field, _text(getattr(self, field), field_name=field))
        if not isinstance(self.nodes, (tuple, list)) or not self.nodes:
            raise ValueError("joint task graph nodes must be a non-empty list")
        if not isinstance(self.authority_edges, (tuple, list)):
            raise TypeError("joint task graph authority_edges must be a list")
        object.__setattr__(self, "nodes", tuple(self.nodes))
        object.__setattr__(self, "authority_edges", tuple(self.authority_edges))
        if any(type(node) is not ScriptedJointNodeSpec for node in self.nodes):
            raise TypeError("joint task graph requires typed nodes")
        if any(type(edge) is not ScriptedJointAuthorityEdge for edge in self.authority_edges):
            raise TypeError("joint task graph requires typed edges")
        node_ids = {node.node_id for node in self.nodes}
        if len(node_ids) != len(self.nodes):
            raise ValueError("joint task graph node_id values must be unique")
        if len(self.joint_director_ids()) != 1:
            raise ValueError("joint task graph must contain exactly one active joint director")
        if any(node.task_group_id != self.task_group_id for node in self.nodes):
            raise ValueError("joint task graph node task_group_id must match graph task_group_id")
        for edge in self.authority_edges:
            if edge.parent_node_id not in node_ids or edge.child_node_id not in node_ids:
                raise ValueError("joint task graph authority edge references an unknown node")
            for support_node in (edge.supporting_node_id, edge.supported_node_id):
                if support_node is not None and support_node not in node_ids:
                    raise ValueError("joint task graph support edge references an unknown node")
        # Only command precedence is acyclic. Reciprocal support is legal.
        commands = tuple(DependencyEdge(edge.parent_node_id, edge.child_node_id)
                         for edge in self.authority_edges if edge.relationship == "commands")
        if len(set(commands)) != len(commands):
            raise ValueError("joint task graph duplicate command edge")
        report = order_dependencies((node.node_id for node in self.nodes), commands)
        if not report.valid:
            raise ValueError("joint task graph invalid command precedence: " + report.issues[0].code)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> "ScriptedJointTaskGraph":
        if not isinstance(raw, Mapping):
            raise TypeError("joint task graph must be a mapping")
        raw_nodes = raw.get("nodes")
        raw_edges = raw.get("authority_edges", ())
        if not isinstance(raw_nodes, (list, tuple)):
            raise ValueError("joint task graph nodes must be a non-empty list")
        if not isinstance(raw_edges, (list, tuple)):
            raise TypeError("joint task graph authority_edges must be a list")
        return cls(
            version=raw.get("version"), graph_id=raw.get("graph_id"),
            task_group_id=raw.get("task_group_id"), coordination_mode=raw.get("coordination_mode"),
            nodes=tuple(ScriptedJointNodeSpec.from_mapping(item) for item in raw_nodes),
            authority_edges=tuple(ScriptedJointAuthorityEdge.from_mapping(item) for item in raw_edges),
        )

    def active_node_ids(self) -> tuple[str, ...]:
        return tuple(node.node_id for node in self.nodes if node.active)

    def command_target_ids(self, source_node_id: str) -> tuple[str, ...]:
        """Return active children reachable through declared command edges."""

        source = str(source_node_id).strip()
        active = set(self.active_node_ids())
        if source not in active:
            return ()
        targets = {
            edge.child_node_id
            for edge in self.authority_edges
            if edge.parent_node_id == source
            and edge.relationship == "commands"
            and edge.child_node_id in active
        }
        return tuple(node_id for node_id in self.active_node_ids() if node_id in targets)

    def joint_director_ids(self) -> tuple[str, ...]:
        return tuple(node.node_id for node in self.nodes if node.active and node.domain == "joint")

    def allows_command(self, source_node_id: str, target_node_id: str) -> bool:
        return str(target_node_id).strip() in set(self.command_target_ids(source_node_id))

    def matches_intent(self, action: object) -> bool:
        """Match the common selection, not the separate live right to issue.

        A routed subset can be smaller than a director's complete output. The
        Policy endpoint owns the complete target check, the router each edge.
        """
        return (
            type(action) is ScriptedJointCoordinationIntent
            and all(type(getattr(action, name)) is str for name in (
                "producer_id", "graph_id", "coordination_mode", "observation_version",
                "communication_state", "authority_scope"))
            and action.graph_id == self.graph_id
            and type(action.task_group_id) is int and action.task_group_id == self.task_group_id
            and action.coordination_mode == self.coordination_mode
            and action.producer_id in self.active_node_ids()
            and type(action.target_node_ids) is tuple
            and all(type(node) is str and node and node == node.strip() for node in action.target_node_ids)
            and type(action.clock_s) in (int, float) and isfinite(action.clock_s) and action.clock_s >= 0
            and action.communication_state == "available"
            and action.authority_scope == "task_graph_coordination"
        )


@dataclass(frozen=True, slots=True)
class ScriptedJointCoordinationIntent:
    """Opaque action payload emitted by the joint producer."""

    producer_id: str
    graph_id: str
    task_group_id: int
    coordination_mode: str
    target_node_ids: tuple[str, ...]
    clock_s: float
    observation_version: str
    communication_state: str
    authority_scope: str


class ScriptedJointCoordinationModel:
    """Emit graph-scoped coordination intents without reading domain geometry."""

    def __init__(self, *, producer_id: str = "joint:director") -> None:
        self.producer_id = _text(producer_id, field_name="producer_id")
        self._graph: ScriptedJointTaskGraph | None = None
        self._closed = False

    def _matches_continuation(self, graph: ScriptedJointTaskGraph, producer_id: str) -> bool:
        return (set(vars(self)) == {"producer_id", "_graph", "_closed"} and not self._closed
                and self._graph == graph and self.producer_id == producer_id)

    def reset(self, *, context: Any) -> None:
        if not isinstance(context, Mapping):
            raise TypeError("joint scripted coordination reset requires a mapping context")
        raw_graph = context.get("task_graph")
        if type(raw_graph) is ScriptedJointTaskGraph:
            graph = raw_graph
        elif isinstance(raw_graph, Mapping):
            graph = ScriptedJointTaskGraph.from_mapping(raw_graph)
        else:
            raise TypeError("joint scripted coordination reset requires context['task_graph']")
        self.producer_id = _text(context.get("agent_id", self.producer_id), field_name="agent_id")
        self._graph = graph
        self._closed = False

    def decide(self, *, observation: Any, context: Any, dt: float) -> ScriptedJointCoordinationIntent:
        del observation, dt
        if self._closed:
            raise RuntimeError("joint scripted coordination model is closed")
        if self._graph is None:
            raise RuntimeError("joint scripted coordination model must be reset before deciding")
        model_context = context if isinstance(context, Mapping) else {}
        return ScriptedJointCoordinationIntent(
            producer_id=self.producer_id,
            graph_id=self._graph.graph_id,
            task_group_id=self._graph.task_group_id,
            coordination_mode=self._graph.coordination_mode,
            target_node_ids=self._graph.command_target_ids(self.producer_id),
            clock_s=float(model_context.get("clock_s", 0.0)),
            observation_version=str(model_context.get("observation_version", "")),
            communication_state=str(model_context.get("communication_state", "available")),
            authority_scope=str(model_context.get("authority_scope", "unspecified")),
        )

    def close(self) -> None:
        self._graph = None
        self._closed = True


def make_joint_scripted_coordination_model(**kwargs: Any) -> ScriptedJointCoordinationModel:
    return ScriptedJointCoordinationModel(**kwargs)


JOINT_SCRIPTED_MODEL_REGISTRY = PolicyRegistry(
    (
        PolicyRegistration(
            policy_id=JOINT_SCRIPTED_COORDINATION_MODEL_ID,
            domain="joint",
            role_ids=("joint_coordination_director",),
            factory=make_joint_scripted_coordination_model,
            status="adapter",
            note=(
                "Versioned task-graph coordination producer; domain execution "
                "and command-link consumers remain open."
            ),
        ),
    )
)


__all__ = [
    "JOINT_SCRIPTED_COORDINATION_MODEL_ID",
    "JOINT_SCRIPTED_MODEL_REGISTRY",
    "SCRIPTED_JOINT_TASK_GRAPH_VERSION",
    "ScriptedJointAuthorityEdge",
    "ScriptedJointCoordinationIntent",
    "ScriptedJointCoordinationModel",
    "ScriptedJointNodeSpec",
    "ScriptedJointTaskGraph",
    "make_joint_scripted_coordination_model",
]
