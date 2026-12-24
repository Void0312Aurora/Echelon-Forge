"""Producer-neutral Runtime request and owner-derived catalog-lock semantics.

This owner stops at projection and admission. It neither lowers requests into
simulation manifests nor constructs runtime providers. Filesystem and CLI I/O
remain in maintenance tools.
"""
from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

from echelon_forge_sdk.composition.declarations import (
  ContentPin, Declaration, DeclarationError, DeclarationIndex, DeclarationKey,
)
from echelon_forge_sdk.composition.references import ExplicitReference, bind_references
from echelon_forge_sdk.composition.identity import reject_duplicate_json_pairs
from python.simulation.composition import manifest as low_level
from python.simulation.composition.contract_shapes import (
  ContractIssuesError,
  ValidationIssue,
  append_issue as _issue,
  inspect_closed_object,
  iter_value_locations,
  duplicate_ordinals,
  object_schema as _object_schema,
  string_array_schema as _string_array,
  string_schema,
)


REQUEST_SCHEMA_VERSION = "echelon_forge.runtime_composition_request.v1"
LOCK_SCHEMA_VERSION = "echelon_forge.admitted_catalog_lock.v1"
LOCK_CONTRACT_VERSION = "echelon_forge.admitted_catalog_lock_contract.v1"
AUTHORITY_SCHEMA_VERSION = "echelon_forge.owner_authority_registry.v1"
AUTHORITY_REGISTRY_ID = "echelon_forge.runtime_composition_owners"
AUTHORITY_REGISTRY_VERSION = "1.0.0"
CANONICALIZATION_ID = low_level.CANONICALIZATION_ID
HASH_ALGORITHM = low_level.HASH_ALGORITHM
# Runtime request values intentionally have a stricter domain than the v1
# canonical encoder; this named profile does not alter serialized identities.
REQUEST_VALUE_PROFILE = "echelon_forge.runtime_request_values.v1"
MAX_CANONICAL_VALUE_DEPTH = 64

ID_RE = low_level.ID_RE
VERSION_RE = low_level.VERSION_RE
HEX64_RE = low_level.HEX64_RE
CATEGORIES = ("model", "system", "backend", "domain", "evidence", "security")
TRUST_DECISIONS = ("admitted",)
ARTIFACT_KINDS = ("repository_builtin", "native_package", "cordis_package")
OWNER_AUTHORITY_BY_CATEGORY = {
  "model": "owner.model",
  "system": "owner.scheduler",
  "backend": "owner.backend",
  "domain": "owner.domain",
  "evidence": "owner.evidence",
  "security": "owner.security",
}


class ContractError(ContractIssuesError):
  """Raised when request or owner-catalog admission fails."""


def _category_key(category: str) -> DeclarationKey:
  return DeclarationKey("runtime.catalog.category", category)


def _descriptor_key(category: str, descriptor_id: str) -> DeclarationKey:
  # V1 uniqueness is by category + descriptor ID, not implementation version.
  # Implementation IDs/versions are separately owner fields with validation.
  return DeclarationKey(f"runtime.catalog.descriptor.{category}", descriptor_id)


def _try_register(index: DeclarationIndex, record: Declaration) -> bool:
  try:
    index.register(record)
  except DeclarationError:
    return False
  return True


def _semantic_pin(digest: str) -> ContentPin:
  # The manifest v1 canonical payload identity is not a raw-octet SHA pin.
  return ContentPin(CANONICALIZATION_ID, digest)


def parse_request_json(text: str) -> Any:
  """Decode raw JSON text without silently accepting repeated decoded keys.

  Parsing is distinct from v1 admission: the result must still be passed to
  validate_request (including its ASCII, integer, and shape checks).
  """
  return json.loads(text, object_pairs_hook=reject_duplicate_json_pairs)


def _string_schema(pattern: str | None = None) -> dict[str, Any]:
  return string_schema(pattern or low_level.ASCII_PATTERN)


def _version_schema() -> dict[str, Any]:
  return _string_schema(VERSION_RE.pattern)


def _authority_payload(registry: dict[str, Any]) -> dict[str, Any]:
  return {
    key: value
    for key, value in registry.items()
    if key not in {"canonical_json", "registry_sha256"}
  }


def default_authority_registry() -> dict[str, Any]:
  registry: dict[str, Any] = {
    "schema_version": AUTHORITY_SCHEMA_VERSION,
    "registry_id": AUTHORITY_REGISTRY_ID,
    "registry_version": AUTHORITY_REGISTRY_VERSION,
    "categories": [
      {"category": category, "owner_id": OWNER_AUTHORITY_BY_CATEGORY[category]}
      for category in CATEGORIES
    ],
    "canonicalization": CANONICALIZATION_ID,
    "hash_algorithm": HASH_ALGORITHM,
  }
  normalized = low_level.normalize_value(deepcopy(registry), "$")
  registry["canonical_json"] = low_level.canonical_json_bytes(_authority_payload(normalized)).decode("utf-8")
  registry["registry_sha256"] = low_level.canonical_sha256(_authority_payload(normalized))
  return registry


