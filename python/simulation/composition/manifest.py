"""Pure value owner for the host-neutral Runtime manifest v1 contract.

Owns schema generation, normalization, diagnostics, dependency construction,
and default compatibility authoring. Does not read files, import tooling,
construct runtime providers, or execute stages. Runtime v1 NFC/int64/UTF-8
identity remains separate from Authority v2.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
import re
from typing import Any, Iterable

from echelon_forge_sdk.composition.identity import (
  SORTED_UTF8_JSON_V1 as CANONICALIZATION_ID,
  INT64_MIN,
  INT64_MAX,
  canonical_v1_bytes as canonical_json_bytes,
  canonical_v1_sha256 as canonical_sha256,
  normalize_v1_nfc as normalize_nfc,
  normalize_v1_value as normalize_value,
)
from echelon_forge_sdk.composition.declarations import (
  Declaration, DeclarationError, DeclarationIndex, DeclarationKey, FrozenDeclarations,
)
from echelon_forge_sdk.composition.references import ExplicitReference, RequiredSlots, bind_references
from echelon_forge_sdk.composition.graph import DagReport, DependencyEdge, order_dependencies
from python.simulation.composition._native_registry_metadata_generated import REGISTRY_METADATA
from python.simulation.composition.registry_metadata import ComponentRegistration, RegistryMetadata
from python.simulation.composition._header_emission import cpp_raw_string_chunks
from python.simulation.composition.contract_shapes import (
  ASCII_PATTERN,
  ContractIssuesError,
  ValidationIssue,
  append_issue,
  duplicate_ordinals,
  inspect_closed_object,
  iter_value_locations,
  object_schema as _object_schema,
  string_array_schema,
  string_schema as _string_schema,
)


SCHEMA_VERSION = "echelon_forge.simulation_composition_manifest.v1"
RESOLVED_SCHEMA_VERSION = "echelon_forge.resolved_simulation_composition.v1"
COMPOSITION_CONTRACT_VERSION = "1.0.0"
RESOLVER_CONTRACT_VERSION = "echelon_forge.simulation_composition_resolver.v1"
HASH_ALGORITHM = "sha256"
BACKEND_SERVICE_KEY = "runtime.world_batch_backend"

ID_RE = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

SCOPE_ORDER = ("application", "backend", "batch", "world", "episode")
SCOPE_PARENT = {
  "application": None,
  "backend": "application",
  "batch": "backend",
  "world": "batch",
  "episode": "world",
}

SERVICE_KEYS = (
  "simulation.environment.model",
  "simulation.unit_factory",
  "simulation.effects.model",
  "simulation.sensor.model",
  "simulation.acoustic.model",
  "simulation.control.model",
  "simulation.guidance.model",
  "runtime.engagement_event_recorder",
  "runtime.engagement_event_store",
  "runtime.weapon_release.damage_bridge",
  "runtime.weapon_release.service",
  BACKEND_SERVICE_KEY,
  "runtime.composition_evidence_sink",
)

ERROR_CODES = (
  "composition.invalid_json_type",
  "composition.unsupported_schema_version",
  "composition.missing_field",
  "composition.unexpected_field",
  "composition.invalid_identifier",
  "composition.invalid_version",
  "composition.duplicate_id",
  "composition.duplicate_value",
  "composition.unknown_plugin",
  "composition.unknown_provider",
  "composition.unknown_consumer",
  "composition.unknown_service",
  "composition.service_not_offered",
  "composition.missing_service_binding",
  "composition.ambiguous_service_binding",
  "composition.scope_capture_violation",
  "composition.provider_conflict",
  "composition.provider_dependency_cycle",
  "composition.unknown_component",
  "composition.unknown_system_dependency",
  "composition.system_conflict",
  "composition.system_dependency_cycle",
  "composition.backend_provider_mismatch",
  "composition.invalid_scope_policy",
  "composition.invalid_reconfiguration_policy",
  "composition.invalid_evidence_policy",
  "composition.noncanonical_number",
)


class ContractError(ContractIssuesError):
  """Raised when resolution is requested for an invalid manifest."""


def _string_array(*, min_items: int = 0) -> dict[str, Any]:
  # v1 manifest schemas explicitly include minItems, including zero.
  return string_array_schema(min_items=min_items)


def manifest_schema() -> dict[str, Any]:
  identifier = _string_schema(pattern=ID_RE.pattern, max_length=128)
  version = _string_schema(pattern=VERSION_RE.pattern)
  canonical_value: dict[str, Any] = {
    "oneOf": [
      {"type": "null"},
      {"type": "boolean"},
      {"type": "integer", "minimum": INT64_MIN, "maximum": INT64_MAX},
      {"type": "string", "pattern": ASCII_PATTERN},
      {"type": "array", "items": {"$ref": "#/$defs/canonical_value"}},
      {
        "type": "object",
        "propertyNames": {"pattern": ASCII_PATTERN},
        "additionalProperties": {"$ref": "#/$defs/canonical_value"},
      },
    ]
  }

  plugin = _object_schema(
    {
      "plugin_id": identifier,
      "implementation_id": identifier,
      "plugin_version": version,
      "composition_contract_range": _string_schema(),
      "host_support": {
        "type": "array",
        "items": {"enum": ["native", "cordis"]},
        "minItems": 1,
        "uniqueItems": True,
      },
      "determinism_class": {
        "enum": ["truth_affecting_deterministic", "diagnostics_only"]
      },
      "artifact": _object_schema(
        {
          "kind": {"enum": ["repository_builtin", "native_package", "cordis_package"]},
          "identity": _string_schema(),
          "sha256": {"type": ["string", "null"], "pattern": HEX64_RE.pattern},
        }
      ),
      "required_capabilities": _string_array(),
      "conflicts": _string_array(),
      "configuration": {"$ref": "#/$defs/canonical_value"},
    }
  )

  provider = _object_schema(
    {
      "provider_id": identifier,
      "plugin_id": identifier,
      "implementation_version": version,
      "scope": {"enum": list(SCOPE_ORDER)},
      "cardinality": {"enum": ["one_per_scope"]},
      "offered_services": _string_array(min_items=1),
      "required_services": _string_array(),
      "required_capabilities": _string_array(),
      "conflicts": _string_array(),
      "after_provider_ids": _string_array(),
      "restart_policy": {
        "enum": ["rebuild_scope_generation", "process_restart", "diagnostics_restart"]
      },
      "teardown_policy": {"enum": ["reverse_dependency_order"]},
      "configuration": {"$ref": "#/$defs/canonical_value"},
    }
  )

  service_binding = _object_schema(
    {
      "consumer_kind": {"enum": ["provider", "system"]},
      "consumer_id": identifier,
      "service_key": _string_schema(),
      "provider_id": identifier,
    }
  )

  component = _object_schema(
    {
      "component_id": _string_schema(),
      "plugin_id": identifier,
      "registration_id": identifier,
    }
  )

  system = _object_schema(
    {
      "contribution_id": identifier,
      "plugin_id": identifier,
      "registration_factory_id": identifier,
      "domain": {
        "enum": ["common", "air", "naval", "ground", "cross_domain", "diagnostics"]
      },
      "required_services": _string_array(),
      "required_components": _string_array(),
      "provided_components": _string_array(),
      "semantic_stage_ids": _string_array(),
      "executable_node_ids": _string_array(),
      "read_state_shards": _string_array(),
      "write_state_shards": _string_array(),
      "required_barriers": _string_array(),
      "required_capabilities": _string_array(),
      "conflicts": _string_array(),
      "after": _string_array(),
      "before": _string_array(),
    }
  )

  scope_policy = _object_schema(
    {
      "scope": {"enum": list(SCOPE_ORDER)},
      "parent_scope": {"type": ["string", "null"], "enum": [*SCOPE_ORDER, None]},
      "cardinality": {"enum": ["singleton", "one_per_parent"]},
      "rebuild_trigger": _string_schema(),
    }
  )

  schema = _object_schema(
    {
      "schema_version": {"const": SCHEMA_VERSION},
      "composition_id": identifier,
      "contract_versions": _object_schema(
        {
          "composition": {"const": COMPOSITION_CONTRACT_VERSION},
          "runtime": version,
          "content": version,
          "stage": version,
        }
      ),
      "requested_profile": _object_schema(
        {"profile_id": identifier, "profile_version": version}
      ),
      "plugins": {"type": "array", "items": plugin, "minItems": 1},
      "providers": {"type": "array", "items": provider, "minItems": 1},
      "service_bindings": {"type": "array", "items": service_binding},
      "component_contributions": {"type": "array", "items": component},
      "system_contributions": {"type": "array", "items": system},
      "backend_request": _object_schema(
        {
          "backend_profile_id": identifier,
          "provider_id": identifier,
          "required_capabilities": _string_array(),
        }
      ),
      "scope_policies": {
        "type": "array",
        "items": scope_policy,
        "minItems": len(SCOPE_ORDER),
        "maxItems": len(SCOPE_ORDER),
      },
      "reconfiguration_policy": _object_schema(
        {
          "truth_affecting_change": {"const": "rebuild_scope_generation"},
          "active_episode_change": {"const": "forbidden"},
          "allowed_barriers": _string_array(min_items=1),
        }
      ),
      "evidence_policy": _object_schema(
        {
          "canonicalization": {"const": CANONICALIZATION_ID},
          "hash_algorithm": {"const": HASH_ALGORITHM},
          "include_provider_versions": {"const": True},
          "include_graph_hash": {"const": True},
          "include_scope_generations": {"const": True},
        }
      ),
      "compatibility_claims": _string_array(),
    }
  )
  schema.update(
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "$id": (
        "https://echelon-forge.local/contracts/"
        "simulation_composition_manifest.v1.schema.json"
      ),
      "title": "Echelon Forge Simulation Composition Manifest v1",
      "$comment": (
        "JSON Schema treats 1.0 as an integer by mathematical value. Consumers MUST also run "
        "the executable lexical-number validator, which rejects fraction/exponent tokens. "
        "The v1 native admission subset accepts ASCII text only; ASCII is already NFC, while "
        "full Unicode NFC admission remains closed until every producer links one normalizer."
      ),
      "$defs": {"canonical_value": canonical_value},
    }
  )
  return schema


def resolved_schema() -> dict[str, Any]:
  manifest = manifest_schema()
  manifest.pop("$schema", None)
  manifest.pop("$id", None)
  manifest.pop("title", None)
  manifest.pop("$comment", None)
  definitions = manifest.pop("$defs")
  return {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": (
      "https://echelon-forge.local/contracts/"
      "resolved_simulation_composition.v1.schema.json"
    ),
    "title": "Echelon Forge Resolved Simulation Composition v1",
    "$defs": definitions,
    "type": "object",
    "additionalProperties": False,
    "properties": {
      "schema_version": {"const": RESOLVED_SCHEMA_VERSION},
      "resolver_contract_version": {"const": RESOLVER_CONTRACT_VERSION},
      "requested_manifest_sha256": {"type": "string", "pattern": HEX64_RE.pattern},
      "resolved_manifest_sha256": {"type": "string", "pattern": HEX64_RE.pattern},
      "provider_construction_order": _string_array(),
      "system_registration_order": _string_array(),
      "manifest": manifest,
    },
    "required": [
      "schema_version",
      "resolver_contract_version",
      "requested_manifest_sha256",
      "resolved_manifest_sha256",
      "provider_construction_order",
      "system_registration_order",
      "manifest",
    ],
  }


def _sorted_unique_strings(values: Any) -> list[str]:
  if not isinstance(values, list):
    return values
  normalized = [normalize_nfc(value) for value in values]
  if duplicate_ordinals(normalized):
    raise ValueError("duplicate string after Unicode NFC normalization")
  return sorted(normalized, key=lambda value: value.encode("utf-8"))


def normalize_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
  normalized = normalize_value(deepcopy(manifest), "$")

  for plugin in normalized.get("plugins", []):
    for field in ("host_support", "required_capabilities", "conflicts"):
      plugin[field] = _sorted_unique_strings(plugin.get(field, []))
  normalized["plugins"] = sorted(
    normalized.get("plugins", []), key=lambda row: row.get("plugin_id", "").encode("utf-8")
  )

  for provider in normalized.get("providers", []):
    for field in (
      "offered_services",
      "required_services",
      "required_capabilities",
      "conflicts",
      "after_provider_ids",
    ):
      provider[field] = _sorted_unique_strings(provider.get(field, []))
  normalized["providers"] = sorted(
    normalized.get("providers", []),
    key=lambda row: row.get("provider_id", "").encode("utf-8"),
  )

  normalized["service_bindings"] = sorted(
    normalized.get("service_bindings", []),
    key=lambda row: (
      row.get("consumer_kind", "").encode("utf-8"),
      row.get("consumer_id", "").encode("utf-8"),
      row.get("service_key", "").encode("utf-8"),
      row.get("provider_id", "").encode("utf-8"),
    ),
  )
  normalized["component_contributions"] = sorted(
    normalized.get("component_contributions", []),
    key=lambda row: row.get("component_id", "").encode("utf-8"),
  )

  set_fields = (
    "required_services",
    "required_components",
    "provided_components",
    "semantic_stage_ids",
    "executable_node_ids",
    "read_state_shards",
    "write_state_shards",
    "required_barriers",
    "required_capabilities",
    "conflicts",
    "after",
    "before",
  )
  for system in normalized.get("system_contributions", []):
    for field in set_fields:
      system[field] = _sorted_unique_strings(system.get(field, []))
  normalized["system_contributions"] = sorted(
    normalized.get("system_contributions", []),
    key=lambda row: row.get("contribution_id", "").encode("utf-8"),
  )

  normalized["scope_policies"] = sorted(
    normalized.get("scope_policies", []),
    key=lambda row: SCOPE_ORDER.index(row.get("scope"))
    if row.get("scope") in SCOPE_ORDER
    else len(SCOPE_ORDER),
  )
  if isinstance(normalized.get("backend_request"), dict):
    normalized["backend_request"]["required_capabilities"] = _sorted_unique_strings(
      normalized["backend_request"].get("required_capabilities", [])
    )
  if isinstance(normalized.get("reconfiguration_policy"), dict):
    normalized["reconfiguration_policy"]["allowed_barriers"] = _sorted_unique_strings(
      normalized["reconfiguration_policy"].get("allowed_barriers", [])
    )
  normalized["compatibility_claims"] = _sorted_unique_strings(
    normalized.get("compatibility_claims", [])
  )
  return normalized


def _issue(issues: list[ValidationIssue], code: str, path: str, detail: Any) -> None:
  append_issue(issues, str(code), str(path), str(detail))


def _validate_ascii_text(issues: list[ValidationIssue], value: Any, path: str) -> None:
  for location in iter_value_locations(value, path):
    if isinstance(location.value, str) and not location.value.isascii():
      _issue(
        issues,
        "composition.invalid_json_type",
        location.path.removesuffix(f".{location.value}") if location.is_key else location.path,
        "v1 native admission accepts ASCII object keys only"
        if location.is_key else "v1 native admission accepts ASCII text only",
      )


def _validate_identifier(
  issues: list[ValidationIssue], value: Any, path: str, *, version: bool = False
) -> None:
  if not isinstance(value, str) or not value:
    _issue(issues, "composition.invalid_json_type", path, "expected non-empty string")
    return
  pattern = VERSION_RE if version else ID_RE
  if pattern.fullmatch(value) is None:
    code = "composition.invalid_version" if version else "composition.invalid_identifier"
    _issue(issues, code, path, f"value {value!r} does not match {pattern.pattern}")
  elif not version and len(value) > 128:
    _issue(issues, "composition.invalid_identifier", path, "identifier exceeds 128 characters")


def _validate_string_array(
  issues: list[ValidationIssue],
  values: Any,
  path: str,
  *,
  min_items: int = 0,
  allowed: set[str] | None = None,
) -> bool:
  if not isinstance(values, list):
    _issue(issues, "composition.invalid_json_type", path, "expected array")
    return False
  if len(values) < min_items:
    _issue(issues, "composition.invalid_json_type", path, f"expected at least {min_items} entries")
  valid = True
  for index, value in enumerate(values):
    item_path = f"{path}[{index}]"
    if not isinstance(value, str) or not value:
      _issue(issues, "composition.invalid_json_type", item_path, "expected non-empty string")
      valid = False
      continue
    if allowed is not None and value not in allowed:
      _issue(issues, "composition.invalid_json_type", item_path, f"unsupported value {value!r}")
      valid = False

  def marker(value: Any) -> str:
    marker_value = normalize_nfc(value) if isinstance(value, str) else value
    return json.dumps(marker_value, sort_keys=True, ensure_ascii=False)

  for index in duplicate_ordinals(values, key=marker):
    value = values[index]
    item_path = f"{path}[{index}]"
    if isinstance(value, str) and value:
      _issue(issues, "composition.duplicate_value", item_path, "duplicate after Unicode NFC")
      valid = False
    detail = (
      f"duplicate value {value!r} after Unicode NFC normalization"
      if isinstance(value, str) else f"duplicate value {value!r}"
    )
    _issue(issues, "composition.duplicate_value", item_path, detail)
  return valid


def _required_fields(
  issues: list[ValidationIssue], value: Any, path: str, expected: set[str]
) -> bool:
  shape = inspect_closed_object(value, expected)
  if not shape.is_object:
    _issue(issues, "composition.invalid_json_type", path, "expected object")
    return False
  for field in sorted(shape.missing):
    _issue(issues, "composition.missing_field", f"{path}.{field}", "field is required")
  for field in sorted(shape.unexpected):
    _issue(issues, "composition.unexpected_field", f"{path}.{field}", "field is not allowed")
  return shape.has_required_fields


def _declaration_key(kind: str, identifier: str) -> DeclarationKey:
  # Runtime reference spelling is exact (valid identifiers are ASCII). NFC
  # collisions among rejected spellings are an independent owner diagnostic.
  return DeclarationKey(f"runtime.{kind}", identifier)


def _register_declaration(
  declarations: DeclarationIndex, authored_ids: list[str], kind: str,
  identifier: Any, ordinal: int, path: str,
) -> bool | None:
  if not isinstance(identifier, str):
    return None
  authored_ids.append(identifier)
  try:
    declarations.register(Declaration(_declaration_key(kind, identifier), kind, path, ordinal))
  except DeclarationError as error:
    if error.diagnostic.code != "kernel.declaration.duplicate":
      raise
    # The owner reports filtered declaration ordinals, including NFC-only
    # collisions, below. Duplicate declarations never replace the first row.
    return False
  return True


def _diagnose_declaration_collisions(
  issues: list[ValidationIssue], authored_ids: list[str], collection: str,
) -> None:
  for ordinal in duplicate_ordinals(authored_ids, key=normalize_nfc):
    _issue(issues, "composition.duplicate_id", f"$.{collection}[{ordinal}]",
           f"duplicate value {authored_ids[ordinal]!r} after Unicode NFC normalization")
  authored_ids.clear()


def _find_declaration(
  declarations: DeclarationIndex | FrozenDeclarations, kind: str, identifier: Any,
) -> Declaration | None:
  # An unhashable JSON field historically failed aggregate manifest shape
  # admission before its lookup diagnostic could be emitted, unlike a scalar
  # wrong-type value. Preserve that owner diagnostic without another registry.
  hash(identifier)
  return declarations.find(_declaration_key(kind, identifier)) if isinstance(identifier, str) else None


def _strings(value: Any) -> list[str]:
  # Offered-service policy only examines string entries in actual arrays.
  return [entry for entry in value if isinstance(entry, str)] if isinstance(value, list) else []


def _reference_items(value: Any) -> Iterable[Any]:
  """Preserve v1 diagnostics on malformed fields after owner shape rejection.

  Strings and object keys were historically visited as iterable occurrences;
  non-iterable fields or unhashable occurrences trigger the aggregate malformed
  value issue. This never admits a malformed array or changes successful inputs.
  """
  for item in value:
    hash(item)
    yield item


@dataclass(frozen=True)
class _ManifestAnalysis:
  issues: list[ValidationIssue]
  provider_graph: DagReport = DagReport()
  system_graph: DagReport = DagReport()


def _scope_can_supply(provider_scope: str, consumer_scope: str) -> bool:
  if provider_scope not in SCOPE_ORDER or consumer_scope not in SCOPE_ORDER:
    return False
  return SCOPE_ORDER.index(provider_scope) <= SCOPE_ORDER.index(consumer_scope)


def _dependency_issues(
  report: DagReport, *, provider: bool, malformed_nodes: frozenset[str] = frozenset(),
) -> list[ValidationIssue]:
  """Present common graph facts using the Runtime owner's diagnostic vocabulary."""
  path = "$.providers" if provider else "$.system_contributions"
  issues: list[ValidationIssue] = []
  for issue in report.issues:
    # The graph's invalid-node facts about an already diagnosed malformed
    # identifier were not separately exposed by v1. Unexpected common graph
    # failures on well-formed identities still reject rather than publishing
    # a partial order.
    if issue.code in {"kernel.graph.invalid_node", "kernel.graph.unknown_endpoint"} and issue.subject in malformed_nodes:
      continue
    if issue.code == "kernel.graph.cycle":
      code = (
        "composition.provider_dependency_cycle"
        if provider else "composition.system_dependency_cycle"
      )
      detail = ",".join(report.residual)
    elif issue.code == "kernel.graph.duplicate_node":
      code, detail = "composition.duplicate_id", issue.subject
    elif issue.code == "kernel.graph.unknown_endpoint":
      code = (
        "composition.unknown_provider" if provider else "composition.unknown_system_dependency"
      )
      detail = issue.subject
    elif issue.code == "kernel.graph.invalid_node":
      code, detail = "composition.invalid_identifier", issue.subject
    else:
      raise RuntimeError(f"unexpected dependency graph issue: {issue.code}")
    issues.append(ValidationIssue(code, path, detail))
  return issues


