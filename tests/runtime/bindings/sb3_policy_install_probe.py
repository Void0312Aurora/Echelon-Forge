"""Actual locally trained SB3 pair consumed outside an installed wheel's source.

Requires explicitly installed RL extras. Nothing is downloaded or unpickled from
an external source: this process produces the only model/sidecar it loads.
"""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import sys
import tempfile
import zipfile


def _exercise_leader(root: Path, wheel_data: bytes, work: Path) -> None:
    """Select a shipped scenario and a locally trained ZIP with the installed owners."""
    from dataclasses import asdict
    from types import SimpleNamespace

    import numpy as np
    from stable_baselines3 import PPO

    from python.composition.byte_facts import raw_sha256
    from python.env_config import resolve_env_settings
    from python.experiment.definition import (
        ConfigComposition, EvaluationProtocol, Experiment, ExperimentRegistry, ScenarioRef, SeedSpec,
    )
    from python.experiment.input_lock_artifacts import write_resolved_input_lock_artifacts
    from python.experiment.resolved_input_lock import (
        InputLockError, build_resolved_input_lock, project_compiled_scenario_dependencies,
    )
    from python.rl.policy_checkpoint import prepare_sb3_checkpoint
    from python.rl.runtime import leader_env, single_world_batch_runtime
    from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv
    from python.scenario.compiler import ScenarioCompiler
    from python.training import input_lock, vec_env_factory

    relative = "scenarios/test/test_aero.json"
    scenario = root / relative
    with zipfile.ZipFile(io.BytesIO(wheel_data)) as archive:
        for item in (scenario, *(Path(mod.__file__).resolve() for mod in (
            input_lock, vec_env_factory, leader_env, single_world_batch_runtime,
        ))):
            assert item.is_relative_to(root) and archive.read(item.relative_to(root).as_posix()) == item.read_bytes()
    execution = {"env": {"action_mode": "full", "include_visual": False, "include_proprio": True,
                         "mission_obs_mode": "nav_v2", "execution_step_runtime_mode": "compiled"}}
    config = work / "execution.json"
    config.write_text(json.dumps(execution), encoding="utf-8")
    model_path = work / "execution.zip"
    source = WorldBatchVecEnv(scenario_path=str(scenario), n_envs=1,
                              **resolve_env_settings(execution, SimpleNamespace()))
    try:
        model = PPO("MultiInputPolicy", source, n_steps=2, batch_size=2, n_epochs=1, seed=73, device="cpu",
                    policy_kwargs={"net_arch": {"pi": [16], "vf": [16]}})
        model.learn(4)
        members, selected = prepare_sb3_checkpoint(str(model_path), model=model, train_config=execution)
        assert set(members) == {model_path.name}
        model_path.write_bytes(members[model_path.name])
    finally:
        source.close()
    training = {"agent_layer": "leader", "n_envs": 1, "leader_env": {
        "decision_interval_steps": 1, "execution_backend": "frozen_model", "execution_algo": "PPO",
        "execution_train_config": str(config), "execution_model_path": str(model_path),
    }}
    registry = ExperimentRegistry()
    registry.register_config_base("leader", training)
    registry.register_evaluation_protocol(EvaluationProtocol("installed", "installed leader step"))
    experiment = Experiment("leader", ScenarioRef(relative), ConfigComposition("leader"), SeedSpec((73,)), "installed")
    compiled = ScenarioCompiler.compile_path(str(scenario))
    dependencies = project_compiled_scenario_dependencies(compiled, repo_root=root)
    dependencies["leader_execution"] = {
        "config_pin": {"profile": "raw-file-sha256.v1", "digest": raw_sha256(config.read_bytes())},
        "model_pin": asdict(selected.model_pin),
    }
    lock = build_resolved_input_lock(experiment, registry, repo_root=root, compiled_scenario=compiled,
                                     dependencies=dependencies)
    projection = work / "resolved.json"
    write_resolved_input_lock_artifacts(lock, projection_path=projection, native_input_lock_path=work / "input.json")
    training["runtime"] = {"resolved_input_lock_path": str(projection)}
    boot = SimpleNamespace(train_config=training, runtime_cfg=training["runtime"], agent_layer="leader",
                           env_settings=None, scenario_path=str(scenario), n_envs=1, training_seed=73,
                           leader_env_cls=leader_env.LeaderTrainingEnv, leader_batched_vec_env_cls=None)
    env = vec_env_factory.build_leader_vec_env(boot)
    try:
        model_path.write_bytes(b"no longer the admitted model")
        try:
            input_lock.assert_training_input_lock(boot)
        except InputLockError as exc:
            assert "model_pin_mismatch" in str(exc)
        else:
            raise AssertionError("installed leader accepted a replacement checkpoint")
        config.unlink()
        env.reset()
        world = env.envs[0].env._exec_runtime.world_vec
        assert world._compiled_scenario is compiled
        before = world.runtime_facade.native_snapshot_facts().step
        _, reward, _, _ = env.step(np.zeros((1, *env.action_space.shape), dtype=np.float32))
        assert np.isfinite(reward).all() and world.runtime_facade.native_snapshot_facts().step > before
        print("Installed leader lock, retained execution model and native step passed", lock.digest)
    finally:
        env.close()


