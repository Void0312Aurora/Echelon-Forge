from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.env_config import resolve_env_settings
from python.experiment.definition import (
    ConfigComposition, EvaluationProtocol, Experiment, ExperimentRegistry, ScenarioRef, SeedSpec,
)
from python.experiment.input_lock_artifacts import write_resolved_input_lock_artifacts
from python.experiment.resolved_input_lock import (
    InputLockError, build_resolved_input_lock, project_compiled_scenario_dependencies,
)
from python.scenario.compiler import ScenarioCompiler
from python.training.input_lock import assert_training_input_lock


def _locked_training(tmp_path, *, root_alias_target=None):
    imported = tmp_path / "imported.json"
    imported.write_text(json.dumps({"entities": [], "meta": {"label": "original"}}))
    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps({"imports": [{"file": str(imported)}], "entities": []}))
    if root_alias_target is not None:
        target = tmp_path / root_alias_target
        scenario.rename(target)
        try:
            scenario.symlink_to(target.name)
        except OSError as exc:
            pytest.skip(f"file symlinks unavailable: {exc}")
    config = {"n_envs": 2, "policy": "MultiInputPolicy", "runtime": {"world_batch_vec_env": True}}
    registry = ExperimentRegistry()
    registry.register_config_base("base", config)
    registry.register_evaluation_protocol(EvaluationProtocol("smoke", "training preflight"))
    experiment = Experiment("training", ScenarioRef("scenario.json"), ConfigComposition("base"),
                            SeedSpec((239,)), "smoke")
    compiled = ScenarioCompiler.compile_path(str(scenario))
    candidate = build_resolved_input_lock(
        experiment, registry, repo_root=tmp_path,
        dependencies=project_compiled_scenario_dependencies(compiled, repo_root=tmp_path),
        compiled_scenario=compiled,
    )
    projection = tmp_path / "resolved.json"
    write_resolved_input_lock_artifacts(
        candidate, projection_path=projection, native_input_lock_path=tmp_path / "payload.json"
    )
    config = copy.deepcopy(config)
    config["runtime"]["production_evidence"] = {"resolved_input_lock_path": str(projection)}
    bootstrap = SimpleNamespace(
        train_config=config, runtime_cfg=config["runtime"], scenario_path=str(scenario),
        training_seed=239, n_envs=2, env_settings=resolve_env_settings(config, SimpleNamespace()),
    )
    return bootstrap, candidate, imported


def test_training_lock_accepts_matching_inputs_and_transport_locations(tmp_path):
    bootstrap, candidate, _ = _locked_training(tmp_path)
    bootstrap.runtime_cfg["production_evidence"]["run_receipt_path"] = "owner-output.json"
    assert assert_training_input_lock(bootstrap, repo_root=tmp_path) == candidate.digest


@pytest.mark.parametrize("target_name", ["actual.json", "actual.payload"])
def test_training_accepts_its_own_unchanged_aliased_root_lock(tmp_path, target_name):
    bootstrap, candidate, _ = _locked_training(tmp_path, root_alias_target=target_name)
    dependencies = candidate.as_dict()["input_lock"]["dependencies"]
    assert target_name in dependencies and "scenario.json" not in dependencies
    assert assert_training_input_lock(bootstrap, repo_root=tmp_path) == candidate.digest
    target = tmp_path / target_name
    target.write_text('{"entities": [], "meta": {"changed": true}}', encoding="utf-8")
    ScenarioCompiler.clear_cache()
    with pytest.raises(InputLockError, match="training_scenario_dependencies_mismatch"):
        assert_training_input_lock(bootstrap, repo_root=tmp_path)


