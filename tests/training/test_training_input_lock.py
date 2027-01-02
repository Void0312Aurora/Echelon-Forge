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


def _locked_training(tmp_path, *, root_alias_target=None, hyperparameters=None):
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
    if hyperparameters is not None:
        config["hyperparameters"] = hyperparameters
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


@pytest.mark.parametrize("layer", ["cooperative_execution", "leader"])
def test_other_training_factories_never_skip_declared_input_locks(tmp_path, monkeypatch, layer):
    from python.training import vec_env_factory
    from python.training.input_lock import admit_training_input_lock

    bootstrap, _, _ = _locked_training(tmp_path)
    bootstrap.agent_layer = layer
    bootstrap.training_seed += 1
    monkeypatch.setattr(vec_env_factory, "admit_training_input_lock",
                        lambda value: admit_training_input_lock(value, repo_root=tmp_path))
    monkeypatch.setattr(vec_env_factory, "load_training_dependencies",
                        lambda: pytest.fail("factory ignored the declared input lock"))
    factory = (vec_env_factory.build_cooperative_world_batch_vec_env if layer == "cooperative_execution"
               else vec_env_factory.build_leader_vec_env)
    with pytest.raises(InputLockError, match="training_seed"):
        factory(bootstrap)


def _training_handoff_inputs(tmp_path, monkeypatch, edit, *, cooperative=False):
    from tests.training.test_train_entry_test_only_smoke import SMOKE_SCENARIO

    data = copy.deepcopy(SMOKE_SCENARIO)
    if cooperative:
        from tests.support.multi_agent_scenarios import _cooperative_cruise_scenario

        pair = _cooperative_cruise_scenario()
        data["entities"] = pair["entities"]
        data["cooperative_roster"] = pair["cooperative_roster"]
    scenario = tmp_path / "scenario.json"
    selected = scenario
    if edit == "same-mtime-import":
        selected = tmp_path / "prefab.json"
        selected.write_text(json.dumps({"entities": data.pop("entities")}), encoding="utf-8")
        data["imports"] = [{"file": str(selected)}]
    elif edit in ("same-mtime-manifest", "same-mtime-payload", "retained-world", "native-resources"):
        from python.scenario.compiler import service
        from tests.scenario.test_world_resource_bundle import _bundle, _publish, _replace_input, _resources

        monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
        entities = data.pop("entities")
        if edit == "native-resources":
            from tests.scenario.test_world_resource_bundle import _terrain_resources

            resources = _terrain_resources(catalog=True, overlay=True)
            for entity in entities:
                entity["type"] = "SelectedAircraft"
        else:
            resources = _resources()
        if cooperative:
            resources = _replace_input(resources, "scenario.prefab", lambda row: row.update(entities=entities))
        selection = _publish(tmp_path, _bundle(resources))
        data["world_bundle"] = selection
        selected = tmp_path / (selection["manifest_file"] if edit == "same-mtime-manifest"
                               else selection["payload_files"][0])
    scenario.write_text(json.dumps(data), encoding="utf-8")
    return scenario, selected


def _replace_training_input(selected, edit):
    import os

    stamp = selected.stat()
    if edit in ("same-mtime-manifest", "same-mtime-payload", "retained-world", "native-resources"):
        selected.write_bytes(selected.read_bytes() + b" ")
    else:
        changed = json.loads(selected.read_bytes())
        changed["entities"][0]["pos"][2] = 4000.0
        selected.write_text(json.dumps(changed), encoding="utf-8")
    mtime = stamp.st_mtime_ns + (1_000_000_000 if edit is True else 0)
    os.utime(selected, ns=(stamp.st_atime_ns, mtime))
    assert selected.stat().st_mtime_ns == mtime


