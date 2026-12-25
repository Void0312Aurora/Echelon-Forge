"""Full target traceability and fail-closed exact detached capability selection."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_capabilities import (
  RUNTIME_IDENTITY_READ_OPERATION,
  ConsumerCapabilityFamily,
  ConsumerCapabilityRefusal,
  ConsumerCapabilityRefusalCode,
  ConsumerCapabilityStatus,
  ConsumerDeploymentMode,
  consumer_capability_catalog,
  consumer_capability_family,
  detached_identity_capability,
  negotiate_detached_identity_capability,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import (
  RuntimeIdentityArtifactSelection,
  RuntimeIdentityProjectionError,
  project_runtime_identity,
  read_verified_runtime_identity,
  runtime_identity_read_contract,
)


# The original complete functional envelope is the independent coverage oracle;
# checking only the implementation enum would not detect a missing family.
_EXPECTED_FAMILIES = (
  "platform_discovery",
  "session_lifecycle",
  "world_authoring",
  "world_entity_access",
  "environment",
  "dynamics_time",
  "information_views",
  "agency_policy_tasking",
  "resources_content",
  "snapshot_events_streaming",
  "state_transfer",
  "replay_offline",
  "experiment_research",
  "batch_learning",
  "diagnostics_evidence",
  "administration_security",
  "extensibility_tooling",
)
_ROOT = Path(__file__).resolve().parents[3]


def test_inventory_preserves_every_target_family_and_holds_incomplete_scope() -> None:
  catalog = consumer_capability_catalog()
  assert tuple(entry.family.value for entry in catalog) == _EXPECTED_FAMILIES
  assert tuple(family.value for family in ConsumerCapabilityFamily) == _EXPECTED_FAMILIES
  assert tuple(mode.value for mode in ConsumerDeploymentMode) == ("embedded", "remote", "offline")
  for entry in catalog:
    assert consumer_capability_family(entry.family) == entry
    assert entry.target_scope and entry.owner_references and entry.prerequisites and entry.held_reason
    # Full families are held even when a previous narrow contract was qualified.
    assert entry.status is ConsumerCapabilityStatus.HELD
    for evidence in entry.qualified_slices:
      assert evidence.status is ConsumerCapabilityStatus.QUALIFIED
      assert evidence.scope and evidence.evidence_references and evidence.limitations
      if evidence.mode is ConsumerDeploymentMode.EMBEDDED:
        assert "caller-serialized" in evidence.limitations.lower()
      else:
        assert evidence.mode in (None, ConsumerDeploymentMode.OFFLINE)
  embedded = [
    (entry.family, evidence) for entry in catalog for evidence in entry.qualified_slices
    if evidence.mode is ConsumerDeploymentMode.EMBEDDED
  ]
  expected = (
    (ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "runtime.ordinary_room_temperature 1.0",
     "tests/runtime/bindings/test_consumer_room_service.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "exact selected read Host",
     "tests/runtime/bindings/test_embedded_consumer_host.py"),
    (ConsumerCapabilityFamily.INFORMATION_VIEWS, "echelon_forge.neutral_text_record 1",
     "tests/runtime/bindings/test_consumer_record_service.py"),
    (ConsumerCapabilityFamily.PLATFORM_DISCOVERY, "Exact prebound local Host selector inventory",
     "tests/runtime/bindings/test_consumer_read_operations.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "Opt-in bounded local selected read attempts",
     "tests/runtime/bindings/test_consumer_read_operations.py"),
    (ConsumerCapabilityFamily.WORLD_AUTHORING, "ef.scenario.inline_compiled_inspection 1",
     "tests/runtime/bindings/test_selected_authoring_resource_services.py"),
    (ConsumerCapabilityFamily.RESOURCES_CONTENT, "ef.presentation-resource.v1.selected_read 1",
     "tests/runtime/bindings/test_selected_authoring_resource_services.py"),
    (ConsumerCapabilityFamily.EXPERIMENT_RESEARCH, "echelon_forge.experiment.input_lock_artifacts 1",
     "tests/experiment/test_consumer_evidence.py"),
    (ConsumerCapabilityFamily.REPLAY_OFFLINE, "echelon_forge.experiment.recorded_trace_manifest 1",
     "tests/experiment/test_consumer_evidence.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "Opt-in durable selected local read-attempt metadata",
     "tests/runtime/bindings/test_consumer_read_journal.py"),
    (ConsumerCapabilityFamily.WORLD_AUTHORING, "ef.scenario.prebound_prefab_compiled_inspection 1",
     "tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py"),
    (ConsumerCapabilityFamily.WORLD_AUTHORING, "ef.scenario.selected_static_world_materialization 1",
     "tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py"),
    (ConsumerCapabilityFamily.REPLAY_OFFLINE, "echelon_forge.experiment.recorded_trace_history 1",
     "tests/experiment/test_consumer_history.py"),
    (ConsumerCapabilityFamily.ENVIRONMENT, "ef.environment_substrate.world_zone_projection_inspection 1",
     "tests/scenario/test_consumer_environment_projection.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "Exact prebound same-contract owner scope",
     "tests/runtime/bindings/test_scoped_consumer_host.py"),
    (ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING, "ef.runtime.ordinary_room_temperature.latest_publication 1",
     "tests/runtime/bindings/test_consumer_latest_publication.py"),
    (ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING, "ef.runtime.ordinary_room_temperature.sampled_publications 1",
     "tests/runtime/bindings/test_consumer_sampled_publication.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "ef.runtime.ordinary_room_temperature.selected_completion_status 1",
     "tests/runtime/bindings/test_consumer_completion_status.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "ef.runtime.ordinary_room_temperature.admitted_step_status 1",
     "tests/runtime/bindings/test_consumer_admitted_room_step.py"),
    (ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING, "ef.neutral_record.commit_journal 1",
     "tests/runtime/bindings/test_consumer_record_journal.py"),
    (ConsumerCapabilityFamily.STATE_TRANSFER, "Actual neutral record owner import",
     "tests/runtime/bindings/test_consumer_checkpoint_evidence.py"),
    (ConsumerCapabilityFamily.STATE_TRANSFER, "ef.neutral_record.checkpoint_evidence 1",
     "tests/runtime/bindings/test_consumer_checkpoint_evidence.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "Actual selected Native room step durable admission",
     "tests/runtime/bindings/test_consumer_durable_room_step.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "Actual selected local Host capacity admission",
     "tests/runtime/bindings/test_consumer_scoped_tls.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "Actual local Host overlapping-call refusal",
     "tests/runtime/bindings/test_scoped_consumer_host.py"),
    (ConsumerCapabilityFamily.DYNAMICS_TIME, "ef.runtime.ordinary_room_temperature.time_facts 1",
     "tests/runtime/bindings/test_consumer_selected_time.py"),
    (ConsumerCapabilityFamily.DYNAMICS_TIME, "ef.runtime.ordinary_room_temperature.time_facts 2",
     "tests/runtime/bindings/test_consumer_selected_time.py"),
    (ConsumerCapabilityFamily.DYNAMICS_TIME, "ef.runtime.ordinary_room_temperature.fixed_step_control 1",
     "tests/runtime/bindings/test_consumer_selected_time.py"),
    (ConsumerCapabilityFamily.AGENCY_POLICY_TASKING, "ef.agency.selected_member_admission 1",
     "tests/runtime/bindings/test_consumer_agency_admission.py"),
    (ConsumerCapabilityFamily.BATCH_LEARNING, "ef.runtime.ordinary_room_temperature.selected_batch 1",
     "tests/runtime/bindings/test_consumer_batch.py"),
    (ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING, "Actual selected neutral record owner durable commit history",
     "tests/runtime/bindings/test_consumer_record_history.py"),
    (ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING, "ef.neutral_record.commit_journal 2",
     "tests/runtime/bindings/test_consumer_record_history.py"),
    (ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING, "ef.neutral_record.commit_delivery 1",
     "tests/runtime/bindings/test_consumer_record_history.py"),
    (ConsumerCapabilityFamily.EXPERIMENT_RESEARCH, "echelon_forge.experiment.input_lock_artifacts 2",
     "tests/experiment/test_consumer_evidence.py"),
    (ConsumerCapabilityFamily.REPLAY_OFFLINE, "echelon_forge.experiment.recorded_trace_manifest 2",
     "tests/experiment/test_consumer_evidence.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "Actual participating selected Room, Time, Completion and Batch Host factories",
     "tests/runtime/bindings/test_scoped_consumer_host.py"),
    (ConsumerCapabilityFamily.WORLD_AUTHORING, "ef.scenario.selected_static_world_materialization 2",
     "tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py"),
    (ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING, "ef.neutral_record.commit_delivery 2",
     "tests/runtime/bindings/test_consumer_record_history.py"),
    (ConsumerCapabilityFamily.SESSION_LIFECYCLE, "Opt-in shared exact-owner local attachment capacity",
     "tests/runtime/bindings/test_embedded_consumer_host.py"),
    (ConsumerCapabilityFamily.WORLD_AUTHORING, "ef.scenario.selected_static_world_materialization 3",
     "tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py"),
    (ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING, "ef.neutral_record.commit_delivery 3",
     "tests/runtime/bindings/test_consumer_record_history.py"),
  )
  assert len(embedded) == len(expected)
  for family, scope, check in expected:
    matches = [evidence for actual, evidence in embedded if actual is family and scope in evidence.scope]
    assert len(matches) == 1 and check in matches[0].evidence_references
    if scope == "exact selected read Host":
      evidence = matches[0]
      assert "two actual" in evidence.scope
      assert "one exact service per session" in evidence.limitations
      assert "tests/runtime/bindings/test_multi_service_consumer_host.py" in evidence.evidence_references
  c_candidates = [
    evidence for evidence in consumer_capability_family(ConsumerCapabilityFamily.EXTENSIBILITY_TOOLING).qualified_slices
    if "C11" in evidence.scope
  ]
  assert len(c_candidates) == 1 and c_candidates[0].mode is None
  assert "not a frozen cross-release ABI" in c_candidates[0].limitations
  pipe = [
    evidence for evidence in consumer_capability_family(ConsumerCapabilityFamily.PLATFORM_DISCOVERY).qualified_slices
    if "ef.consumer.selected_read.pipe.v1" in evidence.scope
  ]
  assert len(pipe) == 1 and pipe[0].mode is None
  assert "not a qualified Remote deployment" in pipe[0].limitations
  input_lock_binary = [
    evidence for evidence in consumer_capability_family(ConsumerCapabilityFamily.EXPERIMENT_RESEARCH).qualified_slices
    if "independently pinned pair over separately selected bounded binary chunks" in evidence.scope
  ]
  assert len(input_lock_binary) == 1 and input_lock_binary[0].mode is None
  assert isinstance(catalog, tuple)
  with pytest.raises(FrozenInstanceError):
    catalog[0].held_reason = "pretend qualified"
  with pytest.raises(FrozenInstanceError):
    catalog[0].qualified_slices[0].status = ConsumerCapabilityStatus.HELD


@pytest.mark.static_check
def test_inventory_owner_and_evidence_references_resolve_to_maintained_sources() -> None:
  for entry in consumer_capability_catalog():
    refs = list(entry.owner_references)
    for evidence in entry.qualified_slices:
      refs.extend(evidence.evidence_references)
    for reference in refs:
      path = (_ROOT / reference).resolve(strict=True)
      assert path.is_relative_to(_ROOT), reference


def _select(**changed):
  contract = runtime_identity_read_contract()
  request = {
    "family": ConsumerCapabilityFamily.REPLAY_OFFLINE,
    "operation": RUNTIME_IDENTITY_READ_OPERATION,
    "mode": ConsumerDeploymentMode.OFFLINE,
    "kind": "runtime_identity_128",
    "schema_version": contract.schema_version,
    "digest_profile": contract.digest_profile,
    **changed,
  }
  return negotiate_detached_identity_capability(**request)


def test_exact_offline_offer_reuses_the_existing_owner_contract() -> None:
  descriptor = detached_identity_capability()
  assert descriptor.family is ConsumerCapabilityFamily.REPLAY_OFFLINE
  assert descriptor.operation == RUNTIME_IDENTITY_READ_OPERATION
  assert descriptor.mode is ConsumerDeploymentMode.OFFLINE
  assert descriptor.contract == runtime_identity_read_contract()
  with pytest.raises(FrozenInstanceError):
    descriptor.mode = ConsumerDeploymentMode.REMOTE
  for kind in descriptor.contract.supported_kinds:
    assert _select(kind=kind) == descriptor.contract


@pytest.mark.parametrize("family", [
  family for family in ConsumerCapabilityFamily if family is not ConsumerCapabilityFamily.REPLAY_OFFLINE
])
def test_other_families_never_negotiate_the_detached_reader(family) -> None:
  with pytest.raises(ConsumerCapabilityRefusal) as refused:
    _select(family=family)
  assert refused.value.code is ConsumerCapabilityRefusalCode.HELD_SCOPE
  assert consumer_capability_family(family).held_reason in str(refused.value)


@pytest.mark.parametrize("changed, code", [
  ({"family": "replay_offline"}, ConsumerCapabilityRefusalCode.UNKNOWN_FAMILY),
  ({"family": None}, ConsumerCapabilityRefusalCode.UNKNOWN_FAMILY),
  ({"family": "future_family"}, ConsumerCapabilityRefusalCode.UNKNOWN_FAMILY),
  ({"mode": "offline"}, ConsumerCapabilityRefusalCode.UNKNOWN_MODE),
  ({"mode": None}, ConsumerCapabilityRefusalCode.UNKNOWN_MODE),
  ({"mode": ConsumerDeploymentMode.EMBEDDED}, ConsumerCapabilityRefusalCode.UNSUPPORTED_MODE),
  ({"mode": ConsumerDeploymentMode.REMOTE}, ConsumerCapabilityRefusalCode.UNSUPPORTED_MODE),
  ({"operation": "replay"}, ConsumerCapabilityRefusalCode.UNSUPPORTED_OPERATION),
  ({"operation": "RUNTIME_IDENTITY_READ"}, ConsumerCapabilityRefusalCode.UNSUPPORTED_OPERATION),
  ({"operation": None}, ConsumerCapabilityRefusalCode.UNSUPPORTED_OPERATION),
  ({"kind": "unknown_identity"}, ConsumerCapabilityRefusalCode.INCOMPATIBLE_CONTRACT),
  ({"schema_version": "ef.runtime-identity-projection.v2"},
   ConsumerCapabilityRefusalCode.INCOMPATIBLE_CONTRACT),
  ({"digest_profile": "raw-file-sha256.v2"}, ConsumerCapabilityRefusalCode.INCOMPATIBLE_CONTRACT),
  ({"digest_profile": None}, ConsumerCapabilityRefusalCode.INCOMPATIBLE_CONTRACT),
])
def test_explicit_unknown_or_incompatible_selection_is_refused(changed, code) -> None:
  with pytest.raises(ConsumerCapabilityRefusal) as refused:
    _select(**changed)
  assert refused.value.code is code
  if code is ConsumerCapabilityRefusalCode.INCOMPATIBLE_CONTRACT:
    assert isinstance(refused.value.__cause__, RuntimeIdentityProjectionError)


def test_compatible_contract_selection_grants_no_artifact_admission() -> None:
  contract = _select()
  payload, digest = project_runtime_identity("runtime_identity_128", {"high": 1, "low": 2})
  selected = RuntimeIdentityArtifactSelection(
    "runtime_identity_128", contract.schema_version, ContentPin(contract.digest_profile, digest),
  )
  with pytest.raises(RuntimeIdentityProjectionError):
    read_verified_runtime_identity(payload + b"\n", selection=selected)
  verified = read_verified_runtime_identity(payload, selection=selected)
  assert verified.value_copy() == {"high": 1, "low": 2}
  assert verified.data == payload