def validate_authority_registry(registry: Any) -> list[ValidationIssue]:
  issues: list[ValidationIssue] = []
  if not isinstance(registry, dict):
    return [ValidationIssue("projection.invalid_json_type", "$", "expected object")]
  required = {
    "schema_version", "registry_id", "registry_version", "categories",
    "canonicalization", "hash_algorithm", "canonical_json", "registry_sha256",
  }
  if not inspect_closed_object(registry, required).exact:
    _issue(issues, "projection.invalid_authority_registry", "$", "invalid authority registry shape")
    return sorted(issues)
  if registry["schema_version"] != AUTHORITY_SCHEMA_VERSION:
    _issue(issues, "projection.unsupported_schema_version", "$.schema_version", AUTHORITY_SCHEMA_VERSION)
  if registry["registry_id"] != AUTHORITY_REGISTRY_ID or ID_RE.fullmatch(registry["registry_id"]) is None:
    _issue(issues, "projection.invalid_identifier", "$.registry_id", "invalid authority registry id")
  if registry["registry_version"] != AUTHORITY_REGISTRY_VERSION or VERSION_RE.fullmatch(registry["registry_version"]) is None:
    _issue(issues, "projection.invalid_version", "$.registry_version", "invalid authority registry version")
  if registry["canonicalization"] != CANONICALIZATION_ID or registry["hash_algorithm"] != HASH_ALGORITHM:
    _issue(issues, "projection.invalid_identity", "$.canonicalization", "authority identity algorithm mismatch")
  if not isinstance(registry["canonical_json"], str) or not isinstance(registry["registry_sha256"], str) or HEX64_RE.fullmatch(registry["registry_sha256"]) is None:
    _issue(issues, "projection.invalid_identity", "$.registry_sha256", "expected canonical bytes and SHA-256")
  categories = registry["categories"]
  if not isinstance(categories, list) or not categories:
    _issue(issues, "projection.invalid_json_type", "$.categories", "expected non-empty array")
  else:
    declared = DeclarationIndex()
    for index, row in enumerate(categories):
      path = f"$.categories[{index}]"
      if not inspect_closed_object(row, {"category", "owner_id"}).exact:
        _issue(issues, "projection.invalid_authority", path, "invalid category authority")
        continue
      category, owner = row["category"], row["owner_id"]
      if not isinstance(category, str) or category not in CATEGORIES or owner != OWNER_AUTHORITY_BY_CATEGORY.get(category):
        _issue(issues, "projection.invalid_authority", path, "category owner does not match repository authority")
      if isinstance(category, str) and not _try_register(declared, Declaration(
        _category_key(category), "category_authority", path, index,
      )):
        _issue(issues, "projection.duplicate_value", f"{path}.category", "category is repeated")
    if {row.key.local_id for row in declared.records} != set(CATEGORIES):
      _issue(issues, "projection.invalid_authority", "$.categories", "registry must cover every admitted category")
  if not issues:
    normalized = low_level.normalize_value(deepcopy(registry), "$")
    expected = default_authority_registry()
    if registry != expected:
      _issue(issues, "projection.authority_registry_mismatch", "$", "registry is not the repository authority artifact")
  return sorted(issues)


def request_schema() -> dict[str, Any]:
  versions = _object_schema({
    "composition": _version_schema(),
    "runtime": _version_schema(),
    "content": _version_schema(),
    "stage": _version_schema(),
  })
  intent = _object_schema({
    "simulation_id": _string_schema(ID_RE.pattern),
    "policy_id": _string_schema(ID_RE.pattern),
    "evaluation_id": _string_schema(ID_RE.pattern),
  })
  profile = _object_schema({
    "profile_id": _string_schema(ID_RE.pattern),
    "profile_version": _version_schema(),
  })
  canonical_value = {"$ref": "#/$defs/canonical_value"}
  return {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": REQUEST_SCHEMA_VERSION,
    "type": "object",
    "additionalProperties": False,
    "properties": {
      "schema_version": {"const": REQUEST_SCHEMA_VERSION},
      "request_id": _string_schema(ID_RE.pattern),
      "request_version": _version_schema(),
      "contract_versions": versions,
      "intent": intent,
      "requested_profile": profile,
      "required_capabilities": _string_array(),
      "required_policies": _string_array(),
      "configuration": canonical_value,
    },
    "required": [
      "schema_version", "request_id", "request_version", "contract_versions", "intent",
      "requested_profile", "required_capabilities", "required_policies", "configuration",
    ],
    "$defs": {
      "canonical_value": {
        "oneOf": [
          {"type": "null"},
          {"type": "boolean"},
          {"type": "integer", "minimum": low_level.INT64_MIN, "maximum": low_level.INT64_MAX},
          {"type": "string", "pattern": low_level.ASCII_PATTERN},
          {"type": "array", "items": {"$ref": "#/$defs/canonical_value"}},
          {
            "type": "object",
            "propertyNames": {"pattern": low_level.ASCII_PATTERN},
            "additionalProperties": {"$ref": "#/$defs/canonical_value"},
          },
        ]
      }
    },
  }