def _lock_handoff_config(tmp_path, scenario, config, *, extra_dependencies=None):
    registry = ExperimentRegistry()
    registry.register_config_base("base", config)
    registry.register_evaluation_protocol(EvaluationProtocol("smoke", "native owner continuity"))
    experiment = Experiment("training", ScenarioRef(scenario.name), ConfigComposition("base"),
                            SeedSpec((239,)), "smoke")
    compiled = ScenarioCompiler.compile_path(str(scenario))
    dependencies = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    candidate = build_resolved_input_lock(
        experiment, registry, repo_root=tmp_path, compiled_scenario=compiled,
        dependencies={**dependencies, **(extra_dependencies or {})},
    )
    projection = tmp_path / "resolved.json"
    write_resolved_input_lock_artifacts(
        candidate, projection_path=projection, native_input_lock_path=tmp_path / "payload.json",
    )
    config["runtime"]["production_evidence"] = {"resolved_input_lock_path": str(projection)}
    return compiled


@pytest.mark.parametrize("hyperparameters", [None, {"n_steps": 2}], ids=["hyperparameters", "policy_kwargs"])
def test_inactive_launch_translation_keeps_locked_config_shape(tmp_path, hyperparameters):
    from python.training.deps import translate_launch_decision_config

    bootstrap, candidate, _ = _locked_training(tmp_path, hyperparameters=hyperparameters)
    bootstrap.train_config = translate_launch_decision_config(bootstrap.train_config)
    assert assert_training_input_lock(bootstrap, repo_root=tmp_path) == candidate.digest


@pytest.mark.parametrize("command, altitude, velocity, expected", [
    (3, 10, [9, 12, 0], (0.95, 1.0, 0.0, 0.0)),
    (3, 10, [9, 12, 1], (0.60, 0.0, 0.0, 0.0)),
    (0, 51, [0, 0, 0], (0.60, 0.0, 0.0, 0.0)),
    (4, 1200, [0, 180, 0], (0.45, 1.0, 1.0, 0.0)),
])
def test_nominal_conditions_keep_standalone_action_defaults(tmp_path, command, altitude, velocity, expected):
    from python.rl.runtime.world_batch.common import InitialAgentConditions
    from python.training.action_bias import apply_safe_action_bias, infer_full_action_safe_defaults
    from tests.training.test_train_entry_test_only_smoke import SMOKE_SCENARIO

    data = copy.deepcopy(SMOKE_SCENARIO)
    data["mission_command"]["command_code"] = command
    first = data["entities"][0]
    first.update(pos=[0, 0, altitude], vel=velocity)
    data["entities"].insert(0, dict(first, name="Other", is_agent=False, pos=[0, 0, 4000]))
    path = tmp_path / "scene.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    conditions = InitialAgentConditions.from_scenario(ScenarioCompiler.compile_path(str(path)))
    assert conditions.command_code == command
    assert conditions.altitude_m == altitude
    assert conditions.speed_mps == pytest.approx(sum(v * v for v in velocity) ** 0.5)
    assert infer_full_action_safe_defaults(str(path)) == expected
    with pytest.raises(ValueError, match="exactly one"):
        apply_safe_action_bias(None, "full", str(path), initial_conditions=conditions)


@pytest.mark.parametrize("layer", ["execution", "cooperative_execution"],
                         ids=["training-extras-execution", "training-extras-cooperative_execution"])
