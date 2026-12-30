"""Current organization distribution -> selected role fields -> real Policy gate."""

from __future__ import annotations

from dataclasses import replace
import gc
import weakref

import pytest

from python.tasking_contracts.common.command_link import ScriptedCommandLink
from python.tasking_contracts.joint.agency_lifecycle import (
    JointAgencyOwner, JointAssignment, JointEndpointRef, JointHostRef,
    JointInformationReport, JointInformationSourceRef, JointPositionRef, JointSubjectRef,
)
from python.tasking_contracts.joint.air_report_observation import (
    AIR_REPORT_RECORD_OUTPUT, AirReportObservationOwner, air_report_view,
)
from python.tasking_contracts.policy import AgentBinding, PolicyDescriptor, PolicyRuntimeBinding


class _Recorder:
    def __init__(self):
        self.records = []

    def reset(self, *, context):
        pass

    def decide(self, *, observation, context, dt):
        self.records.append((observation, context))
        return ()

    def close(self):
        pass


def _setup(*, observer_fields=("step_index",)):
    agency, positions, subjects = JointAgencyOwner("view-world"), {}, {}
    for node in ("air", "director", "observer"):
        positions[node] = JointPositionRef(agency.owner_scope, node)
        subjects[node] = JointSubjectRef(agency.owner_scope, node, "inc:1")
        agency.register_position(position=positions[node], node_id=node, assignment=JointAssignment(
            positions[node], subjects[node], JointHostRef(agency.owner_scope, node, "inc:1"),
            JointEndpointRef(agency.owner_scope, node, "inc:1"),
            JointInformationSourceRef(agency.owner_scope, node, "rev:1"), 1,
        ))
    for node, view in (
        ("director", air_report_view("geometry-reader", ("position_m", "observation_clock_s"))),
        ("observer", air_report_view("progress-reader", observer_fields)),
    ):
        agency.issue_information_grant(
            grant_id=f"grant:{node}", grantor=subjects["director"], source_position=positions["air"],
            recipient_position=positions[node], scope="execution_status", classification_ceiling="restricted",
            clock_s=0, valid_until_s=10, view=view,
        )
    report = JointInformationReport(
        "report:1", agency.snapshot(positions["air"]).assignment.information_source,
        1, 0.5, 1, "restricted", 0.7,
        {"kind": "air.completed_step_status.v1", "step_index": 1, "requested_command_code": 2,
         "decision_index": 1, "prior_clock_s": 0.25, "position_m": [10, 20, 30],
         "prior_position_m": [9, 19, 29], "hidden": {"target": "not-a-field"}},
        valid_until_s=8, source_position=positions["air"],
    )
    return agency, positions, subjects, report, [2.0]


def _binding(role="progress-reader", layers=frozenset({"agent_observation"})):
    return AgentBinding(role, layers, frozenset({AIR_REPORT_RECORD_OUTPUT.interface_ref}),
                        frozenset({AIR_REPORT_RECORD_OUTPUT.authority_scope}))


def _owner(agency, positions, time, *, fields=("step_index",), recipient="observer", **kwargs):
    return AirReportObservationOwner(
        agency, source_position=positions["air"], recipient_position=positions[recipient],
        grant_id=f"grant:{recipient}", scope="execution_status", binding=kwargs.pop("binding", _binding()),
        fields=fields, clock=lambda: time[0], **kwargs,
    )


def _runtime(owner, binding=None, **kwargs):
    policy = PolicyDescriptor("air-status-record", "1", owner.observation, AIR_REPORT_RECORD_OUTPUT)
    admission = owner.admit(policy, _binding() if binding is None else binding)
    assert admission.admitted, admission.diagnostics
    recorder = _Recorder()
    runtime = PolicyRuntimeBinding(policy, admission, recorder, bounds=(), timing="window", **kwargs)
    runtime.reset(context={})
    return runtime, recorder


def _admission(agency, positions, report, recipient="observer"):
    return agency.admit_information_report(
        report, grant_id=f"grant:{recipient}", recipient_position=positions[recipient],
        scope="execution_status", clock_s=2,
    )


def _issue_observer(agency, positions, subjects, view):
    return agency.issue_information_grant(
        grant_id="grant:observer", grantor=subjects["director"], source_position=positions["air"],
        recipient_position=positions["observer"], scope="execution_status", classification_ceiling="restricted",
        clock_s=2, valid_until_s=10, view=view,
    )


