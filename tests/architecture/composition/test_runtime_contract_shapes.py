"""Common structural helpers must not erase a contract's own constraints."""

from __future__ import annotations

from types import MappingProxyType

import pytest

from python.runtime_contracts.contract_scalars import is_exact_object
from python.simulation.composition import contract_shapes, evidence, manifest, profile, projection


@pytest.mark.static_check
def test_issue_emission_keeps_order_and_independent_admission_error_types() -> None:
  issues: list[contract_shapes.ValidationIssue] = []
  contract_shapes.append_issue(issues, "z.code", "$.z", "second")
  contract_shapes.append_issue(issues, "a.code", "$.a", "first")
  expected = tuple(reversed(issues))
  errors = (manifest.ContractError, projection.ContractError, profile.ContractError, evidence.ContractError)
  assert len(set(errors)) == len(errors)
  for error_type in errors:
    error = error_type(issues)
    assert error.issues == expected
    assert str(error) == "a.code@$.a; z.code@$.z"
    assert error.issues[0].to_dict() == {"code": "a.code", "path": "$.a", "detail": "first"}


@pytest.mark.static_check
def test_shared_schema_builders_preserve_owner_constraint_distinctions() -> None:
  backend_request = manifest.manifest_schema()["properties"]["backend_request"]["properties"]
  assert backend_request["required_capabilities"]["minItems"] == 0
  request = projection.request_schema()["properties"]
  assert "minItems" not in request["required_capabilities"]
  profile_fields = profile.profile_schema()["properties"]
  assert "minLength" not in profile_fields["projection_version"]
  assert "minLength" not in profile_fields["projection_sha256"]
  assert profile_fields["projection_id"]["minLength"] == 1
  backend = evidence.evidence_schema()["properties"]["backend"]["properties"]
  assert backend["admitted_capabilities"]["minItems"] == 1


@pytest.mark.static_check
def test_closed_object_reports_field_facts_without_value_admission() -> None:
  fields = {"a", "b"}
  value = {"a": object(), "extra": []}
  shape = contract_shapes.inspect_closed_object(value, fields)
  assert shape.is_object and not shape.has_required_fields and not shape.exact
  assert shape.missing == frozenset({"b"})
  assert shape.unexpected == frozenset({"extra"})
  value["b"] = 0
  fields.clear()
  assert shape.missing == frozenset({"b"})
  assert shape.unexpected == frozenset({"extra"})
  assert is_exact_object({"a": object()}, {"a"})
  assert not is_exact_object({"a": 0, 7: 0}, {"a"})


@pytest.mark.static_check
@pytest.mark.parametrize("value", [None, [], [("a", 1)], MappingProxyType({"a": 1})])
def test_closed_object_does_not_coerce_non_dict(value: object) -> None:
  shape = contract_shapes.inspect_closed_object(value, {"a"})
  assert not shape.is_object and not shape.has_required_fields and not shape.exact
  assert not shape.missing and not shape.unexpected
  assert not is_exact_object(value, {"a"})


@pytest.mark.static_check
def test_manifest_required_fields_keeps_legacy_diagnostics_and_continuation() -> None:
  issues: list[contract_shapes.ValidationIssue] = []
  assert not manifest._required_fields(issues, {"z": 1, "c": 2}, "$.value", {"b", "a"})
  assert issues == [
    contract_shapes.ValidationIssue("composition.missing_field", "$.value.a", "field is required"),
    contract_shapes.ValidationIssue("composition.missing_field", "$.value.b", "field is required"),
    contract_shapes.ValidationIssue("composition.unexpected_field", "$.value.c", "field is not allowed"),
    contract_shapes.ValidationIssue("composition.unexpected_field", "$.value.z", "field is not allowed"),
  ]
  issues.clear()
  assert manifest._required_fields(issues, {"a": 1, "z": 2}, "$.value", {"a"})
  assert not is_exact_object({"a": 1, "z": 2}, {"a"})
  assert issues == [contract_shapes.ValidationIssue("composition.unexpected_field", "$.value.z", "field is not allowed")]