@pytest.mark.parametrize("source", ["import", "world", "replaced"])
def test_training_entry_initializes_ppo_from_its_selected_world(tmp_path, monkeypatch, layer, source):
    import sys

    pytest.importorskip("torch")
    sb3 = pytest.importorskip("stable_baselines3")
    import train
    from python.training import vec_env_factory
    from python.training.input_lock import admit_training_input_lock
    from tests.training.test_train_entry_test_only_smoke import SMOKE_TRAIN_CONFIG

    cooperative = layer == "cooperative_execution"
    edit = {"import": "same-mtime-import", "world": "retained-world", "replaced": False}[source]
    scenario, _ = _training_handoff_inputs(tmp_path, monkeypatch, edit, cooperative=cooperative)
    config = copy.deepcopy(SMOKE_TRAIN_CONFIG)
    config["agent_layer"] = layer
    if source != "import":
        config["hyperparameters"]["policy_kwargs"] = {}
    compiled = _lock_handoff_config(tmp_path, scenario, config)
    config_path = tmp_path / "train.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["train.py", "--train_config", str(config_path), "--scenario", str(scenario),
                                     "--seed", "239", "--run_name", "entry", "--output_base", str(tmp_path)])
    monkeypatch.setattr(vec_env_factory, "admit_training_input_lock",
                        lambda value: admit_training_input_lock(value, repo_root=tmp_path))
    prepare = train.prepare_training_bootstrap
    init = sb3.PPO.__init__
    learn = sb3.PPO.learn
    seen = []

    def bootstrap(args):
        value = prepare(args)
        value.log_dir = None  # TensorBoard is not a dependency of this CPU rollout.
        return value

    def initialize(model, policy, env, **options):
        assert env._compiled_scenario is compiled
        assert env.initial_agent_conditions.command_code == 3
        assert env.initial_agent_conditions.altitude_m == (1400 if cooperative else 1200)
        if source == "replaced":
            # The running World has already been admitted. A later selection
            # would call for a different action bias (landing rather than cruise).
            changed = json.loads(scenario.read_bytes())
            changed["mission_command"]["command_code"] = 4
            scenario.write_text(json.dumps(changed), encoding="utf-8")
        init(model, policy, env, **options)

    def observe(model, *args, **kwargs):
        seen.append(model.policy.action_net.bias[3:7].detach().cpu().tolist())
        result = learn(model, *args, **kwargs)
        assert model.num_timesteps == (4 if cooperative else 2)
        return result

    monkeypatch.setattr(train, "prepare_training_bootstrap", bootstrap)
    monkeypatch.setattr(sb3.PPO, "__init__", initialize)
    monkeypatch.setattr(sb3.PPO, "learn", observe)
    assert train.main() == 0
    assert len(seen) == 1
    assert seen[0] == pytest.approx([0.60, 0.0, 0.0, 0.0])
    assert (tmp_path / "entry" / "final_model.zip").is_file()


@pytest.mark.parametrize("edit", [False, True, "same-mtime-root", "same-mtime-import",
                                  "same-mtime-manifest", "same-mtime-payload", "retained-world"])
@pytest.mark.parametrize("training_extras", [False, True], ids=["native-core", "training-extras"])
def test_factory_hands_admitted_compilation_to_actual_native_runtime(tmp_path, monkeypatch, edit, training_extras):
    _check_native_handoff(tmp_path, monkeypatch, edit, training_extras, cooperative=False)


@pytest.mark.parametrize("edit", [False, "same-mtime-root", "same-mtime-import", "same-mtime-manifest",
                                  "same-mtime-payload", "retained-world"])
@pytest.mark.parametrize("training_extras", [False, True], ids=["native-core", "training-extras"])
def test_cooperative_factory_hands_admitted_compilation_to_both_slots(tmp_path, monkeypatch, edit, training_extras):
    _check_native_handoff(tmp_path, monkeypatch, edit, training_extras, cooperative=True)


@pytest.mark.parametrize("cooperative", [False, True])
def test_locked_native_catalog_terrain_overlay_reach_training_resets(tmp_path, monkeypatch, cooperative):
    _check_native_handoff(tmp_path, monkeypatch, "native-resources", False, cooperative=cooperative)


@pytest.mark.parametrize("cooperative", [False, True])
def test_locked_native_handoff_rejects_mutation_of_compiled_layout_only(tmp_path, monkeypatch, cooperative):
    _check_native_handoff(tmp_path, monkeypatch, "derived-layout", False, cooperative=cooperative)


