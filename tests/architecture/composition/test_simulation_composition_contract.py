from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import random
import re
import shutil

import pytest

from tests.architecture.helpers import REPO_ROOT, compile_cpp_snippet
from echelon_forge_sdk.composition.diagnostics import Diagnostic
from echelon_forge_sdk.composition.graph import DagReport
from python.simulation.composition import manifest as contract


SCHEMA = REPO_ROOT / (
  "src/runtime/contracts/composition/"
  "simulation_composition_manifest.v1.schema.json"
)
RESOLVED_SCHEMA = REPO_ROOT / (
  "src/runtime/contracts/composition/"
  "resolved_simulation_composition.v1.schema.json"
)
FIXTURES = REPO_ROOT / "tests/architecture/composition/fixtures"
REQUESTED = FIXTURES / "default_compatibility_manifest.requested.json"
RESOLVED = FIXTURES / "default_compatibility_manifest.resolved.json"
GENERATED_RESOLVED_HEADER = REPO_ROOT / (
  "src/runtime/contracts/composition/"
  "default_compatibility_manifest.v1.generated.h"
)
INVALID_MATRIX = FIXTURES / "invalid_manifest_matrix.v1.json"


def _read_json(path: Path) -> dict:
  return json.loads(path.read_text(encoding="utf-8"))


def _pretty(value: object) -> str:
  return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _pointer_parent(value: object, pointer: str) -> tuple[object, str]:
  parts = [part.replace("~1", "/").replace("~0", "~") for part in pointer.split("/")[1:]]
  current = value
  for part in parts[:-1]:
    current = current[int(part)] if isinstance(current, list) else current[part]
  return current, parts[-1]


def _matching_row(rows: list[dict], match: dict) -> dict:
  matches = [row for row in rows if all(row.get(key) == value for key, value in match.items())]
  assert len(matches) == 1, (match, matches)
  return matches[0]


def _apply_invalid_case(base: dict, case: dict) -> dict:
  manifest = deepcopy(base)
  parent, key = _pointer_parent(manifest, case["path"])
  operation = case["operation"]
  if operation == "replace":
    if isinstance(parent, list):
      parent[int(key)] = deepcopy(case["value"])
    else:
      parent[key] = deepcopy(case["value"])
  elif operation == "append_copy":
    assert isinstance(parent, list)
    parent.append(deepcopy(parent[int(key)]))
  elif operation == "remove_matching":
    rows = parent[key]
    row = _matching_row(rows, case["match"])
    rows.remove(row)
  elif operation == "append_matching_copy":
    rows = parent[key]
    rows.append(deepcopy(_matching_row(rows, case["match"])))
  elif operation == "replace_matching_field":
    row = _matching_row(parent[key], case["match"])
    row[case["target_field"]] = deepcopy(case["value"])
  elif operation == "append_matching_field":
    row = _matching_row(parent[key], case["match"])
    row[case["target_field"]].append(deepcopy(case["value"]))
  else:
    raise AssertionError(operation)
  return manifest


@pytest.mark.static_check
def test_generated_schema_and_default_fixtures_are_fresh() -> None:
  requested = contract.normalize_manifest(contract.default_compatibility_manifest())
  resolved = contract.resolve_manifest(requested)
  assert SCHEMA.read_text(encoding="utf-8") == _pretty(contract.manifest_schema())
  assert RESOLVED_SCHEMA.read_text(encoding="utf-8") == _pretty(contract.resolved_schema())
  assert REQUESTED.read_text(encoding="utf-8") == _pretty(requested)
  assert RESOLVED.read_text(encoding="utf-8") == _pretty(resolved)
  assert GENERATED_RESOLVED_HEADER.read_text(
    encoding="utf-8"
  ) == contract.render_default_resolved_header(resolved)


