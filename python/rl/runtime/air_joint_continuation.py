"""Selected two-aircraft native / admitted Air / scripted Joint continuation.

One aircraft belongs to the release-pinned Air controller and one to the
existing scripted Joint Air member. Each is stepped exactly once in the same
native World. This is a concrete caller-serialized composition, not a generic
checkpoint registry, task handoff or a codec for admitted Joint members.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Callable, Mapping

import ef_py

from python.simulation.air.action import build_pilot_action
from python.simulation.air.observation import build_air_scripted_observation
from python.tasking_contracts.air.execution.model import AirScriptedExecutionModel
from python.tasking_contracts.common.decision_runtime import (
    DECISION_RUNTIME_ACTION_DECIDED, DecisionRuntimeRoster, _DecisionRuntimeContinuationState,
)
from python.tasking_contracts.joint.continuation import _vector
from python.tasking_contracts.joint.coordination import ScriptedJointTaskGraph
from python.tasking_contracts.joint.runtime import ScriptedJointRuntimeConsumer

from .air_continuation import (
    _pilot_from_values, _pilot_values, capture_air_policy_checkpoint, restore_air_policy_checkpoint,
)


_ISSUER = object()


@dataclass(frozen=True, slots=True)
class _Selection:
    policy_entity_id: int
    joint_entity_id: int
    joint_air_node_id: str


@dataclass(frozen=True, slots=True)
class _History:
    native: Any
    native_expectation: Any
    policy: Any
    joint: Any
    selection: _Selection


class AirJointCheckpoint:
    """Private native clone plus immutable owner histories; no live grants.

    This history is process-local, can produce several independent receivers,
    and must be explicitly closed when no longer needed. Its native clone is
    never returned to callers. Closing history does not close existing children.
    """

    __slots__ = ("_issuer", "_history")

    def __init__(self):
        raise TypeError("air_joint.checkpoint_owner_issued")

    @classmethod
    def _issue(cls, history):
        result = object.__new__(cls)
        object.__setattr__(result, "_issuer", _ISSUER)
        object.__setattr__(result, "_history", history)
        return result

    def __setattr__(self, name, value):
        raise AttributeError("air_joint.checkpoint_immutable")

    def __copy__(self):
        raise TypeError("air_joint.checkpoint_process_local")

    def __deepcopy__(self, memo):
        raise TypeError("air_joint.checkpoint_process_local")

    def __reduce_ex__(self, protocol):
        raise TypeError("air_joint.checkpoint_process_local")

    @property
    def agency_history(self):
        return _history(self).joint.agency_history

    def close(self):
        object.__setattr__(self, "_history", None)


def _history(checkpoint):
    if type(checkpoint) is not AirJointCheckpoint or checkpoint._issuer is not _ISSUER:
        raise TypeError("air_joint.checkpoint_kind")
    history = checkpoint._history
    if history is None:
        raise RuntimeError("air_joint.checkpoint_closed")
    if not history.native.validate_snapshot_expectation(history.native_expectation).current():
        raise RuntimeError("air_joint.checkpoint_native_changed")
    return history


def _refs(selection):
    result = []
    for entity_id in (selection.policy_entity_id, selection.joint_entity_id):
        value = ef_py.WorldEntityRef()
        value.world_index, value.entity_id = 0, entity_id
        result.append(value)
    return result


def _packet(native, selection):
    packet = native.read_observation_packet(_refs(selection))
    if (len(packet.agent_observations) != 2 or len(packet.instrument_states) != 2
            or tuple(row.id for row in packet.agent_observations)
            != (selection.policy_entity_id, selection.joint_entity_id)):
        raise ValueError("air_joint.native_entity_selection_mismatch")
    return packet


def _observations(packet):
    return tuple(build_air_scripted_observation(observation, instruments)
                 for observation, instruments in zip(packet.agent_observations, packet.instrument_states))


def _clone_native(native):
    result = native.checkpoint()
    if result is None or not result.valid():
        raise RuntimeError("air_joint.native_checkpoint_failed")
    return result


@dataclass(frozen=True, slots=True)
class _Poll:
    """Live member and detached values. Never put this local guard in history."""

    agent: Any
    scheduler: _DecisionRuntimeContinuationState
    held: Any
    controller: Any = None

    @classmethod
    def air(cls, agent, *, policy):
        state = agent._capture_continuation_state()
        if agent._has_admitted_binding != policy:
            raise TypeError("air_joint.controller_binding_mismatch")
        model = agent.model.model if policy else agent.model
        if type(model) is not AirScriptedExecutionModel:
            raise TypeError("air_joint.scripted_controller_required")
        held = None
        if state.has_action:
            held = (_pilot_values(agent._last_action) if policy else
                    _vector(agent._last_action, model.action_dim))
        return cls(agent, state, held, model.snapshot()._state)

    def require_successor(self, current, report, clock):
        before, after = self.scheduler, current.scheduler
        increment = int(report.action_source == DECISION_RUNTIME_ACTION_DECIDED)
        elapsed = 0.0 if before.last_clock_s is None else clock - before.last_clock_s
        if (current.agent is not self.agent or before.spec != after.spec
                or before.reset_index != after.reset_index or before.episode_seed != after.episode_seed
                or after.last_clock_s != clock or report.clock_s != clock or report.dt_s != elapsed
                or after.decision_index != before.decision_index + increment
                or report.decision_index != after.decision_index
                or (not increment and (self.held != current.held or self.controller != current.controller))):
            raise RuntimeError("air_joint.decision_changed_during_preparation")


@dataclass(frozen=True, slots=True)
class _Boundary:
    policy: _Poll
    wing: _Poll
    director: _Poll
    delivery: tuple
    inboxes: tuple
    last_delivered: tuple
    rejections: tuple


class AirJointRuntime:
    """Own the selected branch, Air roster and Joint consumer after attachment.

    The caller supplies independent endpoint authorization, and serializes all
    access including direct calls on these owners. The endpoint callback checks
    every native submission, including held actions; Policy admission alone does
    not grant execution. Unsupported owners fail capture through their existing
    codecs. No alias isolation against arbitrary same-process references is
    claimed, and a failed step requires disposal rather than partial retry.
    """

    def __init__(self, native, policy_roster, joint, *, policy_entity_id: int,
                 joint_entity_id: int, joint_air_node_id: str,
                 authorize_native_actions: Callable[[Any, float], bool]):
        if type(native) is not ef_py.RuntimeFacadeNativeBranch or not native.valid():
            raise TypeError("air_joint.native_branch_required")
        if type(policy_roster) is not DecisionRuntimeRoster:
            raise TypeError("air_joint.policy_roster_required")
        if type(joint) is not ScriptedJointRuntimeConsumer:
            raise TypeError("air_joint.joint_owner_required")
        if not callable(authorize_native_actions):
            raise TypeError("air_joint.current_native_authorizer_required")
        if (type(policy_entity_id) is not int or type(joint_entity_id) is not int
                or min(policy_entity_id, joint_entity_id) <= 0 or policy_entity_id == joint_entity_id):
            raise ValueError("air_joint.distinct_native_entities_required")
        if tuple(spec.agent_id for spec in policy_roster.snapshot()) != ("air:execution",):
            raise ValueError("air_joint.exact_policy_roster_required")
        nodes = tuple(node for node in joint.graph.nodes if node.active)
        air_nodes = tuple(node for node in nodes if node.domain == "air")
        if (len(nodes) != 2 or len(air_nodes) != 1 or air_nodes[0].node_id != joint_air_node_id
                or air_nodes[0].authority_scope != "platform_control"):
            raise ValueError("air_joint.director_and_air_graph_required")
        self.native, self.policy_roster, self.joint = native, policy_roster, joint
        self._selection = _Selection(policy_entity_id, joint_entity_id, joint_air_node_id)
        self._authorize_native_actions = authorize_native_actions
        self._closed, self._active, self._healthy = False, False, True
        self._world_ref = native.runtime_world_ref()
        self._native_expected = native.snapshot_expectation()
        clock = _packet(native, self._selection).source_time_s
        # Check the actual admitted release, not just the roster label. A
        # host-input Policy has a separate replay contract, not this codec.
        capture_air_policy_checkpoint(policy_roster, policy_roster.capture_member("air:execution"))
        self._expected = self._boundary(clock)
        schedulers = tuple(poll.scheduler for poll in (
            self._expected.policy, self._expected.wing, self._expected.director,
        ))
        if any(s.episode_seed != self._native_expected.facts.episode_seed for s in schedulers):
            raise ValueError("air_joint.episode_seed_mismatch")
        last = schedulers[0].last_clock_s
        if any(s.last_clock_s != last for s in schedulers) or (last is not None and last > clock):
            raise ValueError("air_joint.initial_poll_clock_mismatch")

    def _boundary(self, clock):
        # Public traffic/grants can change between polls. The composition owns
        # both Air controllers, all scheduler polls and delivery to the inbox.
        if self.joint._closed or self.joint._operation_depth or not self.joint._continuation_healthy:
            raise RuntimeError("air_joint.joint_not_idle")
        policy = self.policy_roster.agent("air:execution")
        wing = self.joint.roster.agent(self._selection.joint_air_node_id)
        director_id, = self.joint.graph.joint_director_ids()
        director = self.joint.roster.agent(director_id)
        return _Boundary(
            _Poll.air(policy, policy=True), _Poll.air(wing, policy=False),
            _Poll(director, director._capture_continuation_state(), director._last_action),
            self.joint.command_link._consumer_cursor(clock_s=clock, episode_seed=director.episode_seed),
            tuple(self.joint.pending_command_inboxes.items()),
            self.joint.last_delivered_commands, self.joint.command_rejections,
        )

    def _require_boundary(self, expected, clock, diagnostic):
        if self._closed:
            raise RuntimeError(diagnostic)
        try:
            current = self._boundary(clock)
        except (KeyError, ValueError, TypeError, RuntimeError) as error:
            raise RuntimeError(diagnostic) from error
        if current != expected:
            raise RuntimeError(diagnostic)

    def _require_idle(self):
        if type(self) is not AirJointRuntime or set(vars(self)) != {
            "native", "policy_roster", "joint", "_selection", "_authorize_native_actions",
            "_closed", "_active", "_healthy", "_world_ref", "_native_expected", "_expected",
        }:
            raise TypeError("air_joint.runtime_closure_unsupported")
        if self._closed or not self._healthy or self._active:
            raise RuntimeError("air_joint.idle_healthy_owner_required")
        if not self.native.runtime_world_ref_is_current(self._world_ref):
            raise RuntimeError("air_joint.native_owner_changed")
        if not self.native.validate_snapshot_expectation(self._native_expected).current():
            raise RuntimeError("air_joint.native_changed_outside_runtime")
        packet = _packet(self.native, self._selection)
        self._require_boundary(self._expected, packet.source_time_s, "air_joint.decision_changed_outside_runtime")
        return packet

    def step(self):
        """Advance both real controllers, then one native step, or latch failure.

        External input after a checkpoint (new traffic, grants, callbacks) is a
        receiver choice, not historical authority. Joint-delivered commands use
        the existing model/inbox contract, not invented navigation-task semantics.
        """
        packet = self._require_idle()
        self._active = True
        try:
            expected = self._native_expected
            clock = packet.source_time_s
            policy_obs, joint_obs = _observations(packet)
            member = self.policy_roster.capture_member("air:execution")
            agent = self.policy_roster.independent_member(member)
            policy_step = agent.step(
                observation={name: policy_obs[name].tolist() for name in ("instruments", "mission")},
                clock_s=clock, context={"phase_name": "stable_flight"},
                observation_version=f"native:{clock!r}",
            )
            # Capture the Air result before the director or a command callback
            # can touch that member. A first decision has no previous held value.
            air = _Poll.air(agent, policy=True)
            self._expected.policy.require_successor(air, policy_step.report, clock)
            director, = self.joint.graph.joint_director_ids()
            joint_steps = self.joint.step(
                observations={director: {}, self._selection.joint_air_node_id: joint_obs},
                clock_s=clock, context_by_node={self._selection.joint_air_node_id: {"phase_name": "stable_flight"}},
                observation_versions={self._selection.joint_air_node_id: f"native:{clock!r}"},
            )
            wing = self._selection.joint_air_node_id
            prepared = self._boundary(clock)
            if prepared.policy != air:
                raise RuntimeError("air_joint.policy_changed_during_preparation")
            self._expected.wing.require_successor(prepared.wing, joint_steps[wing].report, clock)
            self._expected.director.require_successor(prepared.director, joint_steps[director].report, clock)
            if prepared.delivery[0] is not self._expected.delivery[0]:
                raise RuntimeError("air_joint.transport_changed_during_preparation")
            joint_agent = self.joint.roster.agent(wing)
            action_dim = joint_agent.model.action_dim
            if action_dim not in (4, 17):
                raise ValueError("air_joint.action_profile_unsupported")
            projected = build_pilot_action(
                joint_steps[wing].action, action_mode="takeoff4" if action_dim == 4 else "full",
                instrument_state=packet.instrument_states[1],
            )
            # The endpoint votes on detached candidates. Neither a retained
            # callback argument nor the returned result aliases a held cache.
            values = (prepared.policy.held, _pilot_values(projected))
            actions = tuple(_pilot_from_values(row) for row in values)
            if self._authorize_native_actions(actions, clock) is not True:
                raise ValueError("air_joint.native_action_not_authorized")
            if tuple(map(_pilot_values, actions)) != values:
                raise RuntimeError("air_joint.endpoint_action_changed")
            if self._closed or not self.native.validate_snapshot_expectation(expected).current():
                raise RuntimeError("air_joint.native_changed_during_preparation")
            self.policy_roster.independent_member(member)
            self._require_boundary(prepared, clock, "air_joint.decision_changed_during_preparation")
            policy_step = replace(policy_step, action=_pilot_from_values(values[0]))
            joint_steps[wing] = replace(joint_steps[wing], action=joint_steps[wing].action.copy())
            assignments = []
            for entity_id, row in zip((self._selection.policy_entity_id, self._selection.joint_entity_id), values):
                assignment = ef_py.WorldPilotActionAssignment()
                assignment.world_index, assignment.entity_id, assignment.action = 0, entity_id, _pilot_from_values(row)
                assignments.append(assignment)
            if not self.native.step_pilot_actions(assignments):
                raise RuntimeError("air_joint.native_step_failed")
            self._native_expected = self.native.snapshot_expectation()
            self._expected = prepared
            return policy_step, joint_steps, _packet(self.native, self._selection)
        except BaseException:
            self._healthy = False
            raise
        finally:
            self._active = False

    def checkpoint(self, *, coordination_state_adapter=None) -> AirJointCheckpoint:
        """Capture idle owners; an explicit model-state hook is trusted owner code."""
        packet = self._require_idle()
        self._active = True
        try:
            member = self.policy_roster.capture_member("air:execution")
            policy = capture_air_policy_checkpoint(self.policy_roster, member)
            transport = self.joint.command_link.snapshot()
            joint = self.joint.snapshot(coordination_state_adapter=coordination_state_adapter)
            if (self._closed or not self.native.validate_snapshot_expectation(self._native_expected).current()
                    or self.joint.command_link.snapshot()._state != transport._state):
                raise RuntimeError("air_joint.source_changed_during_capture")
            self.policy_roster.independent_member(member)
            self._require_boundary(self._expected, packet.source_time_s, "air_joint.source_changed_during_capture")
            native = _clone_native(self.native)
            return AirJointCheckpoint._issue(_History(
                native, native.snapshot_expectation(), policy, joint, self._selection,
            ))
        finally:
            self._active = False

    def close(self):
        """Retire decision owners; drop this runtime's native/callback references."""
        if not self._closed:
            self._closed = True
            self._expected = None
            try:
                self.joint.close()
            finally:
                try:
                    self.policy_roster.close()
                finally:
                    self.native = None
                    self.policy_roster = self.joint = self._authorize_native_actions = None