@pytest.mark.parametrize("role,fields,error", [
    ("progress-reader", ("position_m",), "fields exceed grant"),
    ("progress-reader", ("step_index", "position_m"), "fields exceed grant"),
    ("progress-reader", ("published_clock_s",), "fields exceed grant"),
    ("progress-reader", ("decision_clock_s",), "fields exceed grant"),
    ("progress-reader", ("native_contact_count",), "fields exceed grant"),
    ("geometry-reader", ("step_index",), "role or view mismatch"),
])
def test_reselecting_a_compatible_policy_does_not_expand_current_grant(role, fields, error):
    agency, positions, _, report, time = _setup()
    admitted = _admission(agency, positions, report)
    progress, allowed = _runtime(_owner(agency, positions, time))
    binding = _binding(role)
    calls = []
    other, denied = _runtime(
        _owner(agency, positions, time, fields=fields, binding=binding), binding,
        observation_projector=lambda values, sources: calls.append(values),
    )
    try:
        with pytest.raises(ValueError, match=error):
            other.decide(observation=admitted, context={}, dt=0)
        with pytest.raises(ValueError, match="requires role view"):
            agency.consume_information_admission(admitted, scope="execution_status", clock_s=2)
        assert not calls and not denied.records
        assert progress.decide(observation=admitted, context={}, dt=0) == ()
        assert allowed.records[-1][0] == (1,)
    finally:
        other.close()
        progress.close()
        agency.close()


@pytest.mark.parametrize("change", ["host_only", "schema_version", "view_id", "role_id", "fields"])
def test_receiver_reissue_checks_current_view_before_reading_history(change):
    agency, positions, subjects, report, time = _setup(observer_fields=("step_index", "position_m"))
    admitted = _admission(agency, positions, report)
    receiver = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    agency.close()
    selection = air_report_view("progress-reader", ("position_m", "step_index"))
    runtime, recorder = _runtime(_owner(receiver, positions, time, fields=selection.fields))
    try:
        with pytest.raises(ValueError, match="missing or revoked"):
            runtime.decide(observation=admitted, context={}, dt=0)
        ceiling = air_report_view(" progress-reader ", ("step_index", "position_m", "decision_index"))
        grant = _issue_observer(receiver, positions, subjects, ceiling)
        assert runtime.decide(observation=admitted, context={}, dt=0) == ()
        assert recorder.records[-1][0] == ((10, 20, 30), 1)
        receiver.revoke_information_grant(grant.grant_id, clock_s=2, reason="reissue for another view")
        changed = None if change == "host_only" else replace(
            ceiling, **{change: ("step_index",) if change == "fields" else "other"},
        )
        _issue_observer(receiver, positions, subjects, changed)
        error = "fields exceed grant" if change == "fields" else "role or view mismatch"
        with pytest.raises(ValueError, match=error):
            runtime.decide(observation=admitted, context={}, dt=0)
        assert len(recorder.records) == 1
        if change == "host_only":
            assert receiver.consume_information_admission(admitted, scope="execution_status", clock_s=2) is report.payload
        receiver.revoke_information_grant(grant.grant_id, clock_s=2, reason="restore earlier ceiling")
        _issue_observer(receiver, positions, subjects, ceiling)
        assert runtime.decide(observation=admitted, context={}, dt=0) == ()
        assert recorder.records[0] == recorder.records[1]
    finally:
        runtime.close()
        receiver.close()


@pytest.mark.parametrize("invalid", [
    {"role_id": True}, {"view_id": " "}, {"schema_version": 1}, {"fields": ()},
    {"fields": ["step_index"]}, {"fields": (" step_index",)}, {"fields": ("step_index", "step_index")},
    {"fields": (False,)},
])
def test_information_view_requires_immutable_and_exact_identity_and_fields(invalid):
    ceiling = air_report_view("progress-reader", ("step_index",))
    with pytest.raises((TypeError, ValueError)):
        replace(ceiling, **invalid)