def _analyze_manifest_impl(manifest: Any) -> _ManifestAnalysis:
  issues: list[ValidationIssue] = []
  # Schema emission and executable closed-object checks read the same
  # owner declarations. The executable validator still owns all semantic,
  # lexical-number, conflict and scope checks independently of JSON Schema.
  schema = manifest_schema()
  properties = schema["properties"]
  top_fields = set(schema["required"])
  if not _required_fields(issues, manifest, "$", top_fields):
    return _ManifestAnalysis(sorted(issues))
  _validate_ascii_text(issues, manifest, "$")

  if manifest["schema_version"] != SCHEMA_VERSION:
    _issue(
      issues,
      "composition.unsupported_schema_version",
      "$.schema_version",
      f"expected {SCHEMA_VERSION}",
    )
  _validate_identifier(issues, manifest["composition_id"], "$.composition_id")

  contract_fields = set(properties["contract_versions"]["required"])
  if _required_fields(issues, manifest["contract_versions"], "$.contract_versions", contract_fields):
    for field in sorted(contract_fields):
      _validate_identifier(
        issues,
        manifest["contract_versions"][field],
        f"$.contract_versions.{field}",
        version=True,
      )
    if manifest["contract_versions"]["composition"] != COMPOSITION_CONTRACT_VERSION:
      _issue(
        issues,
        "composition.unsupported_schema_version",
        "$.contract_versions.composition",
        f"expected {COMPOSITION_CONTRACT_VERSION}",
      )

  profile_fields = set(properties["requested_profile"]["required"])
  if _required_fields(issues, manifest["requested_profile"], "$.requested_profile", profile_fields):
    _validate_identifier(issues, manifest["requested_profile"]["profile_id"], "$.requested_profile.profile_id")
    _validate_identifier(
      issues,
      manifest["requested_profile"]["profile_version"],
      "$.requested_profile.profile_version",
      version=True,
    )

  plugin_properties = properties["plugins"]["items"]
  plugin_fields = set(plugin_properties["required"])
  provider_fields = set(properties["providers"]["items"]["required"])
  binding_fields = set(properties["service_bindings"]["items"]["required"])
  component_fields = set(properties["component_contributions"]["items"]["required"])
  system_fields = set(properties["system_contributions"]["items"]["required"])

  plugins = manifest["plugins"] if isinstance(manifest["plugins"], list) else []
  providers = manifest["providers"] if isinstance(manifest["providers"], list) else []
  bindings = (
    manifest["service_bindings"] if isinstance(manifest["service_bindings"], list) else []
  )
  components = (
    manifest["component_contributions"]
    if isinstance(manifest["component_contributions"], list)
    else []
  )
  systems = (
    manifest["system_contributions"]
    if isinstance(manifest["system_contributions"], list)
    else []
  )

  if not isinstance(manifest["plugins"], list):
    _issue(issues, "composition.invalid_json_type", "$.plugins", "expected array")
  if not isinstance(manifest["providers"], list):
    _issue(issues, "composition.invalid_json_type", "$.providers", "expected array")
  for field in (
    "service_bindings",
    "component_contributions",
    "system_contributions",
    "scope_policies",
  ):
    if not isinstance(manifest[field], list):
      _issue(issues, "composition.invalid_json_type", f"$.{field}", "expected array")

  declarations = DeclarationIndex()
  authored_ids: list[str] = []
  for index, plugin in enumerate(plugins):
    path = f"$.plugins[{index}]"
    if not _required_fields(issues, plugin, path, plugin_fields):
      continue
    _validate_identifier(issues, plugin["plugin_id"], f"{path}.plugin_id")
    _validate_identifier(issues, plugin["implementation_id"], f"{path}.implementation_id")
    _validate_identifier(issues, plugin["plugin_version"], f"{path}.plugin_version", version=True)
    _register_declaration(declarations, authored_ids, "plugin", plugin["plugin_id"], index, path)
    if not isinstance(plugin["composition_contract_range"], str) or not plugin[
      "composition_contract_range"
    ]:
      _issue(
        issues,
        "composition.invalid_json_type",
        f"{path}.composition_contract_range",
        "expected non-empty string",
      )
    _validate_string_array(
      issues,
      plugin["host_support"],
      f"{path}.host_support",
      min_items=1,
      allowed={"native", "cordis"},
    )
    for field in ("required_capabilities", "conflicts"):
      _validate_string_array(issues, plugin[field], f"{path}.{field}")
    if plugin["determinism_class"] not in {
      "truth_affecting_deterministic",
      "diagnostics_only",
    }:
      _issue(
        issues,
        "composition.invalid_json_type",
        f"{path}.determinism_class",
        "unknown determinism class",
      )
    artifact_fields = set(plugin_properties["properties"]["artifact"]["required"])
    if _required_fields(issues, plugin["artifact"], f"{path}.artifact", artifact_fields):
      artifact = plugin["artifact"]
      if artifact["kind"] not in {"repository_builtin", "native_package", "cordis_package"}:
        _issue(issues, "composition.invalid_json_type", f"{path}.artifact.kind", artifact["kind"])
      if not isinstance(artifact["identity"], str) or not artifact["identity"]:
        _issue(
          issues,
          "composition.invalid_json_type",
          f"{path}.artifact.identity",
          "expected non-empty string",
        )
      if artifact["sha256"] is not None and (
        not isinstance(artifact["sha256"], str) or HEX64_RE.fullmatch(artifact["sha256"]) is None
      ):
        _issue(issues, "composition.invalid_identifier", f"{path}.artifact.sha256", "expected SHA-256")
    try:
      normalize_value(plugin["configuration"], f"{path}.configuration")
    except ValueError as exc:
      _issue(issues, "composition.noncanonical_number", f"{path}.configuration", str(exc))

  _diagnose_declaration_collisions(issues, authored_ids, "plugins")
  provider_edges: list[DependencyEdge] = []
  duplicate_provider_rows: list[int] = []
  for index, provider in enumerate(providers):
    path = f"$.providers[{index}]"
    if not _required_fields(issues, provider, path, provider_fields):
      continue
    provider_id = provider["provider_id"]
    _validate_identifier(issues, provider_id, f"{path}.provider_id")
    _validate_identifier(issues, provider["plugin_id"], f"{path}.plugin_id")
    _validate_identifier(
      issues, provider["implementation_version"], f"{path}.implementation_version", version=True
    )
    if _register_declaration(declarations, authored_ids, "provider", provider_id, index, path) is False:
      duplicate_provider_rows.append(index)
    if _find_declaration(declarations, "plugin", provider["plugin_id"]) is None:
      _issue(issues, "composition.unknown_plugin", f"{path}.plugin_id", provider["plugin_id"])
    if provider["scope"] not in SCOPE_ORDER:
      _issue(issues, "composition.invalid_scope_policy", f"{path}.scope", provider["scope"])
    if provider["cardinality"] != "one_per_scope":
      _issue(issues, "composition.invalid_scope_policy", f"{path}.cardinality", provider_id)
    if provider["restart_policy"] not in {
      "rebuild_scope_generation",
      "process_restart",
      "diagnostics_restart",
    }:
      _issue(issues, "composition.invalid_json_type", f"{path}.restart_policy", provider_id)
    if provider["teardown_policy"] != "reverse_dependency_order":
      _issue(issues, "composition.invalid_json_type", f"{path}.teardown_policy", provider_id)
    array_fields = (
      "offered_services",
      "required_services",
      "required_capabilities",
      "conflicts",
      "after_provider_ids",
    )
    for field in array_fields:
      _validate_string_array(
        issues, provider[field], f"{path}.{field}", min_items=1 if field == "offered_services" else 0
      )
    offered_services = provider["offered_services"] if isinstance(provider["offered_services"], list) else []
    required_services = provider["required_services"] if isinstance(provider["required_services"], list) else []
    for service in [*offered_services, *required_services]:
      if not isinstance(service, str):
        continue
      if service not in SERVICE_KEYS:
        _issue(issues, "composition.unknown_service", f"{path}.services", service)
    try:
      normalize_value(provider["configuration"], f"{path}.configuration")
    except ValueError as exc:
      _issue(issues, "composition.noncanonical_number", f"{path}.configuration", str(exc))

  _diagnose_declaration_collisions(issues, authored_ids, "providers")
  for index, component in enumerate(components):
    path = f"$.component_contributions[{index}]"
    if not _required_fields(issues, component, path, component_fields):
      continue
    if not isinstance(component["component_id"], str) or not component["component_id"]:
      _issue(issues, "composition.invalid_json_type", f"{path}.component_id", "expected string")
    else:
      _register_declaration(declarations, authored_ids, "component", component["component_id"], index, path)
    if _find_declaration(declarations, "plugin", component["plugin_id"]) is None:
      _issue(issues, "composition.unknown_plugin", f"{path}.plugin_id", component["plugin_id"])
    _validate_identifier(issues, component["registration_id"], f"{path}.registration_id")
  _diagnose_declaration_collisions(issues, authored_ids, "component_contributions")
  for index, system in enumerate(systems):
    path = f"$.system_contributions[{index}]"
    if not _required_fields(issues, system, path, system_fields):
      continue
    system_id = system["contribution_id"]
    _validate_identifier(issues, system_id, f"{path}.contribution_id")
    _validate_identifier(issues, system["registration_factory_id"], f"{path}.registration_factory_id")
    _register_declaration(declarations, authored_ids, "system", system_id, index, path)
    if _find_declaration(declarations, "plugin", system["plugin_id"]) is None:
      _issue(issues, "composition.unknown_plugin", f"{path}.plugin_id", system["plugin_id"])
    if system["domain"] not in {"common", "air", "naval", "ground", "cross_domain", "diagnostics"}:
      _issue(issues, "composition.invalid_json_type", f"{path}.domain", system["domain"])
    for field in system_fields - {"contribution_id", "plugin_id", "registration_factory_id", "domain"}:
      _validate_string_array(issues, system[field], f"{path}.{field}")
    required_services = system["required_services"] if isinstance(system["required_services"], list) else []
    required_components = system["required_components"] if isinstance(system["required_components"], list) else []
    for service in required_services:
      if not isinstance(service, str):
        continue
      if service not in SERVICE_KEYS:
        _issue(issues, "composition.unknown_service", f"{path}.required_services", service)
    for component_id in required_components:
      if not isinstance(component_id, str):
        continue
      if _find_declaration(declarations, "component", component_id) is None:
        _issue(issues, "composition.unknown_component", f"{path}.required_components", component_id)

  _diagnose_declaration_collisions(issues, authored_ids, "system_contributions")
  frozen = declarations.snapshot()
  consumers = tuple(row for row in frozen.records if row.kind in ("provider", "system"))
  def payload(record: Declaration) -> dict[str, Any]:
    return (providers if record.kind == "provider" else systems)[record.payload_index]

  def offered_service_facts(record: Declaration) -> list[str]:
    # A duplicate provider already rejects the manifest. The legacy owner
    # diagnosed offered services using its last authored duplicate row, while
    # retaining the first declaration's payload for scope/required services.
    # Preserve those diagnostics on the failed path without creating a second
    # successful provider lookup or storing alternate payloads in the index.
    for ordinal in reversed(duplicate_provider_rows):
      if providers[ordinal]["provider_id"] == record.key.local_id:
        return _strings(providers[ordinal]["offered_services"])
    return _strings(payload(record)["offered_services"])

  def required_path(record: Declaration) -> str:
    collection = "providers" if record.kind == "provider" else "system_contributions"
    field = "provider_id" if record.kind == "provider" else "contribution_id"
    return f"$.{collection}[{payload(record)[field]}].required_services"

  requirements = []
  for record in consumers:
    slots = []
    for service in _reference_items(payload(record)["required_services"]):
      if isinstance(service, str):
        slots.append(service)
      else:
        # A non-string service key cannot populate an explicit v1 binding.
        _issue(issues, "composition.missing_service_binding", required_path(record), service)
    requirements.append(RequiredSlots(record.key, tuple(slots)))
  references: list[ExplicitReference] = []
  reference_rows: list[tuple[str, dict[str, Any]]] = []
  for index, binding in enumerate(bindings):
    path = f"$.service_bindings[{index}]"
    if not _required_fields(issues, binding, path, binding_fields):
      continue
    consumer_kind = binding["consumer_kind"]
    consumer_id = binding["consumer_id"]
    provider_id = binding["provider_id"]
    service_key = binding["service_key"]
    for field in ("consumer_id", "provider_id"):
      _validate_identifier(issues, binding[field], f"{path}.{field}")
    if not isinstance(service_key, str) or not service_key:
      _issue(issues, "composition.invalid_json_type", f"{path}.service_key", "expected string")
      continue
    # The historical aggregate failure for unhashable key fields is a v1
    # diagnostic choice, not a common binder requirement.
    hash(consumer_kind)
    hash(consumer_id)
    hash(provider_id)
    known_kind = consumer_kind in ("provider", "system")
    if not known_kind:
      _issue(issues, "composition.invalid_json_type", f"{path}.consumer_kind", consumer_kind)
    if service_key not in SERVICE_KEYS:
      _issue(issues, "composition.unknown_service", f"{path}.service_key", service_key)
    if not isinstance(consumer_id, str) or not isinstance(provider_id, str):
      continue
    consumer_key = _declaration_key(consumer_kind if known_kind else "invalid_consumer", consumer_id)
    provider_key = _declaration_key("provider", provider_id)
    references.append(ExplicitReference(consumer_key, service_key, provider_key, "provider"))
    reference_rows.append((path, binding))

  # The common binder owns exact target/consumer joins and slot completeness.
  # Translate its structural diagnostics back to Runtime owner vocabulary.
  binding_report = bind_references(frozen, references, requirements)
  for issue in binding_report.issues:
    code = issue.diagnostic.code
    if issue.source == "reference":
      path, binding = reference_rows[issue.source_ordinal]
      if code == "kernel.binding.missing_reference":
        _issue(issues, "composition.unknown_provider", f"{path}.provider_id", binding["provider_id"])
      elif code == "kernel.binding.unknown_consumer":
        if binding["consumer_kind"] in ("provider", "system"):
          _issue(issues, "composition.unknown_consumer", f"{path}.consumer_id", binding["consumer_id"])
      elif code == "kernel.binding.extra_slot":
        _issue(issues, "composition.unknown_service", f"{path}.service_key", "consumer does not require service")
      elif code == "kernel.binding.duplicate_slot":
        record = frozen.find(issue.consumer)
        if record is not None and issue.slot in _reference_items(payload(record)["required_services"]):
          _issue(issues, "composition.ambiguous_service_binding", required_path(record), issue.slot)
      else:
        raise RuntimeError(f"unexpected Runtime binding issue: {code}")
    elif code == "kernel.binding.missing_slot":
      record = consumers[issue.source_ordinal]
      _issue(issues, "composition.missing_service_binding", required_path(record), issue.slot)
    elif code != "kernel.binding.duplicate_slot":
      raise RuntimeError(f"unexpected Runtime required-slot issue: {code}")
    # Repeated required slots are independently rejected by the owner's array
    # shape checks. Wrong consumer kind is an owner enum diagnostic, not a
    # second unknown-consumer issue.

  # Failed batches have no usable resolved bindings. For owner-policy
  # diagnostics only, inspect known endpoints, including malformed/duplicate
  # rows. On success the provider graph uses the common bound endpoints.
  if binding_report.valid:
    endpoints = tuple(
      (reference_rows[row.source_ordinal], frozen.find(row.consumer), row.target)
      for row in binding_report.bindings.references
    )
  else:
    endpoints = tuple(
      (reference_rows[ordinal], frozen.find(ref.consumer), frozen.find(ref.target))
      for ordinal, ref in enumerate(references)
    )
  for (path, binding), consumer, provider in endpoints:
    if provider is not None and binding["service_key"] not in offered_service_facts(provider):
      _issue(issues, "composition.service_not_offered", f"{path}.provider_id", binding["service_key"])
    if consumer is not None and provider is not None and consumer.kind == "provider":
      provider_scope = payload(provider)["scope"]
      consumer_scope = payload(consumer)["scope"]
      if not _scope_can_supply(provider_scope, consumer_scope):
        _issue(
          issues, "composition.scope_capture_violation", path,
          f"{provider_scope} provider cannot be retained by {consumer_scope} consumer",
        )
      provider_edges.append(DependencyEdge(provider.key.local_id, consumer.key.local_id))

  system_edges: list[DependencyEdge] = []
  for record in consumers:
    provider = record.kind == "provider"
    row = payload(record)
    kind = record.kind
    id_field = "provider_id" if provider else "contribution_id"
    collection = "providers" if provider else "system_contributions"
    path = f"$.{collection}[{row[id_field]}]"
    edges = provider_edges if provider else system_edges
    after = "after_provider_ids" if provider else "after"
    unknown_code = "composition.unknown_provider" if provider else "composition.unknown_system_dependency"
    cycle_code = "composition.provider_dependency_cycle" if provider else "composition.system_dependency_cycle"
    conflict_code = "composition.provider_conflict" if provider else "composition.system_conflict"
    fields = (after,) if provider else (after, "before")
    for field in fields:
      for dependency in _reference_items(row[field]):
        target = _find_declaration(frozen, kind, dependency)
        if target is None:
          _issue(issues, unknown_code, f"{path}.{field}", dependency)
          continue
        if target.key == record.key:
          _issue(issues, cycle_code, f"{path}.{field}", row[id_field])
        source, dependent = (record, target) if field == "before" else (target, record)
        edges.append(DependencyEdge(source.key.local_id, dependent.key.local_id))
    for conflict in _reference_items(row["conflicts"]):
      if _find_declaration(frozen, kind, conflict) is not None:
        _issue(issues, conflict_code, f"{path}.conflicts", conflict)

  provider_graph = order_dependencies(
    [record.key.local_id for record in consumers if record.kind == "provider"], provider_edges,
  )
  system_graph = order_dependencies(
    [record.key.local_id for record in consumers if record.kind == "system"], system_edges,
  )
  def malformed_nodes(kind: str) -> frozenset[str]:
    return frozenset(record.key.local_id for record in consumers if record.kind == kind
                     and (not record.key.local_id or "\0" in record.key.local_id
                          or any(0xD800 <= ord(char) <= 0xDFFF for char in record.key.local_id)))

  issues.extend(_dependency_issues(provider_graph, provider=True, malformed_nodes=malformed_nodes("provider")))
  issues.extend(_dependency_issues(system_graph, provider=False, malformed_nodes=malformed_nodes("system")))

  backend_fields = set(properties["backend_request"]["required"])
  if _required_fields(issues, manifest["backend_request"], "$.backend_request", backend_fields):
    backend = manifest["backend_request"]
    _validate_identifier(issues, backend["backend_profile_id"], "$.backend_request.backend_profile_id")
    backend_provider = _find_declaration(frozen, "provider", backend["provider_id"])
    if backend_provider is None:
      _issue(issues, "composition.unknown_provider", "$.backend_request.provider_id", backend["provider_id"])
    elif BACKEND_SERVICE_KEY not in offered_service_facts(backend_provider):
      _issue(
        issues,
        "composition.backend_provider_mismatch",
        "$.backend_request.provider_id",
        f"provider must offer {BACKEND_SERVICE_KEY}",
      )
    _validate_string_array(
      issues, backend["required_capabilities"], "$.backend_request.required_capabilities"
    )

  scope_fields = set(properties["scope_policies"]["items"]["required"])
  scope_rows = manifest["scope_policies"] if isinstance(manifest["scope_policies"], list) else []
  scope_names: list[str] = []
  for index, row in enumerate(scope_rows):
    path = f"$.scope_policies[{index}]"
    if not _required_fields(issues, row, path, scope_fields):
      continue
    scope = row["scope"]
    if isinstance(scope, str):
      scope_names.append(scope)
    expected_cardinality = "singleton" if scope in {"application", "backend"} else "one_per_parent"
    expected_trigger = {
      "application": "host_reconfiguration_or_shutdown",
      "backend": "backend_switch_or_failure",
      "batch": "batch_resize_or_reconfiguration",
      "world": "world_replacement_or_composition_change",
      "episode": "reset_or_episode_completion",
    }.get(scope)
    if (
      scope not in SCOPE_ORDER
      or row["parent_scope"] != SCOPE_PARENT.get(scope)
      or row["cardinality"] != expected_cardinality
      or row["rebuild_trigger"] != expected_trigger
    ):
      _issue(issues, "composition.invalid_scope_policy", path, f"invalid parent for {scope}")
  if set(scope_names) != set(SCOPE_ORDER) or len(scope_names) != len(SCOPE_ORDER):
    _issue(issues, "composition.invalid_scope_policy", "$.scope_policies", "exact scope hierarchy required")

  reconfiguration_fields = set(properties["reconfiguration_policy"]["required"])
  if _required_fields(
    issues,
    manifest["reconfiguration_policy"],
    "$.reconfiguration_policy",
    reconfiguration_fields,
  ):
    policy = manifest["reconfiguration_policy"]
    if policy["truth_affecting_change"] != "rebuild_scope_generation" or policy[
      "active_episode_change"
    ] != "forbidden":
      _issue(
        issues,
        "composition.invalid_reconfiguration_policy",
        "$.reconfiguration_policy",
        "truth-affecting active mutation is forbidden",
      )
    _validate_string_array(
      issues, policy["allowed_barriers"], "$.reconfiguration_policy.allowed_barriers", min_items=1
    )

  evidence_fields = set(properties["evidence_policy"]["required"])
  if _required_fields(issues, manifest["evidence_policy"], "$.evidence_policy", evidence_fields):
    evidence = manifest["evidence_policy"]
    if (
      evidence["canonicalization"] != CANONICALIZATION_ID
      or evidence["hash_algorithm"] != HASH_ALGORITHM
      or any(evidence[field] is not True for field in (
        "include_provider_versions", "include_graph_hash", "include_scope_generations",
      ))
    ):
      _issue(
        issues,
        "composition.invalid_evidence_policy",
        "$.evidence_policy",
        "v1 evidence identity fields are mandatory",
      )

  _validate_string_array(issues, manifest["compatibility_claims"], "$.compatibility_claims")
  try:
    normalize_manifest(manifest)
  except (TypeError, ValueError) as exc:
    _issue(issues, "composition.invalid_json_type", "$", str(exc))
  return _ManifestAnalysis(sorted(set(issues)), provider_graph, system_graph)