def authority_registry_schema() -> dict[str, Any]:
  category = _object_schema({
    "category": {"enum": list(CATEGORIES)},
    "owner_id": _string_schema(ID_RE.pattern),
  })
  return {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": AUTHORITY_SCHEMA_VERSION,
    "type": "object",
    "additionalProperties": False,
    "properties": {
      "schema_version": {"const": AUTHORITY_SCHEMA_VERSION},
      "registry_id": _string_schema(ID_RE.pattern),
      "registry_version": _version_schema(),
      "categories": {"type": "array", "items": category, "minItems": len(CATEGORIES), "uniqueItems": True},
      "canonicalization": {"const": CANONICALIZATION_ID},
      "hash_algorithm": {"const": HASH_ALGORITHM},
      "canonical_json": _string_schema(),
      "registry_sha256": {"type": "string", "pattern": HEX64_RE.pattern},
    },
    "required": [
      "schema_version", "registry_id", "registry_version", "categories",
      "canonicalization", "hash_algorithm", "canonical_json", "registry_sha256",
    ],
  }


def lock_schema() -> dict[str, Any]:
  provenance = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
      "artifact_kind": {"enum": list(ARTIFACT_KINDS)},
      "artifact_identity": _string_schema(),
      "artifact_sha256": {"type": ["string", "null"], "pattern": HEX64_RE.pattern},
    },
    "required": ["artifact_kind", "artifact_identity", "artifact_sha256"],
    "oneOf": [
      {
        "properties": {"artifact_kind": {"const": "repository_builtin"}},
        "required": ["artifact_kind", "artifact_identity", "artifact_sha256"],
      },
      {
        "properties": {
          "artifact_kind": {"enum": ["native_package", "cordis_package"]},
          "artifact_sha256": {"type": "string", "pattern": HEX64_RE.pattern},
        },
        "required": ["artifact_kind", "artifact_identity", "artifact_sha256"],
      },
    ],
  }
  authority = _object_schema({
    "category": {"enum": list(CATEGORIES)},
    "owner_id": _string_schema(ID_RE.pattern),
  })
  entry = _object_schema({
    "category": {"enum": list(CATEGORIES)},
    "owner_id": _string_schema(ID_RE.pattern),
    "descriptor_id": _string_schema(ID_RE.pattern),
    "implementation_id": _string_schema(ID_RE.pattern),
    "implementation_version": _version_schema(),
    "capabilities": _string_array(),
    "provenance": provenance,
    "trust_decision": {"enum": list(TRUST_DECISIONS)},
  })
  return {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": LOCK_SCHEMA_VERSION,
    "type": "object",
    "additionalProperties": False,
    "properties": {
      "schema_version": {"const": LOCK_SCHEMA_VERSION},
      "contract_version": {"const": LOCK_CONTRACT_VERSION},
      "lock_id": _string_schema(ID_RE.pattern),
      "lock_version": _version_schema(),
      "request_schema_version": {"const": REQUEST_SCHEMA_VERSION},
      "request_sha256": {"type": "string", "pattern": HEX64_RE.pattern},
      "authority_registry_sha256": {"type": "string", "pattern": HEX64_RE.pattern},
      "category_authorities": {"type": "array", "items": authority, "minItems": 1, "uniqueItems": True},
      "entries": {"type": "array", "items": entry, "minItems": 1, "uniqueItems": True},
      "canonicalization": {"const": CANONICALIZATION_ID},
      "hash_algorithm": {"const": HASH_ALGORITHM},
      "canonical_json": _string_schema(),
      "lock_sha256": {"type": "string", "pattern": HEX64_RE.pattern},
    },
    "required": [
      "schema_version", "contract_version", "lock_id", "lock_version",
      "request_schema_version", "request_sha256", "category_authorities", "entries",
      "authority_registry_sha256",
      "canonicalization", "hash_algorithm", "canonical_json", "lock_sha256",
    ],
  }


def normalize_request(request: dict[str, Any]) -> dict[str, Any]:
  normalized = low_level.normalize_value(deepcopy(request), "$")
  normalized["required_capabilities"] = sorted(
    set(normalized["required_capabilities"]), key=lambda value: value.encode("utf-8")
  )
  normalized["required_policies"] = sorted(
    set(normalized["required_policies"]), key=lambda value: value.encode("utf-8")
  )
  return normalized


def _normalize_entry(entry: dict[str, Any]) -> dict[str, Any]:
  normalized = low_level.normalize_value(deepcopy(entry), "$")
  normalized["capabilities"] = sorted(
    set(normalized["capabilities"]), key=lambda value: value.encode("utf-8")
  )
  return normalized


