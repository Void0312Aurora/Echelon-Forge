from __future__ import annotations

import pytest

from copy import deepcopy
import json
from pathlib import Path

from python.simulation.composition import manifest, profile


REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES = REPO_ROOT / "tests/architecture/composition/fixtures"
SCHEMA = REPO_ROOT / "src/runtime/contracts/composition/runtime_profile_projection.v1.schema.json"


def _read(name: str) -> dict:
  return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _set_pointer(value: object, pointer: str, replacement: object) -> None:
  parts = pointer.strip("/").split("/")
  parent = value
  for part in parts[:-1]:
    parent = parent[int(part)] if isinstance(parent, list) else parent[part]
  if isinstance(parent, list):
    parent[int(parts[-1])] = replacement
  else:
    parent[parts[-1]] = replacement


def _inputs() -> tuple[dict, dict, dict, dict]:
  return (
    _read("default_runtime_composition_request.v1.json"),
    _read("default_admitted_catalog_lock.v1.json"),
    _read("default_compatibility_manifest.requested.json"),
    _read("default_compatibility_manifest.resolved.json"),
  )


@pytest.mark.static_check
def test_default_profile_projection_fixture_is_owner_derived_and_fresh() -> None:
  request, lock, requested, resolved = _inputs()
  expected = profile.build_profile_projection(request, lock, requested, resolved)
  actual = _read("default_runtime_profile_projection.v1.json")
  assert actual == expected
  assert (FIXTURES / "default_runtime_profile_projection.v1.json").read_bytes() == manifest.pretty_json_text(expected).encode("utf-8")
  assert (FIXTURES / "invalid_profile_projection_matrix.v1.json").read_bytes() == manifest.pretty_json_text(profile.invalid_matrix()).encode("utf-8")
  assert profile.validate_profile_projection(actual, request, lock, requested, resolved) == []
  assert actual["required_capabilities"] == ["deterministic.step", "runtime.world_batch.cpu"]
  assert SCHEMA.read_text(encoding="utf-8") == manifest.pretty_json_text(profile.profile_schema())


def test_profile_projection_identity_is_catalog_permutation_stable() -> None:
  request, lock, requested, resolved = _inputs()
  expected = profile.build_profile_projection(request, lock, requested, resolved)
  permuted_lock = deepcopy(lock)
  permuted_lock["entries"].reverse()
  for entry in permuted_lock["entries"]:
    entry["capabilities"].reverse()
  assert profile.validate_profile_projection(expected, request, permuted_lock, requested, resolved) == []
  assert profile.build_profile_projection(request, permuted_lock, requested, resolved) == expected


def test_profile_name_is_only_an_alias_for_capabilities_and_policies() -> None:
  request, lock, requested, resolved = _inputs()
  candidate = deepcopy(request)
  candidate["requested_profile"]["profile_id"] = "builtin.air_compatibility"
  assert any(
    issue.code == "profile.unadmitted"
    for issue in profile.validate_profile_projection(
      _read("default_runtime_profile_projection.v1.json"), candidate, lock, requested, resolved
    )
  )

  candidate = deepcopy(request)
  candidate["required_capabilities"] = ["domain.air"]
  assert any(
    issue.code == "profile.capability_policy_mismatch"
    for issue in profile.validate_profile_projection(
      _read("default_runtime_profile_projection.v1.json"), candidate, lock, requested, resolved
    )
  )


def test_profile_projection_rejects_catalog_or_execution_graph_forgery() -> None:
  request, lock, requested, resolved = _inputs()
  actual = _read("default_runtime_profile_projection.v1.json")
  matrix = _read("invalid_profile_projection_matrix.v1.json")
  for case in matrix["cases"]:
    candidate = deepcopy(actual)
    _set_pointer(candidate, case["path"], case["value"])
    issues = profile.validate_profile_projection(candidate, request, lock, requested, resolved)
    assert any(issue.code == case["code"] for issue in issues), (case, issues)


def test_resolved_manifest_pin_and_system_rows_are_bound_to_actual_owner_inputs() -> None:
  request, lock, requested, resolved = _inputs()
  changed = deepcopy(resolved)
  changed["requested_manifest_sha256"] = "0" * 64
  with pytest.raises(profile.ContractError, match="profile.manifest_mismatch") as error:
    profile.build_profile_projection(request, lock, requested, changed)
  assert "kernel.binding.content_mismatch" in error.value.issues[0].detail

  changed = deepcopy(resolved)
  changed["system_registration_order"][0] = "attacker.unadmitted_system"
  with pytest.raises(profile.ContractError, match="profile.manifest_mismatch") as error:
    profile.build_profile_projection(request, lock, requested, changed)
  assert "kernel.binding.missing_reference" in error.value.issues[0].detail

  changed = deepcopy(resolved)
  changed["system_registration_order"].reverse()
  changed["resolved_manifest_sha256"] = manifest.canonical_sha256({
    key: value for key, value in changed.items() if key != "resolved_manifest_sha256"
  })
  # A self-consistent digest of an ordered array is not proof that the
  # submitted array is the actual dependency order selected by its owner.
  with pytest.raises(profile.ContractError, match="profile.manifest_mismatch") as error:
    profile.build_profile_projection(request, lock, requested, changed)
  assert "system_registration_order does not match the owner-derived order" in error.value.issues[0].detail


