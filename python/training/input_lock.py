"""Check opted-in training inputs against the experiment owner's frozen lock.

This is a lightweight preflight for the current invocation.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from python.scenario.compiler import CompiledScenario


_LOCK_PATH = "resolved_input_lock_path"


def _training_lock_path(runtime: dict[str, Any]) -> str | Path | None:
    """Distinguish an absent selection from a malformed or shadowed one."""
    evidence = runtime.get("production_evidence", {})
    if isinstance(evidence, dict) and _LOCK_PATH not in evidence and _LOCK_PATH not in runtime:
        return None

    from python.experiment.resolved_input_lock import InputLockError

    if not isinstance(evidence, dict):
        raise InputLockError("input_lock.training_lock_path: production_evidence must be an object")
    if _LOCK_PATH in evidence and _LOCK_PATH in runtime:
        raise InputLockError("input_lock.training_lock_path: multiple lock declarations")
    path = evidence[_LOCK_PATH] if _LOCK_PATH in evidence else runtime[_LOCK_PATH]
    if not isinstance(path, (str, Path)) or not str(path).strip():
        raise InputLockError("input_lock.training_lock_path: expected a nonempty path")
    return path


def _execution_config(config: dict[str, Any]) -> dict[str, Any]:
    result = dict(config)
    if "runtime" in result:
        runtime = dict(result["runtime"])
        runtime.pop(_LOCK_PATH, None)
        runtime.pop("production_evidence", None)
        runtime.pop("run_recorder", None)
        if runtime:
            result["runtime"] = runtime
        else:
            result.pop("runtime")
    return result


@dataclass(frozen=True)
class TrainingInputAdmission:
    """Process-local handoff of the exact ScenarioCompiler product admitted."""

    digest: str
    compiled_scenario: CompiledScenario


def admit_training_input_lock(
    bootstrap: Any, *, repo_root: str | Path | None = None
) -> TrainingInputAdmission | None:
    """Validate effective inputs and retain the product for runtime consumption."""

    lock_path = _training_lock_path(bootstrap.runtime_cfg)
    if lock_path is None:
        return None

    from python.env_config import resolve_env_settings
    from python.experiment.resolved_input_lock import (
        InputLockError,
        canonical_json_bytes,
        load_resolved_input_lock_path,
        project_compiled_scenario_dependencies,
        scenario_dependency_refs,
    )
    from python.scenario.compiler import ScenarioCompiler

    candidate = load_resolved_input_lock_path(lock_path)
    locked = candidate.as_dict()["input_lock"]
    config = _execution_config(bootstrap.train_config)
    locked_config = _execution_config(locked["config"])
    if canonical_json_bytes(config) != canonical_json_bytes(locked_config):
        raise InputLockError("input_lock.training_config_mismatch")
    if bootstrap.n_envs != locked_config.get("n_envs", 1):
        raise InputLockError("input_lock.training_world_count_mismatch")
    if bootstrap.training_seed is None or bootstrap.training_seed not in locked["effective_seed_set"]:
        raise InputLockError("input_lock.training_seed_mismatch")
    layer = str(locked_config.get("agent_layer", "execution")).strip().lower() or "execution"
    if getattr(bootstrap, "agent_layer", layer) != layer:
        raise InputLockError("input_lock.training_agent_layer_mismatch")
    expected_settings = resolve_env_settings(locked_config, SimpleNamespace())
    if bootstrap.env_settings != expected_settings:
        raise InputLockError("input_lock.training_env_settings_mismatch")

    root = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parents[2]
    # Compare targets, but compile the invoked locator. Compiling only its
    # resolved target would lose the root occurrence and any later retarget.
    scenario_path = Path(bootstrap.scenario_path)
    if scenario_path.resolve() != (root / locked["scenario"]["path"]).resolve():
        raise InputLockError("input_lock.training_scenario_mismatch")
    compiled = ScenarioCompiler.compile_path(str(scenario_path))
    dependencies = project_compiled_scenario_dependencies(compiled, repo_root=root, require_exact_resources=True)
    if canonical_json_bytes(scenario_dependency_refs(locked["dependencies"])) != canonical_json_bytes(
        dependencies
    ):
        raise InputLockError("input_lock.training_scenario_dependencies_mismatch")
    source_facts = [fact for fact in compiled.semantic_dependency_facts if fact.role == "source"]
    if len(source_facts) != 1 or source_facts[0].semantic_content_digest != locked[
        "scenario"
    ].get("content_digest"):
        raise InputLockError("input_lock.training_scenario_content_mismatch")
    return TrainingInputAdmission(candidate.digest, compiled)


def assert_training_input_lock(bootstrap: Any, *, repo_root: str | Path | None = None) -> str | None:
    """Check only; runtime factories use the retained-product admission above."""
    admission = admit_training_input_lock(bootstrap, repo_root=repo_root)
    return admission.digest if admission is not None else None