def normalize_lock(lock: dict[str, Any]) -> dict[str, Any]:
  normalized = low_level.normalize_value(deepcopy(lock), "$")
  normalized["category_authorities"] = sorted(
    normalized["category_authorities"], key=lambda row: row["category"].encode("utf-8")
  )
  normalized["entries"] = sorted(
    (_normalize_entry(row) for row in normalized["entries"]),
    key=lambda row: (row["category"].encode("utf-8"), row["descriptor_id"].encode("utf-8")),
  )
  return normalized


def request_identity(request: dict[str, Any]) -> str:
  issues = validate_request(request)
  if issues:
    raise ContractError(issues)
  return low_level.canonical_sha256(normalize_request(request))


def _validate_string_array(values: Any, path: str, issues: list[ValidationIssue]) -> None:
  if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
    _issue(issues, "projection.invalid_json_type", path, "expected ASCII string array")
    return
  normalized = [low_level.normalize_nfc(value) for value in values]
  for index, value in enumerate(values):
    if not value or not value.isascii() or normalized[index] != value:
      _issue(issues, "projection.invalid_string_value", f"{path}[{index}]", "expected non-empty ASCII NFC string")
  if duplicate_ordinals(normalized):
    _issue(issues, "projection.duplicate_value", path, "values must be unique after NFC normalization")


def _validate_exact_object(value: Any, path: str, fields: set[str], issues: list[ValidationIssue]) -> bool:
  shape = inspect_closed_object(value, fields)
  if not shape.is_object:
    _issue(issues, "projection.invalid_json_type", path, "expected object")
    return False
  for field in sorted(shape.missing):
    _issue(issues, "projection.missing_field", f"{path}.{field}", "required field is missing")
  for field in sorted(shape.unexpected):
    _issue(issues, "projection.unexpected_field", f"{path}.{field}", "field is not in v1 contract")
  return shape.exact


def _validate_canonical_value(value: Any, path: str, issues: list[ValidationIssue]) -> None:
  """Admit runtime_request_values.v1: ASCII, signed int64, no float, depth 64."""
  for location in iter_value_locations(value, path, max_depth=MAX_CANONICAL_VALUE_DEPTH):
    item, where = location.value, location.path
    if location.depth_exceeded:
      _issue(issues, "projection.configuration_depth_exceeded", where, f"maximum depth is {MAX_CANONICAL_VALUE_DEPTH}")
    elif location.is_key:
      if not isinstance(item, str) or not item.isascii():
        _issue(issues, "projection.invalid_string_value", where, "configuration keys must be ASCII")
    elif item is None or isinstance(item, bool | list | dict):
      continue
    elif isinstance(item, int):
      if not low_level.INT64_MIN <= item <= low_level.INT64_MAX:
        _issue(issues, "projection.noncanonical_configuration", where, "integer outside signed 64-bit range")
    elif isinstance(item, float):
      _issue(issues, "projection.noncanonical_configuration", where, "floating-point values are forbidden")
    elif isinstance(item, str):
      if not item.isascii():
        _issue(issues, "projection.invalid_string_value", where, "configuration strings must be ASCII")
    else:
      _issue(issues, "projection.noncanonical_configuration", where, f"unsupported JSON type {type(item).__name__}")


def _lock_payload(lock: dict[str, Any]) -> dict[str, Any]:
  return {key: value for key, value in lock.items() if key not in {"canonical_json", "lock_sha256"}}


def catalog_lock_identity(lock: dict[str, Any]) -> str:
  issues = validate_catalog_lock(lock, check_identity=False)
  if issues:
    raise ContractError(issues)
  return low_level.canonical_sha256(_lock_payload(normalize_lock(lock)))


def validate_request(request: Any) -> list[ValidationIssue]:
  issues: list[ValidationIssue] = []
  required = {
    "schema_version", "request_id", "request_version", "contract_versions", "intent",
    "requested_profile", "required_capabilities", "required_policies", "configuration",
  }
  if not _validate_exact_object(request, "$", required, issues):
    return issues
  if request["schema_version"] != REQUEST_SCHEMA_VERSION:
    _issue(issues, "projection.unsupported_schema_version", "$.schema_version", REQUEST_SCHEMA_VERSION)
  _validate_exact_object(request["contract_versions"], "$.contract_versions", {"composition", "runtime", "content", "stage"}, issues)
  _validate_exact_object(request["intent"], "$.intent", {"simulation_id", "policy_id", "evaluation_id"}, issues)
  _validate_exact_object(request["requested_profile"], "$.requested_profile", {"profile_id", "profile_version"}, issues)
  def nested(path: str) -> Any:
    parent: Any = request
    for part in path.split("."):
      if not isinstance(parent, dict) or part not in parent:
        return None
      parent = parent[part]
    return parent
  for path in ("request_id", "intent.simulation_id", "intent.policy_id", "intent.evaluation_id",
               "requested_profile.profile_id"):
    value = nested(path)
    if not isinstance(value, str) or ID_RE.fullmatch(value) is None:
      _issue(issues, "projection.invalid_identifier", f"$.{path}", "expected stable identifier")
  for path in ("request_version", "requested_profile.profile_version",
               "contract_versions.composition", "contract_versions.runtime",
               "contract_versions.content", "contract_versions.stage"):
    value = nested(path)
    if not isinstance(value, str) or VERSION_RE.fullmatch(value) is None:
      _issue(issues, "projection.invalid_version", f"$.{path}", "expected semantic version")
  for field in ("required_capabilities", "required_policies"):
    _validate_string_array(request[field], f"$.{field}", issues)
  _validate_canonical_value(request["configuration"], "$.configuration", issues)
  try:
    low_level.normalize_value(request["configuration"], "$.configuration")
  except (TypeError, ValueError, UnicodeError, RecursionError) as error:
    _issue(issues, "projection.noncanonical_configuration", "$.configuration", str(error))
  return sorted(issues)


