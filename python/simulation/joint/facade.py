"""Route opaque Joint command envelopes into maintained facade assignments."""

from __future__ import annotations

from math import isfinite
from types import MappingProxyType
from typing import Any, Callable, Mapping, Sequence

from python.tasking_contracts.joint.agency_lifecycle import JointAgencyOwner, JointPositionRef
from python.tasking_contracts.joint.command_link import JointCommandLinkEnvelope, matches_joint_delivery
from python.tasking_contracts.common.command_link import command_is_due
from python.tasking_contracts.joint.coordination import ScriptedJointTaskGraph


CommandBuilder = Callable[[JointCommandLinkEnvelope], Any]
ReportBuilder = Callable[[JointCommandLinkEnvelope], Any]


class JointFacadeCommandRouter:
    """Bind explicit Joint node builders to controlled facade entities.

    The router owns only endpoint validation and batch submission.  A builder
    is the domain owner for the native ``MissionCommand`` payload; the Joint
    layer never interprets Air or Naval fields. Optional Agency selection pins
    each target assignment to an explicitly selected native World generation;
    it neither discovers host/entity mappings nor migrates an embodied owner.
    The host serializes owner operations, including this route call.
    """

    def __init__(
        self,
        backend: Any,
        *,
        entity_key_by_node: Mapping[str, tuple[int, int]],
        command_builder_by_node: Mapping[str, CommandBuilder],
        task_graph: ScriptedJointTaskGraph,
        ignored_node_ids: Sequence[str] = (),
        command_authorizer: Callable[[str, str, Any, float], bool] | None = None,
        agency_owner: JointAgencyOwner | None = None,
        position_by_node: Mapping[str, JointPositionRef] | None = None,
        require_endpoint_available: bool = True,
    ) -> None:
        submit = getattr(backend, "submit_mission_commands", None)
        if not callable(submit):
            raise TypeError("joint facade router backend must expose submit_mission_commands")
        if not isinstance(entity_key_by_node, Mapping) or not isinstance(command_builder_by_node, Mapping):
            raise TypeError("joint facade router endpoints and builders must be mappings")
        if type(task_graph) is not ScriptedJointTaskGraph:
            raise TypeError("joint facade router requires the authoritative ScriptedJointTaskGraph")
        if command_authorizer is not None and not callable(command_authorizer):
            raise TypeError("joint facade router command_authorizer must be callable")
        self.backend = backend
        self.task_graph = task_graph
        self.entity_key_by_node = {
            str(node_id): (int(key[0]), int(key[1]))
            for node_id, key in entity_key_by_node.items()
        }
        self.command_builder_by_node = dict(command_builder_by_node)
        self.ignored_node_ids = frozenset(str(node_id) for node_id in ignored_node_ids)
        self._command_authorizer = command_authorizer
        self._agency_owner = agency_owner
        self._agency_targets = MappingProxyType({})
        self._native_worlds = MappingProxyType({})
        for node_id, builder in self.command_builder_by_node.items():
            if not str(node_id).strip() or not callable(builder):
                raise TypeError("joint facade router builders must be callable and node keyed")
        if agency_owner is None:
            if position_by_node is not None:
                raise ValueError("joint facade router positions require an Agency owner")
        else:
            from python.simulation.facade_batch import FacadeBatchBackend

            if type(agency_owner) is not JointAgencyOwner or type(backend) is not FacadeBatchBackend:
                raise TypeError("joint facade router Agency binding requires maintained native and Agency owners")
            if not isinstance(position_by_node, Mapping) or set(position_by_node) != set(entity_key_by_node):
                raise ValueError("joint facade router requires an explicit position for every native endpoint")
            targets, worlds = {}, {}
            graph_nodes = {node.node_id for node in task_graph.nodes}
            roster = backend.entity_keys
            for node_id, position in position_by_node.items():
                key = entity_key_by_node[node_id]
                if (type(node_id) is not str or node_id not in graph_nodes
                        or type(position) is not JointPositionRef):
                    raise TypeError("joint facade router requires exact graph nodes and Agency positions")
                if (type(key) is not tuple or len(key) != 2
                        or any(type(value) is not int for value in key)):
                    raise TypeError("joint facade router Agency binding requires exact native entity keys")
                if key not in roster:
                    raise ValueError("joint facade router Agency entity is not controlled")
                selected = agency_owner.snapshot(position)
                if (selected.node_id != node_id or selected.assignment is None
                        or not selected.assignment.active
                        or (require_endpoint_available and not selected.endpoint_available)):
                    raise ValueError("joint facade router Agency target is not active or node matched")
                targets[node_id] = selected
                worlds.setdefault(key[0], backend.facade.runtime_world_ref(key[0]))
            self._native_backend = backend
            self._native_facade = backend.facade
            self._agency_targets = MappingProxyType(targets)
            self._native_worlds = MappingProxyType(worlds)
            self.entity_key_by_node = MappingProxyType(self.entity_key_by_node)

    def route(self, envelopes: Sequence[JointCommandLinkEnvelope], *, clock_s: float | None = None) -> tuple[str, ...]:
        if not isinstance(envelopes, Sequence) or isinstance(envelopes, (str, bytes)):
            raise TypeError("joint facade router requires a sequence of command envelopes")
        if clock_s is None:
            if self._command_authorizer is not None or self._agency_owner is not None:
                raise ValueError("joint facade router requires current clock for command authorization")
            now = None  # Existing static graph-only compatibility profile.
        else:
            if isinstance(clock_s, bool) or not isinstance(clock_s, (int, float)) or not isfinite(clock_s) or clock_s < 0:
                raise ValueError("joint facade router clock must be finite and non-negative")
            now = float(clock_s)
        assignments: dict[tuple[int, int], Any] = {}
        routed: list[str] = []
        selected = []
        for envelope in envelopes:
            if not isinstance(envelope, JointCommandLinkEnvelope):
                raise TypeError("joint facade router received a non-envelope payload")
            node_id = str(envelope.target_node_id)
            if node_id in self.ignored_node_ids:
                continue
            if node_id not in self.entity_key_by_node:
                raise KeyError(f"joint facade router has no entity endpoint for {node_id!r}")
            if not matches_joint_delivery(self.task_graph, envelope):
                raise ValueError("joint facade router rejects mismatched coordination intent")
            if not self.task_graph.allows_command(envelope.source_node_id, node_id):
                raise ValueError(
                    f"joint facade router rejects undeclared command edge: "
                    f"{envelope.source_node_id!r} -> {node_id!r}"
                )
            grants = None
            if now is not None:
                if not command_is_due(envelope.deliver_at_s, now):
                    raise ValueError("joint facade router command is not yet due")
                if envelope.expires_at_s is not None and now >= envelope.expires_at_s:
                    raise ValueError("joint facade router command has expired")
                grants = self._require_current_command(envelope, now)
            builder = self.command_builder_by_node.get(node_id)
            if builder is None:
                raise KeyError(f"joint facade router has no command builder for {node_id!r}")
            key = self.entity_key_by_node[node_id]
            if key in assignments:
                raise ValueError(f"joint facade router received duplicate command for {node_id!r}")
            assignments[key] = None
            selected.append((key, builder, envelope, grants))
            routed.append(node_id)
        # Check all destinations before any domain builder. A builder may read
        # current state; all live grants are rechecked after builders, before the
        # single existing backend publication. Native remains final authority.
        if now is not None:
            for _key, _builder, envelope, grants in selected:
                self._require_owner_command(envelope, now, grants)
        for key, builder, envelope, grants in selected:
            if now is not None:
                self._require_owner_command(envelope, now, grants)
            assignments[key] = builder(envelope)
        if now is not None:
            for _key, _builder, envelope, grants in selected:
                self._require_current_command(envelope, now, grants)
            # A later trusted callback may invalidate an earlier destination.
            # Sweep actual owners once more with no intervening user callbacks.
            for _key, _builder, envelope, grants in selected:
                self._require_owner_command(envelope, now, grants)
        if assignments:
            self.backend.submit_mission_commands(assignments)
            # Submission acknowledges enqueue.  CommandLink may deliver later;
            # an immediate readback would incorrectly reject valid delayed state.
        return tuple(routed)

    def _require_current_command(self, envelope: JointCommandLinkEnvelope, now: float, grants=None):
        grants = self._require_owner_command(envelope, now, grants)
        if self._command_authorizer is not None and self._command_authorizer(
            envelope.source_node_id, envelope.target_node_id, envelope.payload, now,
        ) is not True:
            raise ValueError("joint facade router current command scope rejected")
        return self._require_owner_command(envelope, now, grants)

    def _require_owner_command(self, envelope: JointCommandLinkEnvelope, now: float, grants):
        agency = self._agency_owner
        if agency is None:
            return
        node_id = envelope.target_node_id
        selected = self._agency_targets[node_id]
        current = agency.snapshot(selected.position)
        if (current.position_revision != selected.position_revision
                or current.assignment != selected.assignment):
            raise ValueError("joint facade router Agency target assignment changed")
        if self.backend is not self._native_backend or self.backend.facade is not self._native_facade:
            raise ValueError("joint facade router selected native owner changed")
        key = self.entity_key_by_node[node_id]
        if key not in self.backend.entity_keys:
            raise ValueError("joint facade router selected native entity is not controlled")
        if not self._native_facade.runtime_world_ref_is_current(self._native_worlds[key[0]]):
            raise ValueError("joint facade router selected native World changed")
        scope = next(node.authority_scope for node in self.task_graph.nodes if node.node_id == node_id)
        current_grants = agency._command_selection(envelope.source_node_id, node_id, now, scope=scope, selected=grants)
        if not current_grants:
            raise ValueError("joint facade router current Agency command scope rejected")
        return current_grants


