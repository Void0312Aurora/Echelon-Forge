"""Check opted-in training inputs against the experiment owner's frozen lock.

This is a lightweight preflight for the current invocation.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any


def _execution_config(config: dict[str, Any]) -> dict[str, Any]:
    result = dict(config)
    if "runtime" in result:
        runtime = dict(result["runtime"])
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
    compiled_scenario: Any


def admit_training_input_lock(
    bootstrap: Any, *, repo_root: str | Path | None = None
) -> TrainingInputAdmission | None:
    """Validate effective inputs and retain the product for runtime consumption."""

    evidence = bootstrap.runtime_cfg.get("production_evidence")
    lock_path = (
        evidence.get("resolved_input_lock_path")
        if isinstance(evidence, dict)
        else bootstrap.runtime_cfg.get("resolved_input_lock_path")
    )
    if not lock_path:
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
    if bootstrap.env_settings != resolve_env_settings(locked_config, SimpleNamespace()):
        raise InputLockError("input_lock.training_env_settings_mismatch")

    root = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parents[2]
    scenario_path = Path(bootstrap.scenario_path).resolve()
    if scenario_path != (root / locked["scenario"]["path"]).resolve():
        raise InputLockError("input_lock.training_scenario_mismatch")
    compiled = ScenarioCompiler.compile_path(str(scenario_path))
    dependencies = project_compiled_scenario_dependencies(compiled, repo_root=root)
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