def test_issue_requires_typed_view_and_air_catalogue_omits_raw_contacts():
    agency, positions, subjects, report, time = _setup()
    agency.revoke_information_grant("grant:observer", clock_s=2, reason="replace")
    with pytest.raises(TypeError, match="view kind mismatch"):
        _issue_observer(agency, positions, subjects, {"fields": ("step_index",)})
    with pytest.raises(ValueError, match="unsupported_fields"):
        air_report_view("progress-reader", ("native_sensor_contacts",))
    with pytest.raises(ValueError, match="missing or revoked"):
        _admission(agency, positions, report)
    grant = _issue_observer(agency, positions, subjects, air_report_view("progress-reader", ("step_index",)))
    assert grant.view.fields == ("step_index",) and grant.issued_at_s == time[0]
    agency.close()


def test_two_explicit_role_field_ceilings_after_transport_do_not_disclose_payload_in_context():
    agency, positions, subjects, report, time = _setup()
    link = ScriptedCommandLink(active_node_ids=("air", "director", "observer"), command_edges=(),
                               transport_edges=(("air", "director"), ("air", "observer")))
    runtimes = []
    try:
        for recipient, fields, binding in (
            ("observer", ("step_index",), _binding()),
            ("director", ("position_m", "observation_clock_s"), _binding("geometry-reader")),
        ):
            link.send(source_node_id="air", target_node_id=recipient, payload=report, clock_s=time[0])
            delivered, = link.deliver(clock_s=2)
            owner = _owner(agency, positions, time, fields=fields, recipient=recipient, binding=binding)
            runtime, recorder = _runtime(owner, binding)
            runtimes.append(runtime)
            admitted = _admission(agency, positions, delivered.payload, recipient)
            assert runtime.decide(observation=admitted, context={"observation_owner_source": report}, dt=1) == ()
            values, context = recorder.records[-1]
            assert values == ((1,) if recipient == "observer" else ((10, 20, 30), 0.5))
            assert context["observation_provenance"] == tuple(f"agent_observation:{name}" for name in fields)
            facts = context["observation_owner_source"]
            assert set(facts) == {"report_id", "source", "source_assignment_revision",
                                  "recipient_position", "recipient_assignment_revision"}
            assert facts["source"] == report.source and facts["recipient_position"] == positions[recipient]
            with pytest.raises(TypeError):
                facts["payload"] = report.payload
            assert "not-a-field" not in repr((values, context))
            assert "requested_command_code" not in repr(context)
        assert not agency.authorize_command("director", "air", 2)
        assert subjects["director"] == agency.snapshot(positions["director"]).assignment.subject
    finally:
        for runtime in runtimes:
            runtime.close()
        agency.close()
        link.close()


def test_contact_count_only_projects_records_from_restored_report_under_current_rights():
    agency, positions, _, report, time = _setup(observer_fields=("native_contact_count",))
    contacts = [{"id": "hidden-contact", "xyz": [1, 2, 3]}]
    report = replace(report, payload={**report.payload, "native_sensor_contacts": contacts})
    link = ScriptedCommandLink(active_node_ids=("air", "observer"), command_edges=(),
                               transport_edges=(("air", "observer"),))
    runtime, recorder = _runtime(_owner(agency, positions, time, fields=("native_contact_count",)))
    try:
        link.send(source_node_id="air", target_node_id="observer", payload=report, clock_s=1, delay_s=1)
        saved = link.snapshot()
        contacts.clear()
        link.reset()
        link.restore(saved)
        message, = link.deliver(clock_s=time[0])
        admitted = _admission(agency, positions, message.payload)
        runtime.decide(observation=admitted, context={}, dt=1)
        values, context = recorder.records[-1]
        assert values == (1,) and "hidden-contact" not in repr(context)
        agency.revoke_information_grant("grant:observer", clock_s=time[0], reason="withdrawn")
        with pytest.raises(ValueError, match="missing or revoked"):
            runtime.decide(observation=admitted, context={}, dt=1)
        assert len(recorder.records) == 1
    finally:
        runtime.close()
        link.close()
        agency.close()


@pytest.mark.parametrize("contacts", [None, {"id": 7}, "7", [{"id": 7}, 8], [["id", 7]]])
def test_contact_count_rejects_non_record_collections_before_policy(contacts):
    agency, positions, _, report, time = _setup(observer_fields=("native_contact_count",))
    runtime, recorder = _runtime(_owner(agency, positions, time, fields=("native_contact_count",)))
    try:
        report = replace(report, payload={**report.payload, "native_sensor_contacts": contacts})
        with pytest.raises(ValueError, match="native_contacts_invalid"):
            runtime.decide(observation=_admission(agency, positions, report), context={}, dt=1)
        assert not recorder.records
    finally:
        runtime.close()
        agency.close()


