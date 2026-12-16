from __future__ import annotations

import json
from pathlib import Path

import pytest

from python.runtime_contracts.authority import (
  build_release_manifest_shell,
  build_rollout_decision_shell,
  build_state_checkpoint_shell,
  validate_authority_chain,
  validate_authority_envelope,
  validate_authority_payload,
)
from python.runtime_contracts.authority_identity import (
  AuthorityContractError,
  canonical_json_bytes,
  parse_canonical_json_bytes,
)
from tests.support.authority_qualification import (
  adapt_current_resolved_manifest,
  validate_qualification_chain,
  validate_qualification_envelope,
)
from python.runtime_contracts.authority_specifications import AUTHORITY_ENVELOPE_FIELDS, AUTHORITY_SPECS


REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURE_ROOT = REPO_ROOT / "tests" / "architecture" / "composition" / "fixtures"


def _fixture(name: str) -> dict[str, object]:
  return json.loads((FIXTURE_ROOT / name).read_text(encoding="utf-8"))


def _legacy_resolved() -> dict[str, object]:
  return _fixture("default_compatibility_manifest.resolved.json")


def _source_request() -> dict[str, object]:
  return _fixture("default_runtime_composition_request.v1.json")


def _release_payload() -> dict[str, object]:
  return {
    "authority_kind": "release_manifest",
    "schema_version": "echelon_forge.release_manifest.v1",
    "contract_version": "echelon_forge.release_manifest_contract.v1",
    "writer_role": "release_artifact_pipeline",
    "release_id": "release-2026-08-25",
    "writer_generation": "1",
    "reader_generation_min": "1",
    "reader_generation_max": "2",
    "package_set": [{"name": "cmo", "sha256": "a" * 64}],
    "supported_rows": ["windows-amd64-msvc"],
    "provenance_sha256": "b" * 64,
    "sbom_sha256": "c" * 64,
    "toolchain_identity": "msvc-v143",
    "source_revision": "82d5b6e893c442950e334eb3e9ec92f8174eeb35",
    "compatibility_generation": "2",
    "minimum_reader_generation": "1",
    "state_schema_generation": "1",
    "rollback_policy": "checkpoint-recovery",
    "stored_artifact_inventory_sha256": "f" * 64,
    "rollback_deadline": "2026-09-01T00:00:00Z",
    "last_reader_deadline": "2026-10-01T00:00:00Z",
    "irreversible_write_boundary": "none",
  }


def _plan() -> dict[str, object]:
  return adapt_current_resolved_manifest(
    _legacy_resolved(), source_request=_source_request(), source_requested_manifest=_legacy_resolved()["manifest"], plan_id="plan-1"
  )


def _rollout_payload(manifest_sha256: str, plan_sha256: str = "f" * 64) -> dict[str, object]:
  return {
    "authority_kind": "rollout_decision",
    "schema_version": "echelon_forge.rollout_decision.v1",
    "contract_version": "echelon_forge.rollout_decision_contract.v1",
    "writer_role": "release_controller",
    "decision_id": "decision-1",
    "release_id": "release-2026-08-25",
    "manifest_sha256": manifest_sha256,
    "plan_sha256": plan_sha256,
    "plan_reader_generation_min": "1",
    "plan_reader_generation_max": "2",
    "predecessor_decision_id": "",
    "state": "shadow",
    "writer_generation": "1",
    "decision_sequence": "0",
    "cohort": "shadow",
    "rollback_deadline": "2026-09-01T00:00:00Z",
    "checkpoint_id": "",
    "irreversible_write_boundary": "none",
  }


