"""Checks for the typed ScenarioLoader runtime seam.

Verify proxy protocol conformance, maintained construction through the facade,
and the neutral contract module dependency boundary.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports
from tests.architecture.helpers import ensure_repo_root_on_sys_path
from tests.support.paths import REPO_ROOT

ensure_repo_root_on_sys_path()

RUNTIME_CONTRACT_PATH = REPO_ROOT / "python" / "tasking_contracts" / "common" / "runtime_contract.py"


# --- Proxy conformance -----------------------------------------------------


def _protocol_members() -> set[str]:
    from python.tasking_contracts.common.runtime_contract import ScenarioLoaderRuntime

    return {
        name
        for name, member in vars(ScenarioLoaderRuntime).items()
        if not name.startswith("_") and callable(member)
    }


@pytest.mark.static_check
def test_protocol_members_match_required_method_set() -> None:
    from python.tasking_contracts.common.runtime_contract import (
        SCENARIO_LOADER_RUNTIME_OPTIONAL_METHODS,
        SCENARIO_LOADER_RUNTIME_REQUIRED_METHODS,
    )

    assert _protocol_members() == set(SCENARIO_LOADER_RUNTIME_REQUIRED_METHODS)
    assert not (
        SCENARIO_LOADER_RUNTIME_REQUIRED_METHODS & SCENARIO_LOADER_RUNTIME_OPTIONAL_METHODS
    )


def test_scenario_loader_runtime_proxy_defines_every_protocol_method_directly() -> None:
    ensure_repo_imports()
    from python.rl.runtime.world_batch.adapter import _ScenarioLoaderRuntimeProxy

    proxy_class_members = vars(_ScenarioLoaderRuntimeProxy)
    missing = [name for name in sorted(_protocol_members()) if name not in proxy_class_members]
    assert not missing, (
        "_ScenarioLoaderRuntimeProxy must implement the maintained sim-seam protocol "
        f"as real class methods (its __getattr__ raises): missing {missing}"
    )


def test_scenario_loader_runtime_proxy_signatures_match_protocol_exactly() -> None:
    ensure_repo_imports()
    from python.rl.runtime.world_batch.adapter import _ScenarioLoaderRuntimeProxy
    from python.tasking_contracts.common.runtime_contract import ScenarioLoaderRuntime

    mismatched: list[tuple[str, str, str]] = []
    for name in sorted(_protocol_members()):
        protocol_sig = inspect.signature(getattr(ScenarioLoaderRuntime, name))
        proxy_sig = inspect.signature(getattr(_ScenarioLoaderRuntimeProxy, name))
        if protocol_sig != proxy_sig:
            mismatched.append((name, str(protocol_sig), str(proxy_sig)))
    assert not mismatched, f"proxy/protocol signature drift: {mismatched}"


def test_scenario_loader_runtime_proxy_satisfies_runtime_checkable_protocol() -> None:
    ensure_repo_imports()
    from python.rl.runtime.world_batch.adapter import _ScenarioLoaderRuntimeProxy
    from python.tasking_contracts.common.runtime_contract import ScenarioLoaderRuntime

    proxy = _ScenarioLoaderRuntimeProxy(object(), 0)
    assert isinstance(proxy, ScenarioLoaderRuntime)
    # Sanity: the runtime check actually discriminates.
    assert not isinstance(object(), ScenarioLoaderRuntime)


def test_scenario_loader_runtime_proxy_exposes_live_facade_composition_settings() -> None:
    ensure_repo_imports()
    ef_py = pytest.importorskip("ef_py")
    from python.rl.runtime.world_batch.adapter import RuntimeFacadeAdapter
    from python.tasking_contracts.common.runtime_contract import ScenarioLoaderRuntime

    default_adapter = RuntimeFacadeAdapter(1)
    default_loader = default_adapter.make_scenario_loader(0)
    assert isinstance(default_loader.sim, ScenarioLoaderRuntime)
    assert not isinstance(default_loader.sim, ef_py.SimulationKernel)
    assert default_loader.sim.domain_profile() == "all"
    assert default_loader.sim.pipeline_phase_policy() == "semantic_causal_phases"

    subset_adapter = RuntimeFacadeAdapter(
        1,
        domain_profile="core,ground",
        pipeline_phase_policy="legacy",
    )
    subset_loader = subset_adapter.make_scenario_loader(0)
    assert subset_loader.sim.domain_profile() == "core,ground"
    assert subset_loader.sim.pipeline_phase_policy() == "legacy_registration_order"


def test_scenario_loader_runtime_proxy_deliberately_omits_optional_methods() -> None:
    ensure_repo_imports()
    from python.rl.runtime.world_batch.adapter import _ScenarioLoaderRuntimeProxy
    from python.tasking_contracts.common.runtime_contract import (
        SCENARIO_LOADER_RUNTIME_OPTIONAL_METHODS,
    )

    proxy = _ScenarioLoaderRuntimeProxy(object(), 0)
    present = [
        name
        for name in sorted(SCENARIO_LOADER_RUNTIME_OPTIONAL_METHODS)
        if hasattr(proxy, name)
    ]
    assert not present, (
        "optional sim-seam methods are absence-tolerated by every caller and the "
        "maintained proxy deliberately omits them; growing one is a reviewed, "
        f"opt-in decision, not a drive-by: {present}"
    )


# --- 3. Maintained-injection gate --------------------------------------------

def _count_scenario_loader_constructions(path: Path) -> int:
    """AST count of ``ScenarioLoader(...)`` / ``*.ScenarioLoader(...)`` calls.

    AST-based so docstring/comment mentions (e.g. the census in
    runtime_contract.py) never count as construction sites.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == "ScenarioLoader":
            count += 1
        elif isinstance(func, ast.Attribute) and func.attr == "ScenarioLoader":
            count += 1
    return count


