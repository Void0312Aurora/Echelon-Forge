"""Accepted Air navigation tasks continue locally without a command link.

This bounded simulation adapter uses the existing Agency router, native mission
command and scripted Air execution Policy. It owns accepted task lifetime, not
command authority, transport, organization identity or a second scheduler.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import isfinite
from types import MappingProxyType
from typing import Mapping
from weakref import WeakValueDictionary

import numpy as np

from python.simulation.air.action import build_pilot_action
from python.simulation.air.execution_report import AirExecutionReport, _execution_observations
from python.simulation.facade_batch import FacadeBatchBackend
from python.tasking_contracts.air.execution import AirScriptedExecutionModel
from python.tasking_contracts.common.command_link import (
    CommandLinkCheckpoint, CommandLinkEnvelope, ScriptedCommandLink, _payload_is_immutable,
)
from python.tasking_contracts.common.decision_runtime import (
    DecisionRuntimeAgent, DecisionRuntimeAgentSpec, DecisionRuntimeStep,
)
from python.tasking_contracts.joint.agency_lifecycle import (
    JointAgencyOwner, JointInformationAdmission, JointInformationReport, JointPositionRef,
)
from python.tasking_contracts.joint.coordination import ScriptedJointTaskGraph

from .facade import JointFacadeCommandRouter


@dataclass(frozen=True, slots=True)
class AirNavigationTask:
    """Finite vector-flight task; no target selection or engagement permission."""

    task_id: str
    heading_deg: float
    altitude_m: float
    speed_mps: float
    valid_until_s: float
    # Within this Agency's directed sender stream, an unstamped legacy task
    # denotes the first assignment only. Never infer a later issuer at delivery.
    source_assignment_revision: int = field(default=1, kw_only=True)

    def __post_init__(self):
        if type(self.source_assignment_revision) is not int or self.source_assignment_revision <= 0:
            raise ValueError("air.task.positive_source_assignment_revision_required")
        if type(self.task_id) is not str or not self.task_id.strip():
            raise ValueError("air.task.nonempty_task_id_required")
        for value in (self.heading_deg, self.altitude_m, self.speed_mps, self.valid_until_s):
            if type(value) not in (int, float) or not isfinite(value):
                raise ValueError("air.task.finite_navigation_values_required")
        if self.altitude_m < 0 or self.speed_mps <= 0 or self.valid_until_s <= 0:
            raise ValueError("air.task.invalid_navigation_bounds")


@dataclass(frozen=True)
class AirNavigationStep:
    snapshot: object
    tasks: Mapping[str, AirNavigationTask]
    decisions: Mapping[str, DecisionRuntimeStep]
    execution_reports: Mapping[tuple[int, int], AirExecutionReport]


@dataclass(frozen=True, slots=True)
class _TaskTraffic:
    queue: CommandLinkCheckpoint
    inbox: tuple[CommandLinkEnvelope, ...]
    legacy_edges: bool
    emitted_sequences: tuple[int, ...]

    def prepare(self, options, clock, nodes):
        # The receiver selects topology, never a live link to rewind in place.
        if not isinstance(options, Mapping) or set(options) - {
            "active_node_ids", "command_edges", "transport_edges", "transport_routes",
        }:
            raise TypeError("air.task.current_link_topology_required")
        link = ScriptedCommandLink(**dict(options))
        try:
            link.restore(self.queue)
            return _TaskDelivery(link, clock, nodes, restored=self)
        except BaseException:
            link.close()
            raise

    def require_same(self, delivery, clock):
        actual = delivery.capture(clock)
        if (actual.queue._state != self.queue._state or actual.inbox != self.inbox
                or actual.legacy_edges != self.legacy_edges or actual.emitted_sequences != self.emitted_sequences):
            raise ValueError("air.task.transport_history_mismatch")


class _TaskDelivery:
    """One consumer of the host's link. The link alone schedules and expires traffic."""

    __slots__ = ("link", "cursor", "inbox", "emitted", "historical")

    def __init__(self, link, clock, nodes, *, restored=None):
        if type(link) is not ScriptedCommandLink or set(vars(link)) != ScriptedCommandLink._continuation_fields:
            raise TypeError("air.task.maintained_command_link_required")
        if not set(nodes).issubset(link._node_ids):
            raise ValueError("air.task.transport_roster_mismatch")
        self.link = link
        self.cursor = link._delivery_cursor(clock_s=clock)
        if restored is None and any(self.cursor[1:]):
            raise ValueError("air.task.unconsumed_link_required")
        self.inbox = () if restored is None else tuple(replace(item) for item in restored.inbox)

        # The transport is opaque: matching source labels or an equal rebuilt
        # payload are not evidence of an Air completion in this native episode.
        self.emitted = WeakValueDictionary()
        self.historical = WeakValueDictionary()
        if restored is not None:
            selected = set(restored.emitted_sequences)
            for item in self.inbox + link.pending:
                if item.sequence in selected and type(item.payload) is JointInformationReport:
                    self.historical[item.sequence] = item.payload

    def issued_here(self, item):
        return (self.emitted.get(id(item.payload)) is item.payload
                or self.historical.get(item.sequence) is item.payload)

    def require_current(self, clock):
        if self.cursor != self.link._delivery_cursor(clock_s=clock):
            raise RuntimeError("air.task.transport_changed_outside_executor")

    def poll(self, clock):
        self.require_current(clock)
        # Link history shares immutable envelope values. Each destination issues
        # its own identity selections, including when polling restored backlog.
        batch = tuple(replace(item) for item in self.link.deliver(clock_s=clock))
        self.inbox += batch
        self.cursor = self.link._delivery_cursor(clock_s=clock)
        return batch

    def remaining(self, item, clock, *, discard=False):
        self.require_current(clock)
        if not any(entry is item for entry in self.inbox):
            raise ValueError("air.task.current_delivery_required")
        if not discard:
            self.link.require_route(item.source_node_id, item.target_node_id)
            if item.expires_at_s is not None and clock >= item.expires_at_s:
                raise ValueError("air.task.delivery_expired")
        return tuple(entry for entry in self.inbox if entry is not item)

    def capture(self, clock):
        if (type(self.link) is not ScriptedCommandLink
                or set(vars(self.link)) != ScriptedCommandLink._continuation_fields):
            raise TypeError("air.task.maintained_command_link_required")
        self.require_current(clock)
        if any(type(item.payload) not in (AirNavigationTask, JointInformationReport)
               for item in self.inbox + self.link.pending):
            raise TypeError("air.task.unsupported_transport_payload")
        if not _payload_is_immutable(self.inbox):
            raise TypeError("air.task.mutable_inbox_unsupported")
        emitted = tuple(item.sequence for item in self.inbox + self.link.pending
                        if type(item.payload) is JointInformationReport and self.issued_here(item))
        return _TaskTraffic(self.link.snapshot(), self.inbox, self.link._legacy_edge_error, emitted)