def _checkpoint_payload(plan_sha256: str) -> dict[str, object]:
  return {
    "authority_kind": "state_checkpoint",
    "schema_version": "echelon_forge.state_checkpoint.v1",
    "contract_version": "echelon_forge.state_checkpoint_contract.v1",
    "writer_role": "runtime_host",
    "writer_generation": "1",
    "checkpoint_id": "checkpoint-1",
    "plan_sha256": plan_sha256,
    "release_id": "release-2026-08-25",
    "decision_id": "decision-1",
    "run_id": "run-1",
    "host_boot_id": "boot-1",
    "incarnation_epoch": "1",
    "transfer_fence_sequence": "7",
    "world_fragments": [{
      "world_id": "world-1",
      "episode_ids": ["episode-1"],
      "fragment_sequence": "0",
      "state_sha256": "d" * 64,
    }],
    "aggregate_state_sha256": "e" * 64,
    "state_schema_generation": "1",
    "target_reader_generation_min": "1",
    "target_reader_generation_max": "2",
  }


def test_canonical_authority_encoding_matches_rfc_number_profile_and_rejects_ambiguity() -> None:
  assert canonical_json_bytes({"b": 1, "a": [True, "x"]}) == b'{"a":[true,"x"],"b":1}'
  assert canonical_json_bytes({"n": -0.0, "small": 1e-6, "large": 1e6}) == b'{"large":1000000,"n":0,"small":0.000001}'
  assert parse_canonical_json_bytes(b'{"a":1}') == {"a": 1}
  with pytest.raises(AuthorityContractError, match="duplicate object key"):
    parse_canonical_json_bytes(b'{"a":1,"a":2}')
  with pytest.raises(AuthorityContractError, match="not canonical"):
    parse_canonical_json_bytes(b'{ "a": 1 }')
  with pytest.raises(AuthorityContractError, match="outside exact"):
    canonical_json_bytes({"counter": 2**64})
  with pytest.raises(AuthorityContractError, match="integer-valued float"):
    canonical_json_bytes({"counter": 1e20})
  with pytest.raises(AuthorityContractError, match="surrogate"):
    canonical_json_bytes({"\ud800": 1})
  with pytest.raises(AuthorityContractError, match="BOM"):
    parse_canonical_json_bytes(b"\xef\xbb\xbf{}")


def test_canonical_decimal_generations_do_not_depend_on_host_integer_conversion_limit() -> None:
  from python.runtime_contracts.authority import validate_rollout_transition

  # Generation values are canonical decimal *strings*. A valid value need
  # not fit JS Number, native uint64, or Python's int string conversion limit.
  previous_sequence = "9" * 5000
  next_sequence = "1" + "0" * 5000
  release_payload = _release_payload()
  release_payload["reader_generation_min"] = previous_sequence
  release_payload["reader_generation_max"] = next_sequence
  release = build_release_manifest_shell(release_payload)
  assert validate_authority_envelope(release) == release
  with pytest.raises(AuthorityContractError, match="inverted"):
    build_release_manifest_shell({
      **release_payload, "reader_generation_min": next_sequence, "reader_generation_max": previous_sequence,
    })
  previous = _rollout_payload(release["payload_sha256"])
  previous["decision_sequence"] = previous_sequence
  current = {**previous, "decision_id": "decision-2", "predecessor_decision_id": previous["decision_id"], "decision_sequence": next_sequence}
  old, new = [build_rollout_decision_shell(payload) for payload in (previous, current)]
  validate_rollout_transition(old, new)
  with pytest.raises(AuthorityContractError, match="monotonic"):
    validate_rollout_transition(old, build_rollout_decision_shell({
      **current, "decision_sequence": previous_sequence,
    }))