def test_manifest_schema_is_closed_host_neutral_and_integer_canonical() -> None:
  schema = _read_json(SCHEMA)
  assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
  assert schema["additionalProperties"] is False
  assert set(schema["required"]) == {
    "schema_version",
    "composition_id",
    "contract_versions",
    "requested_profile",
    "plugins",
    "providers",
    "service_bindings",
    "component_contributions",
    "system_contributions",
    "backend_request",
    "scope_policies",
    "reconfiguration_policy",
    "evidence_policy",
    "compatibility_claims",
  }
  canonical_types = {
    branch.get("type")
    for branch in schema["$defs"]["canonical_value"]["oneOf"]
    if isinstance(branch.get("type"), str)
  }
  assert "number" not in canonical_types
  assert "integer" in canonical_types
  assert schema["properties"]["composition_id"]["maxLength"] == 128
  assert schema["$defs"]["canonical_value"]["oneOf"][3]["pattern"] == contract.ASCII_PATTERN
  serialized = SCHEMA.read_text(encoding="utf-8").lower()
  for forbidden in ("flecs", "napi", "nanobind", "javascript_object", "c++ pointer"):
    assert forbidden not in serialized


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ is not available on this host")
def test_cpp_contract_header_compiles_as_a_standalone_value_contract() -> None:
  source = r"""
    #include "runtime/contracts/simulation_composition_contract.h"
    int main() {
      using namespace runtime::composition_contracts;
      static_assert(can_supply_scope(CompositionScope::application, CompositionScope::episode));
      static_assert(!can_supply_scope(CompositionScope::episode, CompositionScope::world));
      SimulationCompositionManifest manifest{};
      manifest.schema_version = std::string(kManifestSchemaVersion);
      return manifest.schema_version.empty();
    }
  """
  result = compile_cpp_snippet(source, binary_prefix="simulation_composition_contract")
  assert result.returncode == 0, result.stderr


def test_default_compatibility_fixture_is_valid_and_resolves() -> None:
  requested = _read_json(REQUESTED)
  assert contract.validate_manifest(requested) == []
  resolved = contract.resolve_manifest(requested)
  assert resolved == _read_json(RESOLVED)
  assert len(requested["providers"]) == 11
  assert len(requested["component_contributions"]) == 94
  assert len(requested["system_contributions"]) == 37
  assert len(resolved["provider_construction_order"]) == 11
  assert len(resolved["system_registration_order"]) == 37


@pytest.mark.static_check
def test_reference_profile_artifacts_are_fresh_and_do_not_extend_default_in_place() -> None:
  from tools.maintenance import mechanism_reference_composition as reference

  for path, expected in reference.generated_artifacts().items():
    assert path.read_text(encoding="utf-8") == expected, path
  requested = reference.mechanism_reference_manifest()
  assert contract.validate_manifest(requested) == []
  resolved = contract.resolve_manifest(requested)
  default = contract.default_compatibility_manifest()
  assert len(default["component_contributions"]) == 94
  assert len(default["system_contributions"]) == 37
  assert len(requested["component_contributions"]) == 101
  assert len(requested["system_contributions"]) == 43
  assert requested["component_contributions"][:94] == default["component_contributions"]
  assert requested["system_contributions"][:37] == default["system_contributions"]
  assert resolved["system_registration_order"][:37] == _read_json(RESOLVED)["system_registration_order"]
  assert resolved["requested_manifest_sha256"] != _read_json(RESOLVED)["requested_manifest_sha256"]
  sample = next(row for row in requested["system_contributions"] if row["registration_factory_id"] == "register_sample_environment")
  assert sample["required_services"] == ["simulation.environment.model"]
  assert "EnvironmentModelRef" in sample["required_components"]
  assert {
    "consumer_kind": "system",
    "consumer_id": sample["contribution_id"],
    "service_key": "simulation.environment.model",
    "provider_id": "builtin.environment.default",
  } in requested["service_bindings"]


def test_every_required_service_has_one_explicit_scope_safe_binding() -> None:
  requested = _read_json(REQUESTED)
  providers = {row["provider_id"]: row for row in requested["providers"]}
  systems = {row["contribution_id"]: row for row in requested["system_contributions"]}
  groups: dict[tuple[str, str, str], list[dict]] = {}
  for binding in requested["service_bindings"]:
    groups.setdefault(
      (binding["consumer_kind"], binding["consumer_id"], binding["service_key"]), []
    ).append(binding)
  for provider_id, provider in providers.items():
    for service in provider["required_services"]:
      rows = groups[("provider", provider_id, service)]
      assert len(rows) == 1
      supplier = providers[rows[0]["provider_id"]]
      assert contract._scope_can_supply(supplier["scope"], provider["scope"])
  for system_id, system in systems.items():
    for service in system["required_services"]:
      assert len(groups[("system", system_id, service)]) == 1


