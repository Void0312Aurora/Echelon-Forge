"""Actual selected neutral Agency member admission, lifecycle and scoped capacity."""

from dataclasses import replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402
from echelon_forge_sdk.composition.declarations import ContentPin  # noqa: E402
from echelon_forge_sdk.contracts.consumer_agency import (  # noqa: E402
    AGENCY_MEMBER_ADMISSION_SERVICE,
    AgencyMemberAdmissionState,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason  # noqa: E402
from echelon_forge_sdk.contracts.runtime_identity_projection import DIGEST_PROFILE  # noqa: E402
from python.simulation.consumer_agency import create_neutral_agency_admission_host  # noqa: E402
from python.simulation.neutral_record_transfer import record_world_text  # noqa: E402
from python.tasking_contracts.policy import FieldSpec, ObservationContract  # noqa: E402
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _endpoint, _selection  # noqa: E402


def _attach(host, scope):
    session = host.attach(scope)
    route = AGENCY_MEMBER_ADMISSION_SERVICE
    reader = session.service(route.family, contract_ref=route.contract_ref, contract_version=route.contract_version)
    return session, reader


def _refuses(action, reason, diagnostic=None):
    with pytest.raises(ConsumerRefusal) as error:
        action()
    assert error.value.reason is reason
    if diagnostic is not None:
        assert diagnostic in error.value.diagnostic


def test_actual_neutral_policy_admission_member_scope_and_bounded_independent_sessions():
    first, first_owner = _endpoint()
    second, second_owner = _endpoint(role_id="independent-record-role")
    actual = first.roster.agent(first.member, expected_checkpoint_descriptor_pin=first.descriptor_pin,
                                expected_checkpoint_artifact_pin=first.artifact_pin)
    host = create_neutral_agency_admission_host((first, second), max_active_sessions=2)
    scopes = host.available_scoped_selections()
    assert len(scopes) == 2 and scopes[0] != scopes[1]
    assert host.available_selections() == ()
    first_session, first_reader = _attach(host, scopes[0])
    sibling_session, sibling_reader = _attach(host, scopes[0])
    evidence = first_reader.read()
    assert evidence == sibling_reader.read()
    assert first_session.scoped_access != sibling_session.scoped_access
    assert evidence.source.scope == scopes[0]
    assert evidence.source.agent_id == first.member.agent_id
    assert evidence.source.reset_index == first.member.reset_index
    assert evidence.source.descriptor_pin == first.descriptor_pin
    assert evidence.source.artifact_pin == first.artifact_pin
    assert evidence.admission_state is AgencyMemberAdmissionState.CURRENT_ADMITTED
    assert evidence.policy_id == actual.model.policy.policy_id and evidence.policy_version == actual.model.policy.version
    assert evidence.role_id == actual.spec.role_id and evidence.domain == "neutral"
    assert evidence.scheduler_status == actual.status and evidence.scheduler_decision_period_s == actual.spec.decision_period_s
    assert evidence.checkpoint_ref == actual.model.admission.checkpoint.checkpoint_ref
    assert evidence.checkpoint_owner_ref == actual.model.admission.checkpoint.owner_ref
    assert evidence.stateful is True
    assert (evidence.observation.view_ref, evidence.observation.major, evidence.observation.minor) == (
        actual.model.policy.observation.view_ref, 1, 0,
    )
    assert evidence.observation.required == () and evidence.observation.optional == ()
    assert evidence.observation.admitted_view_ref is None and not evidence.observation.requires_owner_input
    assert (evidence.action.interface_ref, evidence.action.dimension, evidence.action.authority_scope, evidence.action.timing) == (
        actual.model.policy.action.interface_ref, actual.model.policy.action.dimension,
        actual.model.policy.action.authority_scope, actual.model.policy.action.timing,
    )
    assert not any(hasattr(evidence, name) for name in ("model", "binding", "roster", "grant", "text", "observation_values"))
    _refuses(lambda: host.attach(scopes[1]), ConsumerRefusalReason.OWNER_REFUSED, "capacity")
    first_session.close()
    assert first_reader.closed
    second_session, second_reader = _attach(host, scopes[1])
    other = second_reader.read()
    # The actual distinct owner can have identical member/Policy/resource IDs
    # and reset index. The prebound local scope and actual generation differ.
    assert other.source.agent_id == evidence.source.agent_id
    assert other.source.descriptor_pin == evidence.source.descriptor_pin
    assert other.source.owner_generation != evidence.source.owner_generation
    assert other.source.scope == scopes[1] and other.role_id == "independent-record-role"

    world = _selection(ef_py.RuntimeFacade(1))
    expected = record_world_text(first, world, "unrelated actual neutral record")
    assert first_owner.is_current(expected)
    # A progressing record commit is not an admission/assignment change.
    assert sibling_reader.read() == evidence
    host.revoke_scope(scopes[0].scope)
    assert sibling_reader.closed and not second_reader.closed
    _refuses(sibling_reader.read, ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    _refuses(lambda: host.attach(scopes[0]), ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    assert second_reader.read() == other
    host.close()
    assert second_session.closed and first_owner.is_current(expected) and second_owner.is_current(second.expected)


def test_selected_member_reset_retirement_and_stale_attach_release_capacity():
    first, first_owner = _endpoint()
    second, second_owner = _endpoint()
    host = create_neutral_agency_admission_host((first, second), max_active_sessions=1)
    scopes = host.available_scoped_selections()
    session, reader = _attach(host, scopes[0])
    old = reader.read()
    first.roster.reset(episode_seed=4)
    _refuses(reader.read, ConsumerRefusalReason.OWNER_REFUSED, "member_rejected")
    session.close()
    _refuses(lambda: host.attach(scopes[0]), ConsumerRefusalReason.OWNER_REFUSED, "member_rejected")
    # The failed stale preflight cannot leak the live reader capacity.
    second_session, second_reader = _attach(host, scopes[1])
    second.roster.retire_member(second.member)
    _refuses(second_reader.read, ConsumerRefusalReason.OWNER_REFUSED, "member_rejected")
    assert second_owner._current is None
    second_session.close()

    refreshed = replace(first, member=first.roster.capture_member("record"), expected=first_owner.capture())
    new_host = create_neutral_agency_admission_host((refreshed,), max_active_sessions=1)
    new_scope, = new_host.available_scoped_selections()
    _refuses(lambda: host.attach(new_scope), ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
    _refuses(lambda: new_host.attach(scopes[0]), ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
    _, fresh_reader = _attach(new_host, new_scope)
    current = fresh_reader.read()
    assert current.source.owner_generation != old.source.owner_generation
    assert current.source.reset_index == old.source.reset_index + 1
    assert old.admission_state is AgencyMemberAdmissionState.CURRENT_ADMITTED  # retained historical reading
    first_owner.reset(context=None)
    _refuses(fresh_reader.read, ConsumerRefusalReason.OWNER_REFUSED, "member_generation_not_current")
    new_host.close()
    host.close()


def test_assembly_requires_exact_current_member_resource_and_record_selection():
    first, first_owner = _endpoint()
    other, _ = _endpoint()
    for endpoint, diagnostic in (
        (replace(first, member=other.member), "member_owner_mismatch"),
        (replace(first, expected=other.expected), "record_stale"),
        (replace(first, descriptor_pin=ContentPin(DIGEST_PROFILE, "0" * 64)), "descriptor_pin_mismatch"),
    ):
        _refuses(lambda: create_neutral_agency_admission_host((endpoint,), max_active_sessions=1),
                 ConsumerRefusalReason.OWNER_REFUSED, diagnostic)
    with pytest.raises(ValueError, match="duplicate"):
        create_neutral_agency_admission_host((first, first), max_active_sessions=1)
    with pytest.raises(ValueError, match="session"):
        create_neutral_agency_admission_host((first,), max_active_sessions=True)
    with pytest.raises(ValueError, match="finite"):
        create_neutral_agency_admission_host((), max_active_sessions=1)
    first_owner.close()
    _refuses(lambda: create_neutral_agency_admission_host((first,), max_active_sessions=1),
             ConsumerRefusalReason.OWNER_REFUSED, "record_stale")


def test_actual_admitted_typed_view_descriptors_are_not_visibility_or_values():
    required = FieldSpec("neutral-reading", "float64", (2,), "kelvin", "agent_observation", frame="laboratory")
    # Owner admission allows absence of a declared optional field. Its
    # description must not be advertised as actual visible data or grant.
    optional = FieldSpec("neutral-note", "text", source_layer="belief")
    observation = ObservationContract("record-view", 1, 0, (required,), (optional,))
    endpoint, owner = _endpoint(observation=observation, field_catalogue={required.name: required})
    host = create_neutral_agency_admission_host((endpoint,), max_active_sessions=1)
    _, reader = _attach(host, host.available_scoped_selections()[0])
    evidence = reader.read()
    required_read, = evidence.observation.required
    optional_read, = evidence.observation.optional
    assert (
        required_read.name, required_read.schema, required_read.shape, required_read.unit,
        required_read.source_layer, required_read.frame,
    ) == (required.name, required.schema, required.shape, required.unit, required.source_layer, required.frame)
    assert optional_read.name == optional.name and optional_read.source_layer == "belief"
    assert not hasattr(required_read, "value") and not hasattr(optional_read, "available")
    assert not hasattr(evidence, "allowed_source_layers") and not hasattr(evidence, "grant")
    assert owner.is_current(endpoint.expected)
    host.close()
