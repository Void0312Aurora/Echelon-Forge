"""Capability/profile projection and owner-admitted bundle contract.

This contract is deliberately downstream of the runtime composition request and catalog-lock
contracts.  A named profile is only an explicit compatibility alias for a
capability/policy set; it cannot select a component or system outside the
owner-admitted lock and the native resolved artifact.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from python.composition.declarations import (
  ContentPin, Declaration, DeclarationError, DeclarationIndex, DeclarationKey,
)
from python.composition.references import ExplicitReference, RequiredSlots, bind_references
from python.runtime_contracts.authority import AuthorityContractError, validate_resolved_manifest

from python.simulation.composition import projection
from python.simulation.composition import manifest as low_level
from python.simulation.composition.contract_shapes import (
  ContractIssuesError,
  ValidationIssue,
  append_issue as _issue,
  inspect_closed_object,
  duplicate_ordinals,
  object_schema,
  string_array_schema,
  string_schema,
)


SCHEMA_VERSION = "echelon_forge.runtime_profile_projection.v1"
PROJECTION_VERSION = "1.0.0"
PROFILE_KEY = ("builtin.default_compatibility", "1.0.0")
PROFILE_DEFINITIONS: dict[tuple[str, str], dict[str, Any]] = {
  PROFILE_KEY: {
    "required_capabilities": ["deterministic.step", "runtime.world_batch.cpu"],
    "required_policies": ["native_step_authority", "no_mid_episode_truth_reconfiguration"],
    "required_categories": list(projection.CATEGORIES),
  },
  ("builtin.mechanism_reference.v1", "1.0.0"): {
    "required_capabilities": ["deterministic.step", "runtime.world_batch.cpu"],
    "required_policies": ["native_step_authority", "no_mid_episode_truth_reconfiguration"],
    "required_categories": list(projection.CATEGORIES),
  },
}

class ContractError(ContractIssuesError):
  """Raised when profile projection admission fails."""


def _payload(value: dict[str, Any]) -> dict[str, Any]:
  return {key: item for key, item in value.items() if key not in {"canonical_json", "projection_sha256"}}


def projection_identity(value: dict[str, Any]) -> str:
  return low_level.canonical_sha256(_payload(_normalize(value)))


def _normalize(value: dict[str, Any]) -> dict[str, Any]:
  normalized = low_level.normalize_value(deepcopy(value), "$")
  normalized["required_capabilities"] = sorted(
    set(normalized["required_capabilities"]), key=lambda item: item.encode("utf-8")
  )
  normalized["required_policies"] = sorted(
    set(normalized["required_policies"]), key=lambda item: item.encode("utf-8")
  )
  normalized["catalog_entries"] = sorted(
    (
      {
        **item,
        "capabilities": sorted(
          set(item["capabilities"]), key=lambda capability: capability.encode("utf-8")
        ),
      }
      for item in normalized["catalog_entries"]
    ),
    key=lambda item: (item["category"].encode("utf-8"), item["descriptor_id"].encode("utf-8")),
  )
  normalized["component_contributions"] = sorted(
    normalized["component_contributions"],
    key=lambda item: item["component_id"].encode("utf-8"),
  )
  # System order is executable semantics, so this array is intentionally not
  # sorted.  It is copied from the native resolved artifact's order.
  normalized["compatibility_claims"] = sorted(
    set(normalized["compatibility_claims"]), key=lambda item: item.encode("utf-8")
  )
  return normalized


def _validate_exact_object(
  value: Any,
  path: str,
  fields: set[str],
  issues: list[ValidationIssue],
) -> bool:
  shape = inspect_closed_object(value, fields)
  if not shape.is_object:
    _issue(issues, "profile.invalid_json_type", path, "expected object")
    return False
  if not shape.exact:
    _issue(issues, "profile.invalid_shape", path, "fields do not match the v1 contract")
    return False
  return True


def _validate_string(
  value: Any,
  path: str,
  issues: list[ValidationIssue],
  *,
  pattern: Any | None = None,
) -> bool:
  if not isinstance(value, str):
    _issue(issues, "profile.invalid_json_type", path, "expected string")
    return False
  if not value or not value.isascii() or (pattern is not None and pattern.fullmatch(value) is None):
    _issue(issues, "profile.invalid_value", path, "expected a non-empty ASCII contract value")
    return False
  return True


def _validate_string_array(
  value: Any,
  path: str,
  issues: list[ValidationIssue],
) -> bool:
  if not isinstance(value, list):
    _issue(issues, "profile.invalid_json_type", path, "expected string array")
    return False
  valid = True
  for index, item in enumerate(value):
    valid = _validate_string(item, f"{path}[{index}]", issues) and valid
  if valid and duplicate_ordinals(value):
    _issue(issues, "profile.invalid_value", path, "string array values must be unique")
    valid = False
  return valid


def validate_projection_shape(value: Any) -> list[ValidationIssue]:
  issues: list[ValidationIssue] = []
  fields = set(profile_schema()["required"])
  if not _validate_exact_object(value, "$", fields, issues):
    return sorted(issues)

  for field in (
    "schema_version", "projection_id", "canonicalization", "hash_algorithm", "canonical_json",
  ):
    _validate_string(value[field], f"$.{field}", issues)
  _validate_string(value["projection_version"], "$.projection_version", issues, pattern=low_level.VERSION_RE)
  for field in ("request_sha256", "lock_sha256", "authority_registry_sha256", "projection_sha256"):
    _validate_string(value[field], f"$.{field}", issues, pattern=low_level.HEX64_RE)

  profile = value["requested_profile"]
  if _validate_exact_object(profile, "$.requested_profile", {"profile_id", "profile_version"}, issues):
    _validate_string(profile["profile_id"], "$.requested_profile.profile_id", issues)
    _validate_string(
      profile["profile_version"],
      "$.requested_profile.profile_version",
      issues,
      pattern=low_level.VERSION_RE,
    )

  for field in ("required_capabilities", "required_policies", "compatibility_claims"):
    _validate_string_array(value[field], f"$.{field}", issues)

  catalog_entries = value["catalog_entries"]
  if not isinstance(catalog_entries, list):
    _issue(issues, "profile.invalid_json_type", "$.catalog_entries", "expected non-empty array")
  elif not catalog_entries:
    _issue(issues, "profile.invalid_value", "$.catalog_entries", "expected non-empty array")
  else:
    catalog_fields = {"category", "owner_id", "descriptor_id", "capabilities"}
    for index, entry in enumerate(catalog_entries):
      path = f"$.catalog_entries[{index}]"
      if not _validate_exact_object(entry, path, catalog_fields, issues):
        continue
      if not isinstance(entry["category"], str):
        _issue(issues, "profile.invalid_json_type", f"{path}.category", "expected string")
      elif entry["category"] not in projection.CATEGORIES:
        _issue(issues, "profile.invalid_value", f"{path}.category", "category is not admitted")
      _validate_string(entry["owner_id"], f"{path}.owner_id", issues)
      _validate_string(entry["descriptor_id"], f"{path}.descriptor_id", issues)
      _validate_string_array(entry["capabilities"], f"{path}.capabilities", issues)

  components = value["component_contributions"]
  if not isinstance(components, list):
    _issue(issues, "profile.invalid_json_type", "$.component_contributions", "expected non-empty array")
  elif not components:
    _issue(issues, "profile.invalid_value", "$.component_contributions", "expected non-empty array")
  else:
    component_fields = {"component_id", "registration_id"}
    for index, row in enumerate(components):
      path = f"$.component_contributions[{index}]"
      if not _validate_exact_object(row, path, component_fields, issues):
        continue
      _validate_string(row["component_id"], f"{path}.component_id", issues)
      _validate_string(row["registration_id"], f"{path}.registration_id", issues)

  systems = value["system_contributions"]
  if not isinstance(systems, list):
    _issue(issues, "profile.invalid_json_type", "$.system_contributions", "expected non-empty array")
  elif not systems:
    _issue(issues, "profile.invalid_value", "$.system_contributions", "expected non-empty array")
  else:
    system_fields = {"contribution_id", "stage_order"}
    for index, row in enumerate(systems):
      path = f"$.system_contributions[{index}]"
      if not _validate_exact_object(row, path, system_fields, issues):
        continue
      _validate_string(row["contribution_id"], f"{path}.contribution_id", issues)
      if isinstance(row["stage_order"], bool) or not isinstance(row["stage_order"], int):
        _issue(issues, "profile.invalid_json_type", f"{path}.stage_order", "expected integer")
      elif row["stage_order"] < 0:
        _issue(issues, "profile.invalid_value", f"{path}.stage_order", "expected non-negative integer")

  return sorted(issues)


def profile_schema() -> dict[str, Any]:
  string = string_schema()
  version = string_schema(low_level.VERSION_RE.pattern, min_length=None)
  profile = object_schema({"profile_id": string, "profile_version": version})
  catalog_entry = object_schema({
    "category": {"enum": list(projection.CATEGORIES)},
    "owner_id": string,
    "descriptor_id": string,
    "capabilities": string_array_schema(items=string),
  })
  component = object_schema({"component_id": string, "registration_id": string})
  system = object_schema({"contribution_id": string, "stage_order": {"type": "integer", "minimum": 0}})
  return {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": SCHEMA_VERSION,
    "type": "object",
    "additionalProperties": False,
    "properties": {
      "schema_version": {"const": SCHEMA_VERSION},
      "projection_id": string,
      "projection_version": version,
      "requested_profile": profile,
      "request_sha256": string_schema(low_level.HEX64_RE.pattern, min_length=None),
      "lock_sha256": string_schema(low_level.HEX64_RE.pattern, min_length=None),
      "authority_registry_sha256": string_schema(low_level.HEX64_RE.pattern, min_length=None),
      "required_capabilities": string_array_schema(items=string),
      "required_policies": string_array_schema(items=string),
      "catalog_entries": {"type": "array", "items": catalog_entry, "minItems": 1},
      "component_contributions": {"type": "array", "items": component, "minItems": 1},
      "system_contributions": {"type": "array", "items": system, "minItems": 1},
      "compatibility_claims": string_array_schema(items=string),
      "canonicalization": {"const": projection.CANONICALIZATION_ID},
      "hash_algorithm": {"const": projection.HASH_ALGORITHM},
      "canonical_json": string,
      "projection_sha256": string_schema(low_level.HEX64_RE.pattern, min_length=None),
    },
    "required": [
      "schema_version", "projection_id", "projection_version", "requested_profile",
      "request_sha256", "lock_sha256", "authority_registry_sha256",
      "required_capabilities", "required_policies", "catalog_entries",
      "component_contributions", "system_contributions", "compatibility_claims",
      "canonicalization", "hash_algorithm", "canonical_json", "projection_sha256",
    ],
  }


def _admitted_profile_definition(value: Any) -> dict[str, Any]:
  """Resolve the request's exact alias definition, not a contribution selector."""
  if not isinstance(value, dict) or not all(
    isinstance(value.get(field), str) for field in ("profile_id", "profile_version")
  ):
    raise ContractError([ValidationIssue("profile.unadmitted", "$.requested_profile", "profile is not owner-admitted")])
  definitions = tuple(PROFILE_DEFINITIONS.items())
  index = DeclarationIndex()
  consumer = DeclarationKey("runtime.profile.input", "requested_profile")
  index.register(Declaration(consumer, "runtime.profile.input", "runtime.request"))
  for ordinal, ((profile_id, version), _) in enumerate(definitions):
    key = DeclarationKey("runtime.profile.definition", profile_id, version)
    index.register(Declaration(key, "runtime.profile.definition", f"profile.definition:{profile_id}@{version}", ordinal))
  target = DeclarationKey("runtime.profile.definition", value["profile_id"], value["profile_version"])
  report = bind_references(
    index.snapshot(), (ExplicitReference(consumer, "alias", target, "runtime.profile.definition"),),
    (RequiredSlots(consumer, ("alias",)),),
  )
  if not report.valid:
    raise ContractError([ValidationIssue("profile.unadmitted", "$.requested_profile", "profile is not owner-admitted")])
  binding = report.bindings.find(consumer, "alias")
  return definitions[binding.target.payload_index][1]