def test_resolution_is_permutation_stable() -> None:
  baseline = _read_json(REQUESTED)
  expected = contract.resolve_manifest(baseline)
  list_fields = (
    "plugins",
    "providers",
    "service_bindings",
    "component_contributions",
    "system_contributions",
    "scope_policies",
    "compatibility_claims",
  )
  nested_set_fields = (
    "host_support",
    "required_capabilities",
    "conflicts",
    "offered_services",
    "required_services",
    "after_provider_ids",
    "required_components",
    "provided_components",
    "semantic_stage_ids",
    "executable_node_ids",
    "read_state_shards",
    "write_state_shards",
    "required_barriers",
    "after",
    "before",
  )
  for seed in range(32):
    rng = random.Random(seed)
    candidate = deepcopy(baseline)
    for field in list_fields:
      rng.shuffle(candidate[field])
    for collection in (candidate["plugins"], candidate["providers"], candidate["system_contributions"]):
      for row in collection:
        for field in nested_set_fields:
          if field in row:
            rng.shuffle(row[field])
    rng.shuffle(candidate["backend_request"]["required_capabilities"])
    rng.shuffle(candidate["reconfiguration_policy"]["allowed_barriers"])
    assert contract.resolve_manifest(candidate) == expected


def test_resolved_hash_excludes_only_its_own_field() -> None:
  resolved = _read_json(RESOLVED)
  payload = dict(resolved)
  claimed_hash = payload.pop("resolved_manifest_sha256")
  assert claimed_hash == contract.canonical_sha256(payload)
  assert resolved["requested_manifest_sha256"] == contract.canonical_sha256(
    resolved["manifest"]
  )
  assert re.fullmatch(r"[0-9a-f]{64}", claimed_hash)


def test_invalid_manifest_matrix_fails_closed_with_stable_codes() -> None:
  base = _read_json(REQUESTED)
  matrix = _read_json(INVALID_MATRIX)
  assert matrix["schema_version"] == (
    "echelon_forge.simulation_composition_invalid_matrix.v1"
  )
  assert matrix["base_fixture"] == REQUESTED.name
  assert len(matrix["cases"]) >= 10
  for case in matrix["cases"]:
    candidate = _apply_invalid_case(base, case)
    codes = {issue.code for issue in contract.validate_manifest(candidate)}
    assert case["expected_code"] in codes, (case["case_id"], sorted(codes))
    with pytest.raises(contract.ContractError):
      contract.resolve_manifest(candidate)


def test_executable_validator_matches_schema_only_constraints_and_never_raises() -> None:
  base = _read_json(REQUESTED)
  cases = (
    ("providers", 0, "cardinality", "many_per_scope"),
    ("providers", 0, "teardown_policy", "unordered"),
    ("plugins", 0, "artifact", []),
    ("plugins", 0, "host_support", ["browser"]),
  )
  for collection, index, field, value in cases:
    candidate = deepcopy(base)
    candidate[collection][index][field] = value
    issues = contract.validate_manifest(candidate)
    assert issues, (collection, field)
    with pytest.raises(contract.ContractError):
      contract.resolve_manifest(candidate)

  deeply_nested = deepcopy(base)
  nested_configuration: dict = {}
  cursor = nested_configuration
  for _ in range(1200):
    child: dict = {}
    cursor["x"] = child
    cursor = child
  deeply_nested["plugins"][0]["configuration"] = nested_configuration
  issues = contract.validate_manifest(deeply_nested)
  assert any(row.code == "composition.invalid_json_type" for row in issues)
  with pytest.raises(contract.ContractError):
    contract.resolve_manifest(deeply_nested)

  malformed = deepcopy(base)
  malformed["providers"][0]["offered_services"] = 7
  issues = contract.validate_manifest(malformed)
  assert any(row.code == "composition.invalid_json_type" for row in issues)

  malformed_nested_values = (
    ("/plugins/0", 7),
    ("/plugins/0/artifact/kind", []),
    ("/providers/0/provider_id", []),
    ("/providers/0/required_services", 7),
    ("/service_bindings/0/consumer_kind", []),
    ("/component_contributions/0/component_id", []),
    ("/system_contributions/0/after", 7),
    ("/backend_request/provider_id", []),
    ("/scope_policies/0", 7),
  )
  for pointer, value in malformed_nested_values:
    candidate = deepcopy(base)
    parent, key = _pointer_parent(candidate, pointer)
    if isinstance(parent, list):
      parent[int(key)] = value
    else:
      parent[key] = value
    issues = contract.validate_manifest(candidate)
    assert any(row.code == "composition.invalid_json_type" for row in issues), pointer
    with pytest.raises(contract.ContractError):
      contract.resolve_manifest(candidate)