@pytest.mark.parametrize("fields", [(), ("hidden",), ("position_m", "position_m"), (True,)])
def test_field_selection_is_explicit_nonempty_known_and_unique(fields):
    agency, positions, _, _, time = _setup()
    with pytest.raises(ValueError, match="fields"):
        _owner(agency, positions, time, fields=fields)


def test_role_name_does_not_grant_static_visibility_or_expand_selected_fields():
    agency, positions, _, _, time = _setup()
    owner = _owner(agency, positions, time)
    policy = PolicyDescriptor("status-record", "1", owner.observation, AIR_REPORT_RECORD_OUTPUT)
    with pytest.raises(ValueError, match="binding_mismatch"):
        owner.admit(policy, _binding("different-role"))
    for observation in (
        replace(owner.observation, requires_owner_input=False),
        replace(owner.observation, required=owner.observation.required + (
            replace(owner.observation.required[0], name="position_m", shape=(3,)),
        )),
    ):
        with pytest.raises(ValueError, match="unsupported_policy_contract"):
            owner.admit(replace(policy, observation=observation), _binding())
    with pytest.raises(ValueError, match="unsupported_policy_contract"):
        owner.admit(replace(policy, action=replace(AIR_REPORT_RECORD_OUTPUT, dimension=1)), _binding())
    denied_binding = _binding(layers=frozenset({"belief"}))
    denied_owner = _owner(agency, positions, time, binding=denied_binding)
    denied = denied_owner.admit(policy, denied_binding)
    assert not denied.admitted and any("field_source_unauthorized" in d for d in denied.diagnostics)


@pytest.mark.parametrize("kind", ["mapping", "report", "recipient", "grant", "source", "report_kind"])
def test_input_requires_selected_admission_source_recipient_grant_and_air_status_kind(kind):
    agency, positions, _, report, time = _setup()
    runtime, recorder = _runtime(_owner(agency, positions, time))
    admitted = _admission(agency, positions, report)
    if kind == "mapping":
        admitted = dict(report.payload)
    elif kind == "report":
        admitted = report
    elif kind == "recipient":
        admitted = _admission(agency, positions, report, "director")
    elif kind == "grant":
        admitted = replace(admitted, grant_id="different-grant")
    elif kind == "source":
        report = replace(report, source=agency.snapshot(positions["director"]).assignment.information_source)
        admitted = replace(admitted, report=report)
    else:
        admitted = replace(admitted, report=replace(report, payload={"kind": "something.else"}))
    with pytest.raises((TypeError, ValueError)):
        runtime.decide(observation=admitted, context={}, dt=0)
    assert recorder.records == []


@pytest.mark.parametrize("change", [
    "revoked", "source_rehost", "recipient_rehost", "source_retire", "recipient_retire",
    "grantor_retire", "source_unavailable", "recipient_unavailable", "grant_expired", "report_expired",
    "before_publication", "classification", "closed",
])
def test_historical_admission_is_not_live_policy_input_without_current_information_right(change):
    agency, positions, _, report, time = _setup()
    if change == "grant_expired":
        report = replace(report, valid_until_s=None)
    runtime, recorder = _runtime(_owner(agency, positions, time))
    admitted = _admission(agency, positions, report)
    if change == "revoked":
        agency.revoke_information_grant("grant:observer", clock_s=3, reason="withdrawn")
    elif change.endswith("rehost"):
        node = "air" if change.startswith("source") else "observer"
        agency.rehost(positions[node], expected_assignment_revision=1, clock_s=3,
                      host=JointHostRef(agency.owner_scope, node, "inc:2"),
                      endpoint=JointEndpointRef(agency.owner_scope, node, "inc:2"))
    elif change.endswith("retire"):
        node = {"source_retire": "air", "recipient_retire": "observer", "grantor_retire": "director"}[change]
        agency.retire_incumbent(positions[node], expected_assignment_revision=1, clock_s=3, reason="lost")
    elif change.endswith("unavailable"):
        agency.set_endpoint_available(positions["air" if change.startswith("source") else "observer"],
                                      available=False, clock_s=3)
    elif change.endswith("expired"):
        time[0] = 11 if change == "grant_expired" else 9
    elif change == "before_publication":
        time[0] = 0.75
    elif change == "classification":
        admitted = replace(admitted, report=replace(report, classification="sensitive"))
    else:
        agency.close()
    with pytest.raises((ValueError, RuntimeError)):
        runtime.decide(observation=admitted, context={}, dt=0)
    assert recorder.records == []