def restore_air_joint_checkpoint(
    checkpoint: AirJointCheckpoint, *, artifact: bytes, descriptor: bytes,
    graph: ScriptedJointTaskGraph, action_authorizer: Callable,
    command_authorizer: Callable, authorize_native_actions: Callable,
    authorization_context: Mapping[str, Any], agency_owner=None,
    coordination_policy_authorizer=None, coordination_authorization_context=None,
    coordination_state_adapter=None, joint_registries=None, joint_factory_kwargs_by_node=None,
) -> AirJointRuntime:
    """Prepare private receivers, independently admit resources/rights, then return.

    Native uses its supported built-in or retained selected-catalog profile; Air
    rechecks its release pins and held output with current destination authority;
    Joint independently selects graph, callback and optional compatible Agency.
    Any preparation failure closes new models and exposes no runtime. Source
    owners are neither retained nor rewound. This is not a distributed rollback.
    """
    history = _history(checkpoint)
    native = _clone_native(history.native)
    expected = native.snapshot_expectation()
    selection = history.selection
    agent = joint = None
    try:
        agent = restore_air_policy_checkpoint(
            history.policy, artifact=artifact, descriptor=descriptor,
            action_authorizer=action_authorizer,
            instrument_state=lambda: _packet(native, selection).instrument_states[0],
            authorization_context=authorization_context,
        )
        joint = ScriptedJointRuntimeConsumer.from_checkpoint(
            history.joint, graph=graph, command_authorizer=command_authorizer, agency_owner=agency_owner,
            coordination_policy_authorizer=coordination_policy_authorizer,
            coordination_authorization_context=coordination_authorization_context,
            coordination_state_adapter=coordination_state_adapter, registries=joint_registries,
            factory_kwargs_by_node=joint_factory_kwargs_by_node,
        )
        roster = DecisionRuntimeRoster([agent])
        # Run the last external state hook before the callback-free Air check.
        # A well-formed but changed output or controller is not the saved one.
        actual_joint = joint.snapshot(coordination_state_adapter=coordination_state_adapter)
        actual_policy = capture_air_policy_checkpoint(roster, roster.capture_member(agent.spec.agent_id))
        if history.joint.agency_history is not None:
            agency_owner.require_continuation_compatible(history.joint.agency_history)
        if (not history.policy._same_execution(actual_policy) or not history.joint._same_execution(actual_joint)
                or _history(checkpoint) is not history or not native.validate_snapshot_expectation(expected).current()):
            raise RuntimeError("air_joint.receiver_changed_during_preparation")
        return AirJointRuntime(
            native, roster, joint, policy_entity_id=selection.policy_entity_id,
            joint_entity_id=selection.joint_entity_id, joint_air_node_id=selection.joint_air_node_id,
            authorize_native_actions=authorize_native_actions,
        )
    except BaseException:
        try:
            if joint is not None:
                joint.close()
        finally:
            if agent is not None:
                agent.close()
        raise


__all__ = ["AirJointCheckpoint", "AirJointRuntime", "restore_air_joint_checkpoint"]