def _iter_maintained_business_python_files() -> list[Path]:
    roots = [REPO_ROOT / "gym_envs", REPO_ROOT / "python", REPO_ROOT / "scripts"]
    files = [
        REPO_ROOT / "train.py",
        REPO_ROOT / "evaluate.py",
        REPO_ROOT / "world_model_train.py",
    ]
    testing_root = REPO_ROOT / "python" / "testing"
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            if path.is_relative_to(testing_root):
                # python/testing/** is the test-contract harness: raw-kernel
                # ScenarioLoader(sim) injection is explicitly test-only there.
                continue
            files.append(path)
    return [path for path in files if path.is_file()]


@pytest.mark.static_check
def test_maintained_paths_construct_scenario_loader_only_through_the_facade_proxy() -> None:
    construction_sites: dict[str, int] = {}
    for path in _iter_maintained_business_python_files():
        count = _count_scenario_loader_constructions(path)
        if count:
            construction_sites[path.relative_to(REPO_ROOT).as_posix()] = count

    assert construction_sites == {"python/rl/runtime/world_batch/adapter.py": 1}, (
        "maintained business paths must inject ScenarioLoader.sim only via the "
        "facade-backed _ScenarioLoaderRuntimeProxy; raw-kernel injection belongs "
        f"under tests/ or python/testing/ only. found: {construction_sites}"
    )


# --- 4. Neutral-layer import gate --------------------------------------------

_ALLOWED_CONTRACT_IMPORT_ROOTS = {"__future__", "typing"}


@pytest.mark.static_check
def test_runtime_contract_module_imports_stdlib_typing_only() -> None:
    tree = ast.parse(RUNTIME_CONTRACT_PATH.read_text(encoding="utf-8"))
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in _ALLOWED_CONTRACT_IMPORT_ROOTS:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            root = module.split(".", 1)[0]
            if node.level > 0 or root not in _ALLOWED_CONTRACT_IMPORT_ROOTS:
                offenders.append((node.lineno, f"from {'.' * node.level}{module}"))
    assert not offenders, (
        "python/tasking_contracts/common/runtime_contract.py must stay dependency-terminal "
        "(stdlib typing only; no ef_py/numpy/gym_envs/python.rl, no relative imports): "
        f"{offenders}"
    )