def test_nfc_collisions_and_explicit_self_dependencies_fail_closed() -> None:
  base = _read_json(REQUESTED)
  collision = deepcopy(base)
  collision["compatibility_claims"] = ["é", "e\u0301"]
  issues = contract.validate_manifest(collision)
  assert any(row.code == "composition.duplicate_value" for row in issues)

  component_collision = deepcopy(base)
  component_collision["component_contributions"][0]["component_id"] = "é"
  component_collision["component_contributions"][1]["component_id"] = "e\u0301"
  issues = contract.validate_manifest(component_collision)
  assert any(row.code == "composition.duplicate_id" for row in issues)
  assert any(row.code == "composition.invalid_json_type" for row in issues)
  with pytest.raises(contract.ContractError):
    contract.resolve_manifest(component_collision)

  non_ascii = deepcopy(base)
  non_ascii["compatibility_claims"] = ["simulation.é"]
  assert any(
    row.code == "composition.invalid_json_type"
    for row in contract.validate_manifest(non_ascii)
  )
  with pytest.raises(contract.ContractError):
    contract.resolve_manifest(non_ascii)

  provider_self = deepcopy(base)
  provider_id = provider_self["providers"][0]["provider_id"]
  provider_self["providers"][0]["after_provider_ids"] = [provider_id]
  issues = contract.validate_manifest(provider_self)
  assert any(row.code == "composition.provider_dependency_cycle" for row in issues)

  system_self = deepcopy(base)
  system_id = system_self["system_contributions"][0]["contribution_id"]
  system_self["system_contributions"][0]["after"] = [system_id]
  issues = contract.validate_manifest(system_self)
  assert any(row.code == "composition.system_dependency_cycle" for row in issues)

  with pytest.raises(ValueError, match="NFC object-key collision"):
    contract.canonical_json_bytes({"é": 1, "e\u0301": 2})


def test_scope_policy_semantics_and_identifier_length_match_native_contract() -> None:
  base = _read_json(REQUESTED)
  wrong_scope = deepcopy(base)
  wrong_scope["scope_policies"][3]["cardinality"] = "singleton"
  wrong_scope["scope_policies"][3]["rebuild_trigger"] = "anything"
  assert any(
    row.code == "composition.invalid_scope_policy"
    for row in contract.validate_manifest(wrong_scope)
  )

  long_id = deepcopy(base)
  long_id["composition_id"] = "a" * 129
  assert any(
    row.code == "composition.invalid_identifier"
    for row in contract.validate_manifest(long_id)
  )


def test_scope_hierarchy_and_reconfiguration_policy_are_explicit() -> None:
  requested = _read_json(REQUESTED)
  scopes = requested["scope_policies"]
  assert [row["scope"] for row in scopes] == list(contract.SCOPE_ORDER)
  assert {row["scope"]: row["parent_scope"] for row in scopes} == contract.SCOPE_PARENT
  assert requested["reconfiguration_policy"] == {
    "active_episode_change": "forbidden",
    "allowed_barriers": ["episode_end", "pre_run", "world_rebuild"],
    "truth_affecting_change": "rebuild_scope_generation",
  }


def test_backend_request_is_bound_to_the_semantic_backend_service() -> None:
  requested = _read_json(REQUESTED)
  backend = requested["backend_request"]
  assert backend["backend_profile_id"] == "cpu_exact.reference"
  provider = next(
    row for row in requested["providers"] if row["provider_id"] == backend["provider_id"]
  )
  assert contract.BACKEND_SERVICE_KEY in provider["offered_services"]
  assert "CudaResidentBackend" not in REQUESTED.read_text(encoding="utf-8")


@pytest.mark.parametrize("dependency_kind", ["provider_after", "binding_provider", "system_after", "system_before"])
def test_unknown_dependencies_keep_owner_errors_before_common_graph_analysis(monkeypatch, dependency_kind: str) -> None:
  requested = _read_json(REQUESTED)
  missing = "unknown.dependency"
  if dependency_kind == "provider_after":
    row = requested["providers"][0]
    row["after_provider_ids"] = [missing]
    expected = contract.ValidationIssue("composition.unknown_provider", f"$.providers[{row['provider_id']}].after_provider_ids", missing)
  elif dependency_kind == "binding_provider":
    requested["service_bindings"][0]["provider_id"] = missing
    expected = contract.ValidationIssue("composition.unknown_provider", "$.service_bindings[0].provider_id", missing)
  else:
    row = requested["system_contributions"][0]
    field = "after" if dependency_kind == "system_after" else "before"
    row[field] = [missing]
    expected = contract.ValidationIssue("composition.unknown_system_dependency", f"$.system_contributions[{row['contribution_id']}].{field}", missing)

  analyze = contract.order_dependencies
  calls = []

  def only_declared_endpoints(nodes, edges):
    nodes, edges = tuple(nodes), tuple(edges)
    assert missing not in nodes
    assert all(edge.prerequisite in nodes and edge.dependent in nodes for edge in edges)
    calls.append(nodes)
    return analyze(nodes, edges)

  monkeypatch.setattr(contract, "order_dependencies", only_declared_endpoints)
  issues = contract.validate_manifest(requested)
  assert expected in issues
  assert all(issue.code.startswith("composition.") for issue in issues)
  assert len(calls) == 2
  with pytest.raises(contract.ContractError) as raised:
    contract.resolve_manifest(requested)
  assert expected in raised.value.issues
  # Invalid input reaches validation analysis only, never resolved-order emission.
  assert len(calls) == 4


