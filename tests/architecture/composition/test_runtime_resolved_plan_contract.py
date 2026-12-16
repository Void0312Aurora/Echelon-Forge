from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from python.runtime_contracts import authority
from python.simulation.composition import manifest, plan


ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests" / "architecture" / "composition" / "fixtures"


def _read(name: str) -> dict:
  return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _inputs() -> tuple[dict, ...]:
  return tuple(_read(name) for name in (
    "default_runtime_composition_request.v1.json",
    "default_admitted_catalog_lock.v1.json",
    "default_runtime_profile_projection.v1.json",
    "default_backend_provider_request.v1.json",
    "default_compatibility_manifest.requested.json",
    "default_compatibility_manifest.resolved.json",
  ))


@pytest.mark.static_check
def test_closed_plan_fixture_is_owner_derived_and_schema_valid() -> None:
  value = _read("default_resolved_execution_plan.v1.json")
  expected = plan.build_closed_plan(*_inputs())
  assert value == expected
  schema_dir = ROOT / "src/runtime/contracts/composition"
  assert (schema_dir / "resolved_execution_plan.v1.schema.json").read_bytes() == manifest.pretty_json_text(plan.plan_schema()).encode("utf-8")
  assert (schema_dir / "runtime_backend_provider_request.v1.schema.json").read_bytes() == manifest.pretty_json_text(plan.backend_request_schema()).encode("utf-8")
  assert (FIXTURES / "default_resolved_execution_plan.v1.json").read_bytes() == manifest.canonical_json_bytes(expected)
  jsonschema.Draft202012Validator(plan.plan_schema()).validate(value)
  plan.validate_closed_plan(value, *_inputs())
  assert value["authority_payload_bytes"]["authority_kind"] == "resolved_execution_plan"
  assert set(value["input_bindings"]) == {
    "request_sha256", "catalog_lock_sha256", "profile_projection_sha256",
    "backend_request_sha256", "requested_manifest_sha256", "resolved_manifest_sha256",
  }
  assert (schema_dir / "resolved_execution_plan.v1.generated.h").read_text(encoding="utf-8") == plan.generated_header(value)


@pytest.mark.parametrize("path", [
  "/input_bindings/catalog_lock_sha256",
  "/input_bindings/profile_projection_sha256",
  "/input_bindings/backend_request_sha256",
  "/owner_join/backend_provider_id",
])
def test_closed_plan_rejects_any_owner_join_mutation(path: str) -> None:
  value = copy.deepcopy(_read("default_resolved_execution_plan.v1.json"))
  parts = path.strip("/").split("/")
  target = value
  for part in parts[:-1]:
    target = target[part]
  target[parts[-1]] = "0" * 64 if path.endswith("sha256") else "attacker.provider"
  with pytest.raises(plan.ClosedPlanError):
    plan.validate_closed_plan(value, *_inputs())


def test_closed_plan_rejects_stale_projection_even_when_legacy_manifest_is_unchanged() -> None:
  value = copy.deepcopy(_read("default_resolved_execution_plan.v1.json"))
  projection_value = copy.deepcopy(_inputs()[2])
  projection_value["compatibility_claims"] = ["attacker.claim"]
  with pytest.raises(plan.ClosedPlanError, match="profile projection validation"):
    plan.validate_closed_plan(value, _inputs()[0], _inputs()[1], projection_value, *_inputs()[3:])


def test_closed_plan_does_not_admit_hidden_default_or_backend_substitution() -> None:
  backend = copy.deepcopy(_inputs()[3])
  backend["provider_id"] = "builtin.attacker"
  with pytest.raises(plan.ClosedPlanError, match="backend request"):
    plan.build_closed_plan(*_inputs()[:3], backend, *_inputs()[4:])


def test_closed_plan_binds_backend_implementation_to_admitted_catalog_entry() -> None:
  backend = copy.deepcopy(_inputs()[3])
  backend["provider_implementation_version"] = "9.9.9"
  with pytest.raises(plan.ClosedPlanError, match="admitted catalog backend entry"):
    plan.build_closed_plan(*_inputs()[:3], backend, *_inputs()[4:])

@pytest.mark.parametrize(("key", "value"), [
  ("schema_version", "bad"),
  ("provider_id", ""),
  ("provider_id", 2),
  ("backend_profile_id", "non-ASCII-β"),
  ("provider_implementation_version", "1"),
  ("provider_implementation_version", None),
  ("required_capabilities", []),
  ("required_capabilities", [False]),
  ("required_capabilities", ["x", "x"]),
  ("required_capabilities", [""]),
  ("required_capabilities", {"cap": 1}),
  ("extra", "unsupported"),
])
def test_backend_stdlib_admission_rejects_schema_negatives(key, value) -> None:
  backend = copy.deepcopy(_inputs()[3])
  backend[key] = value
  assert not jsonschema.Draft202012Validator(plan.backend_request_schema()).is_valid(backend)
  with pytest.raises(plan.ClosedPlanError, match="backend request rejected"):
    plan.build_closed_plan(*_inputs()[:3], backend, *_inputs()[4:])


def test_backend_stdlib_admission_rejects_missing_field() -> None:
  backend = copy.deepcopy(_inputs()[3])
  del backend["provider_id"]
  with pytest.raises(plan.ClosedPlanError, match="backend request rejected"):
    plan.build_closed_plan(*_inputs()[:3], backend, *_inputs()[4:])


