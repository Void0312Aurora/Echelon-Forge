from __future__ import annotations

import pytest

import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator, RefResolver

from python.runtime_contracts.authority import validate_authority_envelope
from python.runtime_contracts.authority_identity import (
  AuthorityContractError,
  authority_digest_sha256,
  canonical_json_bytes,
)
from python.runtime_contracts.authority_qualification import validate_qualification_envelope
from python.runtime_contracts.authority_specifications import (
  AUTHORITY_SPECS,
  authority_envelope_schema,
  authority_payloads_schema,
)


ROOT = Path(__file__).resolve().parents[3]
SCHEMA = ROOT / "src" / "runtime" / "contracts" / "authority" / "authority_payloads.v1.schema.json"
VECTOR = ROOT / "tests" / "architecture" / "composition" / "fixtures" / "authority_cross_language_vector.v1.json"
VECTOR_NAMES = (
  "authority_resolved_composition_plan.v1.json",
  "authority_resolved_composition_plan.generation2.v1.json",
  "authority_cross_language_vector.v1.json",
  "authority_rollout_decision.v1.json",
  "authority_state_checkpoint.v1.json",
)


@pytest.mark.static_check
def test_authority_schema_selector_and_python_required_fields_are_one_surface() -> None:
  schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
  assert schema == authority_payloads_schema()
  assert json.loads((SCHEMA.parent / "authority_envelope.v1.schema.json").read_text(encoding="utf-8")) == authority_envelope_schema()
  assert len(schema["oneOf"]) == 5
  for kind, spec in AUTHORITY_SPECS.items():
    definition = schema["$defs"][kind]
    assert set(definition["required"]) == set(spec.required_fields)
    assert definition["additionalProperties"] is False


@pytest.mark.static_check
def test_authority_declarations_generate_both_schemas_and_native_metadata_exactly() -> None:
  from tools.maintenance.generate_runtime_authority_contracts import generated_artifacts

  for path, expected in generated_artifacts().items():
    assert (ROOT / path).read_bytes() == expected


def test_authority_field_declarations_are_immutable_and_schema_exports_detached() -> None:
  from python.runtime_contracts.authority_specifications import AuthoritySpec

  properties = {"field": {"type": "array", "items": {"type": "string"}}}
  spec = AuthoritySpec("kind", "domain", "media", "writer", properties)
  properties["field"]["items"]["type"] = "number"
  properties["hidden"] = {}
  assert spec.required_fields == frozenset({"field"})
  assert spec.properties["field"]["items"]["type"] == "string"
  with pytest.raises(TypeError):
    spec.properties["field"]["items"]["type"] = "number"
  exported = spec.payload_schema()
  exported["properties"]["field"]["items"]["type"] = "boolean"
  assert spec.payload_schema()["properties"]["field"]["items"]["type"] == "string"


def _validate_fixture_envelope(name, envelope):
  if name.startswith("authority_resolved_composition_plan."):
    return validate_qualification_envelope(envelope)
  return validate_authority_envelope(envelope)


def test_all_checked_in_authority_vectors_are_exact_schema_and_digest_inputs() -> None:
  for name in VECTOR_NAMES:
    vector = json.loads((VECTOR.parent / name).read_text(encoding="utf-8"))
    payload_bytes = vector["canonical_payload_bytes"].encode("utf-8")
    assert canonical_json_bytes(json.loads(vector["canonical_payload_bytes"])) == payload_bytes
    assert authority_digest_sha256(vector["domain"], vector["media_type"], payload_bytes) == vector["payload_sha256"]
    assert _validate_fixture_envelope(name, json.loads(vector["envelope_json"]))["payload_sha256"] == vector["payload_sha256"]


@pytest.mark.static_check
def test_authority_vectors_are_fresh_from_the_canonical_generator() -> None:
  from tools.maintenance.generate_runtime_authority_vectors import (
    VECTOR_INVENTORY_FIXTURE,
    build_vector_inventory,
    build_vectors,
  )

  vectors = build_vectors()
  for name, expected in vectors.items():
    assert json.loads((VECTOR.parent / name).read_text(encoding="utf-8")) == expected
  assert json.loads(VECTOR_INVENTORY_FIXTURE.read_text(encoding="utf-8")) == build_vector_inventory(vectors)