@pytest.mark.parametrize("phase", ["observation_projector", "model", "action_values", "authorizer", "output"])
@pytest.mark.parametrize("change", ["revoked", "expired", "narrowed"])
def test_rights_change_inside_policy_callback_stops_all_later_callbacks_and_output(phase, change):
    agency, positions, subjects, report, time = _setup(observer_fields=("step_index", "position_m"))
    admitted = _admission(agency, positions, report)
    calls = []

    def callback(name, value):
        calls.append(name)
        if phase == name:
            if change != "expired":
                agency.revoke_information_grant("grant:observer", clock_s=2, reason="withdrawn in callback")
                if change == "narrowed":
                    _issue_observer(agency, positions, subjects, air_report_view("progress-reader", ("position_m",)))
            else:
                time[0] = 11  # Admission's old clock=2 is not a consumption lease.
        return value

    runtime, recorder = _runtime(
        _owner(agency, positions, time),
        observation_projector=lambda values, sources: callback("observation_projector", values),
        action_values=lambda action: callback("action_values", action),
        action_authorizer=lambda action, context, dt: callback("authorizer", True),
        action_projector=lambda action: callback("output", action),
    )
    original = recorder.decide
    recorder.decide = lambda **kwargs: callback("model", original(**kwargs))
    with pytest.raises(ValueError, match="fields exceed grant" if change == "narrowed" else change):
        runtime.decide(observation=admitted, context={}, dt=0)
    expected = ["observation_projector", "model", "action_values", "authorizer", "output"]
    assert calls == expected[:expected.index(phase) + 1]
    assert len(recorder.records) == int(phase != "observation_projector")


@pytest.mark.parametrize("invalid", [True, "2", float("nan"), float("inf"), -1])
def test_current_host_clock_is_checked_on_each_projection_not_cached_from_admission(invalid):
    agency, positions, _, report, time = _setup()
    runtime, recorder = _runtime(_owner(agency, positions, time))
    admitted = _admission(agency, positions, report)
    time[0] = invalid
    with pytest.raises(ValueError, match="invalid_current_clock"):
        runtime.decide(observation=admitted, context={}, dt=0)
    assert recorder.records == []


def test_role_view_never_exposes_an_admission_before_its_own_clock():
    agency, positions, _, report, time = _setup()
    runtime, recorder = _runtime(_owner(agency, positions, time))
    admitted = _admission(agency, positions, report)
    time[0] = 1.5  # After publication, during the grant, but before admission.
    with pytest.raises(ValueError, match="precedes admission"):
        runtime.decide(observation=admitted, context={}, dt=0)
    assert not recorder.records
    time[0] = admitted.admitted_clock_s
    assert runtime.decide(observation=admitted, context={}, dt=0) == ()
    assert recorder.records[0][0] == (1,)


def test_role_view_does_not_keep_agency_alive_or_restore_historical_rights():
    agency, positions, _, report, time = _setup()
    owner = _owner(agency, positions, time)
    runtime, recorder = _runtime(owner)
    admitted = _admission(agency, positions, report)
    restored = JointAgencyOwner.restore_continuation(agency.capture_continuation())
    restored_runtime, restored_recorder = _runtime(_owner(restored, positions, time))
    with pytest.raises(ValueError, match="revoked"):
        restored_runtime.decide(observation=admitted, context={}, dt=0)
    assert restored_recorder.records == []
    agency_ref = weakref.ref(agency)
    del agency
    gc.collect()
    assert agency_ref() is None
    with pytest.raises(RuntimeError, match="agency_owner_gone"):
        runtime.decide(observation=admitted, context={}, dt=0)
    assert recorder.records == []