@pytest.mark.parametrize("reference", [False, True])
@pytest.mark.parametrize(("field", "mutation"), [
  ("provider_construction_order", "unknown"),
  ("provider_construction_order", "empty"),
  ("provider_construction_order", "reverse"),
  ("system_registration_order", "unknown"),
  ("system_registration_order", "reverse"),
  ("system_registration_order", "empty"),
])
def test_closed_plan_and_authority_reject_fully_resealed_false_dependency_order(reference, field, mutation) -> None:
  fixture = (
    ROOT / "tests/fixtures/mechanisms/mechanism_reference_execution_plan.v1.json"
    if reference else FIXTURES / "default_resolved_execution_plan.v1.json"
  )
  closed = json.loads(fixture.read_bytes())
  inputs = closed["owner_inputs"]
  resolved = inputs["resolved_manifest"]
  if mutation == "unknown":
    resolved[field][0] = "attacker.not_declared"
  elif mutation == "empty":
    resolved[field] = []
  else:
    resolved[field].reverse()
  resolved["resolved_manifest_sha256"] = manifest.canonical_sha256({
    key: value for key, value in resolved.items() if key != "resolved_manifest_sha256"
  })

  # Recompute the detached v2 authority, not merely its outer digest.
  envelope = json.loads(closed["authority_envelope_json"])
  envelope["payload"]["resolved_manifest"] = resolved
  envelope["payload"]["resolved_manifest_sha256"] = resolved["resolved_manifest_sha256"]
  envelope["payload_sha256"] = authority.authority_digest_sha256(
    envelope["domain"], envelope["media_type"], authority.canonical_json_bytes(envelope["payload"]),
  )
  with pytest.raises(authority.AuthorityContractError, match="owner-derived order"):
    authority.validate_authority_envelope(envelope)
  with pytest.raises(plan.ClosedPlanError):
    plan.build_closed_plan(
      inputs["request"], inputs["catalog_lock"], inputs["profile_projection"],
      inputs["backend_request"], inputs["requested_manifest"], resolved,
    )

  # Re-seal every affected v1 wrapper field as well. The checker must not
  # treat a consistent detached/outer hash chain as an owner resolution.
  closed["authority_envelope_json"] = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
  closed["authority_payload_bytes"] = envelope["payload"]
  closed["input_bindings"]["resolved_manifest_sha256"] = resolved["resolved_manifest_sha256"]
  body = {key: value for key, value in closed.items() if key not in {"canonical_json", "plan_sha256"}}
  closed["canonical_json"] = manifest.canonical_json_bytes(body).decode()
  closed["plan_sha256"] = manifest.canonical_sha256(body)
  with pytest.raises(plan.ClosedPlanError):
    plan.validate_closed_plan(
      closed, inputs["request"], inputs["catalog_lock"], inputs["profile_projection"],
      inputs["backend_request"], inputs["requested_manifest"], resolved,
    )


@pytest.mark.parametrize("mutation", ["backend_capability", "provider_version", "missing_provider", "extra_provider", "provider_order"])
def test_authority_rejects_resealed_backend_and_provider_metadata(mutation) -> None:
  envelope = json.loads(_read("default_resolved_execution_plan.v1.json")["authority_envelope_json"])
  payload = envelope["payload"]
  if mutation == "backend_capability":
    payload["backend"]["required_capabilities"] = ["attacker.capability"]
  elif mutation == "provider_version":
    payload["provider_versions"][0]["implementation_version"] = "9.0.0"
  elif mutation == "missing_provider":
    payload["provider_versions"].pop()
  elif mutation == "extra_provider":
    payload["provider_versions"].append({"provider_id": "attacker.extra", "implementation_version": "1.0.0"})
  else:
    payload["provider_versions"].reverse()
  envelope["payload_sha256"] = authority.authority_digest_sha256(
    envelope["domain"], envelope["media_type"], authority.canonical_json_bytes(payload),
  )
  with pytest.raises(authority.AuthorityContractError, match="binding mismatch|provider versions"):
    authority.validate_authority_envelope(envelope)


def test_closed_plan_embeds_canonical_lock_after_admitting_set_permutations() -> None:
  request, lock, projected, backend, requested, resolved = _inputs()
  expected = plan.build_closed_plan(request, lock, projected, backend, requested, resolved)
  lock["entries"].reverse()
  for row in lock["entries"]:
    row["capabilities"].reverse()
  assert plan.build_closed_plan(request, lock, projected, backend, requested, resolved) == expected


@pytest.mark.parametrize("arguments", [
  {"plan_id": ""},
  {"plan_id": "p" * 129},
  {"writer_generation": 1},
  {"writer_generation": "01"},
  {"reader_generation_min": "-1"},
  {"reader_generation_min": "9007199254740993", "reader_generation_max": "9007199254740992"},
])
def test_closed_plan_producer_rejects_invalid_identifier_and_generation_window(arguments: dict) -> None:
  with pytest.raises(authority.AuthorityContractError):
    plan.build_closed_plan(*_inputs(), **arguments)


def test_closed_plan_keeps_large_canonical_decimal_generations_in_both_owner_layers() -> None:
  generations = {"writer_generation": "9007199254740993", "reader_generation_min": "9007199254740993", "reader_generation_max": "9007199254740994"}
  result = plan.build_closed_plan(*_inputs(), **generations)
  envelope = json.loads(result["authority_envelope_json"])
  for field, value in generations.items():
    assert result[field] == result["authority_payload_bytes"][field] == envelope["payload"][field] == value
  plan.validate_closed_plan(result, *_inputs())