def test_repeated_runtime_edges_from_distinct_owner_fields_keep_valid_orders() -> None:
  requested = _read_json(REQUESTED)
  expected = contract.resolve_manifest(requested)
  binding = next(row for row in requested["service_bindings"] if row["consumer_kind"] == "provider")
  provider = next(row for row in requested["providers"] if row["provider_id"] == binding["consumer_id"])
  provider["after_provider_ids"] = sorted(set(provider["after_provider_ids"]) | {binding["provider_id"]})
  system = next(row for row in requested["system_contributions"] if row["after"])
  dependency = next(row for row in requested["system_contributions"] if row["contribution_id"] == system["after"][0])
  dependency["before"] = sorted(set(dependency["before"]) | {system["contribution_id"]})
  assert contract.validate_manifest(requested) == []
  actual = contract.resolve_manifest(requested)
  assert actual["provider_construction_order"] == expected["provider_construction_order"]
  assert actual["system_registration_order"] == expected["system_registration_order"]


def test_runtime_cycle_diagnostic_retains_downstream_blocked_nodes() -> None:
  requested = _read_json(REQUESTED)
  for row in requested["system_contributions"]:
    row["after"], row["before"] = [], []
  root, left, right, tail = requested["system_contributions"][:4]
  left["after"] = [root["contribution_id"], right["contribution_id"]]
  right["after"] = [left["contribution_id"]]
  tail["after"] = [right["contribution_id"]]
  residual = sorted(row["contribution_id"] for row in (left, right, tail))
  expected = contract.ValidationIssue("composition.system_dependency_cycle", "$.system_contributions", ",".join(residual))
  assert contract.validate_manifest(requested) == [expected]
  with pytest.raises(contract.ContractError) as raised:
    contract.resolve_manifest(requested)
  assert raised.value.issues == (expected,)


@pytest.mark.parametrize("provider", [True, False])
@pytest.mark.parametrize(("common_code", "owner_code"), [
  ("kernel.graph.duplicate_node", "composition.duplicate_id"),
  ("kernel.graph.unknown_endpoint", None),
  ("kernel.graph.invalid_node", "composition.invalid_identifier"),
])
def test_invalid_common_report_is_never_emitted_as_a_usable_runtime_order(monkeypatch, provider, common_code, owner_code) -> None:
  requested = _read_json(REQUESTED)
  target_ids = {row["provider_id"] for row in requested["providers"]} if provider else {
    row["contribution_id"] for row in requested["system_contributions"]
  }
  analyze = contract.order_dependencies

  def invalidate_resolved_analysis(nodes, edges):
    report = analyze(nodes, edges)
    if set(nodes) == target_ids:
      assert report.valid and not report.residual
      return DagReport(report.order, (), (Diagnostic(common_code, "$.nodes[0]", "graph.subject", "graph issue"),))
    return report

  monkeypatch.setattr(contract, "order_dependencies", invalidate_resolved_analysis)
  if owner_code is None:
    owner_code = "composition.unknown_provider" if provider else "composition.unknown_system_dependency"
  expected = contract.ValidationIssue(
    owner_code, "$.providers" if provider else "$.system_contributions", "graph.subject",
  )
  # Validation and resolution use the same analyzed owner graph; neither can
  # treat a partial or invalid common report as an admitted execution order.
  assert contract.validate_manifest(requested) == [expected]
  with pytest.raises(contract.ContractError) as raised:
    contract.resolve_manifest(requested)
  assert raised.value.issues == (expected,)