def _analyze_manifest(manifest: Any) -> _ManifestAnalysis:
  try:
    return _analyze_manifest_impl(manifest)
  except (AttributeError, IndexError, KeyError, RecursionError, TypeError, ValueError):
    return _ManifestAnalysis([
      ValidationIssue("composition.invalid_json_type", "$", "malformed manifest shape or value")
    ])


def validate_manifest(manifest: Any) -> list[ValidationIssue]:
  """Validate arbitrary input without allowing malformed shapes to escape as exceptions."""
  return _analyze_manifest(manifest).issues


def resolve_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
  analysis = _analyze_manifest(manifest)
  if analysis.issues:
    raise ContractError(analysis.issues)
  normalized = normalize_manifest(manifest)
  provider_graph = analysis.provider_graph
  system_graph = analysis.system_graph
  requested_hash = canonical_sha256(normalized)
  resolved_payload = {
    "schema_version": RESOLVED_SCHEMA_VERSION,
    "resolver_contract_version": RESOLVER_CONTRACT_VERSION,
    "requested_manifest_sha256": requested_hash,
    "provider_construction_order": list(provider_graph.order),
    "system_registration_order": list(system_graph.order),
    "manifest": normalized,
  }
  return {
    **resolved_payload,
    "resolved_manifest_sha256": canonical_sha256(resolved_payload),
  }


