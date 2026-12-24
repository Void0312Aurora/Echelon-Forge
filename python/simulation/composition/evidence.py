"""Runtime composition evidence and strict comparison contract.

The static identity bundle is derived from already accepted request, lock,
profile-projection, resolved-manifest, backend-provider, and native executable
graph owners. Runtime producers add observed scope generations before sealing
the final evidence identity.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from echelon_forge_sdk.composition.declarations import Declaration, DeclarationError, DeclarationIndex, DeclarationKey
from echelon_forge_sdk.composition.references import ExplicitReference, RequiredSlots, bind_references
from python.simulation.composition import manifest as low_level
from python.simulation.composition.plan import ClosedPlanError, validate_plan_inputs
from python.simulation.composition.contract_shapes import (
  ContractIssuesError,
  ValidationIssue,
  iter_value_locations,
  inspect_closed_object,
  object_schema,
  string_array_schema,
  string_schema,
)
from python.simulation.composition.registry_metadata import RegistryCensusError, RegistryMetadata, parse_registry_metadata


SCHEMA_VERSION = "echelon_forge.runtime_composition_evidence.v1"
CONTRACT_VERSION = "1.0.0"
CANONICALIZATION = "echelon_forge.sorted_utf8_json.v1"
HASH_ALGORITHM = "sha256"
HOST_MODE = "native_cpp"
BINDING_VERSION = "native.v1"
SCOPE_NAMES = ("application", "backend", "batch", "world", "episode")
MAX_INT64 = (1 << 63) - 1

class ContractError(ContractIssuesError):
  """Raised when independently admitted evidence does not match its owners."""


def _normalize(value: dict[str, Any]) -> dict[str, Any]:
  normalized = low_level.normalize_value(deepcopy(value), "$")
  normalized["provider_versions"] = sorted(
    normalized["provider_versions"],
    key=lambda row: (row["provider_id"].encode(), row["implementation_version"].encode()),
  )
  normalized["backend"]["admitted_capabilities"] = sorted(
    normalized["backend"]["admitted_capabilities"], key=lambda value: value.encode()
  )
  for world in normalized["world_instances"]:
    world["scope_generations"] = sorted(
      world["scope_generations"],
      key=lambda row: (row["scope"].encode(), row["instance_id"].encode(), row["generation"]),
    )
  normalized["world_instances"] = sorted(
    normalized["world_instances"], key=lambda row: row["world_index"]
  )
  return normalized


def _payload(value: dict[str, Any]) -> dict[str, Any]:
  return {
    key: item
    for key, item in value.items()
    if key not in {"canonical_json", "evidence_sha256"}
  }


def _non_ascii_issues(value: Any, path: str = "$") -> list[ValidationIssue]:
  issues: list[ValidationIssue] = []
  try:
    for location in iter_value_locations(value, path):
      if not location.is_key and isinstance(location.value, str) and not location.value.isascii():
        issues.append(ValidationIssue("evidence.non_ascii_string", location.path, "v1 evidence strings must be ASCII"))
  except RecursionError:
    issues.append(ValidationIssue("evidence.invalid_shape", path, "evidence contains a recursive or excessively nested value"))
  return issues


def _registry_metadata(registry_source: str) -> RegistryMetadata:
  try:
    return parse_registry_metadata(registry_source)
  except RegistryCensusError as error:
    raise ContractError([ValidationIssue("evidence.registry_drift", "$", str(error))]) from error


def _bind_registry_rows(
  declared: list[dict[str, Any]], selected: list[dict[str, Any]],
  *, kind: str, id_field: str, owner_fields: tuple[str, ...],
) -> None:
  """Join exactly one manifest row per implemented registration identity.

  The shared binder owns reference resolution and exact slot coverage; the
  selected/native rows stay in separate owner collections. Runtime owns the
  comparison of factory IDs, registration IDs and execution domains.
  """
  path = f"$.{kind}_contributions"
  consumer = DeclarationKey("runtime.evidence.selection", kind)
  index = DeclarationIndex()
  index.register(Declaration(consumer, "manifest_selection", path))
  namespace = f"runtime.engine.registration.{kind}"
  try:
    for ordinal, row in enumerate(declared):
      index.register(Declaration(
        DeclarationKey(namespace, row[id_field]), kind, "engine.registry", ordinal,
      ))
  except DeclarationError as error:
    raise ContractError([ValidationIssue("evidence.registry_drift", path, str(error))]) from error
  refs = tuple(
    ExplicitReference(consumer, row[id_field], DeclarationKey(namespace, row[id_field]), kind)
    for row in selected
  )
  report = bind_references(index.snapshot(), refs, (
    RequiredSlots(consumer, tuple(row[id_field] for row in declared)),
  ))
  if not report.valid:
    raise ContractError([ValidationIssue(
      "evidence.registry_manifest_mismatch", path,
      f"owner registry and resolved manifest differ: {report.issues[0].diagnostic.code}",
    )])
  for binding in report.bindings.references:
    registered = declared[binding.target.payload_index]
    manifest = selected[binding.source_ordinal]
    if any(registered[field] != manifest[field] for field in owner_fields):
      raise ContractError([ValidationIssue(
        "evidence.registry_manifest_mismatch", path,
        "owner registry registration metadata differs from selected contributions",
      )])


def graph_payload_from_metadata(
  resolved: dict[str, Any], metadata: RegistryMetadata, *, include_reference: bool = False,
) -> dict[str, Any]:
  """Assemble a checked graph from engine metadata for a selected owner profile.

  The sole bounded reference generator explicitly selects its additional rows;
  the default producer never selects them, even through its profile alias.
  The result is static identity material, not observed runtime topology.
  """
  component_rows = metadata.default_components
  system_rows = metadata.default_systems
  if include_reference:
    component_rows += metadata.reference_components
    system_rows += metadata.reference_systems
  components = [row._asdict() for row in component_rows]
  kernel_systems = [row._asdict() for row in metadata.kernel_systems]
  systems = [row._asdict() for row in system_rows]
  selected = resolved["manifest"]
  _bind_registry_rows(
    components, selected["component_contributions"], kind="component",
    id_field="component_id", owner_fields=("registration_id",),
  )
  _bind_registry_rows(
    systems, selected["system_contributions"], kind="system",
    id_field="contribution_id", owner_fields=("registration_factory_id", "domain"),
  )
  if [row.contribution_id for row in sorted(system_rows, key=lambda row: row.stage_order)] != resolved["system_registration_order"]:
    raise ContractError([
      ValidationIssue("evidence.registry_manifest_mismatch", "$.system_registration_order", "owner registry and resolved order differ")
    ])
  return {
    "graph_contract_version": "echelon_forge.executable_system_graph.v1",
    "stage_contract_version": selected["contract_versions"]["stage"],
    "component_contributions": components,
    "kernel_system_contributions": kernel_systems,
    "resolved_system_contributions": systems,
  }


def graph_payload(resolved: dict[str, Any], *, registry_source: str) -> dict[str, Any]:
  return graph_payload_from_metadata(resolved, _registry_metadata(registry_source))


def executable_graph_sha256(resolved: dict[str, Any], *, registry_source: str) -> str:
  return low_level.canonical_sha256(graph_payload(resolved, registry_source=registry_source))


def build_evidence(
  request: dict[str, Any],
  lock: dict[str, Any],
  projection: dict[str, Any],
  backend_request: dict[str, Any],
  resolved: dict[str, Any],
  *,
  registry_source: str,
  world_instances: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
  # A static evidence artifact is a derived observation fixture, not an
  # alternative admission path. Normalize only a validated manifest's set
  # fields (the evidence contract accepts provider permutations), then require
  # the actual resolved owner artifact and every upstream identity/owner join.
  try:
    supplied_manifest = resolved["manifest"]
    if low_level.validate_manifest(supplied_manifest):
      raise ClosedPlanError("resolved evidence manifest is invalid")
    resolved = {**resolved, "manifest": low_level.normalize_manifest(supplied_manifest)}
    request, lock, projection, backend_request, manifest, resolved, _ = validate_plan_inputs(
      request, lock, projection, backend_request, resolved["manifest"], resolved,
    )
  except (ClosedPlanError, KeyError, TypeError) as error:
    raise ContractError([ValidationIssue("evidence.invalid_shape", "$", f"owner inputs rejected: {error}")]) from error
  providers = sorted(
    (
      {
        "provider_id": row["provider_id"],
        "implementation_version": row["implementation_version"],
      }
      for row in manifest["providers"]
    ),
    key=lambda row: row["provider_id"].encode(),
  )
  value = {
    "schema_version": SCHEMA_VERSION,
    "evidence_contract_version": CONTRACT_VERSION,
    "composition_id": manifest["composition_id"],
    "requested_profile_id": manifest["requested_profile"]["profile_id"],
    "requested_profile_version": manifest["requested_profile"]["profile_version"],
    "runtime_request_sha256": lock["request_sha256"],
    "requested_manifest_sha256": resolved["requested_manifest_sha256"],
    "resolved_manifest_sha256": resolved["resolved_manifest_sha256"],
    "catalog_lock_sha256": lock["lock_sha256"],
    "profile_projection_sha256": projection["projection_sha256"],
    "resolver_contract_version": resolved["resolver_contract_version"],
    "provider_versions": providers,
    "backend": {
      "provider_id": backend_request["provider_id"],
      "implementation_version": backend_request["provider_implementation_version"],
      "backend_profile_id": backend_request["backend_profile_id"],
      "admitted_capabilities": backend_request["required_capabilities"],
    },
    "executable_graph_sha256": executable_graph_sha256(resolved, registry_source=registry_source),
    "stage_contract_version": manifest["contract_versions"]["stage"],
    "host_mode": HOST_MODE,
    "binding_version": BINDING_VERSION,
    "world_instances": world_instances
    if world_instances is not None
    else [
      {
        "world_index": 0,
        "scope_generations": [
          {"scope": scope, "instance_id": f"composition:1/world:0/{scope}", "generation": 1}
          for scope in SCOPE_NAMES
        ],
      }
    ],
    "canonicalization": CANONICALIZATION,
    "hash_algorithm": HASH_ALGORITHM,
  }
  value = _normalize(value)
  value["canonical_json"] = low_level.canonical_json_bytes(_payload(value)).decode("utf-8")
  value["evidence_sha256"] = low_level.canonical_sha256(_payload(value))
  return value


def validate_evidence(
  value: dict[str, Any],
  request: dict[str, Any],
  lock: dict[str, Any],
  projection: dict[str, Any],
  backend_request: dict[str, Any],
  resolved: dict[str, Any],
  *,
  registry_source: str,
) -> list[ValidationIssue]:
  issues: list[ValidationIssue] = []
  required = set(evidence_schema()["required"])
  if not inspect_closed_object(value, required).exact:
    return [ValidationIssue("evidence.invalid_shape", "$", "fields do not match v1")]

  issues.extend(_non_ascii_issues(value))

  worlds = value.get("world_instances")
  if not isinstance(worlds, list) or not worlds:
    return [ValidationIssue("evidence.invalid_world_instances", "$.world_instances", "non-empty array required")]
  seen_worlds: set[int] = set()
  worlds_safe_for_normalization = True
  for world_index, world in enumerate(worlds):
    if not inspect_closed_object(world, {"world_index", "scope_generations"}).exact:
      issues.append(ValidationIssue("evidence.invalid_world_instances", f"$.world_instances[{world_index}]", "invalid world row"))
      worlds_safe_for_normalization = False
      continue
    index_value = world.get("world_index")
    valid_world_index = (
      not isinstance(index_value, bool)
      and isinstance(index_value, int)
      and 0 <= index_value <= MAX_INT64
    )
    if not valid_world_index or index_value in seen_worlds:
      issues.append(ValidationIssue("evidence.invalid_world_instances", f"$.world_instances[{world_index}].world_index", "invalid or duplicate world index"))
      worlds_safe_for_normalization = False
    if valid_world_index:
      seen_worlds.add(index_value)
    scopes = world.get("scope_generations")
    if not isinstance(scopes, list) or len(scopes) != 5:
      issues.append(ValidationIssue("evidence.invalid_scope_generation", f"$.world_instances[{world_index}].scope_generations", "all five scopes are required"))
      worlds_safe_for_normalization = False
      continue
    seen_scopes: set[str] = set()
    seen_instance_ids: set[str] = set()
    for scope_index, row in enumerate(scopes):
      path = f"$.world_instances[{world_index}].scope_generations[{scope_index}]"
      if not inspect_closed_object(row, {"scope", "instance_id", "generation"}).exact:
        issues.append(ValidationIssue("evidence.invalid_scope_generation", path, "invalid row"))
        worlds_safe_for_normalization = False
        continue
      scope_name = row.get("scope")
      instance_id = row.get("instance_id")
      valid_scope_name = isinstance(scope_name, str) and scope_name in SCOPE_NAMES
      valid_instance_id = isinstance(instance_id, str) and bool(instance_id)
      valid_generation = (
        not isinstance(row.get("generation"), bool)
        and isinstance(row.get("generation"), int)
        and 1 <= row["generation"] <= MAX_INT64
      )
      if (
        not valid_scope_name
        or not valid_instance_id
        or not valid_generation
        or (valid_scope_name and scope_name in seen_scopes)
        or (valid_instance_id and instance_id in seen_instance_ids)
      ):
        issues.append(ValidationIssue("evidence.invalid_scope_generation", path, "invalid or duplicate scope generation"))
        worlds_safe_for_normalization = False
      if valid_scope_name:
        seen_scopes.add(scope_name)
      if valid_instance_id:
        seen_instance_ids.add(instance_id)
    if seen_scopes != set(SCOPE_NAMES):
      issues.append(ValidationIssue("evidence.invalid_scope_generation", f"$.world_instances[{world_index}].scope_generations", "all five distinct scopes are required"))

  if [world.get("world_index") for world in worlds if isinstance(world, dict)] != list(range(len(worlds))):
    issues.append(ValidationIssue("evidence.invalid_world_instances", "$.world_instances", "world indices must be the contiguous canonical range [0, world_count)"))
    worlds_safe_for_normalization = False

  if not worlds_safe_for_normalization:
    return sorted(set(issues))

  try:
    expected = build_evidence(
      request,
      lock,
      projection,
      backend_request,
      resolved,
      registry_source=registry_source,
      world_instances=worlds,
    )
  except (AttributeError, KeyError, TypeError, ValueError) as error:
    issues.append(
      ValidationIssue(
        "evidence.invalid_shape", "$", f"evidence reconstruction rejected malformed input: {error}"
      )
    )
    return sorted(set(issues))
  groups = (
    ("runtime_request_sha256", "evidence.request_identity_mismatch"),
    ("composition_id", "evidence.manifest_identity_mismatch"),
    ("requested_profile_id", "evidence.manifest_identity_mismatch"),
    ("requested_profile_version", "evidence.manifest_identity_mismatch"),
    ("requested_manifest_sha256", "evidence.manifest_identity_mismatch"),
    ("resolved_manifest_sha256", "evidence.manifest_identity_mismatch"),
    ("catalog_lock_sha256", "evidence.catalog_lock_mismatch"),
    ("profile_projection_sha256", "evidence.profile_projection_mismatch"),
    ("resolver_contract_version", "evidence.resolver_identity_mismatch"),
    ("provider_versions", "evidence.provider_identity_mismatch"),
    ("backend", "evidence.provider_identity_mismatch"),
    ("executable_graph_sha256", "evidence.graph_identity_mismatch"),
    ("stage_contract_version", "evidence.graph_identity_mismatch"),
    ("host_mode", "evidence.host_identity_mismatch"),
    ("binding_version", "evidence.host_identity_mismatch"),
  )
  for field, code in groups:
    if value.get(field) != expected[field]:
      issues.append(ValidationIssue(code, f"$.{field}", "does not match admitted owner input"))
  if value.get("schema_version") != SCHEMA_VERSION or value.get("evidence_contract_version") != CONTRACT_VERSION:
    issues.append(ValidationIssue("evidence.unsupported_version", "$.schema_version", "version is not admitted"))
  if value.get("canonicalization") != CANONICALIZATION or value.get("hash_algorithm") != HASH_ALGORITHM:
    issues.append(ValidationIssue("evidence.invalid_identity_policy", "$.canonicalization", "identity policy mismatch"))

  try:
    normalized = _normalize(value)
  except (AttributeError, KeyError, TypeError, ValueError) as error:
    issues.append(ValidationIssue("evidence.invalid_shape", "$", f"normalization rejected malformed evidence: {error}"))
    return sorted(set(issues))
  if normalized["provider_versions"] != value["provider_versions"] or normalized["backend"]["admitted_capabilities"] != value["backend"]["admitted_capabilities"] or normalized["world_instances"] != value["world_instances"]:
    issues.append(ValidationIssue("evidence.noncanonical_order", "$", "set-like fields are not normalized"))
  try:
    canonical = low_level.canonical_json_bytes(_payload(normalized)).decode("utf-8")
    digest = low_level.canonical_sha256(_payload(normalized))
  except (TypeError, ValueError) as error:
    issues.append(ValidationIssue("evidence.invalid_shape", "$", f"canonicalization rejected malformed evidence: {error}"))
    return sorted(set(issues))
  if value.get("canonical_json") != canonical:
    issues.append(ValidationIssue("evidence.canonical_bytes_mismatch", "$.canonical_json", "canonical bytes mismatch"))
  if value.get("evidence_sha256") != digest:
    issues.append(ValidationIssue("evidence.identity_mismatch", "$.evidence_sha256", "identity mismatch"))
  return sorted(set(issues))


def evidence_schema() -> dict[str, Any]:
  string = string_schema()
  sha = string_schema(low_level.HEX64_RE.pattern, min_length=None)
  provider = object_schema({"provider_id": string, "implementation_version": string})
  backend = object_schema({
    "provider_id": string,
    "implementation_version": string,
    "backend_profile_id": string,
    "admitted_capabilities": string_array_schema(items=string, min_items=1),
  })
  scope = object_schema({
    "scope": {"enum": ["application", "backend", "batch", "world", "episode"]},
    "instance_id": string,
    "generation": {"type": "integer", "minimum": 1, "maximum": MAX_INT64},
  })
  world = object_schema({
    "world_index": {"type": "integer", "minimum": 0, "maximum": MAX_INT64},
    "scope_generations": {
      "type": "array",
      "items": scope,
      "minItems": 5,
      "maxItems": 5,
      "allOf": [
        {
          "contains": {
            "type": "object",
            "properties": {"scope": {"const": scope_name}},
            "required": ["scope"],
          },
          "minContains": 1,
          "maxContains": 1,
        }
        for scope_name in SCOPE_NAMES
      ],
    },
  })
  properties: dict[str, Any] = {
    "schema_version": {"const": SCHEMA_VERSION},
    "evidence_contract_version": {"const": CONTRACT_VERSION},
    "composition_id": string,
    "requested_profile_id": string,
    "requested_profile_version": string,
    "runtime_request_sha256": sha,
    "requested_manifest_sha256": sha,
    "resolved_manifest_sha256": sha,
    "catalog_lock_sha256": sha,
    "profile_projection_sha256": sha,
    "resolver_contract_version": string,
    "provider_versions": {"type": "array", "items": provider, "minItems": 1},
    "backend": backend,
    "executable_graph_sha256": sha,
    "stage_contract_version": string,
    "host_mode": string,
    "binding_version": string,
    "world_instances": {"type": "array", "items": world, "minItems": 1},
    "canonicalization": {"const": CANONICALIZATION},
    "hash_algorithm": {"const": HASH_ALGORITHM},
    "canonical_json": string,
    "evidence_sha256": sha,
  }
  return {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": SCHEMA_VERSION,
    **object_schema(properties),
  }


def generated_header(value: dict[str, Any]) -> str:
  providers = "\n".join(
    f'    {{"{row["provider_id"]}", "{row["implementation_version"]}"}},'
    for row in value["provider_versions"]
  )
  capabilities = "\n".join(
    f'    "{capability}",'
    for capability in value["backend"]["admitted_capabilities"]
  )
  return f'''#pragma once

#include <array>
#include <string_view>

namespace runtime::composition_evidence_contracts::generated {{

struct ProviderVersion {{
    std::string_view provider_id;
    std::string_view implementation_version;
}};

inline constexpr std::string_view kRuntimeRequestSha256 =
    "{value["runtime_request_sha256"]}";
inline constexpr std::string_view kCompositionId = "{value["composition_id"]}";
inline constexpr std::string_view kRequestedProfileId = "{value["requested_profile_id"]}";
inline constexpr std::string_view kRequestedProfileVersion = "{value["requested_profile_version"]}";
inline constexpr std::string_view kRequestedManifestSha256 =
    "{value["requested_manifest_sha256"]}";
inline constexpr std::string_view kResolvedManifestSha256 =
    "{value["resolved_manifest_sha256"]}";
inline constexpr std::string_view kCatalogLockSha256 =
    "{value["catalog_lock_sha256"]}";
inline constexpr std::string_view kProfileProjectionSha256 =
    "{value["profile_projection_sha256"]}";
inline constexpr std::string_view kResolverContractVersion =
    "{value["resolver_contract_version"]}";
inline constexpr std::string_view kExecutableGraphSha256 =
    "{value["executable_graph_sha256"]}";
inline constexpr std::string_view kStageContractVersion = "{value["stage_contract_version"]}";
inline constexpr std::string_view kHostMode = "{value["host_mode"]}";
inline constexpr std::string_view kBindingVersion = "{value["binding_version"]}";
inline constexpr std::string_view kBackendProviderId = "{value["backend"]["provider_id"]}";
inline constexpr std::string_view kBackendImplementationVersion = "{value["backend"]["implementation_version"]}";
inline constexpr std::string_view kBackendProfileId = "{value["backend"]["backend_profile_id"]}";

inline constexpr std::array<ProviderVersion, {len(value["provider_versions"])}> kProviderVersions = {{{{
{providers}
}}}};

inline constexpr std::array<std::string_view, {len(value["backend"]["admitted_capabilities"])}> kBackendCapabilities = {{{{
{capabilities}
}}}};

}} // namespace runtime::composition_evidence_contracts::generated
'''


def invalid_matrix() -> dict[str, Any]:
  return {
    "schema_version": "echelon_forge.invalid_runtime_composition_evidence_matrix.v1",
    "cases": [
      {"id": "catalog-lock", "path": "/catalog_lock_sha256", "value": "0" * 64, "code": "evidence.catalog_lock_mismatch"},
      {"id": "projection", "path": "/profile_projection_sha256", "value": "0" * 64, "code": "evidence.profile_projection_mismatch"},
      {"id": "provider-version", "path": "/provider_versions/0/implementation_version", "value": "9.9.9", "code": "evidence.provider_identity_mismatch"},
      {"id": "backend-profile", "path": "/backend/backend_profile_id", "value": "gpu.candidate", "code": "evidence.provider_identity_mismatch"},
      {"id": "graph", "path": "/executable_graph_sha256", "value": "0" * 64, "code": "evidence.graph_identity_mismatch"},
      {"id": "host", "path": "/host_mode", "value": "python.direct", "code": "evidence.host_identity_mismatch"},
      {"id": "scope", "path": "/world_instances/0/scope_generations/0/generation", "value": 0, "code": "evidence.invalid_scope_generation"},
      {"id": "duplicate-scope", "path": "/world_instances/0/scope_generations/1/scope", "value": "application", "code": "evidence.invalid_scope_generation"},
      {"id": "noncontiguous-world", "path": "/world_instances/0/world_index", "value": 1, "code": "evidence.invalid_world_instances"},
      {"id": "non-ascii-instance", "path": "/world_instances/0/scope_generations/0/instance_id", "value": "composition:1/world:0/applicatión", "code": "evidence.non_ascii_string"},
      {"id": "generation-overflow", "path": "/world_instances/0/scope_generations/0/generation", "value": MAX_INT64 + 1, "code": "evidence.invalid_scope_generation"},
    ],
  }