def test_historical_four_authorities_have_distinct_domains_and_typed_envelopes() -> None:
  plan = _plan()
  release = build_release_manifest_shell(_release_payload())
  rollout = build_rollout_decision_shell(_rollout_payload(release["payload_sha256"], plan["payload_sha256"]))
  checkpoint = build_state_checkpoint_shell(_checkpoint_payload(plan["payload_sha256"]))
  envelopes = [plan, release, rollout, checkpoint]
  assert len({envelope["domain"] for envelope in envelopes}) == 4
  assert len({envelope["media_type"] for envelope in envelopes}) == 4
  assert set(AUTHORITY_SPECS) == {"resolved_execution_plan", "resolved_composition_plan", "release_manifest", "rollout_decision", "state_checkpoint"}
  for envelope in envelopes:
    assert set(envelope) == AUTHORITY_ENVELOPE_FIELDS
    if envelope == plan:
      assert validate_qualification_envelope(envelope) == envelope
    else:
      assert validate_authority_envelope(envelope) == envelope
  validate_qualification_chain(plan, release, rollout, checkpoint)
  with pytest.raises(AuthorityContractError, match="qualification-only"):
    validate_authority_chain(plan, release, rollout, checkpoint)


def test_authority_chain_rejects_rollout_bound_to_a_different_plan() -> None:
  plan = _plan()
  release = build_release_manifest_shell(_release_payload())
  rollout = build_rollout_decision_shell(_rollout_payload(release["payload_sha256"], "0" * 64))
  checkpoint = build_state_checkpoint_shell(_checkpoint_payload(plan["payload_sha256"]))
  with pytest.raises(AuthorityContractError, match="rollout plan digest"):
    validate_qualification_chain(plan, release, rollout, checkpoint)


def test_current_adapter_binds_source_request_and_does_not_rewrite_legacy_artifact() -> None:
  legacy = _legacy_resolved()
  envelope = _plan()
  assert envelope["payload"]["resolved_plan"] == legacy
  assert envelope["payload"]["source_artifact_schema_version"] == legacy["schema_version"]
  tampered_request = dict(_source_request())
  tampered_request["request_id"] = "other-request"
  assert envelope["payload"]["request_sha256"] != adapt_current_resolved_manifest(
    legacy, source_request=tampered_request, source_requested_manifest=legacy["manifest"], plan_id="plan-1"
  )["payload"]["request_sha256"]
  tampered = dict(legacy)
  tampered["evil"] = True
  with pytest.raises(AuthorityContractError, match="unknown or missing|digest"):
    adapt_current_resolved_manifest(tampered, source_request=_source_request(), source_requested_manifest=legacy["manifest"], plan_id="plan-1")
  with pytest.raises(AuthorityContractError, match="source request"):
    adapt_current_resolved_manifest(legacy, source_request={"evil": True}, source_requested_manifest=legacy["manifest"], plan_id="plan-1")
  with pytest.raises(AuthorityContractError, match="requested manifest"):
    adapt_current_resolved_manifest(legacy, source_request=_source_request(), source_requested_manifest={"evil": True}, plan_id="plan-1")


@pytest.mark.parametrize("kind,field", [
  ("release_manifest", "writer_role"),
  ("rollout_decision", "state"),
  ("state_checkpoint", "world_fragments"),
])
def test_typed_shells_reject_none_unknown_nested_and_unordered_values(kind: str, field: str) -> None:
  release = _release_payload()
  payload = release if kind == "release_manifest" else (
    _rollout_payload("a" * 64) if kind == "rollout_decision" else _checkpoint_payload("a" * 64)
  )
  payload[field] = None
  builder = {
    "release_manifest": build_release_manifest_shell,
    "rollout_decision": build_rollout_decision_shell,
    "state_checkpoint": build_state_checkpoint_shell,
  }[kind]
  with pytest.raises(AuthorityContractError):
    builder(payload)
  if kind == "release_manifest":
    payload = _release_payload()
    payload["package_set"] = [{"name": "z", "sha256": "a" * 64}, {"name": "a", "sha256": "b" * 64}]
    with pytest.raises(AuthorityContractError, match="sorted"):
      builder(payload)


def test_envelope_rejects_wrong_owner_domain_signature_context_and_digest() -> None:
  release = build_release_manifest_shell(_release_payload())
  wrong = dict(release)
  wrong["domain"] = "other.domain"
  with pytest.raises(AuthorityContractError, match="domain/media type"):
    validate_authority_envelope(wrong)
  wrong = dict(release)
  wrong["signatures"] = [{"algorithm": "bogus"}]
  with pytest.raises(AuthorityContractError, match="typed context"):
    validate_authority_envelope(wrong)
  wrong = dict(release)
  wrong["payload_sha256"] = "0" * 64
  with pytest.raises(AuthorityContractError, match="digest"):
    validate_authority_envelope(wrong)