class ResolvedManifestError(ValueError):
  """A supplied resolved artifact is not the exact Runtime v1 owner product."""


def validate_resolved_manifest(value: Any) -> None:
  """Admit an externally supplied resolved artifact by owner recomputation.

  This is the low-level manifest's v1 validation, not Authority envelope
  admission. Profile, package and Authority independently retain their own
  additional joins and error vocabulary.
  """
  if not isinstance(value, dict):
    raise ResolvedManifestError("resolved_plan must be an object")
  fields = set(resolved_schema()["required"])
  if not inspect_closed_object(value, fields).exact:
    raise ResolvedManifestError("resolved_plan has unknown or missing fields")
  if value["schema_version"] != RESOLVED_SCHEMA_VERSION:
    raise ResolvedManifestError("resolved_plan schema version mismatch")
  for field in ("resolver_contract_version", "requested_manifest_sha256", "resolved_manifest_sha256"):
    if not isinstance(value[field], str) or not value[field]:
      raise ResolvedManifestError(f"resolved_plan.{field} must be a non-empty string")
  if HEX64_RE.fullmatch(value["requested_manifest_sha256"]) is None:
    raise ResolvedManifestError("resolved_plan.requested_manifest_sha256 must be lowercase SHA-256 hex")
  if value["resolver_contract_version"] != RESOLVER_CONTRACT_VERSION:
    raise ResolvedManifestError("resolved_plan resolver contract version mismatch")
  if HEX64_RE.fullmatch(value["resolved_manifest_sha256"]) is None:
    raise ResolvedManifestError("resolved_plan.resolved_manifest_sha256 must be lowercase SHA-256 hex")
  for field in ("provider_construction_order", "system_registration_order"):
    order = value[field]
    if not isinstance(order, list) or any(not isinstance(item, str) or not item for item in order):
      raise ResolvedManifestError(f"resolved_plan.{field} must contain non-empty strings")
    if duplicate_ordinals(order):
      raise ResolvedManifestError(f"resolved_plan.{field} must be duplicate-free")
  if not isinstance(value["manifest"], dict):
    raise ResolvedManifestError("resolved_plan.manifest is not a valid current manifest")
  # An identity seal cannot prove that the producer used the correct
  # declarations or deterministic dependency order. Recompute at the owner.
  try:
    expected = resolve_manifest(value["manifest"])
  except (TypeError, ValueError) as error:
    raise ResolvedManifestError("resolved_plan.manifest is not a valid current manifest") from error
  body = {key: nested for key, nested in value.items() if key != "resolved_manifest_sha256"}
  if canonical_sha256(body) != value["resolved_manifest_sha256"]:
    raise ResolvedManifestError("resolved_plan digest mismatch")
  if value["requested_manifest_sha256"] != expected["requested_manifest_sha256"]:
    raise ResolvedManifestError("resolved_plan requested manifest digest mismatch")
  for field in ("provider_construction_order", "system_registration_order"):
    if value[field] != expected[field]:
      raise ResolvedManifestError(f"resolved_plan {field} does not match the owner-derived order")
  if value["resolved_manifest_sha256"] != expected["resolved_manifest_sha256"]:
    raise ResolvedManifestError("resolved_plan does not match the owner-derived canonical artifact")


