"""Common-runtime consumer for an admitted scripted joint task graph.

The graph remains a common coordination declaration.  Each active node is
resolved through the registry owned by its domain and is then scheduled by the
neutral ``DecisionRuntimeRoster``.  This module does not project service
payloads into a joint mega-schema and does not import RL, native bindings, or a
simulation backend.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping

from ..common.decision_registry import PolicyRegistry
from ..common.decision_runtime import (
    DECISION_RUNTIME_ACTION_DECIDED,
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeRoster,
    DecisionRuntimeStep,
)
from .command_link import JointCommandLinkEnvelope, ScriptedJointCommandLink
from .coordination import ScriptedJointTaskGraph


@dataclass(frozen=True)
class JointCommandRejection:
    """Transport delivery is not domain execution or command admission."""

    envelope: JointCommandLinkEnvelope
    clock_s: float
    reason: str


class ScriptedJointRuntimeConsumer:
    """Resolve graph nodes through domain registries and run one joint roster."""

    def __init__(
        self,
        graph: ScriptedJointTaskGraph,
        *,
        registries: Mapping[str, PolicyRegistry],
        factory_kwargs_by_node: Mapping[str, Mapping[str, Any]] | None = None,
        decision_period_s: float = 1.0,
        transport_edges: Iterable[tuple[str, str]] | None = None,
        command_authorizer: Callable[[str, str, Any, float], bool] | None = None,
    ) -> None:
        if not isinstance(graph, ScriptedJointTaskGraph):
            raise TypeError("joint runtime consumer requires ScriptedJointTaskGraph")
        if not isinstance(registries, Mapping):
            raise TypeError("joint runtime consumer registries must be domain keyed")
        joint_directors = graph.joint_director_ids()
        if len(joint_directors) != 1:
            raise ValueError(
                "joint runtime graph must contain exactly one active joint director; "
                f"got {len(joint_directors)}"
            )
        kwargs_by_node = factory_kwargs_by_node or {}
        if command_authorizer is not None and not callable(command_authorizer):
            raise TypeError("joint runtime command_authorizer must be callable")
        # Validate topology before constructing any external domain models.
        staged_link = ScriptedJointCommandLink(graph, transport_edges=transport_edges)
        agents: list[DecisionRuntimeAgent] = []
        for node in graph.nodes:
            if not node.active:
                continue
            registry = registries.get(node.domain)
            if not isinstance(registry, PolicyRegistry):
                raise KeyError(f"joint runtime has no registry for domain {node.domain!r}")
            kwargs = kwargs_by_node.get(node.node_id, {})
            if not isinstance(kwargs, Mapping):
                raise TypeError(f"joint runtime factory kwargs for {node.node_id!r} must be a mapping")
            model = registry.create_for(
                domain=node.domain,
                role_id=node.role_id,
                policy_id=node.payload_ref,
                **dict(kwargs),
            )
            spec = DecisionRuntimeAgentSpec(
                agent_id=node.node_id,
                policy_id=node.payload_ref,
                domain=node.domain,
                role_id=node.role_id,
                decision_period_s=decision_period_s,
                communication_state="available",
                authority_scope=node.authority_scope,
                active=True,
            )
            agents.append(DecisionRuntimeAgent(spec, model))
        if not agents:
            raise ValueError("joint runtime graph has no active executable nodes")
        self.graph = graph
        self._joint_director_id = joint_directors[0]
        self.roster = DecisionRuntimeRoster(tuple(agents))
        self.command_link = staged_link
        self._command_authorizer = command_authorizer
        self.last_delivered_commands: tuple[JointCommandLinkEnvelope, ...] = ()
        self._command_rejections: deque[JointCommandRejection] = deque(maxlen=256)
        self._pending_command_inboxes: dict[str, list[JointCommandLinkEnvelope]] = {
            node_id: [] for node_id in self.active_node_ids
        }
        self._closed = False

    @property
    def active_node_ids(self) -> tuple[str, ...]:
        return self.graph.active_node_ids()

    def reset(
        self,
        *,
        context_by_node: Mapping[str, Any] | None = None,
        episode_seed: int | None = None,
    ) -> None:
        if self._closed:
            raise RuntimeError("joint runtime consumer is closed")
        supplied = context_by_node or {}
        self._preflight_inboxes(supplied)
        contexts: dict[str, Any] = {}
        for node_id in self.active_node_ids:
            raw = supplied.get(node_id, {})
            context = dict(raw) if isinstance(raw, Mapping) else {}
            context["joint_command_inbox"] = ()
            if node_id == self._joint_director_id:
                context.setdefault("task_graph", self.graph)
            contexts[node_id] = context
        self.command_link.reset(seed=episode_seed)
        self.last_delivered_commands = ()
        self._command_rejections.clear()
        for inbox in self._pending_command_inboxes.values():
            inbox.clear()
        self.roster.reset(context_by_agent=contexts, episode_seed=episode_seed)

    @property
    def pending_command_inboxes(self) -> Mapping[str, tuple[JointCommandLinkEnvelope, ...]]:
        """Return durable delivered envelopes awaiting target consumption."""

        return {
            node_id: tuple(inbox)
            for node_id, inbox in self._pending_command_inboxes.items()
            if inbox
        }

    @property
    def command_rejections(self) -> tuple[JointCommandRejection, ...]:
        return tuple(self._command_rejections)

    def route_intent(
        self,
        intent: Any,
        *,
        clock_s: float,
        delay_s: float = 0.0,
        ttl_s: float | None = None,
        drop_prob: float = 0.0,
    ) -> tuple[JointCommandLinkEnvelope, ...]:
        """Route one Joint intent to its declared active graph targets."""

        if self._closed:
            raise RuntimeError("joint runtime consumer is closed")
        if getattr(intent, "graph_id", None) != self.graph.graph_id:
            raise ValueError("joint runtime intent graph does not match consumer graph")
        source = str(getattr(intent, "producer_id", "")).strip()
        target_ids = tuple(getattr(intent, "target_node_ids", ()) or ())
        for target_id in target_ids:
            if not self._allows_current_command(source, target_id, intent, clock_s):
                raise ValueError(
                    f"joint runtime command edge is not declared: {source!r} -> {target_id!r}"
                )
            self.command_link.require_route(source, target_id)
        # All command admission checks precede any transport publication.
        envelopes = []
        for target_id in target_ids:
            envelopes.append(
                self.command_link.send(
                    source_node_id=source,
                    target_node_id=target_id,
                    payload=intent,
                    clock_s=clock_s,
                    delay_s=delay_s,
                    ttl_s=ttl_s,
                    drop_prob=drop_prob,
                )
            )
        return tuple(envelopes)

    def _allows_current_command(self, source: str, target: str, payload: Any, now: float) -> bool:
        if not self.graph.allows_command(source, target):
            return False
        if self._command_authorizer is None:
            return True  # Existing static graph-scoped compatibility profile.
        return self._command_authorizer(source, target, payload, float(now)) is True

    @staticmethod
    def _preflight_inboxes(contexts: Mapping[str, Any]) -> None:
        for context in contexts.values():
            if isinstance(context, Mapping) and "joint_command_inbox" in context:
                supplied = context["joint_command_inbox"]
                # Empty legacy placeholders remain accepted but are never
                # mutated, retained or used as the published inbox owner.
                if not isinstance(supplied, (list, tuple)) or supplied:
                    raise ValueError("joint runtime joint_command_inbox is owner-reserved")

    def step(
        self,
        *,
        observations: Mapping[str, Any],
        clock_s: float,
        observation_versions: Mapping[str, str] | None = None,
        context_by_node: Mapping[str, Any] | None = None,
        force_decide: bool = False,
    ) -> dict[str, DecisionRuntimeStep]:
        if self._closed:
            raise RuntimeError("joint runtime consumer is closed")
        supplied = context_by_node or {}
        self._preflight_inboxes(supplied)  # before transport clock/queue mutation
        delivered = self.command_link.deliver(clock_s=clock_s)
        self.last_delivered_commands = delivered
        for envelope in delivered:
            self._pending_command_inboxes.setdefault(envelope.target_node_id, []).append(envelope)
        # TTL also applies when a slower domain decision consumes its inbox.
        for node_id, pending in self._pending_command_inboxes.items():
            retained = []
            for envelope in pending:
                reason = None
                if envelope.expires_at_s is not None and float(clock_s) >= envelope.expires_at_s:
                    reason = "expired_before_consumption"
                elif not self._allows_current_command(envelope.source_node_id, envelope.target_node_id,
                                                      envelope.payload, clock_s):
                    reason = "command_scope_rejected"
                else:
                    try:
                        self.command_link.require_route(envelope.source_node_id, envelope.target_node_id)
                    except (KeyError, ValueError):
                        reason = "transport_unavailable_before_consumption"
                if reason is None:
                    retained.append(envelope)
                else:
                    self._command_rejections.append(JointCommandRejection(envelope, float(clock_s), reason))
            self._pending_command_inboxes[node_id] = retained
        routed_contexts: dict[str, Any] = {
            node_id: (dict(value) if isinstance(value, Mapping) else {})
            for node_id, value in supplied.items()
        }
        for node_id in self.active_node_ids:
            routed_contexts.setdefault(node_id, {})["joint_command_inbox"] = tuple(
                self._pending_command_inboxes.get(node_id, ())
            )
        results = self.roster.step(
            observations=observations,
            clock_s=clock_s,
            observation_versions=observation_versions,
            context_by_agent=routed_contexts,
            force_decide=force_decide,
        )
        for node_id, pending in self._pending_command_inboxes.items():
            result = results.get(node_id)
            if result is not None and result.report.action_source == DECISION_RUNTIME_ACTION_DECIDED:
                pending.clear()
        return results

    def close(self) -> None:
        if not self._closed:
            self.command_link.close()
            self.roster.close()
            self._closed = True

    def snapshot(self):
        # The roster rejects admitted private model state today. A transport
        # checkpoint alone omits delivered inboxes, held actions and cadence;
        # exposing it as a Joint continuation would silently lose that closure.
        raise TypeError("joint_runtime.state_transfer_unsupported")

__all__ = ["ScriptedJointRuntimeConsumer"]
