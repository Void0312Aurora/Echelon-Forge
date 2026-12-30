"""Selected Air completed-status fields under current Joint information rights.

This adapter composes the existing Agency consumption and Policy owner-input
gates. It neither issues rights nor authenticates a report's native provenance.
The host independently selects the recipient role/field ceiling and clock; a
role name or a transport receipt alone establishes none of those choices.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from types import MappingProxyType
from typing import Any, Callable
from weakref import ref

from ..policy import (
    ActionContract, AgentBinding, FieldSpec, ObservationContract,
    OwnerObservationProjection, PolicyAdmission, PolicyCheckpoint,
    PolicyDescriptor, admit_policy,
)
from .agency_lifecycle import (
    JointAgencyOwner, JointInformationAdmission, JointInformationView, JointPositionRef,
)


@dataclass(frozen=True)
class _AirReportView:
    view_id: str = "joint.air_completed_step_status"
    schema_version: str = "1.0"


_VIEW = _AirReportView()
_FIELDS = MappingProxyType({
    field.name: field for field in (
        FieldSpec("step_index", "int64"),
        FieldSpec("requested_command_code", "int64"),
        FieldSpec("decision_index", "int64"),
        FieldSpec("native_contact_count", "int64"),
        FieldSpec("decision_clock_s", "float64", unit="second"),
        FieldSpec("prior_clock_s", "float64", unit="second"),
        FieldSpec("observation_clock_s", "float64", unit="second"),
        FieldSpec("published_clock_s", "float64", unit="second"),
        FieldSpec("prior_position_m", "float64", shape=(3,), unit="metre", frame="world"),
        FieldSpec("position_m", "float64", shape=(3,), unit="metre", frame="world"),
    )
})
# A recorder consumes observations but has no native action endpoint. This view
# does not turn an information right into platform/command authority.
AIR_REPORT_RECORD_OUTPUT = ActionContract(
    "joint.air_completed_step_record", 1, 0, 0, "air_completed_step_record"
)


def air_report_view(role_id: str, fields: tuple[str, ...]) -> JointInformationView:
    """Describe a grant ceiling or a requested subset in the same Air schema."""
    if type(fields) is not tuple or not fields or any(type(name) is not str or name not in _FIELDS for name in fields):
        raise ValueError("air.report_observation.unsupported_fields")
    return JointInformationView(role_id, _VIEW.view_id, _VIEW.schema_version, fields)


class AirReportObservationOwner:
    """Select one source/recipient assignment and one role's exact field ceiling.

    The externally serialized host supplies a current simulation clock callback,
    not the report/admission's historical clock. Only explicitly selected numeric
    fields and bounded identity provenance reach Policy. Source/recipient epoch
    changes require a new owner/admission, even if the subject name is reused.
    Agency/report history remains historical, not a live native observation.
    """

    def __init__(
        self, agency: JointAgencyOwner, *, source_position: JointPositionRef,
        recipient_position: JointPositionRef, grant_id: str, scope: str,
        binding: AgentBinding, fields: tuple[str, ...], clock: Callable[[], float],
    ) -> None:
        if type(agency) is not JointAgencyOwner or type(binding) is not AgentBinding:
            raise TypeError("air.report_observation.requires_agency_and_agent_binding")
        if type(grant_id) is not str or not grant_id.strip() or type(scope) is not str or not scope.strip():
            raise ValueError("air.report_observation.requires_grant_and_scope")
        if not callable(clock):
            raise TypeError("air.report_observation.requires_current_clock")
        self._selection = air_report_view(binding.role_id, tuple(fields))
        self._agency = ref(agency)
        self._source = agency.snapshot(source_position)
        self._recipient = agency.snapshot(recipient_position)
        self._binding = binding
        self._grant_id, self._scope = grant_id.strip(), scope.strip()
        self._clock = clock
        self._observation = ObservationContract(
            _VIEW.view_id, 1, 0, required=tuple(_FIELDS[name] for name in self._selection.fields),
            requires_owner_input=True,
        )
        self._require_selected()

    @property
    def observation(self) -> ObservationContract:
        return self._observation

    def _require_selected(self) -> JointAgencyOwner:
        agency = self._agency()
        if agency is None:
            raise RuntimeError("air.report_observation.agency_owner_gone")
        for selected in (self._source, self._recipient):
            current = agency.snapshot(selected.position)
            if (current != selected or current.assignment is None or not current.assignment.active
                    or not current.endpoint_available):
                raise ValueError("air.report_observation.assignment_changed_or_unavailable")
        return agency

    def admit(
        self, policy: PolicyDescriptor, binding: AgentBinding, *,
        checkpoint: PolicyCheckpoint | None = None,
    ) -> PolicyAdmission:
        """Negotiate only the selected fields/role through existing admission.

        This is static compatibility; no information grant is issued or cached.
        The selected Agency independently checks the actual report on every read.
        """
        self._require_selected()
        if binding != self._binding:
            raise ValueError("air.report_observation.selected_binding_mismatch")
        if policy.observation != self.observation or policy.action != AIR_REPORT_RECORD_OUTPUT:
            raise ValueError("air.report_observation.unsupported_policy_contract")
        return admit_policy(
            policy, binding,
            field_catalogue={field.name: field for field in self.observation.required},
            observation_version=(1, 0), observation_view=_VIEW,
            observation_view_admitter=self._admit_view,
            observation_input_admitter=self._admit_report,
            action_versions={AIR_REPORT_RECORD_OUTPUT.interface_ref: (1, 0)},
            action_dimensions={AIR_REPORT_RECORD_OUTPUT.interface_ref: 0},
            action_timings={AIR_REPORT_RECORD_OUTPUT.interface_ref: "window"},
            checkpoint=checkpoint,
        )

    def _admit_view(self, view: Any) -> _AirReportView:
        if view is not _VIEW:
            raise ValueError("air.report_observation.unsupported_view")
        self._require_selected()
        return _VIEW

    def _consume(self, admission: JointInformationAdmission):
        if type(admission) is not JointInformationAdmission:
            raise TypeError("air.report_observation.requires_information_admission")
        if (admission.grant_id != self._grant_id
                or admission.recipient_position != self._recipient.position):
            raise ValueError("air.report_observation.selected_recipient_or_grant_mismatch")
        now = self._clock()
        if type(now) not in (int, float) or not isfinite(now) or now < 0:
            raise ValueError("air.report_observation.invalid_current_clock")
        agency = self._require_selected()  # Clock callbacks may change the owner.
        agency.require_information_view(
            admission, scope=self._scope, clock_s=now, source_position=self._source.position,
            view=self._selection,
        )
        report = admission.report
        if (report.source != self._source.assignment.information_source
                or report.source_assignment_revision != self._source.assignment.revision):
            raise ValueError("air.report_observation.selected_source_mismatch")
        if report.payload.get("kind") != "air.completed_step_status.v1":
            raise ValueError("air.report_observation.unsupported_report_kind")
        return report.payload

    def _admit_report(self, admission: Any) -> OwnerObservationProjection:
        payload = self._consume(admission)
        report = admission.report
        values = {}
        for field in self.observation.required:
            if field.name in {"observation_clock_s", "published_clock_s"}:
                value = getattr(report, field.name)
            elif field.name == "native_contact_count":
                contacts = payload.get("native_sensor_contacts")
                # Agency has already frozen every JSON object. Consume the report's
                # mapping contract, not the implementation of its read-only storage.
                if type(contacts) is not tuple or any(not isinstance(item, Mapping) for item in contacts):
                    raise ValueError("air.report_observation.native_contacts_invalid")
                value = len(contacts)
            elif field.name not in payload:
                raise ValueError(f"air.report_observation.field_value_missing:{field.name}")
            else:
                value = payload[field.name]
            if field.schema == "int64" and (type(value) is not int or not -(2**63) <= value < 2**63):
                raise ValueError(f"air.report_observation.field_value_invalid:{field.name}")
            if field.name == "decision_clock_s" and (
                type(value) not in (int, float) or not 0 <= value < report.observation_clock_s
            ):
                raise ValueError("air.report_observation.invalid_decision_clock")
            values[field.name] = value
        if ("decision_clock_s" in values and "prior_clock_s" in values
                and values["decision_clock_s"] > values["prior_clock_s"]):
            raise ValueError("air.report_observation.invalid_decision_clock")
        # Never pass the full payload, admission, grant or owner to the model in
        # context. Confidence/geometry/command fields omitted by this view cannot
        # leak through provenance. Host reset/context remain trusted inputs.
        facts = MappingProxyType({
            "report_id": report.report_id,
            "source": report.source,
            "source_assignment_revision": report.source_assignment_revision,
            "recipient_position": self._recipient.position,
            "recipient_assignment_revision": self._recipient.assignment.revision,
        })

        def require_current() -> None:
            self._consume(admission)

        return OwnerObservationProjection(MappingProxyType(values), facts, require_current)


__all__ = ["AIR_REPORT_RECORD_OUTPUT", "AirReportObservationOwner", "air_report_view"]