def _check_native_handoff(tmp_path, monkeypatch, edit, training_extras, *, cooperative):
    if training_extras:
        pytest.importorskip("torch")
        pytest.importorskip("stable_baselines3")

    from python.training import vec_env_factory
    from python.training.input_lock import admit_training_input_lock
    from python.rl.control.wrappers import MultiTimescaleActionWrapper, get_action_wrapper_spec
    from python.rl.runtime.cooperative_world_batch_vec_env import CooperativeWorldBatchVecEnv
    from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv
    from tests.training.test_train_entry_test_only_smoke import SMOKE_TRAIN_CONFIG

    scenario, selected = _training_handoff_inputs(tmp_path, monkeypatch, edit, cooperative=cooperative)
    edit_before_construction = edit not in (False, "retained-world", "native-resources")
    config = copy.deepcopy(SMOKE_TRAIN_CONFIG)
    worlds = 2 if edit == "native-resources" else 1
    config["n_envs"] = worlds
    factory = vec_env_factory.build_execution_world_batch_vec_env
    if cooperative:
        config["agent_layer"] = "cooperative_execution"
        factory = vec_env_factory.build_cooperative_world_batch_vec_env
    compiled = _lock_handoff_config(tmp_path, scenario, config)
    bootstrap = SimpleNamespace(
        train_config=config, runtime_cfg=config["runtime"], scenario_path=str(scenario), agent_layer=config["agent_layer"],
        training_seed=239, n_envs=worlds, env_settings=resolve_env_settings(config, SimpleNamespace()),
    )
    admitted = []

    def admission(value):
        result = admit_training_input_lock(value, repo_root=tmp_path)
        admitted.append(result)
        return result

    load_dependencies = vec_env_factory.load_training_dependencies

    def dependencies():
        ScenarioCompiler.clear_cache()  # A second lookup must not mask re-compilation.
        if edit == "derived-layout":
            # Neither source bytes nor the merged Scenario changed after admission.
            before = compiled.instantiate()
            compiled.runtime_metadata.layout_template.env_randomization["world_yaw_range"] = [45, 45]
            assert compiled.instantiate() == before
        elif edit_before_construction:
            _replace_training_input(selected, edit)
        if training_extras:
            return load_dependencies()
        # Exercise the real environment and wrappers without importing unused
        # optimizers/models/callbacks from the heavyweight training namespace.
        return SimpleNamespace(
            WorldBatchVecEnv=WorldBatchVecEnv,
            CooperativeWorldBatchVecEnv=CooperativeWorldBatchVecEnv,
            MultiTimescaleActionWrapper=MultiTimescaleActionWrapper,
            get_action_wrapper_spec=get_action_wrapper_spec,
        )

    def check_reset(env):
        env.reset()
        handles = env._slots if cooperative else env._handles
        assert len(handles) == env.num_envs == worlds * (2 if cooperative else 1)
        for handle in handles:
            assert handle.loader._compiled_scenario is compiled
            assert handle.loader.sim.get_unit_position(handle.entity_id)[2] == pytest.approx(
                1400.0 if cooperative else 1200.0
            )

        if edit == "native-resources":
            import struct
            import ef_py
            import numpy as np
            from python.scenario.environment_substrate import _eastern_plain_fixture_data as frozen

            facade = env.runtime_facade
            raster = dict(compiled.terrain_resource.members)["expected/rasters/elevation.f32le"].data
            x, y = frozen.ORIGIN_XY_M
            height = struct.unpack_from("<f", raster)[0]
            for index, handle in enumerate(handles):
                ref = ef_py.WorldEntityRef()
                ref.world_index = index // (2 if cooperative else 1)
                ref.entity_id = handle.entity_id
                assert facade.get_agent_observations_batch([ref])[0].health == 73
                assert facade.read_terrain_elevation(ref.world_index, x, y).elevation_m == height
            left = facade.read_terrain_elevation(0, x, y)
            right = facade.read_terrain_elevation(1, x, y)
            reset_one = env._reset_world if cooperative else env._reset_single_world
            reset_one(0, 177)
            assert not facade.terrain_elevation_readout_is_current(left)
            assert facade.read_terrain_elevation(0, x, y).elevation_m == height
            assert facade.terrain_elevation_readout_is_current(right)
            with pytest.raises(ValueError, match="cannot replace bound resources"):
                env._runtime_adapter.load_database("absent")
            # A rejected later slot must not reset an earlier healthy sibling.
            worlds_in_order = env._worlds if cooperative else env._handles
            prior = facade.runtime_world_ref(0)
            worlds_in_order[1].randomization_overrides["world_yaw_range"] = [90, 90]
            with pytest.raises(ValueError, match="world_rotation_unsupported"):
                env.reset()
            assert facade.runtime_world_ref_is_current(prior)
            assert facade.terrain_elevation_readout_is_current(right)
            assert env.projection_requires_reset
            worlds_in_order[1].randomization_overrides.pop("world_yaw_range")
            env.reset()
            actions = np.zeros((env.num_envs, *env.action_space.shape), dtype=np.float32)
            env.step(actions)
            assert facade.batch_failure_status().healthy

    monkeypatch.setattr(vec_env_factory, "admit_training_input_lock", admission)
    monkeypatch.setattr(vec_env_factory, "load_training_dependencies", dependencies)
    if edit_before_construction:
        with pytest.raises(ValueError, match="admitted compiled_scenario is stale"):
            factory(bootstrap)
        assert admitted[0].compiled_scenario is compiled
    else:
        env = factory(bootstrap)
        try:
            assert len(admitted) == 1
            assert env._compiled_scenario is admitted[0].compiled_scenario is compiled
            check_reset(env)
            _replace_training_input(selected, edit)
            with pytest.raises(ValueError, match=("payload_prerequisite_missing" if edit in ("retained-world", "native-resources")
                                                  else "training_scenario_dependencies_mismatch")):
                admit_training_input_lock(bootstrap, repo_root=tmp_path)
            # Failure to admit a new invocation must not replace the running one.
            check_reset(env)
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


