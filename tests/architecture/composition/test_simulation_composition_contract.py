from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import random
import re
import shutil

import pytest

from tests.architecture.helpers import REPO_ROOT, compile_cpp_snippet
from tools.maintenance import simulation_composition_contract as contract


CONTRACT_HEADER = REPO_ROOT / "src/runtime/contracts/simulation_composition_contract.h"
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
SYSTEM_REGISTRATION = REPO_ROOT / "src/core/engine/simulation_kernel_systems.cpp"
SYSTEM_REGISTRY = REPO_ROOT / "src/core/engine/system_contribution_registry.cpp"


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


def test_generated_schema_and_default_fixtures_are_fresh() -> None:
  requested = contract.normalize_manifest(contract.default_compatibility_manifest())
  resolved = contract.resolve_manifest(requested)
  assert SCHEMA.read_text(encoding="utf-8") == _pretty(contract.manifest_schema())
  assert RESOLVED_SCHEMA.read_text(encoding="utf-8") == _pretty(contract.resolved_schema())
  assert REQUESTED.read_text(encoding="utf-8") == _pretty(requested)
  assert RESOLVED.read_text(encoding="utf-8") == _pretty(resolved)
  assert GENERATED_RESOLVED_HEADER.read_text(
    encoding="utf-8"
  ) == contract._default_resolved_header(resolved)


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
  assert "lexical-number validator" in schema["$comment"]
  assert "ASCII text only" in schema["$comment"]
  assert schema["properties"]["composition_id"]["maxLength"] == 128
  assert schema["$defs"]["canonical_value"]["oneOf"][3]["pattern"] == contract.ASCII_PATTERN
  serialized = SCHEMA.read_text(encoding="utf-8").lower()
  for forbidden in ("flecs", "napi", "nanobind", "javascript_object", "c++ pointer"):
    assert forbidden not in serialized


def test_cpp_contract_declares_same_versions_services_scopes_and_errors() -> None:
  header = CONTRACT_HEADER.read_text(encoding="utf-8")
  for token in (
    contract.SCHEMA_VERSION,
    contract.RESOLVED_SCHEMA_VERSION,
    contract.COMPOSITION_CONTRACT_VERSION,
    contract.RESOLVER_CONTRACT_VERSION,
    contract.CANONICALIZATION_ID,
    *contract.SCOPE_ORDER,
    *contract.SERVICE_KEYS,
    *contract.ERROR_CODES,
  ):
    assert f'"{token}"' in header
  for declaration in (
    "struct CompositionPluginDescriptor",
    "struct CompositionProviderDescriptor",
    "struct CompositionServiceBinding",
    "struct CompositionSystemContribution",
    "struct SimulationCompositionManifest",
    "struct ResolvedSimulationComposition",
    "constexpr bool can_supply_scope",
  ):
    assert declaration in header
  lowered = header.lower()
  for forbidden in ("#include <flecs", "#include <nlohmann", "node_api", "nanobind"):
    assert forbidden not in lowered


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


def test_default_fixture_tracks_current_component_and_system_registration() -> None:
  requested = _read_json(REQUESTED)
  engine_source = SYSTEM_REGISTRATION.read_text(encoding="utf-8")
  registry_source = SYSTEM_REGISTRY.read_text(encoding="utf-8")
  assert re.search(
    r"register_selected_contributions\(ecs, execution_profile_,\s*&installed_system_nodes_\)",
    engine_source,
  )
  assert "register_selected_component_contributions(ecs, common)" in registry_source
  assert "register_selected_system_contributions(ecs, common, installed_nodes)" in registry_source
  assert "selected_contribution_view(execution_profile_)" in engine_source
  assert not re.search(r"ecs\.component<[^>]+>\(\);", engine_source)
  assert not re.search(r"ecs\.system<[^>]+>", engine_source)
  assert not re.search(r"register_(?!default_)[a-z0-9_]+\s*\(ecs\)", engine_source)

  component_block = registry_source.split(
    "#define EF_DEFAULT_COMPONENT_CONTRIBUTIONS", 1
  )[1].split("#define EF_DEFAULT_SYSTEM_CONTRIBUTIONS", 1)[0]
  component_block = re.sub(r"\\\s*", "", component_block)
  component_rows = re.findall(
    r"X\(([^,]+),\s*\"([^\"]+)\",\s*\"([^\"]+)\"\)",
    component_block,
  )
  assert len(component_rows) == 94
  assert {(row[1], row[2]) for row in component_rows} == {
    (row["component_id"], row["registration_id"])
    for row in requested["component_contributions"]
  }

  system_block = registry_source.split(
    "#define EF_DEFAULT_SYSTEM_CONTRIBUTIONS", 1
  )[1].split("#define EF_COMPONENT_ROW", 1)[0]
  system_block = re.sub(r"\\\s*", "", system_block)
  system_rows = re.findall(
    r"X\(\"([^\"]+)\",\s*\"([^\"]+)\",\s*\"([^\"]+)\",\s*"
    r"\"([^\"]+)\",\s*(\d+),\s*\"([^\"]*)\"",
    system_block,
  )
  assert len(system_rows) == 37
  assert [row[0] for row in sorted(system_rows, key=lambda row: int(row[4]))] == (
    _read_json(RESOLVED)["system_registration_order"]
  )
  by_id = {row["contribution_id"]: row for row in requested["system_contributions"]}
  for contribution_id, factory, domain, stage_id, order, after in system_rows:
    row = by_id[contribution_id]
    assert factory == row["registration_factory_id"]
    assert domain == row["domain"]
    assert stage_id == f"legacy.stage.{int(order):02d}"
    assert after == (row["after"][0] if row["after"] else "")
  assert re.findall(
    r'X\("(builtin\.kernel\.system\.[^\"]+)",\s*"([^\"]+)",\s*(\d+),',
    registry_source,
  ) == [
    ("builtin.kernel.system.rwr_reset", "kernel.pre_update.00", "0"),
    ("builtin.kernel.system.esm_reset", "kernel.pre_update.01", "1"),
    ("builtin.kernel.system.maws_update", "kernel.pre_update.02", "2"),
  ]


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


def test_reference_registration_bootstraps_common_type_ids_before_extension() -> None:
  registry_source = SYSTEM_REGISTRY.read_text(encoding="utf-8")
  bootstrap = registry_source.split("void register_selected_contributions(", 1)[1]
  assert bootstrap.index("register_selected_component_contributions(ecs, common)") < (
    bootstrap.index("register_selected_system_contributions(ecs, common, installed_nodes)")
  )
  assert bootstrap.index("if (profile == common)") < (
    bootstrap.index("register_state_transfer_component_reflection(ecs)")
  )
  assert bootstrap.index("register_state_transfer_component_reflection(ecs)") < (
    bootstrap.index("ecs.component<SimObject>()")
  )
  assert bootstrap.index("ecs.component<SimObject>()") < (
    bootstrap.index("view.components.subspan(std::size(kDefaultComponents))")
  )
  assert bootstrap.index("view.components.subspan(std::size(kDefaultComponents))") < (
    bootstrap.index("view.systems.subspan(std::size(kDefaultSystems))")
  )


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