# Runtime manifest service policy is independent of the engine structural rows.
_REQUIRED_SERVICES_BY_SYSTEM = {
  "builtin.system.control": ('simulation.control.model',),
  "builtin.system.aero_state": ('simulation.environment.model',),
  "builtin.system.propulsion": ('simulation.environment.model',),
  "builtin.system.aerodynamics": ('simulation.environment.model',),
  "builtin.system.ground_contact": ('simulation.environment.model',),
  "builtin.system.guidance": ('simulation.guidance.model',),
  "builtin.system.ship_motion": ('simulation.environment.model',),
  "builtin.system.sensor": ('simulation.sensor.model',),
  "builtin.system.sonar": ('simulation.acoustic.model',),
  "builtin.system.pilot_weapon_release": ('runtime.weapon_release.service',),
  "builtin.system.naval_weapon_release": ('runtime.weapon_release.service',),
  "builtin.system.damage_common": ('simulation.effects.model',),
  "builtin.system.ground_infantry_movement": ('simulation.environment.model',),
}

EXACT_NODE_BY_SYSTEM = {
  "builtin.system.command_link": ("CommandLinkMovement", "CommandLinkAction", "CommandLinkMission"),
  "builtin.system.action_mapping": ("ActionMapping",),
  "builtin.system.command_lag": ("CommandLag",),
  "builtin.system.control": ("FlightControl",),
  "builtin.system.force_clear": ("ClearForces",),
  "builtin.system.aero_state": ("ComputeAeroState",),
  "builtin.system.propulsion": ("ComputePropulsion",),
  "builtin.system.force": ("ComputeForces",),
  "builtin.system.actuator": ("AdvanceControlSurfaces",),
  "builtin.system.aerodynamics": ("ComputeAerodynamics",),
  "builtin.system.ground_contact": ("GroundContact",),
  "builtin.system.rotational_integration": ("RotationalIntegrate",),
  "builtin.system.guidance": ("MissileGuidance",),
  "builtin.system.leapfrog_integration": ("LeapfrogIntegrate",),
  "builtin.system.navigation": ("NavigationSystem",),
  "builtin.system.sensor": ("SensorSystem",),
  "builtin.system.data_link": ("DataLinkFusionSystem",),
  "builtin.system.instrument": ("UpdateInstruments",),
  "builtin.system.ew": ("EW_Jammer_Control", "EW_Release_Chaff", "EW_Release_Flare", "EW_Lifetime_Manager"),
  "builtin.system.logistics": ("FuelConsumption", "MassUpdate", "LogisticsAction", "ResupplyLogic"),
  "builtin.system.ground_infantry_endurance_prepare": ("GroundInfantryEndurancePrepare",),
  "builtin.system.ground_infantry_movement": ("GroundInfantryMovement",),
  "builtin.system.ground_infantry_endurance_commit": ("GroundInfantryEnduranceCommit",),
}