@pytest.mark.parametrize("target_name", ["actual.json", "actual.payload"])
def test_training_admission_retains_the_invoked_root_occurrence(tmp_path, target_name):
    from python.training.input_lock import admit_training_input_lock

    bootstrap, candidate, _ = _locked_training(tmp_path, root_alias_target=target_name)
    admission = admit_training_input_lock(bootstrap, repo_root=tmp_path)
    assert admission.digest == candidate.digest
    selected = Path(bootstrap.scenario_path)
    target = tmp_path / target_name
    fact = admission.compiled_scenario.semantic_dependency_facts[0]
    assert fact.role == "source" and fact.canonical_path == str(target)
    assert fact.path == str(selected)
    assert admission.compiled_scenario is ScenarioCompiler.compile_path(str(selected))
    alternate = tmp_path / "alternate.json"
    alternate.write_bytes(target.read_bytes())
    assert selected.is_symlink() and selected.resolve() == target
    selected.unlink()
    selected.symlink_to(alternate.name)
    assert not admission.compiled_scenario.is_fresh()
    with pytest.raises(InputLockError, match="training_scenario_dependencies_mismatch"):
        admit_training_input_lock(bootstrap, repo_root=tmp_path)


@pytest.mark.parametrize("change", ["extra", "removed", "root"])
def test_training_lock_rejects_changed_scenario_closure_or_root(tmp_path, change):
    bootstrap, candidate, _ = _locked_training(tmp_path)
    document = candidate.as_dict()
    if change == "extra":
        document["input_lock"]["dependencies"]["former.json"] = {
            "role": "semantic_input", "content_digest": "0" * 64,
        }
    elif change == "removed":
        del document["input_lock"]["dependencies"]["imported.json"]
    else:
        document["input_lock"]["scenario"]["content_digest"] = "0" * 64
    from python.experiment.resolved_input_lock import ResolvedInputLock, canonical_json_bytes

    forged = ResolvedInputLock(
        document,
        hashlib.sha256(canonical_json_bytes(document["input_lock"])).hexdigest(),
    )
    projection = tmp_path / "extra.json"
    write_resolved_input_lock_artifacts(
        forged, projection_path=projection, native_input_lock_path=tmp_path / "extra-payload.json"
    )
    bootstrap.runtime_cfg["production_evidence"]["resolved_input_lock_path"] = str(projection)
    reason = "scenario_content" if change == "root" else "scenario_dependencies"
    with pytest.raises(InputLockError, match=reason):
        assert_training_input_lock(bootstrap, repo_root=tmp_path)


def test_training_scenario_preflight_preserves_unrelated_owner_dependencies(tmp_path):
    bootstrap, candidate, _ = _locked_training(tmp_path)
    document = candidate.as_dict()
    document["input_lock"]["dependencies"]["policy"] = {"id": "p.v1", "digest": "policy-owner-ref"}
    document["input_lock"]["dependencies"]["content"] = "content-owner-ref"
    from python.experiment.resolved_input_lock import ResolvedInputLock, canonical_json_bytes

    augmented = ResolvedInputLock(
        document, hashlib.sha256(canonical_json_bytes(document["input_lock"])).hexdigest()
    )
    projection = tmp_path / "augmented.json"
    write_resolved_input_lock_artifacts(
        augmented, projection_path=projection, native_input_lock_path=tmp_path / "augmented-payload.json"
    )
    bootstrap.runtime_cfg["production_evidence"]["resolved_input_lock_path"] = str(projection)
    assert assert_training_input_lock(bootstrap, repo_root=tmp_path) == augmented.digest


@pytest.mark.parametrize("change,reason", [
    ("policy", "training_config"), ("worlds", "training_world_count"),
    ("seed", "training_seed"), ("environment", "training_env_settings"),
    ("scenario", "training_scenario"), ("import", "training_scenario_dependencies"),
])
def test_training_lock_rejects_current_invocation_drift(tmp_path, change, reason):
    bootstrap, _candidate, imported = _locked_training(tmp_path)
    if change == "policy":
        bootstrap.train_config["policy"] = "SquashedMultiInputPolicy"
    elif change == "worlds":
        bootstrap.n_envs = 3
    elif change == "seed":
        bootstrap.training_seed = 240
    elif change == "environment":
        bootstrap.env_settings["include_visual"] = not bootstrap.env_settings["include_visual"]
    elif change == "scenario":
        bootstrap.scenario_path = str(imported)
    else:
        imported.write_text(json.dumps({"entities": [], "meta": {"label": "changed"}}))
    with pytest.raises(InputLockError, match=reason):
        assert_training_input_lock(bootstrap, repo_root=tmp_path)


