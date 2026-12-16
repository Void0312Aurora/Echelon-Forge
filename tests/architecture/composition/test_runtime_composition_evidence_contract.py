from __future__ import annotations

import pytest

from copy import deepcopy
import json
from pathlib import Path

import jsonschema

from python.simulation.composition import evidence, manifest


REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES = REPO_ROOT / "tests/architecture/composition/fixtures"
SCHEMA_DIR = REPO_ROOT / "src/runtime/contracts/composition"
REGISTRY_PATH = REPO_ROOT / "src/core/engine/system_contribution_registry_rows.inc"


def _registry_source() -> str:
  return REGISTRY_PATH.read_text(encoding="utf-8")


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


def _inputs() -> tuple[dict, ...]:
  return tuple(
    _read(name)
    for name in (
      "default_runtime_composition_request.v1.json",
      "default_admitted_catalog_lock.v1.json",
      "default_runtime_profile_projection.v1.json",
      "default_backend_provider_request.v1.json",
      "default_compatibility_manifest.resolved.json",
    )
  )


@pytest.mark.static_check
def test_default_evidence_fixture_schema_and_generated_header_are_fresh() -> None:
  actual = _read("default_runtime_composition_evidence.v1.json")
  expected = evidence.build_evidence(*_inputs(), registry_source=_registry_source())
  assert actual == expected
  assert evidence.validate_evidence(actual, *_inputs(), registry_source=_registry_source()) == []
  schema = evidence.evidence_schema()
  jsonschema.Draft202012Validator(schema).validate(actual)
  assert (SCHEMA_DIR / "runtime_composition_evidence.v1.schema.json").read_bytes() == manifest.pretty_json_text(schema).encode("utf-8")
  assert (FIXTURES / "default_runtime_composition_evidence.v1.json").read_bytes() == manifest.pretty_json_text(expected).encode("utf-8")
  assert (FIXTURES / "invalid_runtime_composition_evidence_matrix.v1.json").read_bytes() == manifest.pretty_json_text(evidence.invalid_matrix()).encode("utf-8")
  assert (SCHEMA_DIR / "runtime_composition_evidence.v1.generated.h").read_text(encoding="utf-8") == evidence.generated_header(
    expected
  )


def test_executable_graph_hash_joins_owner_registry_94_plus_3_plus_37() -> None:
  resolved = _inputs()[-1]
  payload = evidence.graph_payload(resolved, registry_source=_registry_source())
  assert len(payload["component_contributions"]) == 94
  assert len(payload["kernel_system_contributions"]) == 3
  assert len(payload["resolved_system_contributions"]) == 37
  assert [row["contribution_id"] for row in payload["kernel_system_contributions"]] == [
    "builtin.kernel.system.rwr_reset",
    "builtin.kernel.system.esm_reset",
    "builtin.kernel.system.maws_update",
  ]
  assert evidence.executable_graph_sha256(resolved, registry_source=_registry_source()) == _read(
    "default_runtime_composition_evidence.v1.json"
  )["executable_graph_sha256"]


def test_provider_input_permutation_does_not_change_evidence_identity() -> None:
  request, lock, projection, backend, resolved = _inputs()
  candidate = deepcopy(resolved)
  candidate["manifest"]["providers"].reverse()
  assert evidence.build_evidence(request, lock, projection, backend, candidate, registry_source=_registry_source()) == evidence.build_evidence(
    request, lock, projection, backend, resolved, registry_source=_registry_source()
  )


def test_invalid_evidence_matrix_rejects_every_identity_surface() -> None:
  actual = _read("default_runtime_composition_evidence.v1.json")
  matrix = _read("invalid_runtime_composition_evidence_matrix.v1.json")
  schema_validator = jsonschema.Draft202012Validator(evidence.evidence_schema())
  for case in matrix["cases"]:
    candidate = deepcopy(actual)
    _set_pointer(candidate, case["path"], case["value"])
    issues = evidence.validate_evidence(candidate, *_inputs(), registry_source=_registry_source())
    assert any(issue.code == case["code"] for issue in issues), (case, issues)
    if case["id"] in {"duplicate-scope", "non-ascii-instance", "generation-overflow"}:
      assert list(schema_validator.iter_errors(candidate))


def test_validator_rejects_malformed_world_and_scope_types_without_throwing() -> None:
  actual = _read("default_runtime_composition_evidence.v1.json")

  invalid_world = deepcopy(actual)
  invalid_world["world_instances"][0]["world_index"] = []
  issues = evidence.validate_evidence(invalid_world, *_inputs(), registry_source=_registry_source())
  assert any(issue.code == "evidence.invalid_world_instances" for issue in issues)

  invalid_scope = deepcopy(actual)
  invalid_scope["world_instances"][0]["scope_generations"][0]["scope"] = []
  issues = evidence.validate_evidence(invalid_scope, *_inputs(), registry_source=_registry_source())
  assert any(issue.code == "evidence.invalid_scope_generation" for issue in issues)

  overflow_generation = deepcopy(actual)
  overflow_generation["world_instances"][0]["scope_generations"][0]["generation"] = (
    evidence.MAX_INT64 + 1
  )
  issues = evidence.validate_evidence(overflow_generation, *_inputs(), registry_source=_registry_source())
  assert any(issue.code == "evidence.invalid_scope_generation" for issue in issues)


def test_self_hashed_non_ascii_instance_is_rejected_consistently() -> None:
  candidate = evidence.build_evidence(*_inputs(), registry_source=_registry_source())
  candidate["world_instances"][0]["scope_generations"][0]["instance_id"] = (
    "composition:1/world:0/applicatión"
  )
  candidate = evidence._normalize(candidate)
  candidate["canonical_json"] = manifest.canonical_json_bytes(
    evidence._payload(candidate)
  ).decode("utf-8")
  candidate["evidence_sha256"] = manifest.canonical_sha256(
    evidence._payload(candidate)
  )

  issues = evidence.validate_evidence(candidate, *_inputs(), registry_source=_registry_source())
  assert any(issue.code == "evidence.non_ascii_string" for issue in issues)
  assert list(jsonschema.Draft202012Validator(evidence.evidence_schema()).iter_errors(candidate))
