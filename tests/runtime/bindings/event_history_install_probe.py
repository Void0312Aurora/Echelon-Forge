"""Exercise admitted fidelity requests against a real facade."""
from __future__ import annotations

import ef_py


def fidelity_request(*, families=None, evidence=None):
  baseline = ef_py.make_exact_evaluation_cpu_reference_fidelity_request()
  request = ef_py.RuntimeFidelityRequest()
  request.request_label = baseline.request_label
  request.backend_profile_id = baseline.backend_profile_id
  request.parity_budget_ref = baseline.parity_budget_ref
  request.provider_family = "reference_cpu"
  request.validation_gate = baseline.validation_gate
  request.model_family_scope = baseline.model_family_scope if families is None else families
  request.facade_evidence_refs = baseline.facade_evidence_refs if evidence is None else evidence
  return request


def exercise_fidelity_admission() -> None:
  facade = ef_py.RuntimeFacade(1)
  expected = facade.native_snapshot_expectation(0)
  assert not ef_py.RuntimeFacade(0).maintained_stage_node_manifests()
  stages = {item.node_id: item for item in facade.maintained_stage_node_manifests()}
  assert set(stages) == {"fire_control_launch.v1", "effects_damage.v1", "observation_export.v1"}
  exporter = stages["observation_export.v1"]
  assert isinstance(exporter, ef_py.StageNodeManifest)
  assert exporter.write_state_shards == ["observation"]
  exporter.write_state_shards = ["damage"]
  assert facade.admit_fidelity_request(fidelity_request()).admitted
  fresh = {item.node_id: item for item in facade.maintained_stage_node_manifests()}
  assert fresh[exporter.node_id].write_state_shards == ["observation"]
  cases = [
    (["undeclared.terrain_reconstruction"], None, "model_family_not_maintained"),
    (["observation_packet", "undeclared.terrain_reconstruction"], None, "model_family_not_maintained"),
    (["observation_packet", "observation_packet"], None, "duplicate_model_family"),
    (["observation_packet"], ["RuntimeFacade.not_a_readout"], "evidence_not_maintained"),
    (None, ["RuntimeFacade.capabilities", "RuntimeFacade.not_a_readout"], "evidence_not_maintained"),
    (None, ["RuntimeFacade.capabilities"] * 2, "duplicate_evidence"),
    (["diagnostics_trace"], ["ObservationBatchPacket"], "evidence_outside_model_scope"),
    (["observation_packet"], ["DiagnosticsTrace"], "evidence_outside_model_scope"),
    (["human_readable_diagnostics_prose"], None, "model_family_not_maintained"),
  ]
  for families, refs, reason in cases:
    selection = fidelity_request(families=families, evidence=refs)
    profile = ef_py.make_exact_evaluation_cpu_reference_fidelity_request()
    profile.model_family_scope = selection.model_family_scope
    profile.facade_evidence_refs = selection.facade_evidence_refs
    result = facade.admit_fidelity_request(selection)
    for admission in (ef_py.admit_fidelity_profile_request(profile), result):
      assert not admission.admitted and not admission.baseline_exact_evaluation, (families, refs)
      assert admission.rejection_reason == "fidelity_profile_" + reason, (families, refs, admission.rejection_reason)
      assert admission.errors and not admission.evidence_refs
    assert result.selected_provider_family == "none" and not result.selected_stage_node_id
  assert facade.validate_native_snapshot_expectation(0, expected).current()