@pytest.mark.parametrize("field,value", [
    ("step_index", 1.5), ("step_index", True), ("step_index", 2**63),
    ("position_m", (1, 2)), ("position_m", (1, 2, True)), ("position_m", None),
])
def test_selected_field_values_still_pass_owner_integer_and_existing_policy_numeric_gates(field, value):
    agency, positions, _, report, time = _setup(observer_fields=(field,))
    report = replace(report, payload={**report.payload, field: value})
    runtime, recorder = _runtime(_owner(agency, positions, time, fields=(field,)))
    with pytest.raises(ValueError, match="field_(value|shape)"):
        runtime.decide(observation=_admission(agency, positions, report), context={}, dt=0)
    assert recorder.records == []


def test_known_field_absent_from_report_is_not_defaulted_or_filled_from_context():
    agency, positions, _, report, time = _setup()
    report = replace(report, payload={"kind": "air.completed_step_status.v1"})
    runtime, recorder = _runtime(_owner(agency, positions, time))
    with pytest.raises(ValueError, match="field_value_missing"):
        runtime.decide(observation=_admission(agency, positions, report), context={"step_index": 1}, dt=0)
    assert recorder.records == []


def test_source_position_is_independent_even_when_two_assignments_reuse_source_reference():
    agency, positions, subjects, report, time = _setup()
    # Source references are descriptive owner values, not a uniqueness registry.
    other = JointPositionRef(agency.owner_scope, "other-air")
    previous = agency.snapshot(positions["air"]).assignment
    agency.register_position(position=other, node_id="other-air", assignment=replace(previous, position=other))
    agency.issue_information_grant(
        grant_id="grant:alias", grantor=subjects["director"], source_position=other,
        recipient_position=positions["observer"], scope="execution_status", classification_ceiling="restricted",
        clock_s=0, valid_until_s=10, view=air_report_view("progress-reader", ("step_index",)),
    )
    selection = dict(grant_id="grant:alias", recipient_position=positions["observer"],
                     scope="execution_status", clock_s=2)
    with pytest.raises(ValueError, match="report source position mismatch"):
        agency.admit_information_report(report, **selection)
    # A report actually attributed to the other position is valid there, but
    # its admission still cannot be used by a view selected for the first one.
    other_report = replace(report, source_position=other)
    admitted = agency.admit_information_report(other_report, **selection)
    with pytest.raises(ValueError, match="source position mismatch"):
        agency.consume_information_admission(
            admitted, scope="execution_status", clock_s=2, source_position=positions["air"],
        )
    owner = AirReportObservationOwner(
        agency, source_position=positions["air"], recipient_position=positions["observer"],
        grant_id="grant:alias", scope="execution_status", binding=_binding(), fields=("step_index",),
        clock=lambda: time[0],
    )
    runtime, recorder = _runtime(owner)
    with pytest.raises(ValueError, match="source position mismatch"):
        runtime.decide(observation=admitted, context={}, dt=0)
    assert recorder.records == []


def test_report_rechecks_publisher_position_after_grant_id_reuse_without_losing_history():
    agency, positions, subjects, report, time = _setup()
    other = JointPositionRef(agency.owner_scope, "other-air")
    previous = agency.snapshot(positions["air"]).assignment
    agency.register_position(position=other, node_id="other-air", assignment=replace(previous, position=other))
    admission = _admission(agency, positions, report)
    selection = dict(grant_id=" grant:observer ", scope=" execution_status ", recipient_position=positions["observer"])
    view = AirReportObservationOwner(agency, source_position=positions["air"], binding=_binding(),
                                     fields=("step_index",), clock=lambda: time[0], **selection)
    runtime, recorder = _runtime(view)
    try:
        for position in (other, positions["air"]):
            time[0] += 1
            agency.revoke_information_grant(selection["grant_id"], clock_s=time[0], reason="reassign")
            agency.issue_information_grant(grantor=subjects["director"], source_position=position,
                                           classification_ceiling="restricted", clock_s=time[0],
                                           view=air_report_view("progress-reader", ("step_index",)),
                                           valid_until_s=7, **selection)
            if position == other:
                with pytest.raises(ValueError, match="report source position mismatch"):
                    agency.consume_information_admission(admission, scope="execution_status", clock_s=time[0])
                with pytest.raises(ValueError, match="source position mismatch"):
                    runtime.decide(observation=admission, context={}, dt=0)
                assert not recorder.records
            else:
                assert runtime.decide(observation=admission, context={}, dt=0) == ()
                assert recorder.records[0][0] == (1,) and admission.report is report
    finally:
        runtime.close()
        agency.close()