def _bind_owner_rows(
  request: dict[str, Any], lock: dict[str, Any], requested: dict[str, Any],
  resolved: dict[str, Any], required_categories: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
  """Bind the actual admitted owner inputs and execution rows by ID/slot.

  Runtime still decides category cardinality and required alias membership;
  shared declaration/reference metadata owns exact target and content pin
  resolution. Payload rows remain in their original owner collections.
  """
  index = DeclarationIndex()
  request_key = DeclarationKey("runtime.request", request["request_id"], request["request_version"])
  lock_key = DeclarationKey("runtime.catalog.lock", lock["lock_id"], lock["lock_version"])
  requested_key = DeclarationKey("runtime.manifest", requested["composition_id"], requested["schema_version"])
  resolved_key = DeclarationKey("runtime.manifest.resolved", requested["composition_id"], resolved["schema_version"])
  v1 = low_level.CANONICALIZATION_ID
  index.register(Declaration(request_key, "runtime.request", "runtime.request", content_pin=ContentPin(v1, projection.request_identity(request))))
  index.register(Declaration(lock_key, "runtime.catalog.lock", "runtime.catalog"))
  index.register(Declaration(requested_key, "runtime.manifest", "runtime.manifest", content_pin=ContentPin(v1, low_level.canonical_sha256(requested))))
  index.register(Declaration(resolved_key, "runtime.manifest.resolved", "runtime.manifest.resolver"))

  catalog_rows = tuple(lock["entries"])
  for ordinal, row in enumerate(catalog_rows):
    category = row["category"]
    if category not in required_categories:
      continue
    key = DeclarationKey("runtime.catalog.category", category)
    try:
      index.register(Declaration(key, "runtime.catalog.category", row["owner_id"], ordinal))
    except DeclarationError:
      raise ContractError([ValidationIssue("profile.category_admission", f"$.catalog_entries.{category}", "profile requires exactly one owner-admitted entry")]) from None

  manifest_rows = tuple(requested["system_contributions"])
  for ordinal, row in enumerate(manifest_rows):
    key = DeclarationKey("runtime.manifest.system", row["contribution_id"])
    index.register(Declaration(key, "runtime.manifest.system", row["plugin_id"], ordinal))

  system_order = resolved["system_registration_order"]
  if len(system_order) != len(manifest_rows) or duplicate_ordinals(system_order):
    raise ContractError([ValidationIssue("profile.manifest_mismatch", "$.system_contributions", "resolved system order does not cover the owner contributions exactly")])

  references = [
    ExplicitReference(lock_key, "request", request_key, "runtime.request",
                      ContentPin(v1, lock["request_sha256"])),
    ExplicitReference(resolved_key, "requested_manifest", requested_key, "runtime.manifest",
                      ContentPin(v1, resolved["requested_manifest_sha256"])),
    *(ExplicitReference(
      lock_key, f"category:{category}", DeclarationKey("runtime.catalog.category", category), "runtime.catalog.category",
    ) for category in required_categories),
    *(ExplicitReference(
      resolved_key, f"system:{ordinal}", DeclarationKey("runtime.manifest.system", contribution_id), "runtime.manifest.system",
    ) for ordinal, contribution_id in enumerate(system_order)),
  ]
  report = bind_references(index.snapshot(), references, (
    RequiredSlots(lock_key, ("request", *(f"category:{category}" for category in required_categories))),
    RequiredSlots(resolved_key, ("requested_manifest", *(f"system:{i}" for i in range(len(system_order))))),
  ))
  if not report.valid:
    issue = report.issues[0]
    if issue.slot.startswith("category:"):
      category = issue.slot.removeprefix("category:")
      raise ContractError([ValidationIssue("profile.category_admission", f"$.catalog_entries.{category}", "profile requires exactly one owner-admitted entry")])
    raise ContractError([ValidationIssue("profile.manifest_mismatch", "$.manifest", f"owner input binding failed for {issue.slot}: {issue.diagnostic.code}")])

  catalog_entries = []
  for category in required_categories:
    binding = report.bindings.find(lock_key, f"category:{category}")
    row = catalog_rows[binding.target.payload_index]
    catalog_entries.append({key: row[key] for key in ("category", "owner_id", "descriptor_id", "capabilities")})
  systems = []
  for ordinal in range(len(system_order)):
    binding = report.bindings.find(resolved_key, f"system:{ordinal}")
    row = manifest_rows[binding.target.payload_index]
    systems.append({"contribution_id": row["contribution_id"], "stage_order": ordinal})
  return catalog_entries, systems


def build_profile_projection(
  request: dict[str, Any],
  lock: dict[str, Any],
  requested_manifest: dict[str, Any],
  resolved_manifest: dict[str, Any],
) -> dict[str, Any]:
  profile = request.get("requested_profile") if isinstance(request, dict) else None
  definition = _admitted_profile_definition(profile)
  if (
    not isinstance(request, dict)
    or request.get("required_capabilities") != definition["required_capabilities"]
    or request.get("required_policies") != definition["required_policies"]
  ):
    raise ContractError([ValidationIssue(
      "profile.capability_policy_mismatch", "$.requested_profile", "profile alias does not match its admitted capability/policy set",
    )])
  request_issues = projection.validate_request(request)
  lock_issues = projection.validate_catalog_lock(lock, request=request)
  if request_issues or lock_issues:
    raise ContractError([
      ValidationIssue(issue.code, f"request.{issue.path}", issue.detail)
      for issue in request_issues
    ] + [
      ValidationIssue(issue.code, f"lock.{issue.path}", issue.detail)
      for issue in lock_issues
    ])
  manifest = resolved_manifest.get("manifest") if isinstance(resolved_manifest, dict) else None
  requested = requested_manifest.get("manifest", requested_manifest) if isinstance(requested_manifest, dict) else None
  try:
    payloads_match = low_level.canonical_json_bytes(manifest) == low_level.canonical_json_bytes(requested)
  except (TypeError, ValueError, UnicodeError):
    payloads_match = False
  if not payloads_match:
    raise ContractError([ValidationIssue("profile.manifest_mismatch", "$.manifest", "requested and resolved payloads differ")])
  if not isinstance(requested, dict) or requested.get("requested_profile") != profile:
    raise ContractError([ValidationIssue("profile.manifest_mismatch", "$.manifest.requested_profile", "manifest and requested profile differ")])
  manifest_issues = low_level.validate_manifest(requested)
  if manifest_issues:
    raise ContractError([ValidationIssue(issue.code, f"manifest.{issue.path}", issue.detail) for issue in manifest_issues])
  if requested["contract_versions"] != request["contract_versions"]:
    raise ContractError([ValidationIssue(
      "profile.manifest_mismatch", "$.manifest.contract_versions", "request and manifest contract versions differ",
    )])
  if (not isinstance(resolved_manifest, dict)
      or not isinstance(resolved_manifest.get("system_registration_order"), list)
      or not all(isinstance(row, str) for row in resolved_manifest["system_registration_order"])
      or not isinstance(resolved_manifest.get("schema_version"), str)
      or not isinstance(resolved_manifest.get("requested_manifest_sha256"), str)):
    raise ContractError([ValidationIssue("profile.manifest_mismatch", "$.manifest", "resolved input bindings are incomplete")])
  catalog_entries, systems = _bind_owner_rows(request, lock, requested, resolved_manifest, definition["required_categories"])
  # Binding proves each declared reference exists; it does not establish the
  # resolver's canonical dependency order or validate its schema and digest.
  # Require the recomputed artifact before emitting those rows as executable.
  try:
    validate_resolved_manifest(resolved_manifest)
  except AuthorityContractError as error:
    raise ContractError([ValidationIssue(
      "profile.manifest_mismatch", "$.manifest", str(error),
    )]) from error
  components = [
    {"component_id": row["component_id"], "registration_id": row["registration_id"]}
    for row in low_level.normalize_manifest(manifest)["component_contributions"]
  ]
  payload: dict[str, Any] = {
    "schema_version": SCHEMA_VERSION,
    "projection_id": f"{profile['profile_id']}.projection",
    "projection_version": PROJECTION_VERSION,
    "requested_profile": profile,
    "request_sha256": projection.request_identity(request),
    "lock_sha256": lock["lock_sha256"],
    "authority_registry_sha256": lock["authority_registry_sha256"],
    "required_capabilities": definition["required_capabilities"],
    "required_policies": definition["required_policies"],
    "catalog_entries": catalog_entries,
    "component_contributions": components,
    "system_contributions": systems,
    "compatibility_claims": manifest.get("compatibility_claims", []),
    "canonicalization": projection.CANONICALIZATION_ID,
    "hash_algorithm": projection.HASH_ALGORITHM,
  }
  normalized = _normalize(payload)
  payload["canonical_json"] = low_level.canonical_json_bytes(_payload(normalized)).decode("utf-8")
  payload["projection_sha256"] = projection_identity(payload)
  return _normalize(payload)


def validate_profile_projection(
  value: Any,
  request: dict[str, Any],
  lock: dict[str, Any],
  requested_manifest: dict[str, Any],
  resolved_manifest: dict[str, Any],
) -> list[ValidationIssue]:
  issues: list[ValidationIssue] = []
  if not isinstance(value, dict):
    return [ValidationIssue("profile.invalid_json_type", "$", "expected object")]
  shape_issues = validate_projection_shape(value)
  if shape_issues:
    return shape_issues
  try:
    expected_value = build_profile_projection(request, lock, requested_manifest, resolved_manifest)
  except ContractError as error:
    return [ValidationIssue(issue.code, issue.path, issue.detail) for issue in error.issues]
  try:
    if low_level.canonical_json_bytes(value) != low_level.canonical_json_bytes(expected_value):
      _issue(issues, "profile.projection_mismatch", "$", "projection is not the owner-derived request/lock/manifest join")
    if value.get("projection_sha256") != projection_identity(value):
      _issue(issues, "profile.identity_mismatch", "$.projection_sha256", "does not match canonical projection payload")
    if value.get("canonical_json") != low_level.canonical_json_bytes(_payload(_normalize(value))).decode("utf-8"):
      _issue(issues, "profile.canonical_bytes_mismatch", "$.canonical_json", "does not match canonical projection payload")
  except (KeyError, TypeError, ValueError, UnicodeError) as error:
    _issue(issues, "profile.invalid_json_type", "$", f"projection cannot be canonicalized: {error}")
  return sorted(issues)


def invalid_matrix(projection_fixture: str = "default_runtime_profile_projection.v1.json") -> dict[str, Any]:
  """Retained independent rejection cases for the profile projection contract."""
  return {
    "projection_fixture": projection_fixture,
    "cases": [
      {"path": "/requested_profile/profile_id", "value": "attacker.profile", "code": "profile.projection_mismatch"},
      {"path": "/required_capabilities/0", "value": "attacker.capability", "code": "profile.projection_mismatch"},
      {"path": "/required_policies/0", "value": "attacker.policy", "code": "profile.projection_mismatch"},
      {"path": "/catalog_entries/0/owner_id", "value": "owner.attacker", "code": "profile.projection_mismatch"},
      {"path": "/component_contributions/0/registration_id", "value": "attacker.registration", "code": "profile.projection_mismatch"},
      {"path": "/system_contributions/0/stage_order", "value": 99, "code": "profile.projection_mismatch"},
      {"path": "/compatibility_claims/0", "value": "attacker.claim", "code": "profile.projection_mismatch"},
      {"path": "/required_capabilities", "value": 7, "code": "profile.invalid_json_type"},
      {"path": "/required_policies", "value": None, "code": "profile.invalid_json_type"},
      {"path": "/catalog_entries", "value": "not-an-array", "code": "profile.invalid_json_type"},
      {"path": "/catalog_entries/0/capabilities", "value": 7, "code": "profile.invalid_json_type"},
      {"path": "/component_contributions/0", "value": False, "code": "profile.invalid_json_type"},
      {"path": "/system_contributions/0/stage_order", "value": False, "code": "profile.invalid_json_type"},
      {"path": "/compatibility_claims", "value": False, "code": "profile.invalid_json_type"},
    ],
  }
