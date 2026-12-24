"""Executable Python dependency inventory and boundary ratchet for issue #60."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.architecture.cmake_target_graph import (
  CMakeTargetEdge,
  build_edges,
)
from tools.architecture.dependency_inventory import (
  DependencyEdge,
  Inventory,
  build_inventory,
)
from tools.architecture.dependency_policy import (
  check_python_policy,
  load_transitions,
)
from tools.architecture.graph_algorithms import strongly_connected_components


@pytest.fixture(scope="module")
def inventory() -> Inventory:
  return build_inventory()


def _assert_native_dependency_graphs_acyclic(inventory: Inventory) -> None:
  assert strongly_connected_components(inventory.cpp_edges) == [], "C++ include cycle"
  assert strongly_connected_components(inventory.cmake_edges) == [], "CMake target cycle"


@pytest.mark.static_check
def test_real_native_dependency_graphs_have_no_cycles(inventory: Inventory) -> None:
  assert inventory.cpp_files and inventory.cpp_edges and inventory.cmake_edges
  _assert_native_dependency_graphs_acyclic(inventory)


def _assert_experimental_targets_unreachable_from_production(edges) -> None:
  graph: dict[str, set[str]] = {}
  for edge in edges:
    graph.setdefault(edge.source, set()).add(edge.target)
  experimental = {
    "ef_cuda_resident_backend",
    "ef_cuda_resident_full_window_runner",
    "ef_py_diagnostics",
  }
  for production in ("ef_py", "ef_facade", "ef_facade_backend", "ef_core"):
    pending, seen = [production], set()
    while pending:
      node = pending.pop()
      if node in seen:
        continue
      seen.add(node)
      assert (
        node not in experimental and not node.startswith("ef_gpu_") or node == "ef_gpu_experiments"
      ), f"non-production experimental target reachable from {production}: {node}"
      pending.extend(graph.get(node, ()))


@pytest.mark.static_check
def test_experimental_targets_are_transitively_excluded_from_production(inventory: Inventory) -> None:
  _assert_experimental_targets_unreachable_from_production(inventory.cmake_edges)


def test_experimental_link_guard_rejects_a_renamed_intermediate_target(tmp_path: Path) -> None:
  path = tmp_path / "CMakeLists.txt"
  path.write_text("""