def validate_catalog_lock(lock: Any, *, check_identity: bool = True, request: Any | None = None) -> list[ValidationIssue]:
  issues: list[ValidationIssue] = []
  required = {
    "schema_version", "contract_version", "lock_id", "lock_version", "request_schema_version",
    "request_sha256", "authority_registry_sha256", "category_authorities", "entries", "canonicalization", "hash_algorithm",
    "canonical_json", "lock_sha256",
  }
  if not _validate_exact_object(lock, "$", required, issues):
    return issues
  if lock["schema_version"] != LOCK_SCHEMA_VERSION:
    _issue(issues, "projection.unsupported_schema_version", "$.schema_version", LOCK_SCHEMA_VERSION)
  if lock["contract_version"] != LOCK_CONTRACT_VERSION:
    _issue(issues, "projection.unsupported_contract_version", "$.contract_version", LOCK_CONTRACT_VERSION)
  if lock["request_schema_version"] != REQUEST_SCHEMA_VERSION:
    _issue(issues, "projection.request_schema_mismatch", "$.request_schema_version", REQUEST_SCHEMA_VERSION)
  for field in ("lock_id",):
    if not isinstance(lock[field], str) or ID_RE.fullmatch(lock[field]) is None:
      _issue(issues, "projection.invalid_identifier", f"$.{field}", "expected stable identifier")
  if not isinstance(lock["lock_version"], str) or VERSION_RE.fullmatch(lock["lock_version"]) is None:
    _issue(issues, "projection.invalid_version", "$.lock_version", "expected semantic version")
  if not isinstance(lock["request_sha256"], str) or HEX64_RE.fullmatch(lock["request_sha256"]) is None:
    _issue(issues, "projection.invalid_identity", "$.request_sha256", "expected SHA-256")
  authority_registry = default_authority_registry()
  # The lock is the consumer; its owner-pinned source objects and their exact
  # keys are registered independently of the lock's submitted digest fields.
  declarations = DeclarationIndex()
  lock_key = DeclarationKey(
    "runtime.catalog.lock",
    lock["lock_id"] if isinstance(lock["lock_id"], str) else "",
    lock["lock_version"] if isinstance(lock["lock_version"], str) else None,
  )
  declarations.register(Declaration(lock_key, "catalog_lock", "$"))
  registry_key = DeclarationKey("runtime.catalog.registry", AUTHORITY_REGISTRY_ID, AUTHORITY_REGISTRY_VERSION)
  declarations.register(Declaration(
    registry_key, "authority_registry", "repository.owner_authority_registry",
    content_pin=_semantic_pin(authority_registry["registry_sha256"]),
  ))
  if not isinstance(lock["authority_registry_sha256"], str) or HEX64_RE.fullmatch(lock["authority_registry_sha256"]) is None:
    _issue(issues, "projection.invalid_identity", "$.authority_registry_sha256", "expected SHA-256")
  elif not bind_references(declarations.snapshot(), [ExplicitReference(
    lock_key, "authority_registry", registry_key, "authority_registry", _semantic_pin(lock["authority_registry_sha256"]),
  )]).valid:
    _issue(issues, "projection.authority_registry_mismatch", "$.authority_registry_sha256", "does not match repository authority registry")
  if lock["canonicalization"] != CANONICALIZATION_ID or lock["hash_algorithm"] != HASH_ALGORITHM:
    _issue(issues, "projection.invalid_identity", "$.canonicalization", "identity algorithm mismatch")
  if not isinstance(lock["canonical_json"], str):
    _issue(issues, "projection.invalid_json_type", "$.canonical_json", "expected string")
  if not isinstance(lock["lock_sha256"], str) or HEX64_RE.fullmatch(lock["lock_sha256"]) is None:
    _issue(issues, "projection.invalid_identity", "$.lock_sha256", "expected SHA-256")
  if request is not None:
    request_issues = validate_request(request)
    if request_issues:
      issues.extend(ValidationIssue(issue.code, f"$.request{issue.path[1:]}", issue.detail) for issue in request_issues)
    else:
      request_key = DeclarationKey("runtime.composition.request", request["request_id"], request["request_version"])
      declarations.register(Declaration(
        request_key, "composition_request", "$.request", content_pin=_semantic_pin(request_identity(request)),
      ))
      if not isinstance(lock["request_sha256"], str) or not bind_references(
        declarations.snapshot(), [ExplicitReference(
          lock_key, "request", request_key, "composition_request", _semantic_pin(lock["request_sha256"]),
        )],
      ).valid:
        _issue(issues, "projection.request_identity_mismatch", "$.request_sha256", "does not match supplied request")
  authorities = lock["category_authorities"]
  entries = lock["entries"]
  if not isinstance(authorities, list) or not isinstance(entries, list) or not authorities or not entries:
    _issue(issues, "projection.invalid_json_type", "$.entries", "expected non-empty arrays")
    return sorted(issues)
  for index, authority in enumerate(authorities):
    if not inspect_closed_object(authority, {"category", "owner_id"}).exact:
      _issue(issues, "projection.invalid_authority", f"$.category_authorities[{index}]", "invalid authority")
      continue
    category, owner = authority["category"], authority["owner_id"]
    if not isinstance(category, str) or category not in CATEGORIES or not isinstance(owner, str) or ID_RE.fullmatch(owner) is None:
      _issue(issues, "projection.invalid_authority", f"$.category_authorities[{index}]", "invalid category or owner")
    elif owner != OWNER_AUTHORITY_BY_CATEGORY[category]:
      _issue(issues, "projection.owner_authority_mismatch", f"$.category_authorities[{index}].owner_id", "owner does not match repository authority")
    elif not _try_register(declarations, Declaration(
      _category_key(category), "category_authority", owner, index,
    )):
      _issue(issues, "projection.duplicate_value", f"$.category_authorities[{index}].category", "category has two owners")
  admitted_categories = {row.key.local_id for row in declarations.records if row.kind == "category_authority"}
  if admitted_categories != set(CATEGORIES):
    _issue(issues, "projection.invalid_authority", "$.category_authorities", "authority list must cover every admitted category")
  # Freeze authority metadata; declaration identity is not an admission grant.
  owner_declarations = declarations.snapshot()
  for index, entry in enumerate(entries):
    path = f"$.entries[{index}]"
    expected = {"category", "owner_id", "descriptor_id", "implementation_id", "implementation_version", "capabilities", "provenance", "trust_decision"}
    if not inspect_closed_object(entry, expected).exact:
      _issue(issues, "projection.invalid_entry", path, "invalid entry shape")
      continue
    category = entry["category"]
    descriptor_id = entry["descriptor_id"]
    key = _descriptor_key(category, descriptor_id) if isinstance(category, str) and isinstance(descriptor_id, str) else None
    if not isinstance(category, str) or category not in CATEGORIES:
      _issue(issues, "projection.unknown_category", f"{path}.category", "category is not admitted in v1")
    if key is not None and not _try_register(declarations, Declaration(
      key, "catalog_descriptor", path, index,
    )):
      _issue(issues, "projection.duplicate_entry", path, "descriptor is repeated")
    if isinstance(category, str):
      report = bind_references(owner_declarations, [ExplicitReference(
        lock_key, f"entry[{index}].owner", _category_key(category), "category_authority",
      )])
      owner = report.bindings.references[0].target.owner_ref if report.valid else None
      if owner != entry["owner_id"]:
        _issue(issues, "projection.owner_mismatch", path, "entry owner does not match category authority")
    for field in ("owner_id", "descriptor_id", "implementation_id"):
      if not isinstance(entry[field], str) or ID_RE.fullmatch(entry[field]) is None:
        _issue(issues, "projection.invalid_identifier", f"{path}.{field}", "expected stable identifier")
    if not isinstance(entry["implementation_version"], str) or VERSION_RE.fullmatch(entry["implementation_version"]) is None:
      _issue(issues, "projection.invalid_version", f"{path}.implementation_version", "expected semantic version")
    _validate_string_array(entry["capabilities"], f"{path}.capabilities", issues)
    if entry["trust_decision"] not in TRUST_DECISIONS:
      _issue(issues, "projection.unadmitted_implementation", f"{path}.trust_decision", "only admitted entries may be locked")
    provenance = entry["provenance"]
    if not inspect_closed_object(provenance, {"artifact_kind", "artifact_identity", "artifact_sha256"}).exact:
      _issue(issues, "projection.invalid_provenance", f"{path}.provenance", "invalid provenance shape")
    elif (
      provenance["artifact_kind"] not in ARTIFACT_KINDS
      or not isinstance(provenance["artifact_identity"], str)
      or not provenance["artifact_identity"]
      or not provenance["artifact_identity"].isascii()
      or low_level.normalize_nfc(provenance["artifact_identity"]) != provenance["artifact_identity"]
    ):
      _issue(issues, "projection.invalid_provenance", f"{path}.provenance", "invalid artifact provenance")
    elif provenance["artifact_sha256"] is not None and (
      not isinstance(provenance["artifact_sha256"], str) or HEX64_RE.fullmatch(provenance["artifact_sha256"]) is None
    ):
      _issue(issues, "projection.invalid_provenance", f"{path}.provenance.artifact_sha256", "expected SHA-256 or null")
    elif provenance["artifact_kind"] in {"native_package", "cordis_package"} and (
      not isinstance(provenance["artifact_sha256"], str)
      or HEX64_RE.fullmatch(provenance["artifact_sha256"]) is None
    ):
      _issue(
        issues,
        "projection.provenance_hash_required",
        f"{path}.provenance.artifact_sha256",
        "native_package and cordis_package provenance must carry a SHA-256",
      )
  if request is not None and not any(issue.path.startswith("$.request") for issue in issues):
    locked_categories = {
      entry["category"] for entry in entries
      if isinstance(entry, dict) and isinstance(entry.get("category"), str)
    }
    missing_categories = sorted(set(CATEGORIES) - locked_categories)
    for category in missing_categories:
      _issue(
        issues,
        "projection.missing_category",
        "$.entries",
        f"request-bound lock must admit category {category}",
      )
    admitted_capabilities: set[str] = set()
    for entry in entries:
      if isinstance(entry, dict) and isinstance(entry.get("capabilities"), list):
        admitted_capabilities.update(
          capability for capability in entry["capabilities"] if isinstance(capability, str)
        )
    required_capabilities = request.get("required_capabilities", []) if isinstance(request, dict) else []
    if isinstance(required_capabilities, list):
      for capability in sorted(set(required_capabilities) - admitted_capabilities):
        _issue(
          issues,
          "projection.unmet_capability",
          "$.entries",
          f"request capability {capability} is not covered by the admitted catalog lock",
        )
  if not issues:
    try:
      normalized = normalize_lock(lock)
      if check_identity:
        expected_json = low_level.canonical_json_bytes(_lock_payload(normalized)).decode("utf-8")
        if lock["canonical_json"] != expected_json:
          _issue(issues, "projection.canonical_bytes_mismatch", "$.canonical_json", "does not match canonical lock payload")
        if lock["lock_sha256"] != low_level.canonical_sha256(_lock_payload(normalized)):
          _issue(issues, "projection.identity_mismatch", "$.lock_sha256", "does not match canonical lock payload")
    except (TypeError, ValueError, KeyError, UnicodeError) as error:
      _issue(issues, "projection.noncanonical_lock", "$", str(error))
  return sorted(issues)


