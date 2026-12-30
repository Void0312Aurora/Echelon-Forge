"""Explicit native Air completion to existing Agency information envelope.

The host selects the source assignment/entity BEFORE execution. This adapter
neither discovers a host mapping nor grants information or command rights. It
copies only the Air owner's latest completed status; report values remain
historical after issue, not a lease on the current native World.
"""

from __future__ import annotations

from math import isfinite
from weakref import ref

from python.simulation.air.scenario_runtime import AirFacadeScenarioRuntime
from python.simulation.facade_batch import FacadeBatchBackend
from python.tasking_contracts.joint.agency_lifecycle import (
    JointAgencyOwner,
    JointInformationReport,
    JointPositionRef,
)

from .air_tasking import AirAgencyTaskRuntime


class AirAgencyReportSource:
    """Bind one current Agency assignment to one actual native Air episode.

    Caller serializes owner operations. A rehost/retirement/reset requires a new
    selection and a new completed step; an old result cannot be relabelled for a
    successor. This is an in-process consistency check, not code isolation.
    """

    def __init__(
        self, runtime: AirFacadeScenarioRuntime | AirAgencyTaskRuntime, agency: JointAgencyOwner, *,
        source_position: JointPositionRef, entity_key: tuple[int, int],
    ) -> None:
        if (type(runtime) not in (AirFacadeScenarioRuntime, AirAgencyTaskRuntime)
                or type(runtime.backend) is not FacadeBatchBackend):
            raise TypeError("air.agency_report.requires_native_air_runtime")
        if type(agency) is not JointAgencyOwner or type(source_position) is not JointPositionRef:
            raise TypeError("air.agency_report.requires_agency_owner_and_position")
        runtime._require_open()
        if (runtime._report_epoch is None
                or (type(runtime) is AirFacadeScenarioRuntime and not runtime._step_ready)):
            raise ValueError("air.agency_report.runtime_not_reset")
        if type(entity_key) is not tuple or len(entity_key) != 2 or any(type(v) is not int for v in entity_key):
            raise TypeError("air.agency_report.requires_exact_entity_key")
        if entity_key not in runtime.backend.entity_keys or entity_key not in runtime.current_snapshot.entity_keys:
            raise ValueError("air.agency_report.entity_not_selected")
        world = runtime.backend.facade.runtime_world_ref(entity_key[0])
        selected = agency.snapshot(source_position)
        if selected.assignment is None or not selected.assignment.active or not selected.endpoint_available:
            raise ValueError("air.agency_report.source_not_active")
        if type(runtime) is AirAgencyTaskRuntime:
            runtime._require_report_source(agency, selected.node_id, entity_key)
        self._runtime = ref(runtime)
        self._agency = ref(agency)
        self._epoch = runtime._report_epoch
        self._after_step = runtime._step_index
        self._position = selected
        self._entity_key = entity_key
        self._world = world

    def emit(
        self, *, report_id: str, clock_s: float, classification: str,
        confidence: float, valid_until_s: float | None = None,
    ) -> JointInformationReport:
        """Publish selected historical status, never an execution success claim.

        Classification/confidence/expiry are explicit publisher assertions, not
        inferred sensor accuracy. Existing Agency admission/consumption checks
        current distribution rights after opaque transport delivery.
        """
        runtime, agency = self._runtime(), self._agency()
        if runtime is None or agency is None:
            raise RuntimeError("air.agency_report.source_owner_gone")
        runtime._require_open()
        if runtime._report_epoch is not self._epoch:
            raise ValueError("air.execution_report.episode_changed")
        if not runtime.backend.facade.runtime_world_ref_is_current(self._world):
            raise ValueError("air.agency_report.native_world_changed")
        selected = agency.snapshot(self._position.position)
        if selected != self._position:
            raise ValueError("air.agency_report.source_assignment_changed")
        report = runtime.execution_reports.get(self._entity_key)
        if report is None or report.step_index <= self._after_step:
            raise ValueError("air.agency_report.no_completed_step_after_selection")
        runtime._require_execution_report(report, self._epoch)
        # Public backend readiness also fences external close/failed step. The
        # selected entity is not inferred from a node string or source label.
        if self._entity_key not in runtime.backend.entity_keys:
            raise ValueError("air.agency_report.entity_not_selected")
        assignment = self._position.assignment
        try:
            observation_index = runtime.current_snapshot.entity_keys.index(self._entity_key)
            observation = runtime.current_snapshot.observations[observation_index]
        except (ValueError, IndexError) as exc:
            raise ValueError("air.agency_report.selected_observation_missing") from exc
        contacts = []
        for contact in tuple(getattr(observation, "contacts", ()) or ()):
            contact_id = getattr(contact, "id", None)
            if type(contact_id) is not int:
                raise ValueError("air.agency_report.native_contact_id_invalid")
            values = {}
            for field in ("range", "azimuth", "elevation", "closing_speed", "time_since_update"):
                value = getattr(contact, field, None)
                if type(value) not in (int, float) or not isfinite(value):
                    raise ValueError(f"air.agency_report.native_contact_{field}_invalid")
                values[field] = float(value)
            contacts.append({"entity_id": contact_id, **values})
        message = JointInformationReport(
            report_id=report_id, source=assignment.information_source, source_position=assignment.position,
            source_assignment_revision=assignment.revision,
            observation_clock_s=report.observation_clock_s, published_clock_s=clock_s,
            classification=classification, confidence=confidence, valid_until_s=valid_until_s,
            provenance=(type(runtime).__module__, "facade_batch.completed_step"),
            payload={
                "kind": "air.completed_step_status.v1",
                "entity_key": report.entity_key, "step_index": report.step_index,
                "requested_command_code": report.requested_command_code,
                "task_id": report.task_id, "phase_name": report.phase_name,
                "decision_index": report.decision_index, "action_source": report.action_source,
                "observation_version": report.observation_version,
                "decision_clock_s": report.decision_clock_s,
                "decision_observation_version": report.decision_observation_version,
                "prior_clock_s": report.prior_clock_s,
                "prior_position_m": report.prior_position_m, "position_m": report.position_m,
                "native_sensor_contacts": tuple(contacts),
            },
        )
        if type(runtime) is AirAgencyTaskRuntime:
            runtime._record_emitted_report(message)
        return message


__all__ = ["AirAgencyReportSource"]