add_library(ef_facade STATIC facade.cpp)
add_library(ef_hidden_adapter STATIC helper.cpp)
add_library(ef_cuda_resident_backend STATIC resident.cpp)
target_link_libraries(ef_facade PRIVATE ef_hidden_adapter)
target_link_libraries(ef_hidden_adapter PRIVATE ef_cuda_resident_backend)
""", encoding="utf-8")
  with pytest.raises(AssertionError, match="non-production experimental target reachable from ef_facade"):
    _assert_experimental_targets_unreachable_from_production(build_edges(path))


def test_cpp_cycle_gate_rejects_injected_back_edge(inventory: Inventory) -> None:
  forward = DependencyEdge("cpp_include", "src/components/a.h", "src/components/b.h", "src/components/a.h", 1)
  reverse = DependencyEdge("cpp_include", "src/components/b.h", "src/components/a.h", "src/components/b.h", 1)
  changed = Inventory(inventory.python_modules, inventory.python_edges, inventory.cpp_files,
                      (*inventory.cpp_edges, forward, reverse), inventory.cmake_edges,
                      inventory.unresolved_python_imports)
  with pytest.raises(AssertionError, match=r"C\+\+ include cycle"):
    _assert_native_dependency_graphs_acyclic(changed)


@pytest.mark.static_check
def test_python_dependency_policy_has_no_unregistered_or_growing_edges(inventory: Inventory) -> None:
  transitions = load_transitions()

  findings = check_python_policy(inventory, transitions)

  assert findings == [], "; ".join(
    f"{finding.code}: {finding.source} -> {finding.target} ({finding.sites})"
    for finding in findings
  )


@pytest.mark.static_check
def test_python_dependency_inventory_has_no_unresolved_internal_imports_or_cycles(inventory: Inventory) -> None:
  assert inventory.unresolved_python_imports == ()
  assert strongly_connected_components(inventory.python_edges) == []


@pytest.mark.static_check
def test_unresolved_dynamic_internal_imports_have_no_maintained_source_callers(
  inventory: Inventory,
) -> None:
  # Negative test probes deliberately attempt now-absent imports. Preserve
  # them in the inventory, rather than misclassifying them as real consumers
  # or silently omitting all unresolved literal calls.
  assert not [
    finding for finding in inventory.unresolved_dynamic_python_imports
    if not str(finding["path"]).startswith("tests/")
  ]


def test_literal_dynamic_dependencies_report_missing_internal_targets(tmp_path: Path) -> None:
  from tools.architecture.dependency_inventory import python_inventory

  sources = {
    "python/consumer.py": (
      'import importlib\n'
      'importlib.import_module("python.existing")\n'
      'importlib.import_module("python.removed")\n'
      '__import__("tools.removed")\n'
      'importlib.import_module("python.namespace")\n'
      'importlib.import_module("optional_external")\n'
      'importlib.import_module(".relative", "python")\n'
      '__import__("python.relative", level=1)\n'
    ),
    "python/existing.py": "",
    "python/namespace/sample.py": "",
    "tests/test_consumer.py": (
      'import importlib\n'
      'def test_missing():\n'
      '    importlib.import_module("python.removed")\n'
    ),
  }
  for relative, source in sources.items():
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
  _, edges, unresolved, dynamic = python_inventory(tmp_path)
  assert [edge.target for edge in edges] == ["python.existing"]
  assert unresolved == ()
  assert [(r["path"], r["import"], r["scope"]) for r in dynamic] == [
    ("python/consumer.py", "python.removed", "module"),
    ("python/consumer.py", "tools.removed", "module"),
    ("python/consumer.py", "python.relative", "module"),
    ("tests/test_consumer.py", "python.removed", "deferred"),
  ]


def test_literal_dynamic_aliases_and_known_relative_packages(tmp_path: Path) -> None:
  from tools.architecture.dependency_inventory import python_inventory

  sources = {
    "python/consumer.py": (
      'from importlib import import_module as load\n'
      'import importlib as loader\n'
      'import importlib.resources\n'
      'load("python.existing")\n'
      'if importlib.import_module("python.existing"):\n'
      '    pass\n'
      'loader.import_module(name=".child", package="python.nested")\n'
      'load("python.missing")\n'
      'def local():\n'
      '    from importlib import import_module\n'
      '    import_module(".existing", __package__)\n'
      'def shadow(load):\n'
      '    load("python.false_edge")\n'
      'def shadow_module(loader):\n'
      '    loader.import_module("python.false_edge")\n'
      'def rebind():\n'
      '    from importlib import import_module as only\n'
      '    only = object()\n'
      '    only("python.false_edge")\n'
      'class Example:\n'
      '    load = object()\n'
      '    load("python.false_edge")\n'
      '    def method(self):\n'
      '        load("python.existing")\n'
      '(lambda load: load("python.false_edge"))(None)\n'
      '[load("python.false_edge") for load in []]\n'
      'load("python.existing")\n'
      'load(".unknown", computed_package)\n'
      'loader.import_module("..invalid", "python")\n'
    ),
    "python/nested/__init__.py": (
      'from importlib import import_module\n'
      'import_module(".child", __name__)\n'
      'import_module(".missing", __name__)\n'
    ),
    "python/nested/child.py": "",
    "python/existing.py": "",
  }
  for relative, source in sources.items():
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
  _, edges, unresolved, dynamic = python_inventory(tmp_path)
  actual = [(edge.source, edge.target, edge.scope) for edge in edges if edge.kind == "python_dynamic"]
  assert actual.count(("python.consumer", "python.existing", "module")) == 3
  assert actual.count(("python.consumer", "python.existing", "deferred")) == 2
  assert actual.count(("python.consumer", "python.nested.child", "module")) == 1
  assert actual.count(("python.nested", "python.nested.child", "module")) == 1
  assert len(actual) == 7
  assert unresolved == ()
  assert [(r["path"], r["import"]) for r in dynamic] == [
    ("python/consumer.py", "python.missing"),
    ("python/consumer.py", "python:..invalid"),
    ("python/nested/__init__.py", "python.nested.missing"),
  ]


def test_scripted_opponent_has_a_scenario_owner_and_retired_examples_shim_is_absent(
  inventory: Inventory,
) -> None:
  import importlib
  from python.scenario.runtime import RedScriptedAgent as scenario_red_scripted_agent
  from python.scenario.runtime.red_scripted_agent import (
    RedScriptedAgent as canonical_red_scripted_agent,
  )

  assert scenario_red_scripted_agent is canonical_red_scripted_agent
  with pytest.raises(ModuleNotFoundError):
    importlib.import_module("examples.agents.red_agent")
  assert "examples.agents" not in inventory.python_modules
  assert "examples.agents.red_agent" not in inventory.python_modules
  assert not any(
    edge.source.startswith("gym_envs") and edge.target.startswith("examples")
    for edge in inventory.python_edges
  )


@pytest.mark.parametrize(
  ("source", "target", "path"),
  [
    ("gym_envs.synthetic", "examples.agents", "gym_envs/synthetic.py"),
    ("python.simulation.backend", "python.rl.runtime.simulation_provider", "python/simulation/backend.py"),
    ("echelon_forge_sdk.client.offline", "python.simulation.backend", "echelon_forge_sdk/client/offline.py"),
    ("echelon_forge_sdk.client.offline", "python.runtime_contracts.authority", "echelon_forge_sdk/client/offline.py"),
    ("echelon_forge_sdk.contracts.runtime_identity_projection", "python.runtime_contracts.authority", "echelon_forge_sdk/contracts/runtime_identity_projection.py"),
    ("echelon_forge_sdk.composition.declarations", "echelon_forge_sdk.contracts.consumer_capabilities", "echelon_forge_sdk/composition/declarations.py"),
    ("echelon_forge_sdk.contracts.runtime_identity_projection", "echelon_forge_sdk.client.offline",
     "echelon_forge_sdk/contracts/runtime_identity_projection.py"),
    ("gym_envs.leader_env", "python.rl.runtime.simulation_provider", "gym_envs/leader_env.py"),
  ],
)
def test_new_reverse_dependency_is_rejected(inventory: Inventory, source: str, target: str, path: str) -> None:
  injected = DependencyEdge("python_import", source, target, path, 1)
  changed = Inventory(
    inventory.python_modules,
    (*inventory.python_edges, injected),
    inventory.cpp_files,
    inventory.cpp_edges,
    inventory.cmake_edges,
    inventory.unresolved_python_imports,
  )

  assert any(
    finding.code == "new_forbidden_edge" and finding.source == source and finding.target == target
    for finding in check_python_policy(changed, load_transitions())
  )


def test_unowned_python_package_is_rejected_as_unclassified(inventory: Inventory) -> None:
  modules = dict(inventory.python_modules)
  modules["python.unowned_pkg.helper"] = "python/unowned_pkg/helper.py"
  changed = Inventory(
    modules,
    inventory.python_edges,
    inventory.cpp_files,
    inventory.cpp_edges,
    inventory.cmake_edges,
    inventory.unresolved_python_imports,
  )

  assert any(
    finding.code == "unclassified_module" and finding.source == "python.unowned_pkg.helper"
    for finding in check_python_policy(changed, load_transitions())
  )


@pytest.mark.parametrize(
  ("source", "target", "path"),
  [
    ("evaluate", "tools.diagnostics.common", "evaluate.py"),
    ("tools.eval.eval_utils", "tools.diagnostics.common", "tools/eval/eval_utils.py"),
    ("tools.diagnostics.leader_perf_probe", "tools.eval.sb3_eval_base", "tools/diagnostics/leader_perf_probe.py"),
    ("tools.cli_args", "tools.diagnostics.common", "tools/cli_args.py"),
    ("tools.io_utils", "python.env_config", "tools/io_utils.py"),
  ],
)
def test_tool_shared_eval_and_diagnostics_boundaries_reject_cross_dependencies(
  inventory: Inventory,
  source: str,
  target: str,
  path: str,
) -> None:
  injected = DependencyEdge("python_import", source, target, path, 1)
  changed = Inventory(
    inventory.python_modules,
    (*inventory.python_edges, injected),
    inventory.cpp_files,
    inventory.cpp_edges,
    inventory.cmake_edges,
    inventory.unresolved_python_imports,
  )

  assert any(
    finding.code == "new_forbidden_edge" and finding.source == source and finding.target == target
    for finding in check_python_policy(changed, load_transitions())
  )


def test_transition_growth_is_rejected(inventory: Inventory) -> None:
  transitions = load_transitions()
  synthetic_transition = False
  if not transitions:
    synthetic_transition = True
    synthetic_key = (
      "python_import",
      "gym_envs.synthetic",
      "python.rl.policy_algo.ppo_adaptive_kl",
    )
    transitions = {
      synthetic_key: {
        "kind": synthetic_key[0],
        "source": synthetic_key[1],
        "target": synthetic_key[2],
        "owner": "test",
        "reason": "test",
        "exit_condition": "test",
        "max_sites": 1,
      }
    }
  transition = next(iter(transitions.values()))
  injected = DependencyEdge(
    str(transition["kind"]),
    str(transition["source"]),
    str(transition["target"]),
    "gym_envs/synthetic.py",
    1,
  )
  injected_edges = (injected, injected) if synthetic_transition else (injected,)
  changed = Inventory(
    inventory.python_modules,
    (*inventory.python_edges, *injected_edges),
    inventory.cpp_files,
    inventory.cpp_edges,
    inventory.cmake_edges,
    inventory.unresolved_python_imports,
  )

  assert any(
    finding.code == "transition_growth" and finding.source == injected.source
    for finding in check_python_policy(changed, transitions)
  )


@pytest.mark.parametrize(
  ("target", "edge_present", "expected_code"),
  [
    ("python.rl.runtime.simulation_provider", False, "stale_transition"),
    ("echelon_forge_sdk.composition.declarations", True, "unnecessary_transition"),
  ],
)
def test_transition_entry_must_retire_when_no_longer_needed(target: str, edge_present: bool, expected_code: str) -> None:
  source = "python.simulation.backend"
  path = "python/simulation/backend.py"
  edge = DependencyEdge("python_import", source, target, path, 1)
  inventory = Inventory(
    {source: path, target: target.replace(".", "/") + ".py"},
    (edge,) if edge_present else (),
    (), (), (), (),
  )
  transitions = {
    edge.identity(): {
      "kind": edge.kind,
      "source": source,
      "target": target,
      "owner": "test",
      "reason": "test transition",
      "exit_condition": "original edge removed or allowed",
      "max_sites": 1,
    }
  }
  findings = check_python_policy(inventory, transitions)
  assert [(finding.code, finding.source, finding.target, finding.sites) for finding in findings] == [
    (expected_code, source, target, int(edge_present)),
  ]
  assert check_python_policy(inventory, {}) == []


def test_dependency_cycle_detection_accepts_python_and_cmake_edges() -> None:
  pairs = [("b", "a"), ("a", "b"), ("b", "a"), ("b", "c"),
           ("c", "d"), ("d", "c"), ("d", "sink"), ("self", "self")]
  expected = [["a", "b"], ["c", "d"]]
  for ordered in (pairs, list(reversed(pairs)), []):
    want = expected if ordered else []
    assert strongly_connected_components(tuple(
      DependencyEdge("python", source, target, "example.py", 1)
      for source, target in ordered
    )) == want
    assert strongly_connected_components(tuple(
      CMakeTargetEdge(source, target, "CMakeLists.txt", 1)
      for source, target in ordered
    )) == want


def test_dependency_cycle_detection_handles_deep_source_graph() -> None:
  names = [f"node{ordinal:05}" for ordinal in range(2000)]
  edges = tuple(
    DependencyEdge("python", source, target, "example.py", 1)
    for source, target in zip(names, names[1:])
  )
  assert strongly_connected_components(edges) == []
  # Also require a real long cycle to be reported, rather than treating deep
  # graphs as unsupported or silently dropping their edges.
  back = DependencyEdge("python", names[-1], names[0], "example.py", 2)
  assert strongly_connected_components((*edges, back)) == [names]


def test_dependency_cycle_detection_matches_independent_mutual_reachability() -> None:
  import random

  rng = random.Random(124)
  nodes = [f"module{i}" for i in range(9)]
  for _ in range(80):
    pairs = [(a, b) for a in nodes for b in nodes if rng.random() < 0.18]
    reach = {node: {node} for node in nodes}
    for a, b in pairs:
      reach[a].add(b)
    # The small independent transitive-closure oracle uses no DFS or SCC
    # machinery. Mutual reachability is the defining equivalence relation.
    for k in nodes:
      for a in nodes:
        if k in reach[a]:
          reach[a].update(reach[k])
    remaining = set(nodes)
    expected = []
    while remaining:
      a = min(remaining)
      group = {b for b in remaining if b in reach[a] and a in reach[b]}
      remaining -= group
      if len(group) > 1:
        expected.append(sorted(group))
    edges = [DependencyEdge("python", a, b, "example.py", 1) for a, b in pairs]
    rng.shuffle(edges)
    assert strongly_connected_components(edges) == sorted(expected)


def test_cmake_target_graph_rejects_a_synthetic_back_edge(tmp_path: Path) -> None:
  cmake = tmp_path / "CMakeLists.txt"
  cmake.write_text(
    "\n".join(
      (
        "add_library(ef_core STATIC core.cpp)",
        "add_library(ef_content STATIC content.cpp)",
        "target_link_libraries(ef_core PUBLIC ef_content)",
        "target_link_libraries(ef_content PRIVATE ef_core)",
      )
    ),
    encoding="utf-8",
  )

  edges = build_edges(cmake)

  assert [(edge.source, edge.target) for edge in edges] == [
    ("ef_content", "ef_core"),
    ("ef_core", "ef_content"),
  ]
  assert strongly_connected_components(edges) == [["ef_content", "ef_core"]]
  with pytest.raises(AssertionError, match="CMake target cycle"):
    _assert_native_dependency_graphs_acyclic(Inventory({}, (), (), (), tuple(edges), ()))


def test_cmake_target_graph_preserves_command_line_numbers(tmp_path: Path) -> None:
  cmake = tmp_path / "CMakeLists.txt"
  cmake.write_text(
    "# leading comment\n"
    "add_library(ef_core STATIC core.cpp)\n"
    "add_library(ef_content STATIC content.cpp)\n"
    "target_link_libraries(ef_core PUBLIC\n"
    "  ef_content)\n",
    encoding="utf-8",
  )
  edges = build_edges(cmake)
  edge = next(edge for edge in edges if edge.source == "ef_core" and edge.target == "ef_content")
  assert edge.line == 4


def test_cmake_target_graph_follows_literal_subdirectories_and_public_aliases(tmp_path: Path) -> None:
  root = tmp_path / "CMakeLists.txt"
  child = tmp_path / "native" / "kernel" / "CMakeLists.txt"
  child.parent.mkdir(parents=True)
  root.write_text(
    "add_library(ef_domain STATIC domain.cpp)\n"
    "add_subdirectory(native/kernel)\n"
    "target_link_libraries(ef_domain PRIVATE EchelonForge::kernel)\n",
    encoding="utf-8",
  )
  child.write_text(
    "add_library(ef_kernel STATIC kernel.cpp)\n"
    "add_library(EchelonForge::kernel ALIAS ef_kernel)\n"
    "target_link_libraries(ef_kernel PRIVATE ef_domain)\n",
    encoding="utf-8",
  )
  edges = build_edges(root)
  assert {(edge.source, edge.target) for edge in edges} == {
    ("ef_domain", "ef_kernel"), ("ef_kernel", "ef_domain"),
  }
  assert strongly_connected_components(edges) == [["ef_domain", "ef_kernel"]]
  assert {edge.path for edge in edges} == {root.as_posix(), child.as_posix()}


def test_rl_runtime_package_exports_resolve_without_retired_world_batch_shim() -> None:
  import importlib.util
  import python.rl.runtime as rl_runtime

  assert "world_batch_vec_env" not in rl_runtime.__all__
  assert "world_batch" in rl_runtime.__all__
  assert importlib.util.find_spec("python.rl.runtime.world_batch_vec_env") is None
  missing = [
    name
    for name in rl_runtime.__all__
    if importlib.util.find_spec(f"python.rl.runtime.{name}") is None
  ]
  assert missing == []


@pytest.mark.static_check
def test_retired_universal_env_shim_is_absent_and_parts_stay_lazy(inventory: Inventory) -> None:
  import importlib
  import subprocess
  import sys

  assert "gym_envs.universal_env" not in inventory.python_modules
  with pytest.raises(ModuleNotFoundError):
    importlib.import_module("gym_envs.universal_env")

  repo_root = Path(__file__).resolve().parents[3]
  script = (
    "import sys\n"
    "import gym_envs.universal_env_parts as parts\n"
    "eager = [\n"
    "    m for m in (\n"
    "        'gym_envs.universal_env_parts.common',\n"
    "        'gym_envs.universal_env_parts.info',\n"
    "        'gym_envs.universal_env_parts.naval_actions',\n"
    "        'gym_envs.universal_env_parts.observations',\n"
    "        'python.rl',\n"
    "    )\n"
    "    if m in sys.modules\n"
    "]\n"
    "assert not eager, f'universal_env_parts eagerly imported: {eager}'\n"
    "assert parts.temporal_history_enabled(4) is True\n"
    "assert 'gym_envs.universal_env_parts.history' in sys.modules\n"
    "assert 'gym_envs.universal_env_parts.observations' not in sys.modules\n"
    "assert 'python.rl' not in sys.modules\n"
  )
  result = subprocess.run(
    [sys.executable, "-c", script],
    cwd=repo_root,
    capture_output=True,
    text=True,
    check=False,
  )
  assert result.returncode == 0, result.stderr


@pytest.mark.static_check
def test_tasking_bridge_and_runtime_adapters_do_not_reexport_neutral_contracts() -> None:
  import subprocess
  import sys
  import python.rl.runtime.execution_runtime as execution_runtime
  import python.rl.runtime.leader_window_runtime as leader_window_runtime

  assert not hasattr(execution_runtime, "coerce_timing_dict")
  assert "coerce_timing_dict" not in execution_runtime.__all__
  assert all(hasattr(execution_runtime, name) for name in execution_runtime.__all__)

  assert not hasattr(leader_window_runtime, "coerce_timing_dict")
  assert not hasattr(leader_window_runtime, "LeaderDecisionState")
  assert "coerce_timing_dict" not in leader_window_runtime.__all__
  assert "LeaderDecisionState" not in leader_window_runtime.__all__
  assert all(hasattr(leader_window_runtime, name) for name in leader_window_runtime.__all__)

  repo_root = Path(__file__).resolve().parents[3]
  script = (
    "import sys, types\n"
    "sys.modules['ef_py'] = types.ModuleType('ef_py')\n"
    "import python.rl.tasking.bridge as bridge\n"
    "import python.tasking_contracts.common.bridge_views as bridge_views\n"
    "assert bridge.__all__, 'python.rl.tasking.bridge must declare __all__'\n"
    "leaked_all = sorted(set(bridge.__all__) & set(bridge_views.__all__))\n"
    "assert leaked_all == [], f'leaked in __all__: {leaked_all}'\n"
    "leaked_attr = sorted(name for name in bridge_views.__all__ if hasattr(bridge, name))\n"
    "assert leaked_attr == [], f'leaked attributes: {leaked_attr}'\n"
    "missing = sorted(name for name in bridge.__all__ if not hasattr(bridge, name))\n"
    "assert missing == [], f'missing __all__ attributes: {missing}'\n"
  )
  result = subprocess.run(
    [sys.executable, "-c", script],
    cwd=repo_root,
    capture_output=True,
    text=True,
    check=False,
  )
  assert result.returncode == 0, result.stderr


def test_portable_sdk_missing_static_and_dynamic_imports_fail_closed(tmp_path: Path) -> None:
  from tools.architecture.dependency_inventory import python_inventory

  sources = {
    "echelon_forge_sdk/__init__.py": "",
    "echelon_forge_sdk/contracts/__init__.py": "",
    "echelon_forge_sdk/contracts/existing.py": "",
    "echelon_forge_sdk/client/probe.py": (
      'import echelon_forge_sdk.contracts.existing\n'
      'import echelon_forge_sdk.contracts.missing_direct\n'
      'from echelon_forge_sdk.contracts.missing_from import value\n'
      'from ..contracts.missing_relative import value\n'
      'from importlib import import_module\n'
      'import_module("echelon_forge_sdk.contracts.missing_dynamic")\n'
    ),
  }
  for relative, source in sources.items():
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
  modules, edges, unresolved, dynamic = python_inventory(tmp_path)
  assert "echelon_forge_sdk.client.probe" in modules
  assert [edge.target for edge in edges] == ["echelon_forge_sdk.contracts.existing"]
  assert [row["import"] for row in unresolved] == [
    "echelon_forge_sdk.contracts.missing_direct",
    "echelon_forge_sdk.contracts.missing_from",
    "echelon_forge_sdk.contracts.missing_relative",
  ]
  assert [row["import"] for row in dynamic] == ["echelon_forge_sdk.contracts.missing_dynamic"]
