"""Admitted existing Joint director output, not a second command/grant owner.

The director reads no domain observation fields and emits an opaque typed intent.
The zero-dimensional numeric contract is complemented by this owner's exact DTO
check; delivery and consumption still use the independent current transport and
Agency checks. Built-in selection and an explicit verified resource/state-owner
selection share that endpoint; neither infers an arbitrary private-state codec.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ..common.command_link import _payload_is_immutable
from ..policy import (
    ActionContract, AgentBinding, ObservationContract, PolicyDescriptor,
    PolicyRuntimeBinding, admit_policy, validate_policy_admission,
)
from .coordination import (
    JOINT_SCRIPTED_COORDINATION_MODEL_ID, ScriptedJointCoordinationIntent,
    ScriptedJointCoordinationModel, ScriptedJointTaskGraph,
)


JOINT_COORDINATION_BINDING = AgentBinding(
    "joint_coordination_director", frozenset(), frozenset({"joint.task_graph_coordination"}),
    frozenset({"task_graph_coordination"}),
)


def joint_coordination_policy_descriptor():
    return PolicyDescriptor(
        JOINT_SCRIPTED_COORDINATION_MODEL_ID, "1",
        ObservationContract("joint.coordination.no_domain_fields", 1, 0),
        ActionContract("joint.task_graph_coordination", 1, 0, 0, "task_graph_coordination"),
        stateful=True,
    )


def _require_selection(graph, producer_id, policy_id=JOINT_SCRIPTED_COORDINATION_MODEL_ID):
    if (type(graph) is not ScriptedJointTaskGraph or not _payload_is_immutable(graph)
            or graph.joint_director_ids() != (producer_id,)):
        raise ValueError("joint.policy.director_selection_required")
    node = next(node for node in graph.nodes if node.node_id == producer_id)
    if (node.role_id != JOINT_COORDINATION_BINDING.role_id
            or node.authority_scope != "task_graph_coordination"
            or node.payload_ref != policy_id):
        raise ValueError("joint.policy.director_contract_mismatch")


def _no_domain_observation(values, _sources):
    return values


def _intent_values(action):
    if type(action) is not ScriptedJointCoordinationIntent:
        raise TypeError("joint.policy.typed_intent_required")
    return ()


def _retain_intent(action):
    return action


@dataclass(frozen=True)
class JointCoordinationStateAdapter:
    """Explicit trusted model owner, not a generic codec or captured callback.

    The host independently selects the same descriptor and capture/restore
    implementation for each receiver. Capture must be observational and return
    detached immutable values. Restore affects only its fresh private model.
    Resource bytes are independently admitted by the normal factory/binding.
    """

    policy: PolicyDescriptor
    capture: object
    restore: object

    def __post_init__(self):
        if type(self.policy) is not PolicyDescriptor or not all(
            callable(hook) for hook in (self.capture, self.restore)
        ):
            raise TypeError("joint.policy.explicit_model_state_owner_required")


def bind_joint_coordination_resource(*, policy, resource, expected_descriptor_pin,
                                     owner_loader, graph, producer_id, action_authorizer):
    """Load an independently selected opaque resource at the actual Joint owner.

    Implementation technique is irrelevant. The exact selected Policy must use
    this owner's no-domain-fields / typed coordination-intent contract. Static
    resource identity never substitutes for the current action authorizer.
    """
    _require_selection(graph, producer_id, policy.policy_id)
    expected = replace(joint_coordination_policy_descriptor(), policy_id=policy.policy_id,
                       version=policy.version, checkpoint=policy.checkpoint, metadata=policy.metadata,
                       stateful=policy.stateful)
    if policy != expected or policy.checkpoint is None:
        raise ValueError("joint.policy.resource_contract_mismatch")
    if not callable(action_authorizer):
        raise TypeError("joint.policy.current_authorizer_required")
    admission = admit_policy(
        policy, JOINT_COORDINATION_BINDING, field_catalogue={}, observation_version=(1, 0),
        action_versions={policy.action.interface_ref: (1, 0)},
        action_dimensions={policy.action.interface_ref: 0},
        action_timings={policy.action.interface_ref: "window"},
        checkpoint=policy.checkpoint,
    )
    return PolicyRuntimeBinding.from_checkpoint_resource(
        policy, admission, resource, expected_descriptor_pin=expected_descriptor_pin,
        expected_binding=JOINT_COORDINATION_BINDING, owner_loader=owner_loader,
        bounds=(), timing="window", observation_projector=_no_domain_observation,
        action_values=_intent_values, action_projector=_retain_intent,
        action_authorizer=_IntentEndpoint(graph, producer_id, action_authorizer),
    )


def _require_coordination_contract(binding, *, graph, producer_id):
    binding._require_continuation_boundary()
    policy = binding.policy
    _require_selection(graph, producer_id, policy.policy_id)
    reference = joint_coordination_policy_descriptor()
    endpoint = binding._action_authorizer
    if (policy.observation != reference.observation or policy.action != reference.action
            or validate_policy_admission(policy, binding.admission) != JOINT_COORDINATION_BINDING
            or binding.bounds != () or binding.timing != "window" or binding.optional_defaults
            or binding._observation_projector is not _no_domain_observation
            or binding._action_values is not _intent_values or binding._action_projector is not _retain_intent
            or type(endpoint) is not _IntentEndpoint
            or set(vars(endpoint)) != {"graph", "producer_id", "authorize"} or endpoint.graph != graph
            or endpoint.producer_id != producer_id or not callable(endpoint.authorize)):
        raise TypeError("joint.policy.continuation_binding_unsupported")
    return binding.model


@dataclass(frozen=True)
class _IntentEndpoint:
    graph: ScriptedJointTaskGraph
    producer_id: str
    authorize: object

    def require_intent(self, action):
        if (not self.graph.matches_intent(action) or action.producer_id != self.producer_id
                or action.target_node_ids != self.graph.command_target_ids(self.producer_id)):
            raise ValueError("joint.policy.intent_contract_mismatch")

    def __call__(self, action, context, dt):
        self.require_intent(action)
        # The receiver authorizes at its current clock. A restored intent still
        # has to match the scheduler's original decision, not a later poll.
        restoring = context.get("continuation_restore") is True
        if (action.clock_s != context["decision_clock_s" if restoring else "clock_s"]
                or action.observation_version != context[
                    "decision_observation_version" if restoring else "observation_version"]):
            raise ValueError("joint.policy.intent_context_mismatch")
        # The host callback checks current rights; an identity/descriptor or a
        # previously accepted output never supplies those rights. Route/consume
        # checks remain necessary, including for scheduler-held outputs.
        return self.authorize(action, context, dt)


def bind_joint_coordination_policy(model, *, graph, producer_id, action_authorizer):
    """Opt in one existing director model to the ordinary Policy binding."""
    _require_selection(graph, producer_id)
    if not callable(action_authorizer):
        raise TypeError("joint.policy.current_authorizer_required")
    if type(model) is not ScriptedJointCoordinationModel or model.producer_id != producer_id:
        raise TypeError("joint.policy.builtin_director_required")
    policy = joint_coordination_policy_descriptor()
    admission = admit_policy(
        policy, JOINT_COORDINATION_BINDING, field_catalogue={}, observation_version=(1, 0),
        action_versions={policy.action.interface_ref: (1, 0)},
        action_dimensions={policy.action.interface_ref: 0},
        action_timings={policy.action.interface_ref: "window"},
    )
    return PolicyRuntimeBinding(
        policy, admission, model, bounds=(), timing="window",
        observation_projector=_no_domain_observation, action_values=_intent_values,
        action_authorizer=_IntentEndpoint(graph, producer_id, action_authorizer),
        action_projector=_retain_intent,
    )


def _require_coordination_binding(binding, *, graph, producer_id):
    """Exact built-in closure for the Joint integration's selected local codec."""
    model = _require_coordination_contract(binding, graph=graph, producer_id=producer_id)
    if (binding.policy != joint_coordination_policy_descriptor()
            or binding._admitted_checkpoint_resource_pins() is not None
            or type(model) is not ScriptedJointCoordinationModel):
        raise TypeError("joint.policy.continuation_binding_unsupported")
    return model