class AirAgencyTaskRuntime:
    """Bind already-reset native entities to current Agency assignments.

    Every controlled entity is explicitly selected. Accepted tasks have an
    exclusive deadline; new commands need current rights and an available
    endpoint, whereas existing tasks need the same live assignment and native
    World and live native hosts, not continued connectivity or the original grant. Rehost/succession
    requires a fresh adapter and newly accepted task. Explicit same-assignment
    execution handoff preserves accepted tasks; succession is not handoff. The
    caller serializes these maintained owner calls, including direct owner access.
    """

    def __init__(self, backend: FacadeBatchBackend, agency: JointAgencyOwner, *,
                  task_graph: ScriptedJointTaskGraph,
                  entity_key_by_node: Mapping[str, tuple[int, int]],
                  position_by_node: Mapping[str, JointPositionRef], dt: float = 0.05,
                  decision_period_s: float = 0.0, command_link: ScriptedCommandLink | None = None):
        if type(dt) not in (int, float) or not isfinite(dt) or dt <= 1e-6:
            raise ValueError("air.task.positive_model_dt_required")
        self._bind(backend, agency, task_graph=task_graph, entity_key_by_node=entity_key_by_node,
                   position_by_node=position_by_node)
        if command_link is not None:
            self._delivery = _TaskDelivery(command_link, self._completed_clock, self._keys)
        observations = dict(zip(self._current.entity_keys, backend.air_scripted_observations()))
        try:
            for node, key in self._keys.items():
                agent = DecisionRuntimeAgent(
                    DecisionRuntimeAgentSpec(node, "air.execution.phase_scripted", "air", "platform_execution",
                                             decision_period_s=decision_period_s),
                    AirScriptedExecutionModel(action_dim=17, dt=dt),
                )
                self._agents[node] = agent
                agent.reset(context={"observation": observations[key], "phase_name": "stable_flight"})
        except BaseException:
            self.close()
            raise

    def _bind(self, backend, agency, *, task_graph, entity_key_by_node, position_by_node,
              require_endpoint_available=True):
        """Bind current owners before reset or private continuation preparation."""
        # Reuse the router's complete native/Agency destination admission before
        # constructing any models. No graph label or link state grants rights.
        self._router = JointFacadeCommandRouter(
            backend, task_graph=task_graph, agency_owner=agency,
            entity_key_by_node=entity_key_by_node, position_by_node=position_by_node,
            command_builder_by_node={node: self._build_command for node in entity_key_by_node},
            require_endpoint_available=require_endpoint_available,
        )
        if (not entity_key_by_node or len(set(entity_key_by_node.values())) != len(entity_key_by_node)
                or set(entity_key_by_node.values()) != set(backend.entity_keys)):
            raise ValueError("air.task.exact_complete_native_roster_required")
        nodes = {node.node_id: node for node in task_graph.nodes}
        if any(nodes[node].domain != "air" or nodes[node].authority_scope != "platform_control"
               for node in entity_key_by_node):
            raise ValueError("air.task.air_platform_control_scope_required")
        self._backend, self._facade, self._agency = backend, backend.facade, agency
        self._keys = dict(entity_key_by_node)
        self._positions = {node: agency.snapshot(position) for node, position in position_by_node.items()}
        self._worlds = {key[0]: backend.facade.runtime_world_ref(key[0]) for key in self._keys.values()}
        self._tasks: dict[str, AirNavigationTask] = {}
        self._accepted_commands: dict[str, CommandLinkEnvelope] = {}
        self._delivery: _TaskDelivery | None = None
        # Only completed deliveries still held by a reader are recognizable.
        # Unlike queued traffic, these process-local receipts never transfer.
        self._report_admissions: WeakValueDictionary[tuple[str, int], JointInformationAdmission] = WeakValueDictionary()
        # One ordered sender stream per exact directed edge in this adapter's
        # lifetime. Transport sequence labels are ordering, never issuer rights.
        self._accepted_order: dict[tuple[str, str], tuple[float, int]] = {}
        self._agents: dict[str, DecisionRuntimeAgent] = {}
        self._healthy, self._closed, self._operation_active = True, False, False
        snapshot, self._completed_clock = self._snapshot_clock()
        self._current, self._step_index, self._report_epoch = snapshot, 0, object()
        self._execution_reports: Mapping[tuple[int, int], AirExecutionReport] = MappingProxyType({})

    @property
    def accepted_tasks(self) -> Mapping[str, AirNavigationTask]:
        return MappingProxyType(dict(self._tasks))

    @property
    def accepted_commands(self) -> Mapping[str, CommandLinkEnvelope]:
        """Historical acceptance selections for explicit replacement, not grants."""
        return MappingProxyType(dict(self._accepted_commands))

    @property
    def backend(self) -> FacadeBatchBackend:
        return self._backend

    @property
    def command_link(self) -> ScriptedCommandLink | None:
        """The host owns sends, edge writers and lifetime; this executor owns polling."""
        return None if self._delivery is None else self._delivery.link

    @property
    def delivered_messages(self) -> tuple[CommandLinkEnvelope, ...]:
        """Outstanding host selections, not command or information rights."""
        return () if self._delivery is None else self._delivery.inbox

    def _delivery_clock(self):
        self._require_idle()
        self._require_selected_owners()
        if self._delivery is None:
            raise ValueError("air.task.command_link_required")
        _, clock = self._snapshot_clock()
        self._require_completed_clock(clock)
        return clock

    def poll_transport(self) -> tuple[CommandLinkEnvelope, ...]:
        """Deliver at the native boundary. No acceptance or information read is implied."""
        clock = self._delivery_clock()
        return self._delivery.poll(clock)

    def discard_delivery(self, envelope: CommandLinkEnvelope) -> None:
        """Explicitly retire an unconsumed selection, including expired backlog."""
        clock = self._delivery_clock()
        self._delivery.inbox = self._delivery.remaining(envelope, clock, discard=True)

    def _record_emitted_report(self, report: JointInformationReport) -> None:
        # Called only after the selected publisher validates the actual native
        # step. This is process-local evidence, not a grant or an authenticity
        # guarantee against arbitrary code inside the host.
        if self._delivery is not None:
            self._delivery.emitted[id(report)] = report

    def admit_delivered_report(self, envelope: CommandLinkEnvelope, *, grant_id: str, scope: str):
        """Apply the existing Agency gate to the actual source and destination."""
        clock = self._delivery_clock()
        # No caller conversion/hash hooks between selecting an inbox entry and
        # installing its remainder. A nested poll could otherwise be lost.
        if type(grant_id) is not str or type(scope) is not str:
            raise TypeError("air.task.exact_report_selection_required")
        remaining = self._delivery.remaining(envelope, clock)
        if type(envelope.payload) is not JointInformationReport:
            raise TypeError("air.task.information_report_required")
        source = self._agency.assignment_for_node(envelope.source_node_id)
        target = self._agency.assignment_for_node(envelope.target_node_id)
        if source is None or target is None:
            raise ValueError("air.task.report_assignment_required")
        admission = self._agency.admit_information_report(
            envelope.payload, source_position=source.position, recipient_position=target.position,
            grant_id=grant_id, scope=scope, clock_s=clock, delivery_owner=self,
        )
        if not self._delivery.issued_here(envelope):
            raise ValueError("air.task.report_not_emitted_by_selected_runtime")
        if envelope.issued_clock_s < envelope.payload.published_clock_s:
            raise ValueError("air.task.report_transport_precedes_publication")
        self._report_admissions[(scope.strip(), id(admission))] = admission
        self._delivery.inbox = remaining
        return admission

    def confirms_information_delivery(
        self, admission: JointInformationAdmission, *, agency: JointAgencyOwner, scope: str, clock_s: float,
    ) -> bool:
        """Check local receipt identity and actual World time, not current link reachability."""
        if (agency is not self._agency or type(scope) is not str
                or self._report_admissions.get((scope, id(admission))) is not admission):
            return False
        return clock_s == self._delivery_clock()

    @property
    def entity_key_by_node(self) -> Mapping[str, tuple[int, int]]:
        """Current local selections for report binding, not transferable handles."""
        self._require_selected_owners()
        return MappingProxyType(dict(self._keys))

    def _require_report_source(self, agency: JointAgencyOwner, node: str, key: tuple[int, int]) -> None:
        # Unlike a standalone scenario this executor already owns a concrete
        # node-to-entity selection. The publisher must use that same selection.
        self._require_selected_owners()
        if agency is not self._agency or self._keys.get(node) != key:
            raise ValueError("air.task.report_source_selection_mismatch")

    @property
    def current_snapshot(self):
        return self._current

    @property
    def execution_reports(self) -> Mapping[tuple[int, int], AirExecutionReport]:
        return self._execution_reports

    def _require_execution_report(self, report: AirExecutionReport, epoch: object):
        self._require_selected_owners()
        self._snapshot_clock()
        if self._report_epoch is not epoch or epoch is None:
            raise ValueError("air.execution_report.episode_changed")
        if type(report) is not AirExecutionReport or self._execution_reports.get(report.entity_key) is not report:
            raise ValueError("air.execution_report.not_current_owner_output")

    def _require_open(self):
        if self._closed or not self._healthy:
            raise RuntimeError("air.task.closed_or_incomplete_execution")

    def _require_idle(self):
        self._require_open()
        if self._operation_active:
            raise RuntimeError("air.task.operation_in_progress")

    @staticmethod
    def _prepare_receiver(backend, agency, *, task_graph, entity_key_by_node, position_by_node,
                          members, commands, order, step_index):
        """Build local decision owners only. The host still owns the World and Agency."""
        receiver = object.__new__(AirAgencyTaskRuntime)
        try:
            receiver._bind(backend, agency, task_graph=task_graph,
                           entity_key_by_node=entity_key_by_node, position_by_node=position_by_node,
                           require_endpoint_available=False)
            for member in members:
                state = member.model._state
                model = AirScriptedExecutionModel(
                    action_dim=state.action_dim, dt=state.configured_dt,
                    transition_alt_agl_m=state.transition_alt_agl_m, runway_length_m=state.runway_length_m,
                )
                agent = DecisionRuntimeAgent(member.scheduler.spec, model)
                receiver._agents[member.node] = agent
                model.restore(member.model)
                action = None if member.held is None else np.frombuffer(member.held, dtype=np.float32).copy()
                agent._restore_continuation_state(member.scheduler, action=action)
            receiver._accepted_commands = dict(commands)
            receiver._tasks = {node: command.payload for node, command in receiver._accepted_commands.items()}
            receiver._accepted_order = dict(order)
            receiver._step_index = step_index
            return receiver
        except BaseException:
            if hasattr(receiver, "_closed"):
                receiver.close()
            raise

    def handoff(self, agency: JointAgencyOwner, *, task_graph: ScriptedJointTaskGraph,
                entity_key_by_node: Mapping[str, tuple[int, int]],
                position_by_node: Mapping[str, JointPositionRef], authorize_continuation):
        """Prepare an independently admitted executor, then retire this one.

        Same native provider/World and unchanged assignments only. The receiver
        explicitly authorizes the accepted work, not fresh command authority.
        Failure before publication leaves this executor in place; successful
        handoff retires its local models/report epoch, not external owners.
        """
        self._require_idle()
        if not callable(authorize_continuation):
            raise TypeError("air.task.current_continuation_authorizer_required")
        members, now = _capture_task_execution(self)
        if (type(task_graph) is not ScriptedJointTaskGraph or task_graph != self._router.task_graph
                or dict(entity_key_by_node) != self._keys
                or dict(position_by_node) != {n: s.position for n, s in self._positions.items()}):
            raise ValueError("air.task.continuation_selection_mismatch")
        if type(agency) is not JointAgencyOwner:
            raise TypeError("air.task.independent_agency_owner_required")
        history = self._agency.capture_continuation()
        agency.require_continuation_compatible(history)
        # This operation retains the actual provider, not a portable branch.
        # Read actual native facts/clock/dt and separately pin the World owner;
        # native branch admission would impose an unrelated catalog-copy profile.
        expected = _native_execution_facts(self)
        traffic = None if self._delivery is None else self._delivery.capture(now)
        tasks, order = dict(self._tasks), dict(self._accepted_order)
        commands = dict(self._accepted_commands)
        step_index, epoch = self._step_index, self._report_epoch
        receiver = None
        self._operation_active = True
        try:
            receiver = self._prepare_receiver(
                self._backend, agency, task_graph=task_graph, entity_key_by_node=entity_key_by_node,
                position_by_node=position_by_node, members=members, commands=commands,
                order=order, step_index=step_index,
            )
            # Same-World handoff retains the host's actual link and local inbox.
            receiver._delivery = self._delivery
            prepared, prepared_clock = _capture_task_execution(receiver)
            if not _same_task_members(members, prepared) or prepared_clock != now:
                raise RuntimeError("air.task.continuation_changed_during_preparation")
            receiver._admit_continuation(authorize_continuation, now)
            # Trusted admission may reenter direct owners. Recheck all selected
            # future state before the sole local executor retirement.
            self._require_selected_owners()
            agency.require_continuation_compatible(history)
            if _native_execution_facts(self) != expected:
                raise RuntimeError("air.task.continuation_changed_during_preparation")
            original_now, original_clock = _capture_task_execution(self)
            receiver_now, receiver_clock = _capture_task_execution(receiver)
            if traffic is not None:
                traffic.require_same(receiver._delivery, receiver_clock)
            if (not _same_task_members(members, original_now) or not _same_task_members(prepared, receiver_now)
                    or original_clock != now or receiver_clock != now
                    or self._tasks != tasks or self._accepted_order != order
                    or receiver._tasks != tasks or receiver._accepted_order != order
                    or receiver._step_index != step_index
                    or self._accepted_commands.keys() != commands.keys()
                    or any(self._accepted_commands[n] is not command for n, command in commands.items())
                    or receiver._accepted_commands.keys() != commands.keys()
                    or any(receiver._accepted_commands[n] is not command for n, command in commands.items())
                    or self._step_index != step_index or self._report_epoch is not epoch):
                raise RuntimeError("air.task.continuation_changed_during_preparation")
            # Exact built-in agent/model close has no user callbacks. All
            # allocations/admission/checks precede this local publication point.
            self._operation_active = False
            self.close()
            return receiver
        except BaseException:
            if receiver is not None and hasattr(receiver, "_closed"):
                receiver.close()
            raise
        finally:
            self._operation_active = False

    def _admit_continuation(self, authorize, clock):
        """Freeze receiver operations while the host evaluates a prepared executor."""
        self._require_idle()
        self._operation_active = True
        try:
            if authorize(self.accepted_tasks, clock) is not True:
                raise ValueError("air.task.continuation_not_authorized")
        finally:
            self._operation_active = False

    def _require_selected_owners(self):
        self._require_open()
        if self._backend.facade is not self._facade or set(self._backend.entity_keys) != set(self._keys.values()):
            raise ValueError("air.task.native_owner_changed")
        if any(not self._facade.runtime_world_ref_is_current(world) for world in self._worlds.values()):
            raise ValueError("air.task.native_world_changed")
        for selected in self._positions.values():
            current = self._agency.snapshot(selected.position)
            # Endpoint reachability is deliberately NOT an execution precondition.
            if (current.position_revision != selected.position_revision
                    or current.assignment != selected.assignment):
                raise ValueError("air.task.target_assignment_changed")

    def _snapshot_clock(self, snapshot=None):
        snapshot = self._backend.snapshot() if snapshot is None else snapshot
        _execution_observations(snapshot, tuple(self._backend.entity_keys))
        for observation in snapshot.observations:
            if type(observation.health) not in (int, float) or not isfinite(observation.health):
                raise ValueError("air.task.invalid_native_host_health")
            if observation.health <= 0:
                raise ValueError("air.task.native_host_lost")
        clocks = {float(observation.sim_time) for observation in snapshot.observations}
        if len(clocks) != 1 or not all(isfinite(clock) and clock >= 0 for clock in clocks):
            raise ValueError("air.task.synchronized_native_clock_required")
        return snapshot, clocks.pop()

    def _require_completed_clock(self, now):
        # Published observations are mutable DTOs. Keep the time of the last
        # completed local step independently of the values returned to a caller.
        if now != self._completed_clock:
            raise ValueError("air.task.native_advanced_outside_executor")

    def _build_command(self, envelope: CommandLinkEnvelope):
        import ef_py

        task = envelope.payload
        if type(task) is not AirNavigationTask:
            raise TypeError("air.task.navigation_payload_required")
        # The router checks live scope. A new grant on the same node must not
        # relabel the former incumbent's unaccepted backlog. Already accepted
        # local work deliberately has no continuing dependency on its issuer.
        issuer = self._agency.assignment_for_node(envelope.source_node_id)
        if issuer is None or task.source_assignment_revision != issuer.revision:
            raise ValueError("air.task.source_assignment_changed")
        _snapshot, now = self._snapshot_clock()
        if task.valid_until_s <= now:
            raise ValueError("air.task.expired")
        command = ef_py.MissionCommand()
        command.active, command.command_code = True, 2
        command.cmd_heading_deg = task.heading_deg
        command.cmd_altitude_m = task.altitude_m
        command.cmd_speed_mps = task.speed_mps
        command.authorization_to_fire = False
        return command

    def accept(self, envelope: CommandLinkEnvelope, *, replace_command: CommandLinkEnvelope | None = None) -> None:
        """Accept one delivered navigation task after current router admission.

        Transport delivery/TTL and task lifetime remain distinct. Publication
        through the native router precedes installation as an accepted task;
        a rejected command leaves the previous accepted task unchanged. Per exact
        directed edge, accepted sequence must increase and issue time must not
        regress. Duplicate/late backlog is refused before native submission.
        A different source cannot implicitly replace a still-valid task. The
        serialized host must select its exact accepted envelope with
        ``replace_command``; current incoming Agency rights remain mandatory.
        This comparison is not an issuer priority or a replacement grant.
        """
        self._require_idle()
        self._require_selected_owners()
        _snapshot, now = self._snapshot_clock()
        if type(envelope) is not CommandLinkEnvelope:
            raise TypeError("air.task.command_envelope_required")
        if type(envelope.sequence) is not int or envelope.sequence <= 0:
            raise ValueError("air.task.positive_sequence_required")
        if (type(envelope.issued_clock_s) not in (int, float)
                or not isfinite(envelope.issued_clock_s) or not 0 <= envelope.issued_clock_s <= now):
            raise ValueError("air.task.invalid_issue_clock")
        edge = (envelope.source_node_id, envelope.target_node_id)
        prior = self._accepted_order.get(edge)
        if prior is not None and (envelope.sequence <= prior[1] or envelope.issued_clock_s < prior[0]):
            raise ValueError("air.task.duplicate_or_out_of_order_command")
        current = self._accepted_commands.get(envelope.target_node_id)
        if replace_command is not None and replace_command is not current:
            raise ValueError("air.task.replacement_selection_changed")
        if (current is not None and now < current.payload.valid_until_s
                and current.source_node_id != envelope.source_node_id and replace_command is None):
            raise ValueError("air.task.competing_source_requires_explicit_replacement")
        if self._delivery is not None:
            self._require_completed_clock(now)
            remaining = self._delivery.remaining(envelope, now)
        self._operation_active = True
        try:
            self._router.route((envelope,), clock_s=now)
            self._tasks[envelope.target_node_id] = envelope.payload
            self._accepted_commands[envelope.target_node_id] = envelope
            self._accepted_order[edge] = (envelope.issued_clock_s, envelope.sequence)
            if self._delivery is not None:
                self._delivery.inbox = remaining
        finally:
            self._operation_active = False

    def cancel(self, node_id: str) -> None:
        """Explicit local-host cancellation; reconnection alone does not renew."""
        self._require_idle()
        if node_id not in self._keys:
            raise KeyError(node_id)
        self._tasks.pop(node_id, None)
        self._accepted_commands.pop(node_id, None)

    def _require_tasks(self, now):
        self._require_selected_owners()
        _snapshot, current_clock = self._snapshot_clock()
        if current_clock != now:
            raise ValueError("air.task.native_clock_changed")
        if set(self._tasks) != set(self._keys):
            raise ValueError("air.task.accepted_task_required_for_every_entity")
        if any(now >= task.valid_until_s for task in self._tasks.values()):
            raise ValueError("air.task.expired")
        commands = dict(zip(self._backend.entity_keys, self._backend.read_command_chain()["mission_commands"]))
        for node, key in self._keys.items():
            core, task = commands[key].shared_core, self._tasks[node]
            if (not core.active or core.command_code != 2 or core.authorization_to_fire
                    or (core.cmd_heading_deg, core.cmd_altitude_m, core.cmd_speed_mps)
                    != (task.heading_deg, task.altitude_m, task.speed_mps)):
                raise ValueError("air.task.native_command_replaced")

    def step(self) -> AirNavigationStep:
        """Run the existing local Policy and native step on accepted commands."""
        self._require_idle()
        self._execution_reports = MappingProxyType({})
        self._require_selected_owners()
        current, now = self._snapshot_clock()
        self._require_tasks(now)
        self._require_completed_clock(now)
        keys = tuple(current.entity_keys)
        before = _execution_observations(current, keys)
        observations = dict(zip(current.entity_keys, self._backend.air_scripted_observations()))
        instruments = dict(zip(current.entity_keys, current.instruments))
        decisions, actions = {}, {}
        self._operation_active = True
        try:
            for node, key in self._keys.items():
                decision = self._agents[node].step(
                    observation=observations[key], clock_s=now,
                    context={"phase_name": "stable_flight"},
                    observation_version=f"native:{now!r}:{self._tasks[node].task_id}",
                )
                # Cached vectors also seed handoff. Publish a separate array
                # for each result, including polls that reuse a decision.
                decisions[node] = DecisionRuntimeStep(
                    action=decision.action.copy(), report=decision.report,
                )
                actions[key] = build_pilot_action(
                    decision.action, action_mode="full", instrument_state=instruments[key],
                )
            self._require_tasks(now)
            snapshot = self._backend.step(actions)
            _, completed_clock = self._snapshot_clock(snapshot)
            after = _execution_observations(snapshot, keys)
            if any(after[key][0] <= before[key][0] for key in keys):
                raise RuntimeError("air.execution_report.provider_clock_not_advanced")
            reports = MappingProxyType({
                key: AirExecutionReport(
                    key, self._step_index + 1, 2, self._tasks[node].task_id, "stable_flight",
                    decisions[node].report.decision_index, decisions[node].report.action_source,
                    decisions[node].report.observation_version,
                    decisions[node].report.decision_clock_s,
                    decisions[node].report.decision_observation_version,
                    before[key][0], after[key][0], before[key][1], after[key][1],
                ) for node, key in self._keys.items()
            })
        except BaseException:
            self._healthy = False
            raise
        finally:
            self._operation_active = False
        self._completed_clock = completed_clock
        self._current, self._step_index = snapshot, self._step_index + 1
        self._execution_reports = reports
        return AirNavigationStep(snapshot, self.accepted_tasks, MappingProxyType(decisions), reports)

    def close(self):
        """Close only local models; external native and Agency owners stay open."""
        if self._operation_active:
            raise RuntimeError("air.task.operation_in_progress")
        if not self._closed:
            self._closed = True
            self._report_epoch = None
            self._report_admissions.clear()
            self._execution_reports = MappingProxyType({})
            for agent in self._agents.values():
                agent.close()
            self._tasks.clear()
            self._accepted_commands.clear()
            self._accepted_order.clear()
            self._delivery = None