def test_service_slot_binding_has_no_first_match_or_cross_kind_fallback() -> None:
  requested = _read_json(REQUESTED)
  binding = next(row for row in requested["service_bindings"] if row["consumer_kind"] == "provider")
  consumer_id, service = binding["consumer_id"], binding["service_key"]
  first = next(row for row in requested["providers"] if row["provider_id"] == binding["provider_id"])
  alternative = deepcopy(first)
  alternative["provider_id"] = "builtin.alternate"
  requested["providers"].append(alternative)
  duplicate = {**binding, "provider_id": alternative["provider_id"]}
  requested["service_bindings"].append(duplicate)

  case = deepcopy(requested)
  expected = contract.ValidationIssue(
    "composition.ambiguous_service_binding", f"$.providers[{consumer_id}].required_services", service,
  )
  assert expected in contract.validate_manifest(case)
  with pytest.raises(contract.ContractError):
    contract.resolve_manifest(case)

  # A valid existing plugin identity is not a provider identity. A removed
  # consumer reference also cannot satisfy the original consumer's slot.
  candidate = deepcopy(requested)
  candidate["service_bindings"].pop()
  modified = next(row for row in candidate["service_bindings"] if row == binding)
  ordinal = candidate["service_bindings"].index(modified)
  plugin_id = candidate["plugins"][0]["plugin_id"]
  modified["provider_id"] = plugin_id
  modified["consumer_id"] = plugin_id
  issues = contract.validate_manifest(candidate)
  assert contract.ValidationIssue(
    "composition.unknown_provider", f"$.service_bindings[{ordinal}].provider_id", plugin_id,
  ) in issues
  assert contract.ValidationIssue(
    "composition.unknown_consumer", f"$.service_bindings[{ordinal}].consumer_id", plugin_id,
  ) in issues
  assert contract.ValidationIssue(
    "composition.missing_service_binding", f"$.providers[{consumer_id}].required_services", service,
  ) in issues
  with pytest.raises(contract.ContractError):
    contract.resolve_manifest(candidate)


def test_owner_namespaces_distinguish_same_logical_id_and_do_not_bind_opaque_payload() -> None:
  requested = _read_json(REQUESTED)
  plugin_id = requested["plugins"][0]["plugin_id"]
  replacement = requested["providers"][0]["provider_id"]
  assert replacement != plugin_id
  requested["plugins"][0]["plugin_id"] = replacement
  for field in ("providers", "component_contributions", "system_contributions"):
    for row in requested[field]:
      if row["plugin_id"] == plugin_id:
        row["plugin_id"] = replacement
  # A configuration string may look like a declaration key but is opaque
  # owner data, not a registration or an implicit cross-kind reference.
  requested["plugins"][0]["configuration"] = {"provider_id": "nonexistent.provider"}
  assert contract.validate_manifest(requested) == []
  resolved = contract.resolve_manifest(requested)
  assert resolved["manifest"]["plugins"][0]["configuration"] == {"provider_id": "nonexistent.provider"}
  assert replacement in resolved["provider_construction_order"]


def test_shared_structural_location_and_duplicates_preserve_owner_boundaries() -> None:
  from python.simulation.composition.contract_shapes import duplicate_ordinals, iter_value_locations

  value = {"outer": [{"é": "value"}, "text"]}
  locations = list(iter_value_locations(value, "$", max_depth=2))
  assert [(row.path, row.is_key, row.depth, row.depth_exceeded) for row in locations] == [
    ("$", False, 0, False),
    ("$.outer", True, 0, False),
    ("$.outer", False, 1, False),
    ("$.outer[0]", False, 2, False),
    ("$.outer[0].é", True, 2, False),
    ("$.outer[0].é", False, 3, True),
    ("$.outer[1]", False, 2, False),
  ]
  assert duplicate_ordinals(["é", "e\u0301", "x", "x"]) == (3,)
  assert duplicate_ordinals(["é", "e\u0301", "x", "x"], key=contract.normalize_nfc) == (1, 3)


def test_raw_string_header_chunks_preserve_historical_framing() -> None:
  from python.simulation.composition._header_emission import cpp_raw_string_chunks

  assert cpp_raw_string_chunks("abcdefg", chunk_size=3, delimiter="EFJSON", trailing_comma=True) == (
    '    R"EFJSON(abc)EFJSON",',
    '    R"EFJSON(def)EFJSON",',
    '    R"EFJSON(g)EFJSON",',
  )
  assert cpp_raw_string_chunks("", chunk_size=3, delimiter="EFPLAN") == (
    '    R"EFPLAN()EFPLAN"',
  )