def default_request() -> dict[str, Any]:
  return {
    "schema_version": REQUEST_SCHEMA_VERSION,
    "request_id": "default.experiment",
    "request_version": "1.0.0",
    "contract_versions": {"composition": "1.0.0", "runtime": "1.0.0", "content": "1.0.0", "stage": "1.0.0"},
    "intent": {"simulation_id": "default.simulation", "policy_id": "default.policy", "evaluation_id": "default.evaluation"},
    "requested_profile": {"profile_id": "builtin.default_compatibility", "profile_version": "1.0.0"},
    "required_capabilities": ["deterministic.step", "runtime.world_batch.cpu"],
    "required_policies": ["native_step_authority", "no_mid_episode_truth_reconfiguration"],
    "configuration": {"seed": 42, "time_step_ns": 16666667},
  }


def default_entries() -> list[dict[str, Any]]:
  def entry(
    category: str,
    owner: str,
    descriptor: str,
    implementation: str,
    capabilities: str | list[str],
  ) -> dict[str, Any]:
    capability_values = [capabilities] if isinstance(capabilities, str) else list(capabilities)
    return {
      "category": category,
      "owner_id": owner,
      "descriptor_id": descriptor,
      "implementation_id": implementation,
      "implementation_version": "1.0.0",
      "capabilities": capability_values,
      "provenance": {"artifact_kind": "repository_builtin", "artifact_identity": "echelon-forge-source-tree", "artifact_sha256": None},
      "trust_decision": "admitted",
    }
  return [
    entry("model", "owner.model", "builtin.default.models", "echelon_forge.native_builtin", "simulation.model.default"),
    entry(
      "system",
      "owner.scheduler",
      "builtin.default.system_graph",
      "echelon_forge.native_builtin",
      ["deterministic.step", "simulation.system.default"],
    ),
    entry("backend", "owner.backend", "builtin.backend.flecs_cpu", "echelon_forge.native_builtin", "runtime.world_batch.cpu"),
    entry("domain", "owner.domain", "builtin.domain.combined", "echelon_forge.native_builtin", "domain.combined"),
    entry("evidence", "owner.evidence", "builtin.composition.evidence", "echelon_forge.native_builtin", "runtime.composition.evidence"),
    entry("security", "owner.security", "builtin.repository.admission", "echelon_forge.native_builtin", "runtime.repository_builtin"),
  ]


