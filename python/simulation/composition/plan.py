"""Closed resolved execution-plan contract.

The legacy resolved manifest remains an input-only compatibility artifact.  A
closed plan records every owner-derived join needed to admit execution so a
consumer cannot silently select a different request, catalog lock, profile
projection, backend request, or manifest.  This module is intentionally a
pure contract/compiler helper; durable storage and production cutover are handled
by the runtime artifact ledger and activation owners.
"""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Any, Mapping

from echelon_forge_sdk.composition.declarations import Declaration, DeclarationIndex, DeclarationKey
from echelon_forge_sdk.composition.references import ExplicitReference, RequiredSlots, bind_references
from python.runtime_contracts import authority
from python.simulation.composition.contract_shapes import duplicate_ordinals, inspect_closed_object, string_schema, string_array_schema
from python.simulation.composition import projection
from python.simulation.composition import profile
from python.simulation.composition import manifest as composition
from python.simulation.composition._header_emission import cpp_raw_string_chunks


SCHEMA_VERSION = "echelon_forge.resolved_execution_plan.v1"
CONTRACT_VERSION = "1.0.0"
CANONICALIZATION = composition.CANONICALIZATION_ID
HASH_ALGORITHM = "sha256"
class ClosedPlanError(ValueError):
  """Raised when a closed plan cannot be admitted."""


def _payload(value: Mapping[str, Any]) -> dict[str, Any]:
  return {key: item for key, item in value.items() if key not in {"canonical_json", "plan_sha256"}}


def _canonical_bytes(value: Mapping[str, Any]) -> bytes:
  return composition.canonical_json_bytes(dict(value))


def _digest(value: Mapping[str, Any]) -> str:
  return composition.canonical_sha256(dict(value))


BACKEND_SCHEMA_VERSION = "echelon_forge.runtime_backend_provider_request.v1"


def backend_request_schema() -> dict[str, Any]:
  """Describe the same v1 backend admission surface, without filesystem I/O."""
  return {
    "$id": BACKEND_SCHEMA_VERSION,
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "additionalProperties": False,
    "properties": {
      "backend_profile_id": string_schema(),
      "provider_id": string_schema(),
      "provider_implementation_version": string_schema(composition.VERSION_RE.pattern),
      "required_capabilities": string_array_schema(min_items=1),
      "schema_version": {"const": BACKEND_SCHEMA_VERSION},
    },
    "required": [
      "schema_version", "backend_profile_id", "provider_id",
      "provider_implementation_version", "required_capabilities",
    ],
    "title": "Echelon Forge Runtime Backend Provider Request v1",
    "type": "object",
  }


def _validate_backend_request(value: Mapping[str, Any]) -> None:
  """Admit only the v1 shape and scalar constraints, then join owner identities."""
  required = set(backend_request_schema()["required"])
  if not inspect_closed_object(value, required).exact:
    raise ClosedPlanError("backend request rejected: fields are not exact")
  if value["schema_version"] != BACKEND_SCHEMA_VERSION:
    raise ClosedPlanError("backend request rejected: schema version is not admitted")

  def is_ascii_string(item: Any) -> bool:
    return isinstance(item, str) and bool(item) and item.isascii()

  for key in ("provider_id", "backend_profile_id"):
    if not is_ascii_string(value[key]):
      raise ClosedPlanError(f"backend request rejected: {key} must be a non-empty ASCII string")
  version = value["provider_implementation_version"]
  # JSON Schema pattern uses search semantics: retain even its trailing-newline
  # edge. The admitted catalog/provider join below also validates this value.
  if not isinstance(version, str) or not composition.VERSION_RE.search(version):
    raise ClosedPlanError("backend request rejected: invalid provider implementation version")
  capabilities = value["required_capabilities"]
  if (
    not isinstance(capabilities, list) or not capabilities
    or not all(is_ascii_string(item) for item in capabilities)
    or duplicate_ordinals(capabilities)
  ):
    raise ClosedPlanError("backend request rejected: capabilities must be a non-empty unique ASCII string array")


def backend_provider_request(lock: Mapping[str, Any], resolved: Mapping[str, Any]) -> dict[str, Any]:
  """Derive a candidate backend request for the six-input owner join."""
  backend = resolved["manifest"]["backend_request"]
  entries = [row for row in lock["entries"] if row["category"] == "backend"]
  if len(entries) != 1:
    raise ClosedPlanError("resolved plan requires exactly one admitted backend entry")
  return {
    "schema_version": BACKEND_SCHEMA_VERSION,
    "backend_profile_id": backend["backend_profile_id"],
    "provider_id": backend["provider_id"],
    "provider_implementation_version": entries[0]["implementation_version"],
    "required_capabilities": sorted(backend["required_capabilities"]),
  }