@pytest.mark.parametrize("delimiter", ["EFPLAN", "abcdefghijklmnop"])
def test_raw_string_header_chunks_resolve_collisions_deterministically(delimiter: str) -> None:
  from python.simulation.composition._header_emission import cpp_raw_string_chunks

  fallback = delimiter[:14] + "_1"
  second_fallback = delimiter[:14] + "_2"
  payload = f'before ){delimiter}" ){fallback}" after'
  expected = (f'    R"{second_fallback}({payload}){second_fallback}"',)
  assert cpp_raw_string_chunks(payload, chunk_size=1000, delimiter=delimiter) == expected
  assert cpp_raw_string_chunks(payload, chunk_size=1000, delimiter=delimiter) == expected


def test_raw_string_header_chunks_compile_and_round_trip() -> None:
  from python.simulation.composition._header_emission import cpp_raw_string_chunks

  payload = 'some )EFPLAN" and )EFPLAN_1" and\nmore text )EFPLAN"'
  chunks = cpp_raw_string_chunks(payload, chunk_size=33, delimiter="EFPLAN")
  source = "#include <iostream>\n#include <string_view>\nint main() {\n"
  source += "  constexpr std::string_view value =\n" + "\n".join(chunks)
  source += ";\n  std::cout << value;\n}\n"
  result = compile_cpp_snippet(source, binary_prefix="runtime_raw_string_header")
  assert result.returncode == 0, result.stderr
  assert result.stdout == payload


@pytest.mark.parametrize("delimiter", ["", "é", "has space", "a)", "abcdefghijklmnopq"])
def test_raw_string_header_chunks_reject_bad_delimiters(delimiter: str) -> None:
  from python.simulation.composition._header_emission import cpp_raw_string_chunks

  with pytest.raises(ValueError, match="delimiter"):
    cpp_raw_string_chunks("content", chunk_size=8, delimiter=delimiter)


@pytest.mark.parametrize("chunk_size", [0, -1, True])
def test_raw_string_header_chunks_reject_bad_sizes(chunk_size: int) -> None:
  from python.simulation.composition._header_emission import cpp_raw_string_chunks

  with pytest.raises(ValueError, match="chunk_size"):
    cpp_raw_string_chunks("content", chunk_size=chunk_size, delimiter="EFJSON")


@pytest.mark.parametrize("flag", [
  "include_provider_versions", "include_graph_hash", "include_scope_generations",
])
def test_manifest_evidence_boolean_fields_do_not_accept_integers(flag):
  value = _read_json(REQUESTED)
  value["evidence_policy"][flag] = 1
  assert any(row.code == "composition.invalid_evidence_policy" for row in contract.validate_manifest(value))


@pytest.mark.parametrize(("collection", "id_field", "field", "legacy_code"), [
  ("providers", "provider_id", "required_services", "composition.missing_service_binding"),
  ("providers", "provider_id", "after_provider_ids", "composition.unknown_provider"),
  ("system_contributions", "contribution_id", "required_services", "composition.missing_service_binding"),
  ("system_contributions", "contribution_id", "after", "composition.unknown_system_dependency"),
  ("system_contributions", "contribution_id", "before", "composition.unknown_system_dependency"),
])
def test_malformed_scalar_reference_preserves_v1_issue_aggregation(collection, id_field, field, legacy_code) -> None:
  candidate = _read_json(REQUESTED)
  owner_id = candidate[collection][0][id_field]
  candidate[collection][0][field] = "xyx"
  expected = [contract.ValidationIssue("composition.invalid_json_type", f"$.{collection}[0].{field}", "expected array")]
  expected += [contract.ValidationIssue(legacy_code, f"$.{collection}[{owner_id}].{field}", ch) for ch in ("x", "y")]
  if collection == "providers" and field == "required_services":
    expected.append(contract.ValidationIssue("composition.unknown_service", "$.service_bindings[0].service_key", "consumer does not require service"))
  # Historical v1 rejects the scalar shape but reports its iterable occurrence
  # facts as well. The shared binding graph must never admit the scalar input.
  assert contract.validate_manifest(candidate) == sorted(expected)
  with pytest.raises(contract.ContractError) as rejected:
    contract.resolve_manifest(candidate)
  assert rejected.value.issues == tuple(sorted(expected))


@pytest.mark.parametrize(("pointer", "value"), [
  ("/providers/0/plugin_id", []),
  ("/component_contributions/0/plugin_id", {}),
  ("/providers/0/required_services", None),
  ("/providers/0/after_provider_ids", 7),
  ("/system_contributions/0/after", [None, 7, {}]),
  ("/system_contributions/0/before", False),
  ("/service_bindings/0/consumer_kind", []),
])
def test_unhashable_or_noniterable_reference_preserves_v1_malformed_aggregate(pointer, value) -> None:
  candidate = _read_json(REQUESTED)
  candidate["composition_id"] = ""  # compound invalid input: prior aggregate owns visibility
  parent, field = _pointer_parent(candidate, pointer)
  parent[field] = value
  expected = contract.ValidationIssue("composition.invalid_json_type", "$", "malformed manifest shape or value")
  assert contract.validate_manifest(candidate) == [expected]
  with pytest.raises(contract.ContractError) as rejected:
    contract.resolve_manifest(candidate)
  assert rejected.value.issues == (expected,)