@dataclass(frozen=True)
class _TaskMember:
    node: str
    scheduler: object
    model: object
    held: bytes | None


def _native_execution_facts(source):
    return tuple((i, *(getattr(facts, name) for name in (
        "step", "state_digest", "event_cursor", "rng_digest", "terminated", "episode_seed")),
        source._facade.world_time_step(i))
        for i in sorted(source._worlds) for facts in (source._facade.native_snapshot_facts(i),))


def _capture_task_execution(source):
    """Capture only the exact maintained task/controller/scheduler closure."""
    if type(source) is not AirAgencyTaskRuntime or set(vars(source)) != {
        "_router", "_backend", "_facade", "_agency", "_keys", "_positions", "_worlds",
        "_tasks", "_accepted_commands", "_accepted_order", "_agents", "_healthy", "_closed", "_operation_active",
        "_current", "_completed_clock", "_step_index", "_report_epoch", "_execution_reports", "_delivery",
        "_report_admissions",
    }:
        raise TypeError("air.task.continuation_owner_closure_unsupported")
    source._require_selected_owners()
    backend, router = source._backend, source._router
    if (type(backend) is not FacadeBatchBackend or type(router) is not JointFacadeCommandRouter
            or set(vars(router)) != {
                "backend", "task_graph", "entity_key_by_node", "command_builder_by_node",
                "ignored_node_ids", "_command_authorizer", "_agency_owner", "_agency_targets",
                "_native_worlds", "_native_backend", "_native_facade",
            }
            or router.backend is not backend or router._agency_owner is not source._agency
            or router._native_facade is not source._facade
            or dict(router.entity_key_by_node) != source._keys
            or router._command_authorizer is not None or router.ignored_node_ids
            or router.command_builder_by_node != {n: source._build_command for n in source._keys}
            or type(router.task_graph) is not ScriptedJointTaskGraph
            or not _payload_is_immutable(router.task_graph)
            or set(source._agents) != set(source._keys)
            or len({id(a.model) for a in source._agents.values()}) != len(source._agents)
            or type(source._step_index) is not int or source._step_index < 0):
        raise TypeError("air.task.continuation_binding_closure_unsupported")
    _snapshot, now = source._snapshot_clock()
    source._require_tasks(now)
    source._require_completed_clock(now)
    if source._delivery is not None:
        if type(source._delivery) is not _TaskDelivery:
            raise TypeError("air.task.maintained_delivery_required")
        source._delivery.require_current(now)
    if any(type(t) is not AirNavigationTask or not _payload_is_immutable(t) for t in source._tasks.values()):
        raise TypeError("air.task.continuation_task_closure_unsupported")
    if (source._accepted_commands.keys() != source._tasks.keys() or any(
        type(command) is not CommandLinkEnvelope or not _payload_is_immutable(command)
        or command.target_node_id != node or command.payload is not source._tasks[node]
        or source._accepted_order.get((command.source_node_id, node))
        != (command.issued_clock_s, command.sequence)
        for node, command in source._accepted_commands.items()
    )):
        raise TypeError("air.task.continuation_acceptance_closure_unsupported")
    if any(
        type(edge) is not tuple or len(edge) != 2
        or any(type(n) is not str for n in edge)
        or edge[1] not in source._keys or not router.task_graph.allows_command(*edge)
        or type(value) is not tuple or len(value) != 2
        or type(value[0]) not in (int, float) or not np.isfinite(value[0]) or not 0 <= value[0] <= now
        or type(value[1]) is not int or value[1] <= 0
        for edge, value in source._accepted_order.items()
    ):
        raise TypeError("air.task.continuation_order_closure_unsupported")
    members = []
    for node, agent in source._agents.items():
        if (type(agent) is not DecisionRuntimeAgent or agent._has_admitted_binding
                or type(agent.model) is not AirScriptedExecutionModel
                or agent.model.action_dim != 17 or agent.spec.agent_id != node
                or agent.spec.policy_id != "air.execution.phase_scripted"
                or agent.spec.domain != "air" or agent.spec.role_id != "platform_execution"):
            raise TypeError("air.task.continuation_model_unsupported")
        scheduler, model = agent._capture_continuation_state(), agent.model.snapshot()
        held = None
        if scheduler.has_action:
            action = agent._last_action
            if (type(action) is not np.ndarray or action.dtype != np.dtype("float32")
                    or action.shape != (17,) or not np.isfinite(action).all()):
                raise TypeError("air.task.continuation_output_unsupported")
            held = action.tobytes()
        members.append(_TaskMember(node, scheduler, model, held))
    return tuple(members), now


def _same_task_members(first, second):
    return tuple((m.node, m.scheduler, m.model._state, m.held) for m in first) == tuple(
        (m.node, m.scheduler, m.model._state, m.held) for m in second
    )


__all__ = ["AirNavigationTask", "AirNavigationStep", "AirAgencyTaskRuntime"]
