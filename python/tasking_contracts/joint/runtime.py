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
from functools import wraps
from typing import Any, Callable, Iterable, Mapping
from weakref import WeakValueDictionary

from ..common.command_link import _payload_is_immutable, command_is_due
from ..common.decision_registry import PolicyRegistry
from ..common.decision_runtime import (
    DECISION_RUNTIME_ACTION_DECIDED,
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeRoster,
    DecisionRuntimeStep,
)
from .agency_lifecycle import JointAgencyOwner, JointCommandGrant
from .command_link import JointCommandLinkEnvelope, ScriptedJointCommandLink, matches_joint_delivery
from .coordination import ScriptedJointCoordinationIntent, ScriptedJointTaskGraph


@dataclass(frozen=True)
class JointCommandRejection:
    """Transport delivery is not domain execution or command admission."""

    envelope: JointCommandLinkEnvelope
    clock_s: float
    reason: str


def _joint_operation(*, decision_state=False, resets_episode=False):
    """Fence snapshots during work and after incomplete decision-state updates.

    Existing execution failures still propagate without implicit compensation.
    Only a completed episode reset certifies the selected closure again.
    """
    def decorate(method):
        @wraps(method)
        def run(self, *args, **kwargs):
            self._operation_depth += 1
            try:
                result = method(self, *args, **kwargs)
            except BaseException:
                if decision_state:
                    self._continuation_healthy = False
                raise
            else:
                if resets_episode:
                    self._continuation_healthy = True
                return result
            finally:
                self._operation_depth -= 1
        return run
    return decorate