@pytest.mark.parametrize("name", [
  "authority_resolved_composition_plan.v1.json",
  "authority_resolved_composition_plan.generation2.v1.json",
])
def test_legacy_authority_vectors_are_qualification_only(name: str) -> None:
  envelope = json.loads(_fixture(name)["envelope_json"])
  assert validate_qualification_envelope(envelope) == envelope
  with pytest.raises(AuthorityContractError, match="qualification-only"):
    validate_authority_envelope(envelope)
  with pytest.raises(AuthorityContractError, match="qualification-only"):
    validate_authority_payload("resolved_composition_plan", envelope["payload"])


@pytest.mark.parametrize("field,invalid", [
  ("requested_profile", None),
  ("requested_profile", {"profile_id": "missing-version"}),
  ("backend", True),
  ("provider_versions", [None]),
])
def test_current_nested_plan_shape_rejects_wrong_types_before_join(field, invalid) -> None:
  envelope = json.loads(_fixture("default_resolved_execution_plan.v1.json")["authority_envelope_json"])
  envelope["payload"][field] = invalid
  with pytest.raises(AuthorityContractError, match="fields are not exact"):
    validate_authority_envelope(envelope)


def test_manifest_owner_rejections_preserve_production_and_qualification_error_boundaries() -> None:
  from python.runtime_contracts import authority

  assert not hasattr(authority, "validate_resolved_manifest")
  current = json.loads(_fixture("default_resolved_execution_plan.v1.json")["authority_envelope_json"])
  legacy = json.loads(_fixture("authority_resolved_composition_plan.v1.json")["envelope_json"])
  expected = "resolved_plan has unknown or missing fields"
  del current["payload"]["resolved_manifest"]["provider_construction_order"]
  del legacy["payload"]["resolved_plan"]["provider_construction_order"]
  with pytest.raises(AuthorityContractError) as production_rejection:
    validate_authority_envelope(current)
  assert str(production_rejection.value) == f"resolved_manifest rejected: {expected}"
  with pytest.raises(AuthorityContractError) as legacy_rejection:
    validate_qualification_envelope(legacy)
  assert str(legacy_rejection.value) == expected
  with pytest.raises(AuthorityContractError) as adapter_rejection:
    adapt_current_resolved_manifest(
      legacy["payload"]["resolved_plan"],
      source_request=_source_request(),
      source_requested_manifest=_legacy_resolved()["manifest"],
      plan_id="plan-1",
    )
  assert str(adapter_rejection.value) == expected


def test_illegal_envelope_and_payload_kind_types_fail_closed() -> None:
  with pytest.raises(AuthorityContractError, match="envelope must be an object"):
    validate_authority_envelope(None)
  envelope = build_release_manifest_shell(_release_payload())
  envelope["payload"]["authority_kind"] = []
  with pytest.raises(AuthorityContractError, match="unknown kind"):
    validate_authority_envelope(envelope)



def test_current_closed_plan_uses_production_chain_and_rejects_owner_swaps() -> None:
  plan = json.loads(_fixture("default_resolved_execution_plan.v1.json")["authority_envelope_json"])
  release = build_release_manifest_shell(_release_payload())
  rollout = build_rollout_decision_shell(_rollout_payload(release["payload_sha256"], plan["payload_sha256"]))
  checkpoint = build_state_checkpoint_shell(_checkpoint_payload(plan["payload_sha256"]))
  validate_authority_chain(plan, release, rollout, checkpoint)
  with pytest.raises(AuthorityContractError, match="owner kind mismatch"):
    validate_authority_chain(plan, rollout, release, checkpoint)
