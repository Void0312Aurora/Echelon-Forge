"""Opt-in maintained Air execution profile on the existing Policy/runtime seam.

The checked-in JSON is controller configuration, not trained weights. Its
release digest is pinned by this owner; artifact-supplied metadata is untrusted.
Live authorization is mandatory and supplied by the existing endpoint owner.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable

import numpy as np

from gym_envs.universal_env_parts.spaces import make_action_space
from python.composition.declarations import ContentPin
from python.simulation.air.action import build_pilot_action
from python.tasking_contracts.air.execution.model import AIR_SCRIPTED_EXECUTION_MODEL_ID
from python.tasking_contracts.air.registry import AIR_SCRIPTED_MODEL_REGISTRY
from python.tasking_contracts.common.decision_runtime import (
    DecisionRuntimeAgent, DecisionRuntimeAgentSpec,
)
from python.tasking_contracts.policy import (
    ActionContract, AgentBinding, FieldSpec, ObservationContract, PolicyCheckpoint,
    PolicyDescriptor, PolicyRuntimeBinding, admit_policy,
)
from python.tasking_contracts.policy_checkpoint_resource import verify_checkpoint_resource

from .world_batch.typed_observation_view import (
    admit_typed_observation_view_spec, maintained_observation_view_spec,
)


AIR_EXECUTION_ARTIFACT = Path(__file__).resolve().parents[3] / (
    "examples/policies/air_execution_scripted.v1.json"
)
AIR_EXECUTION_FIELDS = (
    FieldSpec("instruments", "air.instrument_vector.float32.v1", (42,), "mixed_owner_units"),
    FieldSpec("mission", "air.mission.basic.float32.v1", (4,), "mixed_owner_units"),
)
AIR_EXECUTION_CHECKPOINT = PolicyCheckpoint(
    "repo://examples/policies/air_execution_scripted.v1.json",
    "8e7e8ca484f30ead39d7e6e8fc8c97675ad1fc1efa15386c30db4a52c8ebdee7",
    AIR_SCRIPTED_EXECUTION_MODEL_ID, "1", "gym_envs.observation_view", 1, 0,
    "air.takeoff4", 1, 0, "python.tasking_contracts.air.execution",
)
AIR_EXECUTION_DESCRIPTOR = AIR_EXECUTION_ARTIFACT.with_name(
    "air_execution_scripted.checkpoint.v1.json"
)
# The owner release selects metadata independently of candidate input bytes.
# Reissuing a same-key descriptor needs an explicit release-pin update.
AIR_EXECUTION_DESCRIPTOR_PIN = ContentPin(
    "raw-file-sha256.v1", "366b828a476d2cee6912d30db2baf08117968ba2679581e4e5d6679bed8ebb12"
)
AIR_EXECUTION_BINDING = AgentBinding(
    "autopilot_controller", frozenset({"agent_observation"}),
    frozenset({"air.takeoff4"}), frozenset({"platform_control"}),
)


def air_execution_policy_descriptor() -> PolicyDescriptor:
    return PolicyDescriptor(
        AIR_SCRIPTED_EXECUTION_MODEL_ID, "1",
        ObservationContract("gym_envs.observation_view", 1, 0, required=AIR_EXECUTION_FIELDS),
        ActionContract("air.takeoff4", 1, 0, 4, "platform_control"),
        stateful=True, checkpoint=AIR_EXECUTION_CHECKPOINT,
    )


def admit_air_execution_policy(policy: PolicyDescriptor, *, checkpoint: PolicyCheckpoint | None):
    """Owner evidence is independent of caller-supplied implementation metadata."""
    if checkpoint != AIR_EXECUTION_CHECKPOINT:
        raise ValueError("air.policy.checkpoint_provenance_unverified")
    return _admit_air_execution_contract(policy, checkpoint=checkpoint)


def _admit_air_execution_contract(policy: PolicyDescriptor, *, checkpoint: PolicyCheckpoint | None):
    view = maintained_observation_view_spec()
    return admit_policy(
        policy,
        AIR_EXECUTION_BINDING,
        field_catalogue={field.name: field for field in AIR_EXECUTION_FIELDS},
        observation_version=(1, 0), action_versions={"air.takeoff4": (1, 0)},
        action_dimensions={"air.takeoff4": 4}, action_timings={"air.takeoff4": "window"},
        checkpoint=checkpoint, observation_view=view,
        observation_view_admitter=admit_typed_observation_view_spec,
    )


def _project_air_observation(values, _sources):
    return {
        field.name: np.asarray(value, dtype=np.float32)
        for field, value in zip(AIR_EXECUTION_FIELDS, values)
    }


def _air_action_values(action):
    return action.tolist() if isinstance(action, np.ndarray) else action


@dataclass(frozen=True)
class _AirPilotActionProjector:
    instrument_state: Callable[[], Any]

    def __call__(self, action):
        return build_pilot_action(action, action_mode="takeoff4", instrument_state=self.instrument_state())


def _air_binding_options(action_authorizer, instrument_state):
    if not callable(action_authorizer) or not callable(instrument_state):
        raise TypeError("Air policy requires owner authorization and instrument callbacks")
    space = make_action_space("takeoff4")
    return dict(
        bounds=tuple(zip(map(float, space.low), map(float, space.high))), timing="window",
        observation_projector=_project_air_observation,
        action_values=_air_action_values,
        action_authorizer=action_authorizer,
        action_projector=_AirPilotActionProjector(instrument_state),
    )


def create_air_execution_policy_agent(
    *, policy_id: str, artifact: bytes,
    action_authorizer: Callable[[Any, Any, float], Any],
    instrument_state: Callable[[], Any],
    checkpoint: PolicyCheckpoint | None = AIR_EXECUTION_CHECKPOINT,
    descriptor: bytes | None = None,
    legacy_body_only: bool = False,
    decision_period_s: float = 0.0,
) -> DecisionRuntimeAgent:
    """Select a maintained registration, admit, verify, load, then bind.

    Callers reset/step/close the returned existing DecisionRuntimeAgent and
    submit its PilotAction through their existing facade. No default changes.
    Endpoint authorization must check live rights on every decision; this
    function does not mint grants or interpret metadata as permissions.

    The normal path consumes independently release-pinned descriptor and body
    bytes through the existing resource constructor. A supplied ``descriptor``
    may be a relocated copy of that selection, not a new expected pin. The
    explicit ``legacy_body_only`` path retains the earlier body-pin contract;
    neither path implies restoration of a live controller's private state.
    ``decision_period_s`` selects the existing scheduler cadence, not physical
    stepping or action validity; the default preserves decision-on-every-poll.
    """
    policy = air_execution_policy_descriptor()
    spec = DecisionRuntimeAgentSpec(
        "air:execution", policy_id, "air", "autopilot_controller",
        authority_scope="platform_control", decision_period_s=decision_period_s,
    )
    registration = AIR_SCRIPTED_MODEL_REGISTRY.get(policy_id)
    if (registration.domain != "air" or spec.role_id not in registration.role_ids
            or registration.status != "maintained"):
        raise ValueError("air.policy.registration_not_admitted")
    if policy_id != policy.policy_id:
        raise ValueError("air.policy.profile_mismatch")
    binding_options = _air_binding_options(action_authorizer, instrument_state)
    admission = admit_air_execution_policy(policy, checkpoint=checkpoint)
    if type(legacy_body_only) is not bool:
        raise TypeError("air.policy.legacy_body_only_must_be_boolean")
    if legacy_body_only and descriptor is not None:
        raise ValueError("air.policy.legacy_descriptor_conflict")

    def load_owner(payload):
        config = json.loads(payload)
        if config != {
            "schema_version": "air.execution.checkpoint.v1", "model_id": policy_id,
            "action_mode": "takeoff4", "action_dim": 4, "dt": 0.05,
        }:
            raise ValueError("air.policy.checkpoint_configuration_mismatch")
        return AIR_SCRIPTED_MODEL_REGISTRY.create_for(
            domain="air", role_id=spec.role_id, policy_id=policy_id,
            statuses=frozenset({"maintained"}), action_dim=config["action_dim"], dt=config["dt"],
        )

    binding_options["owner_loader"] = load_owner
    if legacy_body_only:
        bound = PolicyRuntimeBinding.from_checkpoint_artifact(
            policy, admission, artifact, **binding_options,
        )
    else:
        resource = verify_checkpoint_resource(
            AIR_EXECUTION_DESCRIPTOR.read_bytes() if descriptor is None else descriptor,
            artifact, expected_descriptor_pin=AIR_EXECUTION_DESCRIPTOR_PIN,
            expected_metadata=AIR_EXECUTION_CHECKPOINT,
        )
        bound = PolicyRuntimeBinding.from_checkpoint_resource(
            policy, admission, resource,
            expected_descriptor_pin=AIR_EXECUTION_DESCRIPTOR_PIN,
            expected_binding=AIR_EXECUTION_BINDING, **binding_options,
        )
    return DecisionRuntimeAgent(spec, bound)


class _AirDecisionInput:
    """Host-owned decision input through the same admitted Policy protocol."""

    def __init__(self, read_input):
        self._read_input = read_input
        self._closed = False

    def reset(self, *, context):
        if self._closed:
            raise RuntimeError("air.policy.input_closed")

    def decide(self, *, observation, context, dt):
        if self._closed:
            raise RuntimeError("air.policy.input_closed")
        # Never pass the caller's extra raw fields: only the contract projection
        # provided to this model by the existing PolicyRuntimeBinding.
        # Validate original types and precision at the binding before the
        # existing native projector performs its float32 conversion. Coercing
        # here would turn bool/text into numbers or round an out-of-bounds
        # binary64 value back into the admitted interval.
        return self._read_input(observation, context, dt)

    def close(self):
        self._closed = True


def create_air_execution_input_agent(
    *, policy_id: str, read_input: Callable[[Any, Any, float], Any],
    action_authorizer: Callable[[Any, Any, float], Any], instrument_state: Callable[[], Any],
    decision_period_s: float = 0.0,
) -> DecisionRuntimeAgent:
    """Admit deterministic host/human input without a separate privileged lane.

    The host owns its input source. This function does not read a UI, establish
    user identity or rights, or present the scripted checkpoint as human input
    provenance. Observation/action contracts, bounds, current endpoint admission
    and native submission are identical to the maintained execution profile.
    The input provider's private state has no continuation/transfer contract.
    Optional AirExecutionInputRecorder / AirExecutionInputReplay callables record
    and replay this exact input-returned boundary, not accepted actions or grants.
    The host owns their lifetime; reset does not implicitly rewind external input.
    Select the same scheduler cadence as the scripted member for fresh roster
    replacement. Held polls consume no input and confer no submission rights.
    """
    if not isinstance(policy_id, str) or not policy_id.strip():
        raise ValueError("air.policy.input_identity_required")
    if not all(callable(value) for value in (read_input, action_authorizer, instrument_state)):
        raise TypeError("Air input policy requires input, authorization and instrument callbacks")
    spec = DecisionRuntimeAgentSpec(
        "air:execution", policy_id, "air", "autopilot_controller",
        authority_scope="platform_control", decision_period_s=decision_period_s,
    )
    policy = replace(air_execution_policy_descriptor(), policy_id=policy_id, checkpoint=None)
    admission = _admit_air_execution_contract(policy, checkpoint=None)
    bound = PolicyRuntimeBinding(
        policy, admission, _AirDecisionInput(read_input),
        **_air_binding_options(action_authorizer, instrument_state),
    )
    return DecisionRuntimeAgent(spec, bound)