class ScriptedJointRuntimeConsumer:
    """Resolve graph nodes through domain registries and run one joint roster."""

    _known_consumers = WeakValueDictionary()

    def __init__(
        self,
        graph: ScriptedJointTaskGraph,
        *,
        registries: Mapping[str, PolicyRegistry],
        factory_kwargs_by_node: Mapping[str, Mapping[str, Any]] | None = None,
        decision_period_s: float = 1.0,
        transport_edges: Iterable[tuple[str, str]] | None = None,
        transport_routes: Mapping[tuple[str, str], tuple[str, ...]] | None = None,
        command_authorizer: Callable[[str, str, Any, float], bool] | None = None,
        agency_owner: Any | None = None,
        coordination_policy_authorizer: Callable[[Any, Mapping[str, Any], float], Any] | None = None,
    ) -> None:
        if type(graph) is not ScriptedJointTaskGraph:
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
        if agency_owner is not None and not callable(getattr(agency_owner, "authorize_command", None)):
            raise TypeError("joint runtime agency_owner must provide scoped authorize_command")
        if coordination_policy_authorizer is not None and not callable(coordination_policy_authorizer):
            raise TypeError("joint.policy.current_authorizer_required")
        # Validate topology before constructing any external domain models.
        staged_link = ScriptedJointCommandLink(graph, transport_edges=transport_edges,
                                              transport_routes=transport_routes)
        agents: list[DecisionRuntimeAgent] = []
        model = None
        try:
            for node in graph.nodes:
                if not node.active:
                    continue
                registry = registries.get(node.domain)
                if not isinstance(registry, PolicyRegistry):
                    raise KeyError(f"joint runtime has no registry for domain {node.domain!r}")
                kwargs = kwargs_by_node.get(node.node_id, {})
                if not isinstance(kwargs, Mapping):
                    raise TypeError(f"joint runtime factory kwargs for {node.node_id!r} must be a mapping")
                kwargs = dict(kwargs)
                admitted_director = node.node_id == joint_directors[0] and coordination_policy_authorizer is not None
                if admitted_director:
                    kwargs.setdefault("producer_id", node.node_id)
                model = registry.create_for(
                    domain=node.domain, role_id=node.role_id, policy_id=node.payload_ref, **kwargs,
                )
                if admitted_director:
                    from ..policy import PolicyRuntimeBinding
                    from .policy import _require_coordination_contract, bind_joint_coordination_policy
                    if type(model) is not PolicyRuntimeBinding:
                        model = bind_joint_coordination_policy(
                            model, graph=graph, producer_id=node.node_id,
                            action_authorizer=coordination_policy_authorizer,
                        )
                    elif getattr(model._action_authorizer, "authorize", None) is not coordination_policy_authorizer:
                        raise ValueError("joint.policy.independently_selected_authorizer_required")
                spec = DecisionRuntimeAgentSpec(
                    agent_id=node.node_id, policy_id=node.payload_ref, domain=node.domain,
                    role_id=node.role_id, decision_period_s=decision_period_s,
                    communication_state="available", authority_scope=node.authority_scope, active=True,
                )
                agent = DecisionRuntimeAgent(spec, model)
                agents.append(agent)
                if admitted_director:
                    _require_coordination_contract(model, graph=graph, producer_id=node.node_id)
                model = None
        except BaseException:
            try:
                if model is not None:
                    model.close()
            finally:
                staged_link.close()
                for agent in agents:
                    agent.close()
            raise
        if not agents:
            raise ValueError("joint runtime graph has no active executable nodes")
        self.graph = graph
        self._joint_director_id = joint_directors[0]
        self.roster = DecisionRuntimeRoster(tuple(agents))
        self.command_link = staged_link
        self._command_authorizer = command_authorizer
        self._agency_owner = agency_owner
        # Local to the live consumer, never embedded in a transport DTO or
        # checkpoint. An empty tuple is a permanent refusal; None is historical
        # traffic awaiting first independent admission at the receiver.
        self._command_selections: dict[int, tuple[JointCommandLinkEnvelope, tuple[JointCommandGrant, ...] | None]] = {}
        self.last_delivered_commands: tuple[JointCommandLinkEnvelope, ...] = ()
        self._command_rejections: deque[JointCommandRejection] = deque(maxlen=256)
        self._pending_command_inboxes: dict[str, list[JointCommandLinkEnvelope]] = {
            node_id: [] for node_id in self.active_node_ids
        }
        self._closed = False
        self._operation_depth = 0
        self._continuation_healthy = True
        self._known_consumers[id(self)] = self

    @property
    def active_node_ids(self) -> tuple[str, ...]:
        return self.graph.active_node_ids()

    @_joint_operation(decision_state=True, resets_episode=True)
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
        self._command_selections.clear()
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

    @_joint_operation()
    def route_intent(
        self,
        intent: ScriptedJointCoordinationIntent,
        *,
        clock_s: float,
        delay_s: float = 0.0,
        ttl_s: float | None = None,
        drop_prob: float = 0.0,
    ) -> tuple[JointCommandLinkEnvelope, ...]:
        """Route one Joint intent to its declared active graph targets."""

        if self._closed:
            raise RuntimeError("joint runtime consumer is closed")
        if not self.graph.matches_intent(intent) or not command_is_due(intent.clock_s, clock_s):
            raise ValueError("joint runtime intent graph or issue context does not match consumer graph")
        source = intent.producer_id
        target_ids = intent.target_node_ids
        if len(set(target_ids)) != len(target_ids):
            raise ValueError("joint runtime duplicate command target")
        if not _payload_is_immutable(intent):
            raise TypeError("joint runtime requires an immutable coordination intent")
        selections = {}
        for target_id in target_ids:
            selection = self._select_command(source, target_id, intent, clock_s)
            if selection is None:
                raise ValueError(
                    f"joint runtime command edge is not declared: {source!r} -> {target_id!r}"
                )
            selections[target_id] = selection
        # Later callbacks can revoke an earlier grant or disable its route.
        # No callback may run between the final owner sweep and publication.
        for target_id, selection in selections.items():
            self.command_link.require_route(source, target_id)
            if selection and not self._live_grants(source, target_id, clock_s, selection):
                raise ValueError("joint runtime command edge changed during admission")
        envelopes = []
        for target_id, selection in selections.items():
            envelope = self.command_link.send(
                source_node_id=source, target_node_id=target_id, payload=intent,
                clock_s=clock_s, delay_s=delay_s, ttl_s=ttl_s, drop_prob=drop_prob,
            )
            if selection:
                self._command_selections[envelope.sequence] = envelope, selection
            envelopes.append(envelope)
        self._prune_selections()
        return tuple(envelopes)

    def _live_grants(self, source, target, now, selected=None, *, require_endpoints=True):
        scope = next(node.authority_scope for node in self.graph.nodes if node.node_id == target)
        return self._agency_owner._command_selection(
            source, target, now, scope=scope, selected=selected, require_endpoints=require_endpoints,
        )

    def _select_command(self, source, target, payload, now, selected=None):
        """None denies. Only the maintained Agency profile binds live grants."""
        if not self.graph.allows_command(source, target):
            return None
        agency = self._agency_owner
        selection = ()
        if type(agency) is JointAgencyOwner:
            selection = self._live_grants(source, target, now, selected)
            if not selection:
                return None
        elif agency is not None:
            scope = next(node.authority_scope for node in self.graph.nodes if node.node_id == target)
            if agency.authorize_command(source, target, float(now), scope=scope) is not True:
                return None
        if self._command_authorizer is not None and self._command_authorizer(source, target, payload, float(now)) is not True:
            return None
        return selection

    def _outstanding(self):
        yield from self.command_link.pending
        for inbox in self._pending_command_inboxes.values():
            yield from inbox

    def _prune_selections(self):
        if self._command_selections:
            self._command_selections = {
                item.sequence: entry for item in self._outstanding()
                if (entry := self._command_selections.get(item.sequence)) and entry[0] is item
            }

    def _withdrawn_sequences(self):
        if type(self._agency_owner) is not JointAgencyOwner:
            return ()
        withdrawn = []
        for item in self._outstanding():
            bound, grants = self._command_selections.get(item.sequence, (None, ()))
            if bound is not item or (grants is not None and not self._live_grants(
                item.source_node_id, item.target_node_id, self.command_link._last_clock_s,
                grants, require_endpoints=False,
            )):
                withdrawn.append(item.sequence)
        return tuple(sorted(withdrawn))

    def _admit_inbox_item(self, item, now):
        if not matches_joint_delivery(self.graph, item):
            return False
        selected = None
        if type(self._agency_owner) is JointAgencyOwner:
            bound, selected = self._command_selections.get(item.sequence, (None, ()))
            if bound is not item:
                return False
        selection = self._select_command(item.source_node_id, item.target_node_id, item.payload, now, selected)
        if selection:
            self._command_selections[item.sequence] = item, selection
        return selection is not None

    @staticmethod
    def _preflight_inboxes(contexts: Mapping[str, Any]) -> None:
        for context in contexts.values():
            if isinstance(context, Mapping) and "joint_command_inbox" in context:
                supplied = context["joint_command_inbox"]
                # Empty legacy placeholders remain accepted but are never
                # mutated, retained or used as the published inbox owner.
                if not isinstance(supplied, (list, tuple)) or supplied:
                    raise ValueError("joint runtime joint_command_inbox is owner-reserved")

    @_joint_operation(decision_state=True)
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
                elif not self._admit_inbox_item(envelope, clock_s):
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
        if type(self._agency_owner) is JointAgencyOwner:
            # Recheck after all user authorizers. Competing sources have no
            # implied priority in this profile; never use arrival order to pick.
            for node, pending in self._pending_command_inboxes.items():
                live = []
                for item in pending:
                    grants = self._command_selections[item.sequence][1]
                    if self._live_grants(item.source_node_id, node, clock_s, grants):
                        live.append(item)
                    else:
                        self._command_rejections.append(JointCommandRejection(item, float(clock_s), "command_scope_rejected"))
                if len({item.source_node_id for item in live}) > 1:
                    self._command_rejections.extend(JointCommandRejection(item, float(clock_s), "command_source_conflict")
                                                    for item in live)
                    live.clear()
                self._pending_command_inboxes[node] = live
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
        self._prune_selections()
        return results

    @_joint_operation()
    def close(self) -> None:
        if not self._closed:
            self._command_selections.clear()
            self.command_link.close()
            self.roster.close()
            self._closed = True
            self._known_consumers.pop(id(self), None)

    def snapshot(self, *, coordination_state_adapter=None):
        """Capture the closed built-in scripted composition, never opaque models.

        The optional admitted built-in director uses its exact owner closure;
        arbitrary Policy bindings and native World remain separate owners. The
        lazy import keeps ordinary Joint routing independent of model codecs.
        """
        from .continuation import capture_joint_checkpoint
        return capture_joint_checkpoint(self, consumer_type=ScriptedJointRuntimeConsumer,
                                        coordination_state_adapter=coordination_state_adapter)

    @classmethod
    def from_checkpoint(cls, checkpoint, *, graph, command_authorizer, agency_owner=None,
                        coordination_policy_authorizer=None, coordination_authorization_context=None,
                        coordination_state_adapter=None, registries=None, factory_kwargs_by_node=None):
        """Prepare a new owner with independently selected graph and authority.

        No live source is rewound; callbacks and active grants are never restored.
        Agency-enabled history requires an independently selected compatible
        receiver organization with its own current grants. Historical organization
        values alone do not confer authority.
        """
        if cls is not ScriptedJointRuntimeConsumer:
            raise TypeError("joint_runtime.state_transfer_unsupported: custom consumer")
        from .continuation import restore_joint_checkpoint
        return restore_joint_checkpoint(
            checkpoint, graph=graph, command_authorizer=command_authorizer,
            agency_owner=agency_owner, consumer_type=ScriptedJointRuntimeConsumer,
            coordination_policy_authorizer=coordination_policy_authorizer,
            coordination_authorization_context=coordination_authorization_context,
            coordination_state_adapter=coordination_state_adapter, registries=registries,
            factory_kwargs_by_node=factory_kwargs_by_node,
        )

__all__ = ["ScriptedJointRuntimeConsumer"]