def _bind_backend_owner(
  lock: dict[str, Any], resolved_manifest: dict[str, Any], backend_request: dict[str, Any],
) -> dict[str, Any]:
  """Use exact metadata bindings for both backend owner declarations.

  The lock and manifest have already passed their independent domain
  validators; the binding does not confer either admission or a new provider.
  """
  entries = [entry for entry in lock["entries"] if entry["category"] == "backend"]
  if len(entries) != 1:
    raise ClosedPlanError("catalog lock must contain exactly one admitted backend entry")
  entry = entries[0]
  manifest = resolved_manifest["manifest"]
  providers = manifest["providers"]
  consumer = DeclarationKey("runtime.closed_plan.input", "backend_request")
  index = DeclarationIndex()
  index.register(Declaration(consumer, "backend_request", "runtime.closed_plan"))
  index.register(Declaration(
    DeclarationKey("runtime.catalog.backend", entry["descriptor_id"], entry["implementation_version"]),
    "catalog_backend", entry["owner_id"],
  ))
  for ordinal, row in enumerate(providers):
    index.register(Declaration(
      DeclarationKey("runtime.manifest.provider", row["provider_id"], row["implementation_version"]),
      "manifest_provider", row["plugin_id"], ordinal,
    ))
  backend_id = backend_request["provider_id"]
  version = backend_request["provider_implementation_version"]
  report = bind_references(
    index.snapshot(),
    (
      ExplicitReference(consumer, "catalog_backend", DeclarationKey("runtime.catalog.backend", backend_id, version), "catalog_backend"),
      ExplicitReference(consumer, "manifest_backend", DeclarationKey("runtime.manifest.provider", backend_id, version), "manifest_provider"),
    ),
    (RequiredSlots(consumer, ("catalog_backend", "manifest_backend")),),
  )
  if entry["trust_decision"] != "admitted" or any(issue.slot == "catalog_backend" for issue in report.issues):
    raise ClosedPlanError("backend request is not bound to the admitted catalog backend entry")
  if not report.valid:
    raise ClosedPlanError("backend request implementation version does not match resolved provider")
  backend = manifest["backend_request"]
  if (
    backend["provider_id"] != backend_id
    or backend["backend_profile_id"] != backend_request["backend_profile_id"]
    or backend["required_capabilities"] != backend_request["required_capabilities"]
  ):
    raise ClosedPlanError("backend request does not match resolved manifest owner input")
  return entry