def _file_pin(path):
    return {"profile": "raw-file-sha256.v1", "digest": hashlib.sha256(path.read_bytes()).hexdigest()}


def _leader_lock(tmp_path, scenario, execution, *, backend="single", model=None, pins=None, algo="PPO"):
    runtime = {"execution_world_batch_runtime": True, "execution_device": "cpu"}
    if backend == "shared-memory":
        runtime["shared_memory_vec_env"] = True
    if backend == "batched":
        runtime.update(batched_execution_inference=True, allow_experimental_singleprocess_batched_leader=True,
                       leader_world_batch_runtime=True)
    leader = {"decision_interval_steps": 1}
    resources = {}
    if execution is not None:
        leader["execution_train_config"] = str(execution)
        resources["config_pin"] = _file_pin(execution)
    if model is not None:
        leader.update(execution_backend="frozen_model", execution_model_path=str(model), execution_algo=algo)
        resources["model_pin"] = _file_pin(model)
    if pins is not None:
        resources = pins
    count = 1 if backend == "single" else 2
    config = {"agent_layer": "leader", "n_envs": count, "runtime": runtime, "leader_env": leader}
    compiled = _lock_handoff_config(tmp_path, scenario, config, extra_dependencies=(
        {"leader_execution": resources} if resources else {}
    ))
    return SimpleNamespace(
        train_config=config, runtime_cfg=runtime, scenario_path=str(scenario), agent_layer="leader",
        training_seed=239, n_envs=count, env_settings=None,
    ), compiled


@pytest.mark.parametrize("case", ["default", "exact", "changed", "missing", "duplicate", "nonobject",
                                  "nonfinite", "wrong-profile", "unused", "model-missing", "sidecar-unused",
                                  "unavailable", "model-changed", "model-invalid", "model-unavailable"])