def main(wheel: Path) -> None:
    assert sys.flags.isolated, "invoke with python -I"
    assert "sitecustomize" not in sys.modules
    import gymnasium as gym
    from gymnasium import spaces
    import numpy as np
    import torch

    from gym_envs.universal_env_parts.spaces import make_action_space
    from python.composition.byte_facts import raw_sha256
    from python.composition.declarations import ContentPin
    from python.rl import policy_checkpoint as owner
    from python.rl import sb3_checkpoint_resource as resource
    from python.rl.policy_algo import policies, ppo_adaptive_kl
    from python.rl.policy_algo.model_contracts import resolve_launch_decision_contract
    from python.rl.policy_algo.policies import HierarchicalMoEExecutionPolicy
    from python.rl.policy_algo.ppo_adaptive_kl import AdaptiveKLPPO
    from python.rl.runtime import simulation_provider
    from python.training import cooperative_policy_dispatch as dispatch

    root = Path(owner.__file__).resolve().parents[2]
    assert root.is_relative_to(Path(sys.prefix).resolve()), root
    assert not Path.cwd().resolve().is_relative_to(root)
    wheel_data = wheel.read_bytes()
    with zipfile.ZipFile(io.BytesIO(wheel_data)) as archive:
        for module in (owner, resource, simulation_provider, policies, ppo_adaptive_kl, dispatch):
            path = Path(module.__file__).resolve()
            assert path.is_relative_to(root)
            assert archive.read(path.relative_to(root).as_posix()) == path.read_bytes()

    class TrainingEnv(gym.Env):
        observation_space = spaces.Dict({
            "instruments": spaces.Box(-1.0, 1.0, (42,), np.float32),
            "mission": spaces.Box(-1.0e6, 1.0e6, (20,), np.float32),
        })
        action_space = make_action_space("air_combat_hybrid_v1")

        def reset(self, *, seed=None, options=None):
            super().reset(seed=seed)
            return {name: np.zeros(space.shape, np.float32) for name, space in self.observation_space.spaces.items()}, {}

        def step(self, action):
            observation, _ = self.reset()
            return observation, -float(np.mean(np.square(action))), False, False, {}

    torch.set_num_threads(1)
    config = {"hyperparameters": {"policy_kwargs": {
        "net_arch": {"pi": [16], "vf": [16]}, "hybrid_action_spec": "air_combat_hybrid_v1",
        "launch_decision_contract_version": "launch_decision_owner_v1",
        "launch_decision_mode": "direct_boundary_v1_strict", "hybrid_event_head_lr_scale": 1.0,
    }}}
    env = TrainingEnv()
    try:
        model = AdaptiveKLPPO(
            HierarchicalMoEExecutionPolicy, env, n_steps=4, batch_size=4, n_epochs=1,
            policy_kwargs=config["hyperparameters"]["policy_kwargs"], seed=47, device="cpu",
        )
        model.learn(8)
        with tempfile.TemporaryDirectory(prefix="installed-sb3-owner-") as directory:
            path = Path(directory) / "selected.zip"
            model.save(path)
            sidecar = Path(owner.write_sb3_launch_decision_sidecar(
                str(path), model=model, owner_contract=resolve_launch_decision_contract(config),
                source_config_fingerprint=owner.launch_decision_config_fingerprint(config),
            ))
            selection = resource.SB3CheckpointSelection(
                ContentPin("raw-file-sha256.v1", raw_sha256(path.read_bytes())),
                ContentPin("raw-file-sha256.v1", raw_sha256(sidecar.read_bytes())),
            )
            routes = {"execution": {"model_path": path.name, "expected_config": config,
                                    "model_pin": vars(selection.model_pin), "sidecar_pin": vars(selection.sidecar_pin)}}
            selected = dispatch.resolve_cooperative_policy_loads(
                {"cooperative_execution": {"policy_models": routes}}, train_config_path=str(path.parent / "run.json"),
            )["execution"]
            assert selected.model_path == str(path) and selected.resource_selection == selection
            child = simulation_provider.load_execution_policy(
                selected.model_path, algo_name="AdaptiveKLPPO", expected_config=selected.expected_config,
                resource_selection=selected.resource_selection,
            )
            # Exercise the actual wheel producer and the colocated receipt
            # reader separately from the raw-member path above.
            saved = str(path.parent / "receipt.zip")
            products, pins = owner.prepare_sb3_checkpoint(saved, model=model, train_config=config, save_kind="final")
            for name, content in products.items():
                (path.parent / name).write_bytes(content)
            receipt_path = resource.receipt_path(saved)
            pin = raw_sha256(products[receipt_path.name])
            receipt = resource.SB3CheckpointReceipt.read(saved, sha256=pin)
            assert receipt.selection == pins and receipt.num_timesteps == model.num_timesteps
            receipt_path.unlink()
            retained = simulation_provider.load_execution_policy(
                saved, expected_config=config, resource_selection=receipt,
            )
            observation, _ = env.reset()
            expected = model.predict(observation, deterministic=True)[0]
            np.testing.assert_array_equal(expected, retained.predict(observation, deterministic=True)[0])
            np.testing.assert_array_equal(expected, child.predict(observation, deterministic=True)[0])
            assert child.policy._hmoe_residual_gate == model.policy._hmoe_residual_gate == 1.0
            assert child.policy.optimizer.state_dict()["state"]
            initialized = AdaptiveKLPPO(
                HierarchicalMoEExecutionPolicy, env, n_steps=4, batch_size=4, n_epochs=1,
                policy_kwargs=config["hyperparameters"]["policy_kwargs"], seed=53, device="cpu",
            )
            owner.initialize_sb3_policy_parameters(
                initialized, str(path), algo="AdaptiveKLPPO", device="cpu",
                expected_config=config, resource_selection=selection,
            )
            # Parameter import preserves the fresh receiver's schedule, not the training state.
            assert initialized.policy._hmoe_residual_gate == 0.0
            fresh_prediction = initialized.predict(observation, deterministic=True)[0]
            assert initialized.num_timesteps == 0
            assert not initialized.policy.optimizer.state_dict()["state"]
            for name, value in model.policy.state_dict().items():
                copied = initialized.policy.state_dict()[name]
                assert torch.equal(value, copied) and value.data_ptr() != copied.data_ptr()
            sidecar.write_text(json.dumps({"replacement": True}))
            try:
                simulation_provider.load_execution_policy(
                    str(path), algo_name="AdaptiveKLPPO", expected_config=config, resource_selection=selection,
                )
            except ValueError as exc:
                assert "sidecar_pin_mismatch" in str(exc)
            else:
                raise AssertionError("installed loader accepted wrong selected sidecar")
            np.testing.assert_array_equal(expected, child.predict(observation, deterministic=True)[0])
            np.testing.assert_array_equal(fresh_prediction, initialized.predict(observation, deterministic=True)[0])
            initialized.policy.set_hmoe_training_progress(model._hmoe_applied_progress)
            np.testing.assert_array_equal(expected, initialized.predict(observation, deterministic=True)[0])
            child.set_env(env)
            child.learn(4, reset_num_timesteps=False)
            assert child.num_timesteps == 12
    finally:
        env.close()
    with tempfile.TemporaryDirectory(prefix="installed-leader-") as directory:
        _exercise_leader(root, wheel_data, Path(directory))
    assert not any(name == "tests" or name.startswith(("tests.", "tools.")) for name in sys.modules)
    print("Installed trained SB3 exact ZIP/sidecar, policy-only initialization, independent lifetime and resumed update passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    main(parser.parse_args().wheel.resolve(strict=True))