def validate_plan_inputs(
  request: Mapping[str, Any],
  lock: Mapping[str, Any],
  projection_value: Mapping[str, Any],
  backend_request: Mapping[str, Any],
  requested_manifest: Mapping[str, Any],
  resolved_manifest: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
  """Admit the six owner inputs once for plan and static evidence assembly."""
  inputs = (request, lock, projection_value, backend_request, requested_manifest, resolved_manifest)
  if not all(isinstance(value, Mapping) for value in inputs):
    raise ClosedPlanError("closed plan owner inputs must be objects")
  request_value, lock_value, projection_value, backend_value, requested_value, resolved_value = (
    deepcopy(dict(value)) for value in inputs
  )
  _validate_backend_request(backend_value)
  # This is the owning four-input join: it verifies request, catalog seals,
  # alias policy, requested manifest, exact resolver output and projection.
  projection_issues = profile.validate_profile_projection(
    projection_value, request_value, lock_value, requested_value, resolved_value
  )
  if projection_issues:
    raise ClosedPlanError(
      "profile projection validation failed: "
      + "; ".join(f"{issue.code}@{issue.path}" for issue in projection_issues)
    )
  if resolved_value["manifest"] != requested_value:
    raise ClosedPlanError("requested and resolved manifest payloads differ")

  # The request and lock identities are defined over normalized sets. Embed
  # those exact pinned payloads rather than accepting an internally valid
  # permutation and handing native admission a different byte representation.
  request_value = projection.normalize_request(request_value)
  lock_value = projection.normalize_lock(lock_value)
  backend_entry = _bind_backend_owner(lock_value, resolved_value, backend_value)
  return request_value, lock_value, projection_value, backend_value, requested_value, resolved_value, backend_entry


def build_closed_plan(
  request: Mapping[str, Any],
  lock: Mapping[str, Any],
  projection_value: Mapping[str, Any],
  backend_request: Mapping[str, Any],
  requested_manifest: Mapping[str, Any],
  resolved_manifest: Mapping[str, Any],
  *,
  plan_id: str = "plan-default-closed",
  writer_generation: str = "1",
  reader_generation_min: str = "1",
  reader_generation_max: str = "1",
) -> dict[str, Any]:
  request_value, lock_value, projection_value, backend_value, requested_value, resolved_value, backend_entry = validate_plan_inputs(
    request, lock, projection_value, backend_request, requested_manifest, resolved_manifest
  )
  bindings = {
    "request_sha256": projection.request_identity(request_value),
    "catalog_lock_sha256": lock_value["lock_sha256"],
    "profile_projection_sha256": projection_value["projection_sha256"],
    "backend_request_sha256": _digest(backend_value),
    "requested_manifest_sha256": _digest(requested_value),
    "resolved_manifest_sha256": resolved_value["resolved_manifest_sha256"],
  }
  owner_join = {
    "composition_id": resolved_value["manifest"]["composition_id"],
    "requested_profile": deepcopy(resolved_value["manifest"]["requested_profile"]),
    "backend_provider_id": backend_value["provider_id"],
    "backend_profile_id": backend_value["backend_profile_id"],
    "backend_implementation_version": backend_value["provider_implementation_version"],
    "catalog_backend_owner_id": backend_entry["owner_id"],
    "catalog_backend_implementation_id": backend_entry["implementation_id"],
    "catalog_backend_provenance": deepcopy(backend_entry["provenance"]),
    "catalog_backend_capabilities": sorted(backend_entry["capabilities"]),
    "resolver_contract_version": resolved_value["resolver_contract_version"],
  }
  authority_payload = {
    "authority_kind": "resolved_execution_plan",
    "schema_version": "echelon_forge.resolved_execution_plan.v1",
    "contract_version": "echelon_forge.resolved_execution_plan_contract.v1",
    "writer_role": "plan_compiler",
    "plan_id": plan_id,
    "writer_generation": writer_generation,
    "reader_generation_min": reader_generation_min,
    "reader_generation_max": reader_generation_max,
    "request_sha256": bindings["request_sha256"],
    "catalog_lock_sha256": bindings["catalog_lock_sha256"],
    "profile_projection_sha256": bindings["profile_projection_sha256"],
    "backend_request_sha256": bindings["backend_request_sha256"],
    "requested_manifest_sha256": bindings["requested_manifest_sha256"],
    "resolved_manifest_sha256": bindings["resolved_manifest_sha256"],
    "composition_id": owner_join["composition_id"],
    "requested_profile": owner_join["requested_profile"],
    "backend": {
      "provider_id": owner_join["backend_provider_id"],
      "profile_id": owner_join["backend_profile_id"],
      "implementation_version": owner_join["backend_implementation_version"],
      "required_capabilities": backend_value["required_capabilities"],
    },
    "provider_versions": [
      {"provider_id": row["provider_id"], "implementation_version": row["implementation_version"]}
      for row in resolved_value["manifest"]["providers"]
    ],
    "resolved_manifest": resolved_value,
  }
  plan_authority = authority.build_resolved_execution_plan_authority(authority_payload)
  body: dict[str, Any] = {
    "schema_version": SCHEMA_VERSION,
    "plan_contract_version": CONTRACT_VERSION,
    "plan_id": plan_id,
    "writer_role": "plan_compiler",
    "writer_generation": writer_generation,
    "reader_generation_min": reader_generation_min,
    "reader_generation_max": reader_generation_max,
    "authority_envelope_json": json.dumps(plan_authority, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
    "authority_payload_bytes": plan_authority["payload"],
    "owner_inputs": {
      "request": request_value,
      "catalog_lock": lock_value,
      "profile_projection": projection_value,
      "backend_request": backend_value,
      "requested_manifest": requested_value,
      "resolved_manifest": resolved_value,
    },
    "input_bindings": bindings,
    "owner_join": owner_join,
    "canonicalization": CANONICALIZATION,
    "hash_algorithm": HASH_ALGORITHM,
  }
  normalized = json.loads(_canonical_bytes(body))
  normalized["canonical_json"] = _canonical_bytes(normalized).decode("utf-8")
  normalized["plan_sha256"] = _digest(_payload(normalized))
  return normalized


def validate_closed_plan(
  value: Mapping[str, Any],
  request: Mapping[str, Any],
  lock: Mapping[str, Any],
  projection_value: Mapping[str, Any],
  backend_request: Mapping[str, Any],
  requested_manifest: Mapping[str, Any],
  resolved_manifest: Mapping[str, Any],
) -> None:
  expected = build_closed_plan(
    request, lock, projection_value, backend_request, requested_manifest, resolved_manifest,
    plan_id=str(value.get("plan_id", "")),
    writer_generation=str(value.get("writer_generation", "")),
    reader_generation_min=str(value.get("reader_generation_min", "")),
    reader_generation_max=str(value.get("reader_generation_max", "")),
  )
  if dict(value) != expected:
    raise ClosedPlanError("closed plan is stale, tampered, or joined to a different owner input")
  if value.get("canonical_json") != _canonical_bytes(_payload(value)).decode("utf-8"):
    raise ClosedPlanError("closed plan canonical_json is not the canonical payload")
  if value.get("plan_sha256") != _digest(_payload(value)):
    raise ClosedPlanError("closed plan digest does not seal the canonical payload")


def plan_schema() -> dict[str, Any]:
  sha = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
  string = {"type": "string", "minLength": 1, "pattern": "^[\\u0000-\\u007F]*$"}
  bindings = {
    "type": "object", "additionalProperties": False,
    "properties": {key: sha for key in ("request_sha256", "catalog_lock_sha256", "profile_projection_sha256", "backend_request_sha256", "requested_manifest_sha256", "resolved_manifest_sha256")},
    "required": ["request_sha256", "catalog_lock_sha256", "profile_projection_sha256", "backend_request_sha256", "requested_manifest_sha256", "resolved_manifest_sha256"],
  }
  owner_join = {
    "type": "object", "additionalProperties": False,
    "properties": {
      "composition_id": string,
      "requested_profile": {"type": "object", "additionalProperties": False, "properties": {"profile_id": string, "profile_version": string}, "required": ["profile_id", "profile_version"]},
      "backend_provider_id": string,
      "backend_profile_id": string,
      "backend_implementation_version": string,
      "catalog_backend_owner_id": string,
      "catalog_backend_implementation_id": string,
      "catalog_backend_provenance": {
        "type": "object", "additionalProperties": False,
        "properties": {"artifact_identity": string, "artifact_kind": string, "artifact_sha256": {"type": ["string", "null"], "pattern": "^[0-9a-f]{64}$"}},
        "required": ["artifact_identity", "artifact_kind", "artifact_sha256"],
      },
      "catalog_backend_capabilities": {"type": "array", "items": string, "minItems": 1, "uniqueItems": True},
      "resolver_contract_version": string,
    },
    "required": ["composition_id", "requested_profile", "backend_provider_id", "backend_profile_id", "backend_implementation_version", "catalog_backend_owner_id", "catalog_backend_implementation_id", "catalog_backend_provenance", "catalog_backend_capabilities", "resolver_contract_version"],
  }
  owner_inputs = {
    "type": "object", "additionalProperties": False,
    "properties": {key: {"type": "object"} for key in ("request", "catalog_lock", "profile_projection", "backend_request", "requested_manifest", "resolved_manifest")},
    "required": ["request", "catalog_lock", "profile_projection", "backend_request", "requested_manifest", "resolved_manifest"],
  }
  return {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": SCHEMA_VERSION,
    "type": "object",
    "additionalProperties": False,
    "properties": {
      "schema_version": {"const": SCHEMA_VERSION},
      "plan_contract_version": {"const": CONTRACT_VERSION},
      "plan_id": string,
      "writer_role": {"const": "plan_compiler"},
      "writer_generation": {"pattern": "^(?:0|[1-9][0-9]*)$", "type": "string"},
      "reader_generation_min": {"pattern": "^(?:0|[1-9][0-9]*)$", "type": "string"},
      "reader_generation_max": {"pattern": "^(?:0|[1-9][0-9]*)$", "type": "string"},
      "authority_envelope_json": string,
      "authority_payload_bytes": {"type": "object"},
      "owner_inputs": owner_inputs,
      "input_bindings": bindings,
      "owner_join": owner_join,
      "canonicalization": {"const": CANONICALIZATION},
      "hash_algorithm": {"const": HASH_ALGORITHM},
      "canonical_json": string,
      "plan_sha256": sha,
    },
    "required": ["schema_version", "plan_contract_version", "plan_id", "writer_role", "writer_generation", "reader_generation_min", "reader_generation_max", "authority_envelope_json", "authority_payload_bytes", "owner_inputs", "input_bindings", "owner_join", "canonicalization", "hash_algorithm", "canonical_json", "plan_sha256"],
  }


def generated_header(value: Mapping[str, Any]) -> str:
  encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
  literals = "\n".join(cpp_raw_string_chunks(encoded, chunk_size=16000, delimiter="EFPLAN"))
  return (
    "#pragma once\n\n"
    "#include <string_view>\n\n"
    "namespace runtime::contracts::generated {\n"
    "// clang-format off\n"
    "inline const std::string_view kDefaultResolvedExecutionPlanJson =\n"
    + literals
    + ";\n"
    "// clang-format on\n"
    "} // namespace runtime::contracts::generated\n"
  )
