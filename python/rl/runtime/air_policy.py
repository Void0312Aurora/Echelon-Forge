"""Opt-in maintained Air execution profile on the existing Policy/runtime seam.

The checked-in JSON is controller configuration, not trained weights. Its
release digest is pinned by this owner; artifact-supplied metadata is untrusted.
Live authorization is mandatory and supplied by the existing endpoint owner.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import numpy as np

from gym_envs.universal_env_parts.spaces import make_action_space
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
    view = maintained_observation_view_spec()
    return admit_policy(
        policy,
        AgentBinding("autopilot_controller", frozenset({"agent_observation"}),
                     frozenset({"air.takeoff4"}), frozenset({"platform_control"})),
        field_catalogue={field.name: field for field in AIR_EXECUTION_FIELDS},
        observation_version=(1, 0), action_versions={"air.takeoff4": (1, 0)},
        action_dimensions={"air.takeoff4": 4}, action_timings={"air.takeoff4": "window"},
        checkpoint=checkpoint, observation_view=view,
        observation_view_admitter=admit_typed_observation_view_spec,
    )


def create_air_execution_policy_agent(
    *, policy_id: str, artifact: bytes,
    action_authorizer: Callable[[Any, Any, float], Any],
    instrument_state: Callable[[], Any],
    checkpoint: PolicyCheckpoint | None = AIR_EXECUTION_CHECKPOINT,
) -> DecisionRuntimeAgent:
    """Select a maintained registration, admit, verify, load, then bind.

    Callers reset/step/close the returned existing DecisionRuntimeAgent and
    submit its PilotAction through their existing facade. No default changes.
    Endpoint authorization must check live rights on every decision; this
    function does not mint grants or interpret metadata as permissions.
    """
    policy = air_execution_policy_descriptor()
    spec = DecisionRuntimeAgentSpec(
        "air:execution", policy_id, "air", "autopilot_controller",
        authority_scope="platform_control",
    )
    registration = AIR_SCRIPTED_MODEL_REGISTRY.get(policy_id)
    if (registration.domain != "air" or spec.role_id not in registration.role_ids
            or registration.status != "maintained"):
        raise ValueError("air.policy.registration_not_admitted")
    if policy_id != policy.policy_id:
        raise ValueError("air.policy.profile_mismatch")
    if not callable(action_authorizer) or not callable(instrument_state):
        raise TypeError("Air policy requires owner authorization and instrument callbacks")
    admission = admit_air_execution_policy(policy, checkpoint=checkpoint)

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

    space = make_action_space("takeoff4")
    bound = PolicyRuntimeBinding.from_checkpoint_artifact(
        policy, admission, artifact, owner_loader=load_owner,
        bounds=tuple(zip(map(float, space.low), map(float, space.high))), timing="window",
        observation_projector=lambda values, _sources: {
            field.name: np.asarray(value, dtype=np.float32)
            for field, value in zip(AIR_EXECUTION_FIELDS, values)
        },
        action_values=lambda action: action.tolist(), action_authorizer=action_authorizer,
        action_projector=lambda action: build_pilot_action(
            action, action_mode="takeoff4", instrument_state=instrument_state(),
        ),
    )
    return DecisionRuntimeAgent(spec, bound)