def test_training_preflight_rejects_same_mtime_import_replacement(tmp_path):
    bootstrap, _candidate, imported = _locked_training(tmp_path)
    stamp = imported.stat().st_mtime_ns
    imported.write_text(
        json.dumps({"entities": [], "meta": {"label": "same-mtime-replacement"}}),
        encoding="utf-8",
    )
    import os

    os.utime(imported, ns=(imported.stat().st_atime_ns, stamp))
    with pytest.raises(InputLockError, match="training_scenario_dependencies_mismatch"):
        assert_training_input_lock(bootstrap, repo_root=tmp_path)


def test_training_factory_rejects_changed_lock_before_loading_runtime(tmp_path, monkeypatch):
    from python.training import vec_env_factory

    bootstrap, _candidate, _ = _locked_training(tmp_path)
    bootstrap.training_seed = 240
    from python.training.input_lock import admit_training_input_lock

    original_check = admit_training_input_lock
    monkeypatch.setattr(vec_env_factory, "admit_training_input_lock",
                         lambda value: original_check(value, repo_root=tmp_path))

    def unexpected_runtime():
        pytest.fail("runtime dependencies must not load for mismatched inputs")

    monkeypatch.setattr(vec_env_factory, "load_training_dependencies", unexpected_runtime)
    with pytest.raises(InputLockError, match="training_seed"):
        vec_env_factory.build_execution_world_batch_vec_env(bootstrap)


def test_training_without_a_lock_keeps_existing_path():
    assert assert_training_input_lock(SimpleNamespace(runtime_cfg={})) is None


@pytest.mark.parametrize("location", ["direct", "beside-evidence", "duplicate", "blank", "null", "malformed"])
def test_lock_transport_is_unambiguous_and_never_silently_disabled(tmp_path, location):
    bootstrap, candidate, _ = _locked_training(tmp_path)
    runtime = bootstrap.runtime_cfg
    key = "resolved_input_lock_path"
    evidence = runtime["production_evidence"]
    if location in ("direct", "beside-evidence"):
        runtime[key] = evidence.pop(key)
        if location == "direct":
            del runtime["production_evidence"]
        else:
            evidence["run_receipt_path"] = "receipt.json"
        assert assert_training_input_lock(bootstrap, repo_root=tmp_path) == candidate.digest
        bootstrap.training_seed += 1
        with pytest.raises(InputLockError, match="training_seed"):
            assert_training_input_lock(bootstrap, repo_root=tmp_path)
        return
    if location == "duplicate":
        runtime[key] = "other.json"
    elif location == "malformed":
        runtime["production_evidence"] = [evidence]
    else:
        evidence[key] = None if location == "null" else ""
    with pytest.raises(InputLockError, match="training_lock_path"):
        assert_training_input_lock(bootstrap, repo_root=tmp_path)


