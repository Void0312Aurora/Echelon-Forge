"""Continue accepted navigation on an independent World without retiring the source.

The default requires a host-replayed input prefix. Explicit include_world=True
additionally retains the native owner's verified resource and execution history.
An explicitly attached command link contributes queue and inbox history, never
its live writers or current authority.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace
from weakref import ref

import ef_py

from python.simulation.facade_batch import FacadeBatchBackend
from python.tasking_contracts.joint.agency_lifecycle import JointAgencyCheckpoint, JointAgencyOwner
from python.tasking_contracts.joint.coordination import ScriptedJointTaskGraph

from .air_tasking import (
    AirAgencyTaskRuntime, _TaskTraffic, _capture_task_execution, _native_execution_facts, _same_task_members,
)


@dataclass(frozen=True, slots=True)
class _Replay:
    source_backend: ref
    worlds: tuple
    roster: tuple
    graph: ScriptedJointTaskGraph
    slots: tuple
    positions: tuple
    organization: JointAgencyCheckpoint
    native: tuple
    world_state: ef_py.RuntimeNativeWorldCheckpoint | None
    clock: float
    step_index: int
    members: tuple
    commands: tuple
    order: tuple
    traffic: _TaskTraffic | None


def _require_batch(backend, *, count=None):
    if (type(backend) is not FacadeBatchBackend or type(backend.facade) is not ef_py.RuntimeFacade
            or backend.world_count() < 1 or backend.facade.world_count() != backend.world_count()
            or (count is not None and count != backend.world_count())
            or {world for world, _ in backend.entity_keys} != set(range(backend.world_count()))):
        raise ValueError("air.task.replay_complete_world_roster_required")


def _verify_receiver(receiver, history, commands, roster):
    _require_batch(receiver.backend, count=len(history.worlds))
    members, now = _capture_task_execution(receiver)
    if (now != history.clock or _native_execution_facts(receiver) != history.native
            or receiver._step_index != history.step_index
            or not _same_task_members(members, history.members)
            or receiver._accepted_order != dict(history.order)
            or receiver._keys != {node: roster[slot] for node, slot in history.slots}
            or receiver._router.task_graph != history.graph
            or receiver.backend.entity_keys != roster
            or any(receiver._accepted_commands.get(node) is not command for node, command in commands.items())):
        raise ValueError("air.task.replay_boundary_mismatch")
    if history.world_state is not None and not history.world_state.same_state_as(
            receiver.backend.capture_world_batch()):
        raise ValueError("air.task.replay_native_history_mismatch")
    if history.traffic is not None:
        history.traffic.require_same(receiver._delivery, now)
        if receiver.command_link._edge_writers:
            raise ValueError("air.task.unpublished_transport_writer")


class AirTaskReplayCheckpoint:
    """Reusable process-local task history, optionally including all native Worlds."""

    __slots__ = ("_history", "_preparing", "_published")

    def __reduce_ex__(self, protocol):
        raise TypeError("air.task.process_local_checkpoint")

    def __init__(self, source: AirAgencyTaskRuntime, *, include_world: bool = False):
        if type(source) is not AirAgencyTaskRuntime:
            raise TypeError("air.task.replay_source_required")
        if type(include_world) is not bool:
            raise TypeError("air.task.explicit_world_selection_required")
        if hasattr(self, "_history"):
            raise RuntimeError("air.task.replay_checkpoint_already_initialized")
        source._require_idle()
        _require_batch(source.backend)
        # Cross-World admission requires the full private codec, not the
        # weaker fact comparison of the single-World host-prefix mode.
        if not include_world and source.backend.world_count() != 1:
            raise ValueError("air.task.replay_single_world_required")
        self._preparing = False
        self._published = []
        source._operation_active = True
        try:
            members, clock = _capture_task_execution(source)
            if set(source._worlds) != set(range(source.backend.world_count())):
                raise ValueError("air.task.replay_complete_world_roster_required")
            roster = source.backend.entity_keys
            slots = {key: slot for slot, key in enumerate(roster)}
            # Explicit native capture must fail closed on unsupported resources.
            # The snapshot carries logical selections, never reusable Flecs ids.
            world_state = source.backend.capture_world_batch() if include_world else None
            self._history = _Replay(
                ref(source.backend), tuple(source._worlds.values()), roster,
                source._router.task_graph, tuple((n, slots[key]) for n, key in source._keys.items()),
                tuple((n, s.position) for n, s in source._positions.items()),
                source._agency.capture_continuation(), _native_execution_facts(source), world_state, clock,
                source._step_index, members, tuple(source.accepted_commands.items()),
                tuple(source._accepted_order.items()),
                None if source._delivery is None else source._delivery.capture(clock),
            )
        finally:
            source._operation_active = False

    def close(self):
        self._history = None
        self._published.clear()

    def _require_open(self):
        if self._history is None:
            raise RuntimeError("air.task.replay_checkpoint_closed")
        return self._history

    @property
    def organization(self) -> JointAgencyCheckpoint:
        return self._require_open().organization

    @contextmanager
    def _preparation(self):
        h = self._require_open()
        if self._preparing:
            raise RuntimeError("air.task.replay_preparation_in_progress")
        self._preparing = True
        try:
            yield h
        finally:
            self._preparing = False

    def resume(self, backend: FacadeBatchBackend, agency: JointAgencyOwner, *, task_graph,
               entity_key_by_node, position_by_node, authorize_continuation, link_options=None) -> AirAgencyTaskRuntime:
        """Rebind to an already replayed World; never submit or advance during admission."""
        with self._preparation() as h:
            return self._resume(h, backend, agency, task_graph, dict(entity_key_by_node),
                                dict(position_by_node), authorize_continuation, link_options)

    def restore(self, agency: JointAgencyOwner, *, task_graph, slot_by_node, position_by_node,
                authorize_continuation, link_options=None) -> AirAgencyTaskRuntime:
        """Restore without replay. Host owns the runtime, backend and any restored link."""
        with self._preparation() as h:
            if h.world_state is None:
                raise ValueError("air.task.native_checkpoint_required")
            slots = dict(slot_by_node)
            if (any(type(node) is not str or type(slot) is not int for node, slot in slots.items())
                    or slots != dict(h.slots)):
                raise ValueError("air.task.replay_slot_mismatch")
            positions = dict(position_by_node)
            self._require_open()
            backend = FacadeBatchBackend.restore_world_batch(h.world_state)
            try:
                roster = backend.entity_keys
                if len(roster) != len(h.roster):
                    raise ValueError("air.task.replay_selection_mismatch")
                keys = {node: roster[slot] for node, slot in h.slots}
                return self._resume(h, backend, agency, task_graph, keys, positions, authorize_continuation, link_options)
            except BaseException:
                backend.close()
                raise

    def _resume(self, h, backend, agency, task_graph, keys, positions, authorize_continuation, link_options):
        if type(backend) is not FacadeBatchBackend or type(agency) is not JointAgencyOwner:
            raise TypeError("air.task.replay_maintained_owners_required")
        if not callable(authorize_continuation):
            raise TypeError("air.task.current_continuation_authorizer_required")
        if (h.traffic is None) != (link_options is None):
            raise ValueError("air.task.transport_profile_mismatch")
        _require_batch(backend, count=len(h.worlds))
        roster = backend.entity_keys
        if (type(task_graph) is not ScriptedJointTaskGraph or task_graph != h.graph
                or len(roster) != len(h.roster) or positions != dict(h.positions)
                or (h.world_state is None and roster != h.roster)
                or keys != {node: roster[slot] for node, slot in h.slots}):
            raise ValueError("air.task.replay_selection_mismatch")
        if backend is h.source_backend() or any(
            backend.facade.runtime_world_ref_is_current(world) for world in h.worlds
        ):
            raise ValueError("air.task.independent_replayed_world_required")
        if any(backend.facade.runtime_world_ref_is_current(world) for world in self._published):
            raise ValueError("air.task.replay_world_already_published")
        agency.require_continuation_compatible(h.organization)
        # The immutable task remains history; explicit compare-and-replace uses
        # a distinct envelope selection in every independent World.
        commands = {node: replace(command) for node, command in h.commands}
        receiver = AirAgencyTaskRuntime._prepare_receiver(
            backend, agency, task_graph=task_graph, entity_key_by_node=keys,
            position_by_node=positions, members=h.members, commands=commands,
            order=h.order, step_index=h.step_index,
        )
        delivery = None
        try:
            if h.traffic is not None:
                delivery = h.traffic.prepare(link_options, h.clock, keys)
                receiver._delivery = delivery
            self._require_open()
            agency.require_continuation_compatible(h.organization)
            _verify_receiver(receiver, h, commands, roster)
            receiver._admit_continuation(authorize_continuation, h.clock)
            if self._require_open() is not h:
                raise RuntimeError("air.task.replay_checkpoint_changed")
            agency.require_continuation_compatible(h.organization)
            _verify_receiver(receiver, h, commands, roster)
            self._published.extend(receiver._worlds.values())
            return receiver
        except BaseException:
            if delivery is not None:
                delivery.link.close()
            receiver.close()
            raise


__all__ = ["AirTaskReplayCheckpoint"]