def test_leader_admission_checks_only_selected_execution_dependencies(tmp_path, case):
    scenario = tmp_path / "leader.json"
    scenario.write_text('{"entities": []}')
    execution = tmp_path / "execution.json"
    execution.write_text({"duplicate": '{"env": {}, "env": {}}', "nonobject": "[]",
                          "nonfinite": '{"x": 1e999}'}.get(case, '{"env": {}}'))
    pins = {"config_pin": _file_pin(execution)}
    model = None
    if case == "wrong-profile":
        pins["config_pin"]["profile"] = "semantic"
    elif case in ("missing", "default"):
        pins.clear()
    elif case == "unused":
        pins["model_pin"] = _file_pin(execution)
    elif case.startswith("model-") or case == "sidecar-unused":
        model = tmp_path / "model.zip"
        model.write_bytes(b"not for execution")
        if case != "model-missing":
            pins["model_pin"] = _file_pin(model)
        if case == "sidecar-unused":
            pins["sidecar_pin"] = _file_pin(model)
        elif case == "model-invalid":
            pins["model_pin"]["digest"] = "abc"
    boot, _ = _leader_lock(tmp_path, scenario, None if case == "default" else execution, model=model, pins=pins)
    if case in ("default", "exact"):
        assert assert_training_input_lock(boot, repo_root=tmp_path)
        return
    if case == "changed":
        execution.write_text('{"env": {}} ')
    elif case == "unavailable":
        execution.unlink()
    elif case == "model-changed":
        model.write_bytes(b"another model")
    elif case == "model-unavailable":
        model.unlink()
    with pytest.raises(InputLockError, match="input_lock.training_leader_"):
        assert_training_input_lock(boot, repo_root=tmp_path)


def _leader_factory(tmp_path, monkeypatch, boot, *, after_admission=None):
    from python.training import vec_env_factory
    from python.training.bootstrap import _load_leader_runtime_classes
    from python.training.input_lock import admit_training_input_lock

    boot.leader_env_cls, boot.leader_batched_vec_env_cls = _load_leader_runtime_classes("leader")

    def admit(value):
        admission = admit_training_input_lock(value, repo_root=tmp_path)
        ScenarioCompiler.clear_cache()
        if after_admission is not None:
            after_admission()
        return admission

    monkeypatch.setattr(vec_env_factory, "admit_training_input_lock", admit)
    return vec_env_factory.build_leader_vec_env(boot)


@pytest.mark.parametrize("backend", ["single", "subprocess", "shared-memory", "batched"],
                         ids=lambda mode: "training-extras-" + mode)
