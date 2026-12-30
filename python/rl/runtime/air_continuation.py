"""Exact process-local continuation of the maintained scripted Air Policy owner.

The existing roster resolves live membership; the existing scheduler and Policy
binding own their respective lifecycle facts. Air owns its private model and
PilotAction codecs. This module does not snapshot a native World, a Joint inbox,
an endpoint's authority, or arbitrary Policy implementations.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite
from typing import Any, Callable, Mapping

import ef_py
import numpy as np

from python.composition.declarations import ContentPin
from python.tasking_contracts.air.execution.model import AirExecutionCheckpoint, AirScriptedExecutionModel
from python.tasking_contracts.common.decision_runtime import (
    DecisionRuntimeAgent, DecisionRuntimeAgentSpec, DecisionRuntimeMemberRef,
    DecisionRuntimeRoster, _DecisionRuntimeContinuationState,
)
from python.tasking_contracts.policy import (
    PolicyRuntimeBinding, validate_policy_action, validate_policy_admission,
)

from . import air_policy as owner


_ISSUER = object()
_ACTION_FIELDS = (
    "stick_pitch", "stick_roll", "rudder", "throttle", "gear_handle", "flaps",
    "speedbrake", "brake", "brake_left", "brake_right", "radar_active",
    "radar_scan_az", "radar_scan_el", "tms_up", "master_arm", "fire_weapon",
    "fire_gun", "weapon_select_id", "jettison_emergency", "program_chaff",
    "program_flare", "jammer_transmit", "jammer_mode", "active",
)
_ARTIFACT_PIN = ContentPin("raw-file-sha256.v1", owner.AIR_EXECUTION_CHECKPOINT.artifact_sha256)


@dataclass(frozen=True, slots=True)
class _AirPolicyState:
    model: AirExecutionCheckpoint
    scheduler: _DecisionRuntimeContinuationState
    held_action: tuple[float | int | bool, ...] | None
    descriptor_pin: ContentPin
    artifact_pin: ContentPin


class AirPolicyCheckpoint:
    """Opaque immutable local history, with no live owner, callback or grant.

    Restore independently consumes the exact release again and creates a fresh
    binding epoch. The old member reference is never restored or revived.
    """

    __slots__ = ("_issuer", "_state")

    def __init__(self):
        raise TypeError("air.policy.checkpoint_owner_issued")

    @classmethod
    def _issue(cls, state):
        checkpoint = object.__new__(cls)
        object.__setattr__(checkpoint, "_issuer", _ISSUER)
        object.__setattr__(checkpoint, "_state", state)
        return checkpoint

    def __setattr__(self, name, value):
        raise AttributeError("air.policy.checkpoint_immutable")

    def __copy__(self):
        raise TypeError("air.policy.checkpoint_not_transferable")

    def __deepcopy__(self, memo):
        raise TypeError("air.policy.checkpoint_not_transferable")

    def __reduce_ex__(self, protocol):
        raise TypeError("air.policy.checkpoint_not_transferable")

    def _same_execution(self, other: AirPolicyCheckpoint) -> bool:
        # The two private model checkpoints have distinct local identities.
        return (self._state.model._state == other._state.model._state
                and self._state == replace(other._state, model=self._state.model))


def _require_air_owner(agent: DecisionRuntimeAgent) -> PolicyRuntimeBinding:
    agent._require_continuation_boundary()
    binding = agent.model
    expected_spec = DecisionRuntimeAgentSpec(
        "air:execution", owner.AIR_EXECUTION_CHECKPOINT.policy_id, "air", "autopilot_controller",
        authority_scope="platform_control", decision_period_s=agent.spec.decision_period_s,
    )
    options = owner._air_binding_options(binding._action_authorizer, lambda: None)
    if (
        agent.spec != expected_spec
        or binding.policy != owner.air_execution_policy_descriptor()
        or validate_policy_admission(binding.policy, binding.admission) != owner.AIR_EXECUTION_BINDING
        or binding._admitted_checkpoint_resource_pins() != (owner.AIR_EXECUTION_DESCRIPTOR_PIN, _ARTIFACT_PIN)
        or type(binding.model) is not AirScriptedExecutionModel
        or binding._observation_projector is not owner._project_air_observation
        or binding._action_values is not owner._air_action_values
        or type(binding._action_projector) is not owner._AirPilotActionProjector
        or binding.bounds != options["bounds"] or binding.timing != options["timing"]
        or binding.optional_defaults
    ):
        raise TypeError("air.policy.continuation_owner_unsupported")
    model = binding.model
    if (model.action_dim, model._configured_dt, model.transition_alt_agl_m, model.runway_length_m) != (
        4, 0.05, 140.0, 0.0,
    ):
        raise ValueError("air.policy.continuation_configuration_mismatch")
    return binding


def _pilot_values(action: Any) -> tuple[float | int | bool, ...]:
    """Detach the entire native DTO, independently of the selected action profile."""
    if type(action) is not ef_py.PilotAction:
        raise TypeError("air.policy.continuation_output_unsupported")
    fields = {name for name in dir(action) if not name.startswith("_")}
    if fields != set(_ACTION_FIELDS):
        raise TypeError("air.policy.continuation_output_closure_unsupported")
    values = tuple(getattr(action, name) for name in _ACTION_FIELDS)
    if any(type(value) not in (float, int, bool) or not isfinite(value) for value in values):
        raise ValueError("air.policy.continuation_output_invalid")
    return values


def _pilot_from_values(values):
    action = ef_py.PilotAction()
    for name, value in zip(_ACTION_FIELDS, values, strict=True):
        setattr(action, name, value)
    return action


def _capture_action(action: Any, binding: PolicyRuntimeBinding) -> tuple[float | int | bool, ...]:
    values = _pilot_values(action)
    errors = validate_policy_action(
        binding.policy, values[:4], bounds=binding.bounds, timing=binding.timing,
    )
    if errors:
        raise ValueError(";".join(errors))
    # The maintained takeoff4 projector never emits weapons/sensor/auxiliary
    # commands. A caller-mutated DTO must not acquire new endpoint authority by
    # masquerading as a captured scripted output.
    baseline = owner.build_pilot_action([0, 0, 0, 0], action_mode="takeoff4")
    if action.gear_handle not in (0.0, 1.0) or any(
        getattr(action, name) != getattr(baseline, name) for name in _ACTION_FIELDS[5:]
    ):
        raise ValueError("air.policy.continuation_output_profile_mismatch")
    return values


def capture_air_policy_checkpoint(
    roster: DecisionRuntimeRoster, expected: DecisionRuntimeMemberRef,
) -> AirPolicyCheckpoint:
    """Capture one idle, independent current member and its exact static selection.

    This is caller-serialized, like the existing roster maintenance boundary;
    it is neither a concurrent lease nor a universal cross-owner transaction.
    The source and all existing member handles remain unchanged.
    """
    if type(roster) is not DecisionRuntimeRoster:
        raise TypeError("air.policy.continuation_roster_unsupported")
    agent = roster.independent_member(
        expected, expected_checkpoint_descriptor_pin=owner.AIR_EXECUTION_DESCRIPTOR_PIN,
        expected_checkpoint_artifact_pin=_ARTIFACT_PIN,
    )
    binding = _require_air_owner(agent)
    scheduler = agent._capture_continuation_state()
    model = binding.model.snapshot()
    action = _capture_action(agent._last_action, binding) if scheduler.has_action else None
    # All supported concrete capture work is local and invokes no model loader,
    # decision or endpoint callback. Recheck selection before issuing history.
    if roster.independent_member(expected) is not agent:
        raise RuntimeError("air.policy.continuation_member_changed")
    return AirPolicyCheckpoint._issue(_AirPolicyState(
        model, scheduler, action, owner.AIR_EXECUTION_DESCRIPTOR_PIN, _ARTIFACT_PIN,
    ))


def restore_air_policy_checkpoint(
    checkpoint: AirPolicyCheckpoint, *, artifact: bytes, descriptor: bytes,
    action_authorizer: Callable[[Any, Any, float], Any],
    instrument_state: Callable[[], Any],
    authorization_context: Mapping[str, Any],
) -> DecisionRuntimeAgent:
    """Prepare an independent Air receiver, then publish its fresh binding epoch.

    Exact descriptor/body bytes are selected again through the maintained
    factory. Private model, cadence, elapsed clocks, decision index and a
    detached held PilotAction continue; source callbacks and grants do not.
    A held output passes the destination's current action gate before release,
    without deciding again or reprojecting it with different instruments.
    Future cached outputs retain the existing scheduler semantics; native action
    validity/expiry and endpoint submission remain their actual owner's job.
    The caller supplies the destination's current authorization clock/context,
    independently of historical scheduler time; history never supplies freshness.
    """
    if (
        type(checkpoint) is not AirPolicyCheckpoint
        or getattr(checkpoint, "_issuer", None) is not _ISSUER
        or type(getattr(checkpoint, "_state", None)) is not _AirPolicyState
    ):
        raise TypeError("air.policy.continuation_checkpoint_kind")
    state = checkpoint._state
    if (state.descriptor_pin, state.artifact_pin) != (owner.AIR_EXECUTION_DESCRIPTOR_PIN, _ARTIFACT_PIN):
        raise ValueError("air.policy.continuation_resource_mismatch")
    if not isinstance(authorization_context, Mapping):
        raise TypeError("air.policy.continuation_authorization_context_required")
    context = dict(authorization_context)
    clock = context.get("clock_s")
    if type(clock) not in (float, int) or not isfinite(clock) or clock < 0:
        raise ValueError("air.policy.continuation_authorization_clock_required")
    agent = owner.create_air_execution_policy_agent(
        policy_id=state.scheduler.spec.policy_id, artifact=artifact, descriptor=descriptor,
        action_authorizer=action_authorizer, instrument_state=instrument_state,
        decision_period_s=state.scheduler.spec.decision_period_s,
    )
    try:
        binding = _require_air_owner(agent)
        binding.model.restore(state.model)
        action = None
        if state.held_action is not None:
            action = _pilot_from_values(state.held_action)
            _capture_action(action, binding)
            context.update({
                "agent_id": agent.spec.agent_id, "policy_id": agent.spec.policy_id,
                "policy_version": binding.policy.version,
                "domain": agent.spec.domain, "role_id": agent.spec.role_id,
                "authority_scope": agent.spec.authority_scope,
                "communication_state": agent.spec.communication_state,
                "dt_s": 0.0,
                "episode_seed": state.scheduler.episode_seed,
                "reset_index": state.scheduler.reset_index,
                "policy_checkpoint_ref": owner.AIR_EXECUTION_CHECKPOINT.checkpoint_ref,
                "policy_checkpoint_sha256": owner.AIR_EXECUTION_CHECKPOINT.artifact_sha256,
                "policy_checkpoint_owner": owner.AIR_EXECUTION_CHECKPOINT.owner_ref,
                "decision_clock_s": state.scheduler.last_decision_clock_s,
                "decision_observation_version": state.scheduler.last_decision_observation_version,
                "continuation_restore": True,
            })
            binding._validate_owner_action(
                np.asarray([action.stick_pitch, action.stick_roll, action.rudder, action.throttle]),
                context, 0.0, lambda: _require_air_owner(agent),
            )
        if binding.model.snapshot()._state != state.model._state:
            raise RuntimeError("air.policy.continuation_receiver_changed")
        agent._restore_continuation_state(state.scheduler, action=action)
        return agent
    except BaseException:
        agent.close()
        raise