@pytest.mark.parametrize("phase", ["observation_projector", "model"])
def test_recipient_succession_with_new_current_grant_still_requires_fresh_role_selection(phase):
    agency, positions, subjects, report, time = _setup()
    previous = agency.snapshot(positions["observer"]).assignment
    successor = JointSubjectRef(agency.owner_scope, "replacement-observer", "inc:1")
    agency.allow_successor(positions["observer"], successor)
    admitted = _admission(agency, positions, report)

    def succeed():
        agency.retire_incumbent(positions["observer"], expected_assignment_revision=1, clock_s=2, reason="lost")
        grant = agency.issue_succession_grant(
            positions["observer"], grant_id="succession", grantor=subjects["director"], successor=successor,
            clock_s=2, valid_until_s=5, reason="selected receiver",
        )
        agency.accept_succession(grant, host=previous.host, endpoint=previous.endpoint,
                                 information_source=previous.information_source, clock_s=2)
        _issue_observer(agency, positions, subjects, air_report_view("progress-reader", ("step_index",)))

    def project(values, _sources):
        if phase == "observation_projector":
            succeed()
        return values

    runtime, recorder = _runtime(_owner(agency, positions, time), observation_projector=project)
    original = recorder.decide

    def decide(**kwargs):
        output = original(**kwargs)
        if phase == "model":
            succeed()
        return output

    recorder.decide = decide
    with pytest.raises(ValueError, match="assignment_changed"):
        runtime.decide(observation=admitted, context={}, dt=0)
    assert len(recorder.records) == int(phase == "model")
    fresh_runtime, fresh_recorder = _runtime(_owner(agency, positions, time))
    assert fresh_runtime.decide(observation=admitted, context={}, dt=0) == ()
    assert fresh_recorder.records[0][0] == (1,)


def test_current_clock_callback_owner_change_is_checked_before_reading_payload():
    agency, positions, _, report, time = _setup()
    owner = _owner(agency, positions, time)
    admitted = _admission(agency, positions, report)
    runtime, recorder = _runtime(owner)

    def clock():
        agency.set_endpoint_available(positions["observer"], available=False, clock_s=2)
        return 2

    owner._clock = clock
    with pytest.raises(ValueError, match="unavailable"):
        runtime.decide(observation=admitted, context={}, dt=0)
    assert recorder.records == []


def test_readable_historical_report_is_not_silently_refreshed_or_automatically_subscribed():
    agency, positions, _, report, time = _setup(observer_fields=("step_index", "position_m"))
    runtime, recorder = _runtime(_owner(agency, positions, time, fields=("step_index", "position_m")))
    admitted = _admission(agency, positions, report)
    assert runtime.decide(observation=admitted, context={}, dt=0) == ()
    updated = replace(
        report, report_id="later-report", observation_clock_s=3, published_clock_s=3,
        payload={**report.payload, "step_index": 2, "position_m": (15, 25, 35)},
    )
    time[0] = 3
    # A newer report exists, but no event subscription or latest-report lookup
    # replaces the caller-selected historical value. Rights still apply now.
    assert runtime.decide(observation=admitted, context={}, dt=1) == ()
    assert recorder.records[-1][0] == (1, (10, 20, 30))
    new_admission = agency.admit_information_report(
        updated, grant_id="grant:observer", recipient_position=positions["observer"],
        scope="execution_status", clock_s=3,
    )
    assert runtime.decide(observation=new_admission, context={}, dt=0) == ()
    assert recorder.records[-1][0] == (2, (15, 25, 35))