class JointFacadeReportRouter:
    """Submit domain-owned pilot reports and verify common report identity.

    The Joint layer routes opaque envelopes only.  Report builders remain
    domain-owned and may populate Air, Naval, or Ground slices without a
    cross-domain report schema.
    """

    def __init__(
        self,
        backend: Any,
        *,
        entity_key_by_node: Mapping[str, tuple[int, int]],
        report_builder_by_node: Mapping[str, ReportBuilder],
        ignored_node_ids: Sequence[str] = (),
    ) -> None:
        submit = getattr(backend, "submit_pilot_reports", None)
        if not callable(submit):
            raise TypeError("joint facade report router backend must expose submit_pilot_reports")
        if not isinstance(entity_key_by_node, Mapping) or not isinstance(report_builder_by_node, Mapping):
            raise TypeError("joint facade report router endpoints and builders must be mappings")
        self.backend = backend
        self.entity_key_by_node = {
            str(node_id): (int(key[0]), int(key[1]))
            for node_id, key in entity_key_by_node.items()
        }
        self.report_builder_by_node = dict(report_builder_by_node)
        self.ignored_node_ids = frozenset(str(node_id) for node_id in ignored_node_ids)
        for node_id, builder in self.report_builder_by_node.items():
            if not str(node_id).strip() or not callable(builder):
                raise TypeError("joint facade report builders must be callable and node keyed")

    def route(self, envelopes: Sequence[JointCommandLinkEnvelope]) -> tuple[str, ...]:
        if not isinstance(envelopes, Sequence) or isinstance(envelopes, (str, bytes)):
            raise TypeError("joint facade report router requires a sequence of command envelopes")
        assignments: dict[tuple[int, int], Any] = {}
        routed: list[str] = []
        for envelope in envelopes:
            if not isinstance(envelope, JointCommandLinkEnvelope):
                raise TypeError("joint facade report router received a non-envelope payload")
            node_id = str(envelope.target_node_id)
            if node_id in self.ignored_node_ids:
                continue
            if node_id not in self.entity_key_by_node:
                raise KeyError(f"joint facade report router has no entity endpoint for {node_id!r}")
            builder = self.report_builder_by_node.get(node_id)
            if builder is None:
                raise KeyError(f"joint facade report router has no report builder for {node_id!r}")
            key = self.entity_key_by_node[node_id]
            if key in assignments:
                raise ValueError(f"joint facade report router received duplicate report for {node_id!r}")
            assignments[key] = builder(envelope)
            routed.append(node_id)
        if assignments:
            self.backend.submit_pilot_reports(assignments)
            self._verify_common_report_readback(assignments)
        return tuple(routed)

    def _verify_common_report_readback(self, assignments: Mapping[tuple[int, int], Any]) -> None:
        """Verify common report identity, timing, authority, and provenance."""
        read_chain = getattr(self.backend, "read_command_chain", None)
        roster = getattr(self.backend, "entity_keys", None)
        if not callable(read_chain) or roster is None:
            raise RuntimeError(
                "joint facade report router requires maintained pilot-report readback "
                "to acknowledge delivery"
            )
        chain = read_chain()
        reports = tuple(chain.get("pilot_reports", ())) if isinstance(chain, Mapping) else ()
        keys = tuple(roster)
        for key, expected in assignments.items():
            try:
                index = keys.index(key)
            except ValueError as exc:
                raise KeyError(f"joint facade report router readback has no roster entry for {key!r}") from exc
            if index >= len(reports):
                raise RuntimeError(f"joint facade report router readback omitted report for {key!r}")
            actual = reports[index]
            for name in (
                "active",
                "sender_id",
                "task_id",
                "phase_id",
                "timestamp_s",
                "task_group_id",
                "roe_state",
                "authorization_to_fire",
                "assigned_target_id",
                "engagement_authority_holder_id",
                "engagement_authority_grantor_id",
            ):
                expected_value = _field(expected, name)
                actual_value = _field(actual, name)
                if expected_value != actual_value:
                    raise RuntimeError(
                        f"joint facade report router readback mismatch for {key!r}: "
                        f"{name} expected {expected_value!r}, got {actual_value!r}"
                    )


def _field(value: Any, name: str) -> Any:
    # Maintained native reports keep common provenance in shared_core while
    # domain fields such as phase_id live in the corresponding slice.
    for candidate in (
        value,
        getattr(value, "shared_core", None),
        getattr(value, "air", None),
        getattr(value, "naval_command_authority", None),
        getattr(value, "naval", None),
        getattr(value, "ground", None),
    ):
        if candidate is not None and hasattr(candidate, name):
            return getattr(candidate, name)
    return None


__all__ = ["JointFacadeCommandRouter", "JointFacadeReportRouter"]
