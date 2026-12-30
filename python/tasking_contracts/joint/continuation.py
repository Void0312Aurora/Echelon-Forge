"""Exact local continuation for the maintained scripted Joint composition.

Air owns its controller codec; the shared scheduler owns clocks/held-output
metadata; CommandLink owns transport/RNG. This integration closes their actual
Joint inboxes and concrete output shapes. Optional Agency history requires an
independently selected compatible receiver and never restores active grants.
The optional director Policy is re-admitted by its existing binding, with a
fresh epoch/current destination callback. Non-built-in resources additionally
require an explicit trusted model-state adapter and independent receiver
factories. This is not an inferred model-codec registry or native checkpoint.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from math import isfinite
from typing import Mapping

import numpy as np

from ..air.execution.model import AIR_SCRIPTED_EXECUTION_MODEL_ID, AirExecutionCheckpoint, AirScriptedExecutionModel
from ..air.registry import AIR_SCRIPTED_MODEL_REGISTRY
from ..common.command_link import _payload_is_immutable
from ..common.decision_runtime import (
    DecisionRuntimeAgentSpec, DecisionRuntimeRoster, _DecisionRuntimeContinuationState,
)
from ..naval.execution import (
    NAVAL_SCRIPTED_MODEL_REGISTRY, NAVAL_STATION_HOLD_MODEL_ID, NavalStationHoldScriptedModel,
)
from ..policy import PolicyDescriptor, PolicyRuntimeBinding
from .agency_lifecycle import JointAgencyCheckpoint, JointAgencyOwner
from .command_link import ScriptedJointCommandLink
from .coordination import (
    JOINT_SCRIPTED_COORDINATION_MODEL_ID, JOINT_SCRIPTED_MODEL_REGISTRY, ScriptedJointCoordinationIntent,
    ScriptedJointCoordinationModel, ScriptedJointTaskGraph,
)
from .policy import (
    JointCoordinationStateAdapter, _require_coordination_binding, _require_coordination_contract,
)


_ISSUER = object()


@dataclass(frozen=True, slots=True)
class _Vector:
    """Owned float32 bytes, not a read-only view over caller-owned storage."""
    data: bytes


@dataclass(frozen=True, slots=True)
class _Member:
    scheduler: _DecisionRuntimeContinuationState
    model_state: object
    held_action: _Vector | ScriptedJointCoordinationIntent | None
    policy: PolicyDescriptor | None = None
    resource_pins: tuple | None = None
    external_state: bool = False

    def require_output_origin(self) -> None:
        self.scheduler.validate()
        if self.scheduler.has_action != (self.held_action is not None):
            raise ValueError("decision_runtime.continuation_output_mismatch")
        if self.scheduler.spec.domain == "joint" and self.held_action is not None:
            intent = self.held_action
            if (type(intent) is not ScriptedJointCoordinationIntent
                    or intent.clock_s != self.scheduler.last_decision_clock_s
                    or intent.observation_version != self.scheduler.last_decision_observation_version):
                raise ValueError("joint.policy.intent_decision_origin_mismatch")


@dataclass(frozen=True, slots=True)
class _JointState:
    graph: ScriptedJointTaskGraph
    members: tuple[_Member, ...]
    transport: object
    legacy_edge_error: bool
    requires_authorizer: bool
    inboxes: tuple[tuple[str, tuple], ...]
    last_delivered: tuple
    rejections: tuple
    agency_checkpoint: JointAgencyCheckpoint | None
    withdrawn_sequences: tuple[int, ...]


class JointRuntimeCheckpoint:
    """Immutable process-local history; contains no owner callback or live grant."""
    __slots__ = ("_issuer", "_state")

    def __init__(self):
        raise TypeError("joint_runtime.checkpoint_owner_issued")

    @classmethod
    def _issue(cls, state):
        result = object.__new__(cls)
        object.__setattr__(result, "_issuer", _ISSUER)
        object.__setattr__(result, "_state", state)
        return result

    def __setattr__(self, name, value):
        raise AttributeError("joint_runtime.checkpoint_immutable")

    def __copy__(self):
        raise TypeError("joint_runtime.checkpoint_not_transferable")

    def __deepcopy__(self, memo):
        raise TypeError("joint_runtime.checkpoint_not_transferable")

    def __reduce_ex__(self, protocol):
        raise TypeError("joint_runtime.checkpoint_not_transferable")

    @property
    def agency_history(self) -> JointAgencyCheckpoint | None:
        """Organization-only history for explicit receiver reconstruction."""
        return self._state.agency_checkpoint

    def _same_execution(self, other: JointRuntimeCheckpoint) -> bool:
        """Compare re-exported values, not opaque checkpoint objects or live rights."""
        def values(state):
            members = tuple(
                replace(member, model_state=member.model_state._state)
                if type(member.model_state) is AirExecutionCheckpoint else member
                for member in state.members
            )
            # The destination selects its own authorizer and organization. Its
            # grants and audit may differ; compatibility is checked separately.
            return replace(state, members=members, transport=state.transport._state,
                           requires_authorizer=False, agency_checkpoint=None)

        return (not self._state.requires_authorizer or other._state.requires_authorizer) and (
            values(self._state) == values(other._state)
        )


def _unsupported(detail):
    raise TypeError("joint_runtime.state_transfer_unsupported: " + detail)


def _vector(action, dimension):
    if (
        type(action) is not np.ndarray or action.dtype != np.dtype("float32")
        or action.shape != (dimension,) or not np.isfinite(action).all()
    ):
        _unsupported("held vector closure")
    return _Vector(action.tobytes())


def _require_owner(owner, consumer_type):
    if type(owner) is not consumer_type or set(vars(owner)) != {
        "graph", "_joint_director_id", "roster", "command_link", "_command_authorizer",
        "last_delivered_commands", "_command_rejections", "_pending_command_inboxes", "_command_selections",
        "_closed", "_operation_depth", "_continuation_healthy", "_agency_owner",
    }:
        _unsupported("consumer closure")
    if owner._closed or owner._operation_depth:
        raise RuntimeError("joint_runtime.continuation_requires_idle_open_owner")
    if not owner._continuation_healthy:
        raise RuntimeError("joint_runtime.continuation_requires_completed_reset_after_failure")
    if type(owner.graph) is not ScriptedJointTaskGraph or not _payload_is_immutable(owner.graph):
        _unsupported("graph closure")
    roster = owner.roster
    if type(roster) is not DecisionRuntimeRoster:
        _unsupported("roster closure")
    roster._require_independent_continuation_members(owner.active_node_ids)
    if (type(owner.command_link) is not ScriptedJointCommandLink
            or set(vars(owner.command_link)) != ScriptedJointCommandLink._continuation_fields
            or owner.command_link.graph != owner.graph):
        _unsupported("link closure")
    # Live availability reservations are owner-local binding authority, not
    # future transport values. The link codec captures values only; independent
    # receivers issue fresh reservations and source writers remain untouched.
    if owner._joint_director_id != owner.graph.joint_director_ids()[0]:
        _unsupported("director mapping")
    if owner._agency_owner is not None and type(owner._agency_owner) is not JointAgencyOwner:
        _unsupported("agency owner implementation")
    if owner._agency_owner is not None and any(
        other is not owner and not other._closed and other._agency_owner is owner._agency_owner
        for other in tuple(consumer_type._known_consumers.values())
    ):
        _unsupported("shared agency owner")


def capture_joint_checkpoint(owner, *, consumer_type, coordination_state_adapter=None):
    """Read concrete, idle owners only. A failure publishes no partial history."""
    _require_owner(owner, consumer_type)
    if coordination_state_adapter is not None and type(coordination_state_adapter) is not JointCoordinationStateAdapter:
        raise TypeError("joint.policy.explicit_model_state_owner_required")
    members = []
    for node in owner.graph.nodes:
        if not node.active:
            continue
        agent = owner.roster.agent(node.node_id)
        expected = DecisionRuntimeAgentSpec(
            node.node_id, node.payload_ref, node.domain, node.role_id,
            decision_period_s=agent.spec.decision_period_s, authority_scope=node.authority_scope,
        )
        if agent.spec != expected:
            _unsupported("member assignment")
        scheduler = agent._capture_continuation_state()
        model = agent.model
        policy = None
        resource_pins = None
        external = False
        if agent._has_admitted_binding:
            if node.domain != "joint" or type(model) is not PolicyRuntimeBinding:
                _unsupported("admitted member codec")
            policy = model.policy
            if coordination_state_adapter is not None:
                if policy != coordination_state_adapter.policy:
                    raise ValueError("joint.policy.state_adapter_selection_mismatch")
                external = True
                resource_pins = model._admitted_checkpoint_resource_pins()
                model = _require_coordination_contract(model, graph=owner.graph, producer_id=node.node_id)
            else:
                model = _require_coordination_binding(model, graph=owner.graph, producer_id=node.node_id)
        action = None
        if external:
            private = coordination_state_adapter.capture(model)
            if not _payload_is_immutable(private):
                _unsupported("external model history must be detached immutable values")
            if scheduler.has_action:
                action = agent._last_action
                agent.model._action_authorizer.require_intent(action)
            if (agent._capture_continuation_state() != scheduler or agent.model.model is not model
                    or agent.model.policy != policy
                    or agent.model._admitted_checkpoint_resource_pins() != resource_pins):
                raise RuntimeError("joint.policy.capture_owner_changed")
            _require_coordination_contract(agent.model, graph=owner.graph, producer_id=node.node_id)
        elif (type(model) is AirScriptedExecutionModel and node.domain == "air"
                and node.payload_ref == AIR_SCRIPTED_EXECUTION_MODEL_ID):
            private = model.snapshot()
            if scheduler.has_action:
                action = _vector(agent._last_action, model.action_dim)
        elif (type(model) is NavalStationHoldScriptedModel and node.domain == "naval"
              and node.payload_ref == NAVAL_STATION_HOLD_MODEL_ID):
            if (set(vars(model)) != {"action_dim", "_closed"} or model._closed
                    or type(model.action_dim) is not int or model.action_dim <= 0):
                _unsupported("naval model closure")
            private = model.action_dim
            if scheduler.has_action:
                action = _vector(agent._last_action, model.action_dim)
        elif (type(model) is ScriptedJointCoordinationModel and node.domain == "joint"
              and node.payload_ref == JOINT_SCRIPTED_COORDINATION_MODEL_ID):
            if not model._matches_continuation(owner.graph, node.node_id):
                _unsupported("joint model closure")
            private = model.producer_id
            if scheduler.has_action:
                action = agent._last_action
                if type(action) is not ScriptedJointCoordinationIntent or not _payload_is_immutable(action):
                    _unsupported("joint output closure")
                if policy is not None:
                    agent.model._action_authorizer.require_intent(action)
        else:
            _unsupported("concrete model codec")
        member = _Member(scheduler, private, action, policy, resource_pins, external)
        member.require_output_origin()
        members.append(member)
    inboxes = tuple((node, tuple(items)) for node, items in owner._pending_command_inboxes.items())
    delivered = owner.last_delivered_commands
    rejections = tuple(owner._command_rejections)
    if set(owner._pending_command_inboxes) != set(owner.active_node_ids) or not all(
        _payload_is_immutable(value) for value in (inboxes, delivered, rejections)
    ):
        _unsupported("delivered payload closure")
    transport = owner.command_link.snapshot()
    agency_checkpoint = (
        None if owner._agency_owner is None else owner._agency_owner.capture_continuation()
    )
    # Built-in captures invoke no loader/decision. The explicit external adapter
    # is trusted observational owner code. Host calls remain serialized; this is
    # not a cross-owner lock/lease or sandbox for a hostile implementation.
    _require_owner(owner, consumer_type)
    if coordination_state_adapter is not None and not any(m.external_state for m in members):
        raise ValueError("joint.policy.state_adapter_profile_mismatch")
    return JointRuntimeCheckpoint._issue(_JointState(
        owner.graph, tuple(members), transport, owner.command_link._legacy_edge_error,
        owner._command_authorizer is not None, inboxes, delivered, rejections, agency_checkpoint,
        owner._withdrawn_sequences(),
    ))


def restore_joint_checkpoint(checkpoint, *, graph, command_authorizer, agency_owner=None, consumer_type,
                             coordination_policy_authorizer=None, coordination_authorization_context=None,
                             coordination_state_adapter=None, registries=None, factory_kwargs_by_node=None):
    """Prepare an independent supported receiver, never rewind the source.

    Callers independently choose the exact graph and present authorization owner.
    Restored traffic is still checked at the next actual issue/consume boundary;
    history is not a delivery receipt, entitlement or native endpoint admission.
    """
    if (
        type(checkpoint) is not JointRuntimeCheckpoint
        or getattr(checkpoint, "_issuer", None) is not _ISSUER
        or type(getattr(checkpoint, "_state", None)) is not _JointState
    ):
        raise TypeError("joint_runtime.checkpoint_kind")
    state = checkpoint._state
    if type(graph) is not ScriptedJointTaskGraph or not _payload_is_immutable(graph) or graph != state.graph:
        raise ValueError("joint_runtime.continuation_graph_mismatch")
    if state.requires_authorizer and not callable(command_authorizer):
        raise ValueError("joint_runtime.continuation_current_authorizer_required")
    if state.agency_checkpoint is not None:
        if type(agency_owner) is not JointAgencyOwner:
            raise ValueError("joint_runtime.continuation_current_agency_owner_required")
        agency_owner.require_continuation_compatible(state.agency_checkpoint)
        if any(not other._closed and other._agency_owner is agency_owner
               for other in tuple(consumer_type._known_consumers.values())):
            _unsupported("shared agency owner")
    elif agency_owner is not None:
        raise ValueError("joint_runtime.continuation_agency_profile_mismatch")
    bound_members = tuple(member for member in state.members if member.policy is not None)
    external_members = tuple(member for member in state.members if member.external_state)
    if external_members:
        if (len(external_members) != 1 or type(coordination_state_adapter) is not JointCoordinationStateAdapter
                or coordination_state_adapter.policy != external_members[0].policy
                or registries is None):
            raise ValueError("joint.policy.independent_model_state_receiver_required")
    elif coordination_state_adapter is not None or registries is not None or factory_kwargs_by_node is not None:
        raise ValueError("joint.policy.state_adapter_profile_mismatch")
    authorization_context = None
    if bound_members:
        if not callable(coordination_policy_authorizer):
            raise ValueError("joint.policy.continuation_current_authorizer_required")
        if not isinstance(coordination_authorization_context, Mapping):
            raise TypeError("joint.policy.continuation_current_context_required")
        authorization_context = dict(coordination_authorization_context)
        clock = authorization_context.get("clock_s")
        if type(clock) not in (int, float) or not isfinite(clock) or clock < 0:
            raise ValueError("joint.policy.continuation_current_clock_required")
    elif coordination_policy_authorizer is not None or coordination_authorization_context is not None:
        raise ValueError("joint.policy.continuation_profile_mismatch")
    kwargs = {} if factory_kwargs_by_node is None else {n: dict(v) for n, v in factory_kwargs_by_node.items()}
    for member in state.members:
        member.require_output_origin()
        spec = member.scheduler.spec
        if member.external_state:
            continue
        if spec.domain == "air":
            private = member.model_state._state
            kwargs[spec.agent_id] = {
                "action_dim": private.action_dim, "dt": private.configured_dt,
                "transition_alt_agl_m": private.transition_alt_agl_m,
                "runway_length_m": private.runway_length_m,
            }
        elif spec.domain == "naval":
            kwargs[spec.agent_id] = {"action_dim": member.model_state}
        else:
            kwargs[spec.agent_id] = {"producer_id": member.model_state}
    receiver = consumer_type(
        graph, registries=registries if external_members else {
            "air": AIR_SCRIPTED_MODEL_REGISTRY, "naval": NAVAL_SCRIPTED_MODEL_REGISTRY,
            "joint": JOINT_SCRIPTED_MODEL_REGISTRY},
        factory_kwargs_by_node=kwargs, transport_edges=state.transport._state.transport_edges,
        transport_routes=dict(state.transport._state.transport_routes),
        command_authorizer=command_authorizer,
        agency_owner=agency_owner,
        decision_period_s=bound_members[0].scheduler.spec.decision_period_s if bound_members else 1.0,
        coordination_policy_authorizer=coordination_policy_authorizer,
    )
    try:
        for member in state.members:
            spec = member.scheduler.spec
            agent = receiver.roster.agent(spec.agent_id)
            if member.policy is not None:
                # This receiver is private and entirely fresh. Detach only its
                # uninitialized member during preparation so the shared owner
                # seam can require a genuinely unattached fresh scheduler. No
                # source handle or old live assignment is removed or restored.
                receiver.roster._agents.pop(spec.agent_id)
                agent._member_rosters.pop(id(receiver.roster))
                try:
                    binding = agent.model
                    require_binding = _require_coordination_contract if member.external_state else _require_coordination_binding
                    model = require_binding(binding, graph=graph, producer_id=spec.agent_id)
                    if binding.policy != member.policy or agent.spec != spec:
                        raise ValueError("joint.policy.continuation_contract_mismatch")
                    if member.external_state:
                        if binding._admitted_checkpoint_resource_pins() != member.resource_pins:
                            raise ValueError("joint.policy.continuation_resource_mismatch")
                        coordination_state_adapter.restore(model, member.model_state)
                        if coordination_state_adapter.capture(model) != member.model_state:
                            raise ValueError("joint.policy.continuation_model_state_mismatch")
                    else:
                        model.reset(context={"task_graph": graph, "agent_id": spec.agent_id})
                    if member.held_action is not None:
                        context = dict(authorization_context)
                        context.update(agent_id=spec.agent_id, policy_id=binding.policy.policy_id,
                                       policy_version=binding.policy.version, domain=spec.domain,
                                       role_id=spec.role_id, authority_scope=spec.authority_scope,
                                       communication_state=spec.communication_state, dt_s=0.0,
                                       decision_clock_s=member.scheduler.last_decision_clock_s,
                                       decision_observation_version=member.scheduler.last_decision_observation_version,
                                       continuation_restore=True)
                        binding._validate_owner_action(member.held_action, context, 0.0,
                            lambda: require_binding(binding, graph=graph, producer_id=spec.agent_id))
                    if not member.external_state and not model._matches_continuation(graph, spec.agent_id):
                        raise RuntimeError("joint.policy.continuation_receiver_changed")
                    if member.external_state and (
                        coordination_state_adapter.capture(model) != member.model_state
                        or binding._admitted_checkpoint_resource_pins() != member.resource_pins
                    ):
                        raise RuntimeError("joint.policy.continuation_receiver_changed")
                    require_binding(binding, graph=graph, producer_id=spec.agent_id)
                    agent._restore_continuation_state(member.scheduler, action=member.held_action)
                    receiver.roster.add(agent)
                except BaseException:
                    agent.close()
                    raise
                continue
            agent.spec = spec
            if spec.domain == "air":
                agent.model.restore(member.model_state)
            elif spec.domain == "joint":
                agent.model.reset(context={"task_graph": graph, "agent_id": spec.agent_id})
            action = member.held_action
            if type(action) is _Vector:
                action = np.frombuffer(action.data, dtype=np.float32).copy()
            agent._restore_continuation_state(member.scheduler, action=action)
        receiver.command_link.restore(state.transport)
        receiver.command_link._legacy_edge_error = state.legacy_edge_error
        receiver._pending_command_inboxes = {node: list(items) for node, items in state.inboxes}
        if agency_owner is not None:
            # Preserve negative history but never copy or recreate a live right.
            withdrawn = set(state.withdrawn_sequences)
            receiver._command_selections = {
                item.sequence: (item, () if item.sequence in withdrawn else None)
                for item in receiver._outstanding()
            }
        receiver.last_delivered_commands = state.last_delivered
        receiver._command_rejections = deque(state.rejections, maxlen=256)
        _require_owner(receiver, consumer_type)
        if state.agency_checkpoint is not None:
            agency_owner.require_continuation_compatible(state.agency_checkpoint)
        return receiver
    except BaseException:
        receiver.close()
        raise


__all__ = ["JointRuntimeCheckpoint"]
