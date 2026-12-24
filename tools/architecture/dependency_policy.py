"""Executable Python layer policy for the cross-language dependency inventory."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from tools.architecture.dependency_inventory import DependencyEdge, Inventory, build_inventory

REPO_ROOT = Path(__file__).resolve().parents[2]
EXCEPTION_PATH = REPO_ROOT / "tests/architecture/fixtures/python_dependency_transitions.json"

# Exact matches for namespace/package roots whose submodules must each carry an
# explicit architectural role rather than falling back to a broad catch-all.
_EXACT_ROLES: dict[str, str] = {
  "python": "shared",
  "echelon_forge_sdk": "sdk_values",
}

# These are responsibility groups, not top-level package names. In particular,
# python/ contains both low-level contracts and high-level training code.
# Do not add an unconditional ("python", "shared") catch-all here: new packages
# under python/ must declare an explicit architectural role so unowned modules
# surface as unclassified_module findings.
_PREFIX_ROLES = (
  ("python.tasking_contracts", "contracts"),
  ("python.architecture", "contracts"),
  ("python.angles", "contracts"),
  ("python.coercion", "contracts"),
  ("echelon_forge_sdk.composition", "sdk_values"),
  ("python.runtime_contracts", "contracts"),
  ("echelon_forge_sdk.contracts", "sdk_contracts"),
  # Client code may consume admitted contracts, not owner/provider internals.
  ("echelon_forge_sdk.client", "consumer_client"),
  ("python.mission_obs_taxonomy", "contracts"),
  ("python.scenario", "substrate"),
  ("python.content", "substrate"),
  ("python.mechanisms", "substrate"),
  # Runtime composition is a stdlib value-contract owner, not a facade/engine.
  ("python.simulation.composition", "contracts"),
  ("python.simulation", "substrate"),
  ("python.rl.tasking.bridge", "compatibility"),
  ("python.rl.runtime", "runtime_adapter"),
  ("python.rl", "policy"),
  ("python.models", "policy"),
  ("python.world_model", "policy"),
  ("python.testing", "test_support"),
  ("python.training_callbacks", "orchestration"),
  ("python.training", "orchestration"),
  ("python.experiment", "orchestration"),
  ("_world_model_train_impl", "orchestration"),
  ("gym_envs", "environment"),
  ("python.artifact_paths", "shared"),
  ("python.env_config", "shared"),
  ("python.runtime_bootstrap", "shared"),
  ("tests", "external"),
  ("tools.cli_args", "tool_shared"),
  ("tools.io_utils", "tool_shared"),
  ("tools.eval", "tool_eval"),
  ("evaluate", "tool_eval"),
  ("tools.diagnostics", "tool_diagnostics"),
  ("tools", "external"),
  ("examples", "external"),
  ("scripts", "external"),
  ("train", "external"),
  ("world_model_train", "external"),
)

# The independently distributable SDK cannot depend on *any* EF package,
# even one whose runtime role is itself contracts. Composition mechanics are
# terminal, public contracts may use them, clients may use both.
ALLOWED_TARGETS = {
  "sdk_values": frozenset({"sdk_values"}),
  "sdk_contracts": frozenset({"sdk_values", "sdk_contracts"}),
  "contracts": frozenset({"contracts", "sdk_values", "sdk_contracts"}),
  "consumer_client": frozenset({"sdk_values", "sdk_contracts", "consumer_client"}),
  "substrate": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared"}),
  "shared": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared"}),
  "environment": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared", "environment", "compatibility"}),
  "compatibility": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared", "policy", "runtime_adapter", "compatibility"}),
  "policy": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared", "environment", "policy", "runtime_adapter", "compatibility"}),
  "runtime_adapter": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared", "environment", "policy", "runtime_adapter", "compatibility"}),
  "orchestration": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared", "environment", "policy", "runtime_adapter", "orchestration", "compatibility"}),
  "tool_shared": frozenset({"tool_shared"}),
  "tool_eval": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared", "environment", "policy", "runtime_adapter", "orchestration", "compatibility", "tool_shared", "tool_eval", "external"}),
  "tool_diagnostics": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared", "environment", "policy", "runtime_adapter", "orchestration", "compatibility", "tool_shared", "tool_diagnostics", "external"}),
  "test_support": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared", "environment", "policy", "runtime_adapter", "orchestration", "test_support", "compatibility", "tool_shared", "tool_eval", "tool_diagnostics", "external"}),
  "external": frozenset({"contracts", "sdk_values", "sdk_contracts", "substrate", "shared", "environment", "policy", "runtime_adapter", "orchestration", "test_support", "compatibility", "tool_shared", "tool_eval", "tool_diagnostics", "consumer_client", "external"}),
}


def role_of(module: str) -> str:
  exact = _EXACT_ROLES.get(module)
  if exact is not None:
    return exact
  for prefix, role in _PREFIX_ROLES:
    if module == prefix or module.startswith(prefix + "."):
      return role
  return "unclassified"


@dataclass(frozen=True)
class PolicyFinding:
  source: str
  target: str
  source_role: str
  target_role: str
  code: str
  sites: int


def _transition_key(edge: DependencyEdge) -> tuple[str, str, str]:
  return edge.kind, edge.source, edge.target


def load_transitions(path: Path = EXCEPTION_PATH) -> dict[tuple[str, str, str], dict[str, object]]:
  payload = json.loads(path.read_text(encoding="utf-8"))
  if payload.get("schema_version") != "python_dependency_transition.v1":
    raise ValueError(f"unsupported transition schema: {payload.get('schema_version')!r}")
  entries = payload.get("entries")
  if not isinstance(entries, list):
    raise ValueError("transition fixture requires an entries list")
  transitions: dict[tuple[str, str, str], dict[str, object]] = {}
  for entry in entries:
    key = (entry["kind"], entry["source"], entry["target"])
    if key in transitions:
      raise ValueError(f"duplicate transition: {key}")
    if not all(str(entry.get(field, "")).strip() for field in ("owner", "reason", "exit_condition")):
      raise ValueError(f"transition requires owner, reason, exit_condition: {key}")
    if type(entry.get("max_sites")) is not int or entry["max_sites"] < 1:
      raise ValueError(f"transition requires positive max_sites: {key}")
    transitions[key] = entry
  return transitions


def check_python_policy(inventory: Inventory, transitions: dict[tuple[str, str, str], dict[str, object]]) -> list[PolicyFinding]:
  sites = Counter(_transition_key(edge) for edge in inventory.python_edges)
  findings: list[PolicyFinding] = []
  for module in inventory.python_modules:
    if role_of(module) == "unclassified":
      findings.append(PolicyFinding(module, "", "unclassified", "", "unclassified_module", 0))
  for (kind, source, target), count in sorted(sites.items()):
    source_role, target_role = role_of(source), role_of(target)
    if source_role == "unclassified" or target_role == "unclassified":
      findings.append(PolicyFinding(source, target, source_role, target_role, "unclassified_edge", count))
    elif target_role not in ALLOWED_TARGETS[source_role]:
      entry = transitions.get((kind, source, target))
      if entry is None:
        findings.append(PolicyFinding(source, target, source_role, target_role, "new_forbidden_edge", count))
      elif count > entry["max_sites"]:
        findings.append(PolicyFinding(source, target, source_role, target_role, "transition_growth", count))
  for (kind, source, target), entry in sorted(transitions.items()):
    count = sites.get((kind, source, target), 0)
    if count == 0:
      findings.append(PolicyFinding(source, target, role_of(source), role_of(target), "stale_transition", 0))
    elif role_of(target) in ALLOWED_TARGETS.get(role_of(source), frozenset()):
      findings.append(PolicyFinding(source, target, role_of(source), role_of(target), "unnecessary_transition", count))
  return findings


def classify_python_edges(inventory: Inventory, transitions: dict[tuple[str, str, str], dict[str, object]]) -> Counter[str]:
  states: Counter[str] = Counter()
  for edge in inventory.python_edges:
    source_role, target_role = role_of(edge.source), role_of(edge.target)
    if source_role == "unclassified" or target_role == "unclassified":
      states["unclassified"] += 1
    elif target_role in ALLOWED_TARGETS[source_role] and target_role == "compatibility":
      states["compatibility"] += 1
    elif target_role in ALLOWED_TARGETS[source_role]:
      states["allowed"] += 1
    elif _transition_key(edge) in transitions:
      states["transitional"] += 1
    else:
      states["forbidden"] += 1
  return states


def policy_report(inventory: Inventory, transitions: dict[tuple[str, str, str], dict[str, object]]) -> dict[str, object]:
  findings = check_python_policy(inventory, transitions)
  return {
    "states": dict(sorted(classify_python_edges(inventory, transitions).items())),
    "transition_count": len(transitions),
    "findings": [
      {
        "code": finding.code,
        "source": finding.source,
        "target": finding.target,
        "source_role": finding.source_role,
        "target_role": finding.target_role,
        "sites": finding.sites,
      }
      for finding in findings
    ],
  }


def main() -> int:
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--format", choices=("summary", "json"), default="summary")
  args = parser.parse_args()
  report = policy_report(build_inventory(), load_transitions())
  if args.format == "json":
    print(json.dumps(report, indent=2, ensure_ascii=True, sort_keys=True))
  else:
    print(f"transition_count={report['transition_count']}")
    print("states=" + ", ".join(f"{key}:{value}" for key, value in report["states"].items()))
    print(f"findings={len(report['findings'])}")
    for finding in report["findings"]:
      print(f"{finding['code']}: {finding['source']} -> {finding['target']} ({finding['sites']})")
  return 0 if not report["findings"] else 1


if __name__ == "__main__":
  raise SystemExit(main())