def _provider(
  provider_id: str,
  scope: str,
  offered: Iterable[str],
  required: Iterable[str] = (),
) -> dict[str, Any]:
  return {
    "provider_id": provider_id,
    "plugin_id": "builtin.core_runtime",
    "implementation_version": "1.0.0",
    "scope": scope,
    "cardinality": "one_per_scope",
    "offered_services": list(offered),
    "required_services": list(required),
    "required_capabilities": [],
    "conflicts": [],
    "after_provider_ids": [],
    "restart_policy": "rebuild_scope_generation",
    "teardown_policy": "reverse_dependency_order",
    "configuration": {},
  }


def _manifest_components(metadata: RegistryMetadata) -> list[ComponentRegistration]:
  components = list(metadata.default_components)
  # Raw manifest v1 authoring has historically presented NavalCommandIntent
  # immediately after MissionCommandPendingQueue; preserve this distinct
  # presentation without changing the actual engine registration order.
  naval = next(row for row in components if row.component_id == "NavalCommandIntent")
  components.remove(naval)
  after = next(index for index, row in enumerate(components)
               if row.component_id == "MissionCommandPendingQueue")
  components.insert(after + 1, naval)
  return components


def default_compatibility_manifest(
  *, registry_metadata: RegistryMetadata = REGISTRY_METADATA,
) -> dict[str, Any]:
  providers = [
    _provider("builtin.backend.flecs_cpu", "backend", (BACKEND_SERVICE_KEY,)),
    _provider("builtin.environment.default", "world", ("simulation.environment.model",)),
    _provider("builtin.unit_factory.default", "world", ("simulation.unit_factory",)),
    _provider("builtin.effects.default", "world", ("simulation.effects.model",)),
    _provider(
      "builtin.sensor.default",
      "world",
      ("simulation.sensor.model",),
      ("simulation.environment.model",),
    ),
    _provider(
      "builtin.acoustic.default",
      "world",
      ("simulation.acoustic.model",),
      ("simulation.environment.model",),
    ),
    _provider(
      "builtin.control.default",
      "world",
      ("simulation.control.model",),
      ("simulation.environment.model",),
    ),
    _provider(
      "builtin.guidance.default",
      "world",
      ("simulation.guidance.model",),
      ("simulation.environment.model", "runtime.engagement_event_recorder"),
    ),
    _provider(
      "builtin.engagement_event_store",
      "world",
      ("runtime.engagement_event_recorder", "runtime.engagement_event_store"),
    ),
    _provider(
      "builtin.weapon_release.damage_bridge",
      "world",
      ("runtime.weapon_release.damage_bridge",),
      ("simulation.effects.model",),
    ),
    _provider(
      "builtin.weapon_release.service",
      "world",
      ("runtime.weapon_release.service",),
      (
        "simulation.unit_factory",
        "runtime.engagement_event_store",
        "runtime.weapon_release.damage_bridge",
      ),
    ),
  ]

  provider_for_service = {
    service: provider["provider_id"]
    for provider in providers
    for service in provider["offered_services"]
  }
  bindings: list[dict[str, str]] = []
  for provider in providers:
    for service in provider["required_services"]:
      bindings.append(
        {
          "consumer_kind": "provider",
          "consumer_id": provider["provider_id"],
          "service_key": service,
          "provider_id": provider_for_service[service],
        }
      )

  systems: list[dict[str, Any]] = []
  for row in registry_metadata.default_systems:
    contribution_id = row.contribution_id
    required_services = _REQUIRED_SERVICES_BY_SYSTEM.get(contribution_id, ())
    system = {
      "contribution_id": contribution_id,
      "plugin_id": "builtin.core_runtime",
      "registration_factory_id": row.registration_factory_id,
      "domain": row.domain,
      "required_services": list(required_services),
      "required_components": [],
      "provided_components": [],
      "semantic_stage_ids": [],
      "executable_node_ids": list(EXACT_NODE_BY_SYSTEM.get(contribution_id, ())),
      "read_state_shards": [],
      "write_state_shards": [],
      "required_barriers": [],
      "required_capabilities": [],
      "conflicts": [],
      "after": [row.after_contribution_id] if row.after_contribution_id else [],
      "before": [],
    }
    systems.append(system)
    for service in required_services:
      bindings.append(
        {
          "consumer_kind": "system",
          "consumer_id": contribution_id,
          "service_key": service,
          "provider_id": provider_for_service[service],
        }
      )

  return {
    "schema_version": SCHEMA_VERSION,
    "composition_id": "builtin.default_compatibility",
    "contract_versions": {
      "composition": COMPOSITION_CONTRACT_VERSION,
      "runtime": "1.0.0",
      "content": "1.0.0",
      "stage": "1.0.0",
    },
    "requested_profile": {
      "profile_id": "builtin.default_compatibility",
      "profile_version": "1.0.0",
    },
    "plugins": [
      {
        "plugin_id": "builtin.core_runtime",
        "implementation_id": "echelon_forge.native_builtin",
        "plugin_version": "1.0.0",
        "composition_contract_range": ">=1.0.0 <2.0.0",
        "host_support": ["native"],
        "determinism_class": "truth_affecting_deterministic",
        "artifact": {
          "kind": "repository_builtin",
          "identity": "echelon-forge-source-tree",
          "sha256": None,
        },
        "required_capabilities": [],
        "conflicts": [],
        "configuration": {},
      }
    ],
    "providers": providers,
    "service_bindings": bindings,
    "component_contributions": [
      {
        "component_id": component.component_id,
        "plugin_id": "builtin.core_runtime",
        "registration_id": component.registration_id,
      }
      for component in _manifest_components(registry_metadata)
    ],
    "system_contributions": systems,
    "backend_request": {
      "backend_profile_id": "cpu_exact.reference",
      "provider_id": "builtin.backend.flecs_cpu",
      "required_capabilities": ["runtime.cpu_exact"],
    },
    "scope_policies": [
      {
        "scope": scope,
        "parent_scope": SCOPE_PARENT[scope],
        "cardinality": "singleton" if scope in {"application", "backend"} else "one_per_parent",
        "rebuild_trigger": {
          "application": "host_reconfiguration_or_shutdown",
          "backend": "backend_switch_or_failure",
          "batch": "batch_resize_or_reconfiguration",
          "world": "world_replacement_or_composition_change",
          "episode": "reset_or_episode_completion",
        }[scope],
      }
      for scope in SCOPE_ORDER
    ],
    "reconfiguration_policy": {
      "truth_affecting_change": "rebuild_scope_generation",
      "active_episode_change": "forbidden",
      "allowed_barriers": ["pre_run", "episode_end", "world_rebuild"],
    },
    "evidence_policy": {
      "canonicalization": CANONICALIZATION_ID,
      "hash_algorithm": HASH_ALGORITHM,
      "include_provider_versions": True,
      "include_graph_hash": True,
      "include_scope_generations": True,
    },
    "compatibility_claims": [
      "legacy.default_kernel_construction.v1",
      "legacy.registration_order.v1",
      "legacy.cpu_exact_backend.v1",
    ],
  }