def test_envelope_schema_executes_against_vector_and_rejects_unknown_payload() -> None:
  envelope_schema = json.loads((SCHEMA.parent / "authority_envelope.v1.schema.json").read_text(encoding="utf-8"))
  payload_schema = json.loads((SCHEMA.parent / "authority_payloads.v1.schema.json").read_text(encoding="utf-8"))
  payload_uri = "https://echelon-forge.local/contracts/authority/authority_payloads.v1.schema.json"
  resolver = RefResolver(base_uri=f"{SCHEMA.parent.as_uri()}/", referrer=envelope_schema, store={payload_uri: payload_schema})
  validator = Draft202012Validator(envelope_schema, resolver=resolver)
  vector = json.loads(VECTOR.read_text(encoding="utf-8"))
  validator.validate(json.loads(vector["envelope_json"]))
  invalid = json.loads(vector["envelope_json"])
  invalid["payload"]["hidden_default"] = True
  assert list(validator.iter_errors(invalid))


def _envelope(name: str) -> dict:
  value = json.loads(_envelope_path(name).read_text(encoding="utf-8"))
  return json.loads(value["envelope_json"] if "envelope_json" in value else value["authority_envelope_json"])


def _envelope_path(name: str) -> Path:
  if name == "mechanism_reference_execution_plan.v1.json":
    return ROOT / "tests/fixtures/mechanisms" / name
  return VECTOR.parent / name


@pytest.fixture(scope="module")
def validator() -> Draft202012Validator:
  envelope = authority_envelope_schema()
  # Local-only store: external-looking $id values never initiate HTTP requests.
  store = {}
  for path in (SCHEMA.parent.parent).rglob("*.schema.json"):
    value = json.loads(path.read_text(encoding="utf-8"))
    store[path.as_uri()] = value
    store["https://echelon-forge.local/contracts/" + path.relative_to(SCHEMA.parent.parent).as_posix()] = value
    if "$id" in value:
      store[value["$id"]] = value
  def local_only(uri):
    raise AssertionError("schema ref missing from local store: " + uri)

  resolver = RefResolver(base_uri=SCHEMA.parent.as_uri() + "/", referrer=envelope, store=store,
                         handlers={"http": local_only, "https": local_only})
  return Draft202012Validator(envelope, resolver=resolver)


ALL_ENVELOPES = (
  *VECTOR_NAMES,
  "default_resolved_execution_plan.v1.json",
  "mechanism_reference_execution_plan.v1.json",
)


@pytest.mark.parametrize("name", ALL_ENVELOPES)
def test_every_retained_kind_and_actual_execution_plan_passes_the_schema_and_owner(name, validator) -> None:
  envelope = _envelope(name)
  validator.validate(envelope)
  normalized = _validate_fixture_envelope(name, envelope)
  assert normalized == envelope
  value = json.loads(_envelope_path(name).read_text(encoding="utf-8"))
  if "canonical_payload_bytes" in value:
    expected = value["canonical_payload_bytes"].encode("utf-8")
  else:
    assert value["authority_payload_bytes"] == envelope["payload"]
    expected = canonical_json_bytes(value["authority_payload_bytes"])
  assert canonical_json_bytes(envelope["payload"]) == expected


@pytest.mark.parametrize("name", ALL_ENVELOPES)
@pytest.mark.parametrize("mutation", ["domain", "media", "unknown-kind", "writer", "missing", "extra", "version"])
def test_all_kinds_fail_closed_for_cross_owner_and_field_mutations(name, mutation, validator) -> None:
  envelope = copy.deepcopy(_envelope(name))
  if mutation == "domain":
    envelope["domain"] = "unknown.owner"
  elif mutation == "media":
    envelope["media_type"] = "application/unknown"
  elif mutation == "unknown-kind":
    envelope["payload"]["authority_kind"] = "hidden_authority"
  elif mutation == "writer":
    envelope["payload"]["writer_role"] = "runtime_host" if envelope["payload"]["writer_role"] != "runtime_host" else "plan_compiler"
  elif mutation == "missing":
    del envelope["payload"]["writer_generation"]
  elif mutation == "extra":
    envelope["payload"]["hidden_default"] = True
  else:
    envelope["payload"]["schema_version"] = "echelon_forge.unknown.v9"
  assert list(validator.iter_errors(envelope))
  with pytest.raises(AuthorityContractError):
    _validate_fixture_envelope(name, envelope)


@pytest.mark.parametrize("name", ALL_ENVELOPES)
def test_hash_and_nested_values_require_owner_validation_not_merely_schema_shape(name, validator) -> None:
  envelope = copy.deepcopy(_envelope(name))
  envelope["payload_sha256"] = "0" * 64
  validator.validate(envelope)  # Shape cannot prove digest binding.
  with pytest.raises(AuthorityContractError, match="detached authority digest mismatch"):
    _validate_fixture_envelope(name, envelope)
  envelope = copy.deepcopy(_envelope(name))
  envelope["signatures"] = [{"algorithm": "x", "key_id": "x", "signature": "x", "signer_context": "x", "extra": True}]
  assert list(validator.iter_errors(envelope))
  with pytest.raises(AuthorityContractError):
    _validate_fixture_envelope(name, envelope)