def build_catalog_lock(request: dict[str, Any], entries: list[dict[str, Any]], *, lock_id: str = "default.admitted_catalog", lock_version: str = "1.0.0") -> dict[str, Any]:
  issues = validate_request(request)
  if issues:
    raise ContractError(issues)
  if not isinstance(entries, list) or not entries:
    raise ContractError([ValidationIssue("projection.invalid_json_type", "$.entries", "expected non-empty array")])
  normalized_entries: list[dict[str, Any]] = []
  entry_issues: list[ValidationIssue] = []
  expected_entry_fields = {
    "category", "owner_id", "descriptor_id", "implementation_id",
    "implementation_version", "capabilities", "provenance", "trust_decision",
  }
  for index, row in enumerate(entries):
    path = f"$.entries[{index}]"
    if not isinstance(row, dict):
      entry_issues.append(ValidationIssue("projection.invalid_entry", path, "expected object"))
      continue
    try:
      normalized = _normalize_entry(row)
    except (TypeError, ValueError, KeyError, OverflowError, UnicodeError) as error:
      entry_issues.append(ValidationIssue("projection.invalid_entry", path, str(error)))
      continue
    if not inspect_closed_object(normalized, expected_entry_fields).exact:
      entry_issues.append(ValidationIssue("projection.invalid_entry", path, "invalid entry shape"))
      continue
    if not isinstance(normalized["category"], str) or not isinstance(normalized["owner_id"], str):
      entry_issues.append(ValidationIssue("projection.invalid_entry", path, "category and owner_id must be strings"))
      continue
    normalized_entries.append(normalized)
  if entry_issues:
    raise ContractError(sorted(entry_issues))
  categories = sorted({row["category"] for row in normalized_entries}, key=lambda value: value.encode("utf-8"))
  unknown_categories = sorted(set(categories) - set(CATEGORIES))
  if unknown_categories:
    raise ContractError([ValidationIssue("projection.unknown_category", "$.entries", f"unknown category: {category}") for category in unknown_categories])
  invalid_owners = [
    ValidationIssue("projection.owner_authority_mismatch", f"$.entries[{index}].owner_id", "owner does not match repository authority")
    for index, row in enumerate(normalized_entries)
    if row["owner_id"] != OWNER_AUTHORITY_BY_CATEGORY[row["category"]]
  ]
  if invalid_owners:
    raise ContractError(invalid_owners)
  authorities = [
    {"category": category, "owner_id": OWNER_AUTHORITY_BY_CATEGORY[category]}
    for category in CATEGORIES
  ]
  authority_registry = default_authority_registry()
  payload: dict[str, Any] = {
    "schema_version": LOCK_SCHEMA_VERSION,
    "contract_version": LOCK_CONTRACT_VERSION,
    "lock_id": lock_id,
    "lock_version": lock_version,
    "request_schema_version": REQUEST_SCHEMA_VERSION,
    "request_sha256": request_identity(request),
    "authority_registry_sha256": authority_registry["registry_sha256"],
    "category_authorities": authorities,
    "entries": normalized_entries,
    "canonicalization": CANONICALIZATION_ID,
    "hash_algorithm": HASH_ALGORITHM,
  }
  candidate = payload | {"canonical_json": "", "lock_sha256": "0" * 64}
  issues = validate_catalog_lock(candidate, check_identity=False, request=request)
  if issues:
    raise ContractError(issues)
  normalized = normalize_lock(payload | {"canonical_json": "", "lock_sha256": ""})
  payload["canonical_json"] = low_level.canonical_json_bytes(_lock_payload(normalized)).decode("utf-8")
  payload["lock_sha256"] = low_level.canonical_sha256(_lock_payload(normalized))
  return normalize_lock(payload)


def projection_invalid_matrix(request_fixture_name: str, lock_fixture_name: str) -> dict[str, Any]:
  """Build the existing projection negative fixture with caller-owned names."""
  return {
    "request_fixture": request_fixture_name,
    "lock_fixture": lock_fixture_name,
    "cases": [
      {"id": "request_unknown_field", "artifact": "request", "path": "/unknown", "value": True, "code": "projection.unexpected_field"},
      {"id": "request_duplicate_capability", "artifact": "request", "path": "/required_capabilities", "value": ["deterministic.step", "deterministic.step"], "code": "projection.duplicate_value"},
      {"id": "lock_unknown_category", "artifact": "lock", "path": "/entries/0/category", "value": "plugin", "code": "projection.unknown_category"},
      {"id": "lock_owner_mismatch", "artifact": "lock", "path": "/entries/0/owner_id", "value": "owner.other", "code": "projection.owner_mismatch"},
      {"id": "lock_unadmitted", "artifact": "lock", "path": "/entries/0/trust_decision", "value": "quarantined", "code": "projection.unadmitted_implementation"},
      {"id": "lock_identity_mismatch", "artifact": "lock", "path": "/lock_sha256", "value": "0" * 64, "code": "projection.identity_mismatch"},
    ],
  }