def test_non_ascii_nested_object_key_preserves_containing_owner_path() -> None:
  candidate = _read_json(REQUESTED)
  candidate["plugins"][0]["configuration"] = {"nested": {"with.dot.é": 1}}
  assert contract.validate_manifest(candidate) == [contract.ValidationIssue(
    "composition.invalid_json_type", "$.plugins[0].configuration.nested",
    "v1 native admission accepts ASCII object keys only",
  )]


@pytest.mark.parametrize(("collection", "id_field", "missing_field"), [
  ("plugins", "plugin_id", "artifact"),
  ("providers", "provider_id", "configuration"),
  ("component_contributions", "component_id", "registration_id"),
  ("system_contributions", "contribution_id", "registration_factory_id"),
])
def test_declaration_duplicate_diagnostic_uses_filtered_owner_ordinal(collection, id_field, missing_field) -> None:
  candidate = _read_json(REQUESTED)
  original = deepcopy(candidate[collection][0])
  previous_count = len(candidate[collection])
  incomplete = deepcopy(original)
  del incomplete[missing_field]
  candidate[collection].insert(0, incomplete)
  candidate[collection].append(original)
  assert contract.validate_manifest(candidate) == [
    contract.ValidationIssue("composition.duplicate_id", f"$.{collection}[{previous_count}]", f"duplicate value {original[id_field]!r} after Unicode NFC normalization"),
    contract.ValidationIssue("composition.missing_field", f"$.{collection}[0].{missing_field}", "field is required"),
  ]


def test_invalid_duplicate_provider_keeps_offered_service_diagnostic_without_authorizing_it() -> None:
  candidate = _read_json(REQUESTED)
  original = deepcopy(candidate["providers"][0])
  original["offered_services"] = []
  ordinal = len(candidate["providers"])
  candidate["providers"].append(original)
  expected = [
    contract.ValidationIssue("composition.duplicate_id", f"$.providers[{ordinal}]", f"duplicate value {original['provider_id']!r} after Unicode NFC normalization"),
    contract.ValidationIssue("composition.invalid_json_type", f"$.providers[{ordinal}].offered_services", "expected at least 1 entries"),
    contract.ValidationIssue("composition.service_not_offered", "$.service_bindings[21].provider_id", "simulation.acoustic.model"),
  ]
  assert contract.validate_manifest(candidate) == expected
  with pytest.raises(contract.ContractError) as rejected:
    contract.resolve_manifest(candidate)
  assert rejected.value.issues == tuple(expected)


@pytest.mark.parametrize("value", [None, False, 0, "", "\x00"])
def test_backend_join_preserves_existing_unknown_provider_diagnostic(value) -> None:
  candidate = _read_json(REQUESTED)
  candidate["backend_request"]["provider_id"] = value
  expected = contract.ValidationIssue("composition.unknown_provider", "$.backend_request.provider_id", str(value))
  assert contract.validate_manifest(candidate) == [expected]
  with pytest.raises(contract.ContractError) as rejected:
    contract.resolve_manifest(candidate)
  assert rejected.value.issues == (expected,)


@pytest.mark.parametrize(("field", "mutation", "message"), [
  ("provider_construction_order", "reverse", "does not match the owner-derived order"),
  ("system_registration_order", "unknown", "does not match the owner-derived order"),
  ("provider_construction_order", "duplicate", "must be duplicate-free"),
])
def test_resolved_artifact_validator_belongs_to_manifest_owner(field, mutation, message) -> None:
  resolved = _read_json(RESOLVED)
  contract.validate_resolved_manifest(resolved)
  if mutation == "reverse":
    resolved[field].reverse()
  elif mutation == "unknown":
    resolved[field][0] = "unknown.contribution"
  else:
    resolved[field].append(resolved[field][0])
  resolved["resolved_manifest_sha256"] = contract.canonical_sha256({key: value for key, value in resolved.items() if key != "resolved_manifest_sha256"})
  with pytest.raises(contract.ResolvedManifestError, match=message):
    contract.validate_resolved_manifest(resolved)