def test_information_policy_checks_age_from_observation_and_confidence_at_actual_use():
    agency, positions, subjects, report, clock = _setup()
    agency.revoke_information_grant("grant:observer", clock_s=1, reason="quality threshold")
    agency.issue_information_grant(
        grant_id="grant:observer", grantor=subjects["director"], source_position=positions["air"],
        recipient_position=positions["observer"], scope="execution_status", classification_ceiling="restricted",
        clock_s=1, valid_until_s=10, view=air_report_view("progress-reader", ("step_index",)),
        max_observation_age_s=1.5, minimum_confidence=0.7,
    )
    with pytest.raises(ValueError, match="confidence below"):
        _admission(agency, positions, replace(report, confidence=0.69))
    late = replace(report, published_clock_s=2, observation_clock_s=0.49)
    with pytest.raises(ValueError, match="observation is too old"):
        _admission(agency, positions, late)
    admitted = _admission(agency, positions, report)
    runtime, recorder = _runtime(_owner(agency, positions, clock))
    try:
        runtime.decide(observation=admitted, context={}, dt=0)
        assert len(recorder.records) == 1
        clock[0] += 0.01
        with pytest.raises(ValueError, match="observation is too old"):
            runtime.decide(observation=admitted, context={}, dt=0)
        assert len(recorder.records) == 1
        # This role's age limit does not invalidate an independently authorized reader.
        assert _admission(agency, positions, late, recipient="director").report is late
    finally:
        runtime.close()
        agency.close()


@pytest.mark.parametrize(("field", "invalid"), [
    ("max_observation_age_s", -1), ("max_observation_age_s", float("inf")),
    ("max_observation_age_s", True), ("minimum_confidence", False),
    ("minimum_confidence", 1.1), ("minimum_confidence", float("nan")),
])
def test_invalid_quality_policy_does_not_reserve_grant_id(field, invalid):
    agency, positions, subjects, _, _ = _setup()
    grant = dict(grant_id="quality", grantor=subjects["director"], source_position=positions["air"],
                 recipient_position=positions["observer"], scope="execution_status",
                 classification_ceiling="restricted", clock_s=1, valid_until_s=10)
    with pytest.raises(ValueError, match=field):
        agency.issue_information_grant(**grant, **{field: invalid})
    assert agency.issue_information_grant(**grant, max_observation_age_s=0).max_observation_age_s == 0


@pytest.mark.parametrize("clock", [True, -1, 0.4, 0.5, 1.5])
def test_decision_clock_must_precede_completion_and_not_follow_the_selected_poll(clock):
    fields = ("decision_clock_s", "prior_clock_s")
    agency, positions, _, report, time = _setup(observer_fields=fields)
    runtime, recorder = _runtime(_owner(agency, positions, time, fields=fields))
    try:
        report = replace(report, payload={**report.payload, "decision_clock_s": clock})
        with pytest.raises(ValueError, match="invalid_decision_clock"):
            runtime.decide(observation=_admission(agency, positions, report), context={}, dt=0)
        assert not recorder.records
    finally:
        runtime.close()
        agency.close()


def test_delivery_selection_rechecks_same_id_replacement_and_does_not_keep_receiver_alive():
    import gc
    import weakref

    agency, positions, subjects, report, clock = _setup()
    agency.revoke_information_grant("grant:observer", clock_s=1, reason="selected delivery")

    def issue(receiver):
        agency.issue_information_grant(
            grant_id="grant:observer", grantor=subjects["director"], source_position=positions["air"],
            recipient_position=positions["observer"], scope="execution_status", classification_ceiling="restricted",
            clock_s=1, valid_until_s=10, view=air_report_view("progress-reader", ("step_index",)),
            delivery_owner=receiver,
        )

    class Receiver:
        def confirms_information_delivery(self, admission, *, agency, scope, clock_s):
            agency.revoke_information_grant(admission.grant_id, clock_s=clock_s, reason="renewed")
            issue(self)
            return True

    receiver = Receiver()
    issue(receiver)
    receipt = agency.admit_information_report(report, grant_id="grant:observer", recipient_position=positions["observer"],
                                               scope="execution_status", clock_s=2, delivery_owner=receiver)
    binding, recorder = _runtime(_owner(agency, positions, clock))
    try:
        with pytest.raises(ValueError, match="grant changed during delivery check"):
            binding.decide(observation=receipt, context={}, dt=0)
        previous = weakref.ref(receiver)
        del receiver
        gc.collect()
        assert previous() is None
        with pytest.raises(ValueError, match="delivery owner unavailable"):
            binding.decide(observation=receipt, context={}, dt=0)
        assert not recorder.records
    finally:
        binding.close()
        agency.close()