@pytest.mark.parametrize("edit", [False, True])
def test_factory_hands_admitted_compilation_to_actual_native_runtime(tmp_path, monkeypatch, edit):
    # The real training factory needs the optional training extras. The
    # lightweight lanes deliberately install only the core test dependencies.
    pytest.importorskip("torch")
    pytest.importorskip("stable_baselines3")
    import os

    from python.training import vec_env_factory
    from python.training.input_lock import admit_training_input_lock
    from tests.training.test_train_entry_test_only_smoke import SMOKE_SCENARIO, SMOKE_TRAIN_CONFIG

    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps(SMOKE_SCENARIO), encoding="utf-8")
    config = copy.deepcopy(SMOKE_TRAIN_CONFIG)
    registry = ExperimentRegistry()
    registry.register_config_base("base", config)
    registry.register_evaluation_protocol(EvaluationProtocol("smoke", "native owner continuity"))
    experiment = Experiment("training", ScenarioRef(scenario.name), ConfigComposition("base"),
                            SeedSpec((239,)), "smoke")
    compiled = ScenarioCompiler.compile_path(str(scenario))
    candidate = build_resolved_input_lock(
        experiment, registry, repo_root=tmp_path, compiled_scenario=compiled,
    )
    projection = tmp_path / "resolved.json"
    write_resolved_input_lock_artifacts(
        candidate, projection_path=projection, native_input_lock_path=tmp_path / "payload.json",
    )
    config["runtime"]["production_evidence"] = {"resolved_input_lock_path": str(projection)}
    bootstrap = SimpleNamespace(
        train_config=config, runtime_cfg=config["runtime"], scenario_path=str(scenario),
        training_seed=239, n_envs=1, env_settings=resolve_env_settings(config, SimpleNamespace()),
    )
    admitted = []

    def admission(value):
        result = admit_training_input_lock(value, repo_root=tmp_path)
        admitted.append(result)
        return result

    original_dependencies = vec_env_factory.load_training_dependencies

    def dependencies():
        # The ordinary edit happens after lock admission, before the actual
        # WorldBatchVecEnv/native owner constructor. No runtime is stubbed.
        if edit:
            stamp = scenario.stat()
            changed = copy.deepcopy(SMOKE_SCENARIO)
            changed["entities"][0]["pos"][2] = 4000.0
            scenario.write_text(json.dumps(changed), encoding="utf-8")
            os.utime(scenario, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 1_000_000_000))
        return original_dependencies()

    monkeypatch.setattr(vec_env_factory, "admit_training_input_lock", admission)
    monkeypatch.setattr(vec_env_factory, "load_training_dependencies", dependencies)
    if edit:
        with pytest.raises(ValueError, match="admitted compiled_scenario is stale"):
            vec_env_factory.build_execution_world_batch_vec_env(bootstrap)
        assert admitted[0].compiled_scenario is compiled
    else:
        env = vec_env_factory.build_execution_world_batch_vec_env(bootstrap)
        try:
            assert env._compiled_scenario is admitted[0].compiled_scenario is compiled
            env.reset()
            assert env._handles[0].loader._compiled_scenario is compiled
            assert env._handles[0].agent_id is not None
        finally:
            env.close()


def test_maintained_air_matrix_lock_matches_its_actual_training_inputs(tmp_path):
    from python.experiment.air_combat_matrix import MATRIX_ENTRIES, REGISTRY, composed_config

    root = Path(__file__).resolve().parents[2]
    entry = MATRIX_ENTRIES[0]
    config = composed_config(entry)
    scenario = root / entry.experiment.scenario.path
    compiled = ScenarioCompiler.compile_path(str(scenario))
    candidate = build_resolved_input_lock(
        entry.experiment, REGISTRY, repo_root=root, effective_seeds=(239,),
        dependencies=project_compiled_scenario_dependencies(compiled, repo_root=root),
    )
    projection = tmp_path / "air-resolved.json"
    write_resolved_input_lock_artifacts(
        candidate, projection_path=projection, native_input_lock_path=tmp_path / "air-input.json"
    )
    config.setdefault("runtime", {})["production_evidence"] = {
        "resolved_input_lock_path": str(projection)
    }
    bootstrap = SimpleNamespace(
        train_config=config, runtime_cfg=config["runtime"], scenario_path=str(scenario),
        training_seed=239, n_envs=config.get("n_envs", 1),
        env_settings=resolve_env_settings(config, SimpleNamespace()),
    )
    assert assert_training_input_lock(bootstrap) == candidate.digest
