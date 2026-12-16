"""Explicit, non-production qualification of retained legacy Authority vectors.

The retired adapter and validation branches exist only to verify historical
persisted fixture obligations. Maintained Runtime authority APIs never import
this module or admit a legacy resolved_composition_plan.
"""

from __future__ import annotations

import hashlib
from typing import Any, Mapping

from python.runtime_contracts.authority_identity import AuthorityContractError
from python.runtime_contracts.authority import (
  _make_authority_envelope,
  _require_sha256,
  _require_string,
  _validate_authority_chain,
  _validate_authority_envelope,
  _validate_payload_fields,
  validate_authority_payload,
)
from python.simulation.composition import manifest as _manifest_owner
from python.simulation.composition.manifest import (
  RESOLVED_SCHEMA_VERSION,
  canonical_sha256 as manifest_canonical_sha256,
)
from python.simulation.composition.projection import validate_request


def _require_resolved_manifest(value: Any) -> None:
  """Translate the manifest owner's rejection at the legacy qualification boundary."""
  try:
    _manifest_owner.validate_resolved_manifest(value)
  except _manifest_owner.ResolvedManifestError as exc:
    raise AuthorityContractError(str(exc)) from exc


def validate_qualification_payload(kind: str, payload: Mapping[str, Any]) -> dict[str, Any]:
  if kind != "resolved_composition_plan":
    return validate_authority_payload(kind, payload)
  normalized = _validate_payload_fields(kind, payload)
  _require_string(normalized["adapter_role"], "adapter_role")
  if normalized["adapter_role"] != "legacy_resolved_manifest_reader":
    raise AuthorityContractError("resolved plan adapter_role is not the one-way legacy reader")
  _require_string(normalized["plan_id"], "plan_id", identifier=True)
  _require_sha256(normalized["request_sha256"], "request_sha256")
  _require_sha256(normalized["source_artifact_sha256"], "source_artifact_sha256")
  _require_sha256(normalized["source_requested_manifest_sha256"], "source_requested_manifest_sha256")
  _require_sha256(normalized["source_request_manifest_binding_sha256"], "source_request_manifest_binding_sha256")
  if normalized["source_artifact_schema_version"] != RESOLVED_SCHEMA_VERSION:
    raise AuthorityContractError("source artifact schema version mismatch")
  _require_resolved_manifest(normalized["resolved_plan"])
  if normalized["source_requested_manifest_sha256"] != normalized["resolved_plan"]["requested_manifest_sha256"]:
    raise AuthorityContractError("source requested-manifest digest mismatch")
  expected_binding = hashlib.sha256(
    (normalized["request_sha256"] + "\0" + normalized["source_requested_manifest_sha256"]).encode("ascii")
  ).hexdigest()
  if normalized["source_request_manifest_binding_sha256"] != expected_binding:
    raise AuthorityContractError("source request/manifest provenance binding mismatch")
  if manifest_canonical_sha256(normalized["resolved_plan"]) != normalized["source_artifact_sha256"]:
    raise AuthorityContractError("source artifact digest mismatch")
  return normalized


def validate_qualification_envelope(envelope: Mapping[str, Any]) -> dict[str, Any]:
  return _validate_authority_envelope(envelope, validate_qualification_payload)


def _build_qualification_envelope(kind: str, payload: Mapping[str, Any]) -> dict[str, Any]:
  normalized = validate_qualification_payload(kind, payload)
  return validate_qualification_envelope(_make_authority_envelope(kind, normalized))


def adapt_current_resolved_manifest(
  resolved_manifest: Mapping[str, Any],
  *,
  source_request: Mapping[str, Any],
  source_requested_manifest: Mapping[str, Any],
  plan_id: str,
  writer_generation: str = "1",
  reader_generation_min: str = "1",
  reader_generation_max: str = "1",
) -> dict[str, Any]:
  """Read one current artifact and bind it to the exact source request."""

  if (not isinstance(resolved_manifest, Mapping) or not isinstance(source_request, Mapping) or
      not isinstance(source_requested_manifest, Mapping)):
    raise AuthorityContractError("resolved artifact, source request, and requested manifest must be objects")
  request_issues = validate_request(dict(source_request))
  if request_issues:
    raise AuthorityContractError("source request is not a valid admitted request")
  candidate = dict(resolved_manifest)
  _require_resolved_manifest(candidate)
  requested_manifest_digest = manifest_canonical_sha256(dict(source_requested_manifest))
  if requested_manifest_digest != candidate["requested_manifest_sha256"]:
    raise AuthorityContractError("source requested manifest does not match resolved artifact")
  return _build_qualification_envelope("resolved_composition_plan", {
    "authority_kind": "resolved_composition_plan",
    "schema_version": "echelon_forge.resolved_composition_plan.v1",
    "contract_version": "echelon_forge.resolved_composition_plan_contract.v1",
    "writer_role": "plan_compiler",
    "adapter_role": "legacy_resolved_manifest_reader",
    "plan_id": plan_id,
    "request_sha256": manifest_canonical_sha256(dict(source_request)),
    "writer_generation": writer_generation,
    "reader_generation_min": reader_generation_min,
    "reader_generation_max": reader_generation_max,
    "source_artifact_sha256": manifest_canonical_sha256(candidate),
    "source_artifact_schema_version": RESOLVED_SCHEMA_VERSION,
    "source_requested_manifest_sha256": requested_manifest_digest,
    "source_request_manifest_binding_sha256": hashlib.sha256(
      (manifest_canonical_sha256(dict(source_request)) + "\0" + requested_manifest_digest).encode("ascii")
    ).hexdigest(),
    "resolved_plan": candidate,
  })


def validate_qualification_chain(plan: Mapping[str, Any], release: Mapping[str, Any], rollout: Mapping[str, Any], checkpoint: Mapping[str, Any]) -> None:
  _validate_authority_chain(*(validate_qualification_envelope(value) for value in (plan, release, rollout, checkpoint)))