def pretty_json_text(value: Any) -> str:
  return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def render_default_resolved_header(value: Any) -> str:
  payload = pretty_json_text(value)
  chunks = cpp_raw_string_chunks(
    payload, chunk_size=8000, delimiter="EFJSON", trailing_comma=True
  )
  rendered_chunks = "\n".join(chunks)
  backend_request = value["manifest"]["backend_request"]
  backend_provider = next(
    provider
    for provider in value["manifest"]["providers"]
    if provider["provider_id"] == backend_request["provider_id"]
  )
  backend_capabilities = backend_request["required_capabilities"]
  rendered_backend_capabilities = "\n".join(
    f'    "{capability}",' for capability in backend_capabilities
  )
  return (
    "#pragma once\n\n"
    "#include <array>\n"
    "#include <string_view>\n\n"
    "namespace runtime::composition_contracts::generated {\n\n"
    f"inline constexpr std::array<std::string_view, {len(chunks)}> "
    "kDefaultCompatibilityResolvedJsonChunks = {\n"
    f"{rendered_chunks}\n"
    "};\n\n"
    "inline constexpr std::string_view kDefaultCompatibilityRequestedSha256 =\n"
    f'    "{value["requested_manifest_sha256"]}";\n'
    "inline constexpr std::string_view kDefaultCompatibilityResolvedSha256 =\n"
    f'    "{value["resolved_manifest_sha256"]}";\n\n'
    "inline constexpr std::string_view kDefaultBackendProfileId = "
    f'"{backend_request["backend_profile_id"]}";\n'
    "inline constexpr std::string_view kDefaultBackendProviderId = "
    f'"{backend_request["provider_id"]}";\n'
    "inline constexpr std::string_view kDefaultBackendImplementationVersion = "
    f'"{backend_provider["implementation_version"]}";\n'
    f"inline constexpr std::array<std::string_view, {len(backend_capabilities)}> "
    "kDefaultBackendRequiredCapabilities = {\n"
    f"{rendered_backend_capabilities}\n"
    "};\n\n"
    "} // namespace runtime::composition_contracts::generated\n"
  )