def test_leader_workers_consume_admitted_inputs_through_native_step(tmp_path, monkeypatch, backend):
    pytest.importorskip("torch")
    pytest.importorskip("stable_baselines3")
    import numpy as np
    from tests.training.test_train_entry_test_only_smoke import SMOKE_TRAIN_CONFIG

    scenario, selected = _training_handoff_inputs(tmp_path, monkeypatch, "same-mtime-import")
    execution = tmp_path / "execution.json"
    execution.write_text(json.dumps(SMOKE_TRAIN_CONFIG))
    boot, compiled = _leader_lock(tmp_path, scenario, execution, backend=backend)
    env = _leader_factory(tmp_path, monkeypatch, boot, after_admission=lambda: execution.write_text("not JSON"))
    try:
        assert env.num_envs == boot.n_envs
        returned = env.env_method("load_execution_config")
        assert returned == [SMOKE_TRAIN_CONFIG] * boot.n_envs
        returned[0]["env"].clear()
        assert env.env_method("load_execution_config") == [SMOKE_TRAIN_CONFIG] * boot.n_envs
        if backend in ("subprocess", "shared-memory"):
            assert len({p.pid for p in env.processes if p.is_alive()}) == 2
            assert all(row.semantic_digest == compiled.semantic_digest for row in env.get_attr("compiled_scenario"))
        else:
            world = (env.envs[0].env._exec_runtime.world_vec if backend == "single"
                     else env._shared_execution_group.world_vec)
            assert world._compiled_scenario is compiled
            if backend == "batched":
                from python.rl.runtime.leader_world_batch_runtime import LeaderWorldBatchExecutionRuntimeGroup

                other = env.envs[1].env
                other.compiled_scenario = None
                supported, reason = LeaderWorldBatchExecutionRuntimeGroup.compatibility_report(env.envs)
                assert not supported and "admitted scenario" in reason
                other.compiled_scenario = compiled
        _replace_training_input(selected, "same-mtime-import")
        env.reset()
        if backend in ("single", "batched"):
            for handle in world._handles:
                assert handle.loader._compiled_scenario is compiled
                assert handle.loader.sim.get_unit_position(handle.entity_id)[2] == pytest.approx(1200.0)
        _, reward, _, _ = env.step(np.zeros((boot.n_envs, *env.action_space.shape), dtype=np.float32))
        assert np.isfinite(reward).all()
        assert all(action is not None for action in env.get_attr("_last_exec_action"))
        with pytest.raises(InputLockError, match="training_scenario_dependencies_mismatch"):
            assert_training_input_lock(boot, repo_root=tmp_path)
    finally:
        env.close()


@pytest.mark.parametrize("edit", ["same-mtime-import", "same-mtime-payload"], ids=lambda name: "training-extras-" + name)
def test_leader_rechecks_admitted_scenario_before_worker_construction(tmp_path, monkeypatch, edit):
    pytest.importorskip("torch")
    pytest.importorskip("stable_baselines3")
    scenario, selected = _training_handoff_inputs(tmp_path, monkeypatch, edit)
    boot, _ = _leader_lock(tmp_path, scenario, None)
    with pytest.raises(ValueError, match="admitted compiled_scenario is stale"):
        _leader_factory(tmp_path, monkeypatch, boot, after_admission=lambda: _replace_training_input(selected, edit))


@pytest.mark.parametrize("value", [False, "false", 0, None])
def test_leader_rejects_retired_or_ambiguous_execution_runtime_before_worker_start(monkeypatch, value):
    from python.training import vec_env_factory

    boot = SimpleNamespace(runtime_cfg={"execution_world_batch_runtime": value})
    monkeypatch.setattr(vec_env_factory, "load_training_dependencies", lambda: pytest.fail("started workers"))
    with pytest.raises(ValueError, match="execution_world_batch_runtime=True"):
        vec_env_factory.build_leader_vec_env(boot)


@pytest.mark.parametrize("cooperative", [False, True])
def test_selected_catalog_never_uses_explicit_ambient_database(tmp_path, monkeypatch, cooperative):
    from python.rl.runtime.cooperative_world_batch_vec_env import CooperativeWorldBatchVecEnv
    from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv
    from tests.scenario.test_world_resource_bundle import _bundle, _catalog_resources, _publish, _replace_input
    from tests.support.multi_agent_scenarios import _cooperative_cruise_scenario
    from python.scenario.compiler import service

    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    scenario = tmp_path / "selected.json"
    data = _cooperative_cruise_scenario()
    entities = data.pop("entities")
    for entity in entities:
        entity["type"] = "SelectedAircraft"
    resources = _replace_input(_catalog_resources(), "scenario.prefab", lambda row: row.update(entities=entities))
    data["world_bundle"] = _publish(tmp_path, _bundle(resources))
    scenario.write_text(json.dumps(data), encoding="utf-8")
    factory = CooperativeWorldBatchVecEnv if cooperative else WorldBatchVecEnv
    with pytest.raises(ValueError, match="conflicts with explicit database_path"):
        factory(scenario_path=str(scenario), n_envs=1, database_path="absent")
