"""Common structural helpers must not erase a contract's own constraints."""

from __future__ import annotations

import pytest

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