@pytest.mark.parametrize(("field", "replacement"), [
  ("schema_version", "bogus"),
  ("resolver_contract_version", "bogus"),
  ("provider_construction_order", []),
  ("provider_construction_order", ["attacker.provider"]),
  ("requested_manifest_sha256", "0" * 64),
])
def test_direct_profile_rejects_resealed_invalid_resolver_artifacts(field, replacement) -> None:
  request, lock, requested, resolved = _inputs()
  resolved[field] = replacement
  resolved["resolved_manifest_sha256"] = manifest.canonical_sha256({
    key: value for key, value in resolved.items() if key != "resolved_manifest_sha256"
  })
  with pytest.raises(profile.ContractError, match="profile.manifest_mismatch"):
    profile.build_profile_projection(request, lock, requested, resolved)
  projected = _read("default_runtime_profile_projection.v1.json")
  assert any(issue.code == "profile.manifest_mismatch" for issue in profile.validate_profile_projection(
    projected, request, lock, requested, resolved,
  ))


def test_direct_profile_rejects_stale_resolver_digest_and_resealed_contract_version_mismatch() -> None:
  from python.simulation.composition import projection

  request, lock, requested, resolved = _inputs()
  stale = deepcopy(resolved)
  stale["resolved_manifest_sha256"] = "0" * 64
  with pytest.raises(profile.ContractError, match="profile.manifest_mismatch"):
    profile.build_profile_projection(request, lock, requested, stale)

  request["contract_versions"]["content"] = "2.0.0"
  lock = projection.build_catalog_lock(request, lock["entries"])
  with pytest.raises(profile.ContractError, match="profile.manifest_mismatch") as error:
    profile.build_profile_projection(request, lock, requested, resolved)
  assert "contract versions differ" in error.value.issues[0].detail


def test_profile_alias_exact_version_and_manifest_owner_join() -> None:
  request, lock, requested, resolved = _inputs()
  changed = deepcopy(request)
  changed["requested_profile"]["profile_version"] = "2.0.0"
  with pytest.raises(profile.ContractError, match="profile.unadmitted"):
    profile.build_profile_projection(changed, lock, requested, resolved)

  supplied = deepcopy(requested)
  supplied["requested_profile"]["profile_id"] = "builtin.mechanism_reference.v1"
  changed = manifest.resolve_manifest(supplied)
  with pytest.raises(profile.ContractError, match="profile.manifest_mismatch"):
    profile.build_profile_projection(request, lock, supplied, changed)


def test_required_category_cardinality_remains_profile_owner_policy() -> None:
  from python.simulation.composition import projection

  request, lock, requested, resolved = _inputs()
  other = deepcopy(lock["entries"][0])
  other["descriptor_id"] = "builtin.alternative_descriptor"
  lock["entries"].append(other)
  lock = projection.normalize_lock(lock)
  lock_payload = {key: value for key, value in lock.items() if key not in {"canonical_json", "lock_sha256"}}
  lock["canonical_json"] = manifest.canonical_json_bytes(lock_payload).decode("utf-8")
  lock["lock_sha256"] = manifest.canonical_sha256(lock_payload)
  # General catalog admission allows distinct descriptors in the same owner
  # category. This named profile requires one exact entry in each category.
  assert projection.validate_catalog_lock(lock, request=request) == []
  with pytest.raises(profile.ContractError, match="profile.category_admission"):
    profile.build_profile_projection(request, lock, requested, resolved)


def test_reference_profile_uses_same_compiler_without_default_alias_substitution() -> None:
  path = REPO_ROOT / "tests/fixtures/mechanisms/mechanism_reference_execution_plan.v1.json"
  closed = json.loads(path.read_bytes())
  owner_inputs = closed["owner_inputs"]
  request = owner_inputs["request"]
  lock = owner_inputs["catalog_lock"]
  requested = owner_inputs["requested_manifest"]
  resolved = closed["authority_payload_bytes"]["resolved_manifest"]
  actual = profile.build_profile_projection(request, lock, requested, resolved)
  assert actual == owner_inputs["profile_projection"]
  assert actual["requested_profile"]["profile_id"] == "builtin.mechanism_reference.v1"
  assert actual["projection_sha256"] != _read("default_runtime_profile_projection.v1.json")["projection_sha256"]
