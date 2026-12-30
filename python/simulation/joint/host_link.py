"""Explicit native embodiment positions drive selected direct-link availability.

This deterministic engineering model is a distance ceiling, not radio propagation
or local sensing. Agency identity/rights and CommandLink delivery remain separate.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import dist, isfinite
from typing import Mapping

from python.simulation.facade_batch import FacadeBatchBackend
from python.tasking_contracts.common.command_link import ScriptedCommandLink
from python.tasking_contracts.joint.agency_lifecycle import JointAgencyOwner, JointPositionRef


@dataclass(frozen=True, slots=True)
class NativeHostLinkReading:
    source_node_id: str
    target_node_id: str
    clock_s: float
    distance_m: float
    available: bool


class NativeHostRangeLink:
    """Bind declared directed edges to selected current native/Agency hosts.

    The host explicitly selects the entity corresponding to each assignment;
    matching labels do not establish that association. All selected hosts must
    be controlled entities in one native World. Refresh after stepping and before
    transport use. Refresh updates only this binding's edges, with the existing
    queue cancellation/recovery semantics. It never advances native time, changes
    an assignment, or publishes an information/command grant.

    Calls are externally serialized. The transport owner reserves this exact edge
    set exclusively; overlapping adapters/direct availability writes reject.
    Rehost, retirement, succession, native reset or transport restore/reset needs
    an explicitly new binding; endpoint outages alone are reversible. Close
    releases only the reservation, not the last published edge values or queues.
    """

    def __init__(self, backend: FacadeBatchBackend, agency: JointAgencyOwner,
                 link: ScriptedCommandLink, *,
                 entity_key_by_node: Mapping[str, tuple[int, int]],
                 position_by_node: Mapping[str, JointPositionRef],
                 max_range_m_by_edge: Mapping[tuple[str, str], float]):
        if (type(backend) is not FacadeBatchBackend or type(agency) is not JointAgencyOwner
                or type(link) is not ScriptedCommandLink):
            raise TypeError("host_link.maintained_owners_required")
        keys, positions, ranges = dict(entity_key_by_node), dict(position_by_node), dict(max_range_m_by_edge)
        if not keys or set(keys) != set(positions) or not ranges:
            raise ValueError("host_link.explicit_hosts_positions_and_edges_required")
        endpoints = set()
        for edge, ceiling in ranges.items():
            if (type(edge) is not tuple or len(edge) != 2 or any(type(node) is not str for node in edge)
                    or not set(edge).issubset(keys) or edge[0] == edge[1]):
                raise ValueError("host_link.invalid_direct_edge")
            if type(ceiling) not in (int, float) or not isfinite(ceiling) or ceiling <= 0:
                raise ValueError("host_link.positive_finite_range_required")
            link.require_declared_transport_edge(*edge)
            endpoints.update(edge)
        if endpoints != set(keys):
            raise ValueError("host_link.unused_host_selection")
        selected = {}
        for node, key in keys.items():
            if (type(key) is not tuple or len(key) != 2 or any(type(value) is not int for value in key)
                    or key not in backend.entity_keys or type(positions[node]) is not JointPositionRef):
                raise ValueError("host_link.controlled_native_host_required")
            state = agency.snapshot(positions[node])
            if state.node_id != node or state.assignment is None or not state.assignment.active:
                raise ValueError("host_link.active_node_assignment_required")
            selected[node] = state
        worlds = {key[0] for key in keys.values()}
        if len(worlds) != 1:
            raise ValueError("host_link.one_native_world_required")
        self._backend, self._agency, self._link = backend, agency, link
        self._facade = backend.facade
        self._world = self._facade.runtime_world_ref(worlds.pop())
        self._keys, self._positions, self._ranges = keys, selected, ranges
        self._closed = False
        self._writer = link.bind_edge_availability_writer("native_host_range", ranges)

    def refresh(self) -> tuple[NativeHostLinkReading, ...]:
        """Read current native positions, then apply all selected availability."""
        if self._closed:
            raise RuntimeError("host_link.closed")
        if (self._backend.facade is not self._facade
                or not self._facade.runtime_world_ref_is_current(self._world)):
            raise ValueError("host_link.native_world_changed")
        enabled = {}
        for node, selected in self._positions.items():
            current = self._agency.snapshot(selected.position)
            if (current.position_revision != selected.position_revision
                    or current.assignment != selected.assignment):
                raise ValueError("host_link.assignment_changed")
            enabled[node] = current.endpoint_available
        snapshot = self._backend.snapshot()
        by_key = dict(zip(snapshot.entity_keys, snapshot.observations))
        if not set(self._keys.values()).issubset(by_key):
            raise ValueError("host_link.native_host_changed")
        clocks, points = set(), {}
        for node, key in self._keys.items():
            observation = by_key[key]
            point = (observation.x, observation.y, observation.z)
            if observation.id != key[1] or not all(isfinite(value) for value in (*point, observation.sim_time, observation.health)):
                raise ValueError("host_link.invalid_native_observation")
            enabled[node] = enabled[node] and observation.health > 0
            clocks.add(observation.sim_time)
            points[node] = point
        if len(clocks) != 1:
            raise ValueError("host_link.synchronized_native_clock_required")
        now = clocks.pop()
        readings = []
        for (source, target), ceiling in self._ranges.items():
            self._link.require_declared_transport_edge(source, target)
            distance = dist(points[source], points[target])
            if not isfinite(distance):
                raise ValueError("host_link.invalid_native_distance")
            readings.append(NativeHostLinkReading(
                source, target, now, distance,
                enabled[source] and enabled[target] and distance <= ceiling,
            ))
        self._link.commit_edge_availability(self._writer, availability_by_edge={
            (row.source_node_id, row.target_node_id): row.available for row in readings
        }, clock_s=now)
        return tuple(readings)

    def close(self) -> None:
        self._writer.close()
        self._closed = True


__all__ = ["NativeHostRangeLink", "NativeHostLinkReading"]
