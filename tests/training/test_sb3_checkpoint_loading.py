"""Actual maintained SB3 producers/loaders; requires the training dependencies.

No trained artifacts are checked in or redistributed. Tests train tiny local
models to exercise exact byte consumption, not flight quality or admission.
"""

from __future__ import annotations

import json
from pathlib import Path

import gymnasium as gym
import numpy as np
import pytest
import torch
from gymnasium import spaces
from stable_baselines3 import PPO

from python.composition.byte_facts import raw_sha256
from python.composition.declarations import ContentPin
from python.rl.policy_algo.model_contracts import resolve_launch_decision_contract
from python.rl.policy_checkpoint import (
    LaunchDecisionMigrationError,
    launch_decision_config_fingerprint, load_sb3_policy,
    write_sb3_launch_decision_sidecar,
)
from python.rl.runtime.simulation_provider import load_execution_policy
from python.rl.sb3_checkpoint_resource import SB3CheckpointSelection


class _TrainingEnv(gym.Env):
    def __init__(self, *, hybrid=False):
        if hybrid:
            from gym_envs.universal_env_parts.spaces import make_action_space
            self.observation_space = spaces.Dict({
                "instruments": spaces.Box(-1.0, 1.0, (42,), np.float32),
                "mission": spaces.Box(-1.0e6, 1.0e6, (20,), np.float32),
            })
            self.action_space = make_action_space("air_combat_hybrid_v1")
        else:
            self.observation_space = spaces.Box(-1.0, 1.0, (3,), np.float32)
            self.action_space = spaces.Box(-1.0, 1.0, (2,), np.float32)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        return self.observation_space.sample() * 0 if isinstance(self.observation_space, spaces.Box) else {
            name: np.zeros(space.shape, np.float32) for name, space in self.observation_space.spaces.items()
        }, {}

    def step(self, action):
        obs, _ = self.reset()
        return obs, -float(np.mean(np.square(action))), False, False, {}


def _pin(path):
    return ContentPin("raw-file-sha256.v1", raw_sha256(path.read_bytes()))


def _train_pair(tmp_path):
    from python.rl.policy_algo.policies import HierarchicalMoEExecutionPolicy
    from python.rl.policy_algo.ppo_adaptive_kl import AdaptiveKLPPO

    config = {"hyperparameters": {"policy_kwargs": {
        "net_arch": {"pi": [16], "vf": [16]}, "hybrid_action_spec": "air_combat_hybrid_v1",
        "launch_decision_contract_version": "launch_decision_owner_v1",
        "launch_decision_mode": "direct_boundary_v1_strict", "hybrid_event_head_lr_scale": 1.0,
    }}}
    env = _TrainingEnv(hybrid=True)
    model = AdaptiveKLPPO(
        HierarchicalMoEExecutionPolicy, env, n_steps=4, batch_size=4, n_epochs=1,
        policy_kwargs=config["hyperparameters"]["policy_kwargs"], seed=19, device="cpu",
    )
    model.learn(8)
    path = tmp_path / "trained.zip"
    model.save(path)
    sidecar = Path(write_sb3_launch_decision_sidecar(
        str(path), model=model, owner_contract=resolve_launch_decision_contract(config),
        source_config_fingerprint=launch_decision_config_fingerprint(config),
    ))
    return env, model, path, sidecar, config


def test_trained_pair_loads_exact_weights_optimizer_and_predictions_with_independent_lifetime(tmp_path):
    torch.set_num_threads(1)
    env, source, path, sidecar, config = _train_pair(tmp_path)
    try:
        selection = SB3CheckpointSelection(_pin(path), _pin(sidecar))
        child = load_sb3_policy(
            str(path)[:-4], algo="AdaptiveKLPPO", device="cpu", expected_config=config,
            resource_selection=selection,
        )
        observation, _ = env.reset()
        expected = source.predict(observation, deterministic=True)[0]
        assert np.array_equal(expected, child.predict(observation, deterministic=True)[0])
        assert child.num_timesteps == source.num_timesteps == 8
        assert child.policy.optimizer.state_dict()["state"]
        child.set_env(env)
        child.learn(4, reset_num_timesteps=False)
        assert child.num_timesteps == 12
        # Check independently restored release weights before further training.
        child = load_sb3_policy(
            str(path), algo="AdaptiveKLPPO", device="cpu", expected_config=config,
            resource_selection=selection,
        )
        original = child.policy.state_dict()
        for name, parameter in source.policy.state_dict().items():
            assert torch.equal(parameter, original[name])
            assert parameter.data_ptr() != original[name].data_ptr()

        path.write_bytes(b"explicit new release at same location")
        sidecar.write_text("{}")
        with pytest.raises(ValueError, match="model_pin_mismatch"):
            load_sb3_policy(
                str(path), algo="AdaptiveKLPPO", device="cpu", expected_config=config,
                resource_selection=selection,
            )
        assert np.array_equal(expected, child.predict(observation, deterministic=True)[0])
        # A failed subsequent construction cannot retire the already loaded model.
        with torch.no_grad():
            next(source.policy.parameters()).add_(1.0)
        assert any(not torch.equal(value, source.policy.state_dict()[key]) for key, value in original.items())
    finally:
        env.close()


@pytest.mark.parametrize("route", ["save", "reload", "explicit"])
def test_launch_pair_agrees_with_the_effective_policy_including_constructor_defaults(tmp_path, route):
    from python.rl.policy_algo.policies import HierarchicalMoEExecutionPolicy
    from python.rl.policy_algo.ppo_adaptive_kl import AdaptiveKLPPO

    torch.set_num_threads(1)
    kwargs = {"net_arch": {"pi": [16], "vf": [16]}, "hybrid_action_spec": "air_combat_hybrid_v1",
              "launch_decision_contract_version": "launch_decision_owner_v1",
              "launch_decision_mode": "governed_composed_v1", "hybrid_event_head_lr_scale": 1.0}
    if route == "explicit":
        kwargs.update(hmoe_residual_scale=0.25, hmoe_head_lr_scale=0.35)
    config = {"hyperparameters": {"policy_kwargs": kwargs}}
    declared = resolve_launch_decision_contract(config)
    env = _TrainingEnv(hybrid=True)
    try:
        source = AdaptiveKLPPO(HierarchicalMoEExecutionPolicy, env, n_steps=4, batch_size=4, n_epochs=1,
                               policy_kwargs=kwargs, seed=31, device="cpu")
        source.learn(8)
        actual = source.policy.get_launch_decision_owner_contract()
        assert (declared == actual) == (route == "explicit")
        path = tmp_path / "governed.zip"
        source.save(path)
        sidecar = path.with_suffix(".launch_decision.json")
        fingerprint = launch_decision_config_fingerprint(config)
        if route == "save":
            with pytest.raises(LaunchDecisionMigrationError, match="policy owner contract"):
                write_sb3_launch_decision_sidecar(str(path), model=source, owner_contract=declared,
                                                 source_config_fingerprint=fingerprint)
            assert not sidecar.exists()
            return
        write_sb3_launch_decision_sidecar(str(path), model=source, owner_contract=actual,
                                         source_config_fingerprint=fingerprint)
        if route == "reload":
            # Historical writer recorded config-only roles. The real policy also
            # enabled a contributor via nonzero defaults, with identical tensors.
            body = json.loads(sidecar.read_text())
            body["owner_contract"] = declared.as_dict()
            sidecar.write_text(json.dumps(body))
            with pytest.raises(LaunchDecisionMigrationError, match="policy owner contract"):
                load_execution_policy(str(path), algo_name="AdaptiveKLPPO", expected_config=config,
                                      resource_selection=SB3CheckpointSelection(_pin(path), _pin(sidecar)))
        else:
            child = load_execution_policy(str(path), algo_name="AdaptiveKLPPO", expected_config=config,
                                          resource_selection=SB3CheckpointSelection(_pin(path), _pin(sidecar)))
            assert child.policy.get_launch_decision_owner_contract() == declared
            obs, _ = env.reset()
            assert np.array_equal(child.predict(obs, deterministic=True)[0], source.predict(obs, deterministic=True)[0])
    finally:
        env.close()


@pytest.mark.parametrize("producer", ["adaptive", "plain", "historical"])
def test_frozen_execution_restores_only_the_progress_applied_by_the_producer(tmp_path, producer):
    from python.rl.policy_algo.policies import HierarchicalMoEExecutionPolicy
    from python.rl.policy_algo.ppo_adaptive_kl import AdaptiveKLPPO

    torch.set_num_threads(1)
    env = _TrainingEnv(hybrid=True)
    try:
        algorithm = PPO if producer == "plain" else AdaptiveKLPPO
        source = algorithm(HierarchicalMoEExecutionPolicy, env, n_steps=4, batch_size=4, n_epochs=1,
                           policy_kwargs={"net_arch": {"pi": [16], "vf": [16]},
                                          "hybrid_action_spec": "air_combat_hybrid_v1",
                                          "hmoe_residual_warmup_fraction": 0.5}, seed=31, device="cpu")
        source.learn(8)
        path = tmp_path / "policy.zip"
        if producer == "adaptive":
            # A callback may observe a different schedule counter from the last
            # one the policy was actually given. Save the applied value.
            source._current_progress_remaining = 0.75
            source._apply_hmoe_training_progress()
            source._current_progress_remaining = 0.0
            assert source.policy._hmoe_residual_gate == 0.5
        source.save(path, exclude=["_hmoe_applied_progress"] if producer == "historical" else None)
        obs, _ = env.reset()
        for algo in (algorithm.__name__, "auto"):
            loaded = load_execution_policy(str(path), algo_name=algo, resource_selection=SB3CheckpointSelection(_pin(path)))
            if producer == "historical":
                assert loaded.policy._hmoe_residual_gate == 0.0  # no implicit legacy migration
            else:
                assert loaded.policy._hmoe_residual_gate == source.policy._hmoe_residual_gate
                assert np.array_equal(loaded.predict(obs, deterministic=True)[0], source.predict(obs, deterministic=True)[0])
    finally:
        env.close()


@pytest.mark.parametrize("component", ["state_dict_manifest", "optimizer_manifest", "replay_manifest"])
def test_actual_trained_load_rejects_internally_inconsistent_but_pinned_sidecar(tmp_path, component):
    torch.set_num_threads(1)
    env, _, path, sidecar, config = _train_pair(tmp_path)
    try:
        body = json.loads(sidecar.read_text())
        body[component] = {"internally": "wrong but independently selected bytes"}
        sidecar.write_text(json.dumps(body))
        with pytest.raises(LaunchDecisionMigrationError, match=component + " differs"):
            load_sb3_policy(
                str(path), algo="AdaptiveKLPPO", device="cpu", expected_config=config,
                resource_selection=SB3CheckpointSelection(_pin(path), _pin(sidecar)),
            )
    finally:
        env.close()


@pytest.mark.parametrize("algo", ["PPO", "auto"])
def test_ordinary_frozen_execution_provider_loads_real_trained_resource(tmp_path, algo):
    torch.set_num_threads(1)
    env = _TrainingEnv()
    try:
        source = PPO("MlpPolicy", env, n_steps=4, batch_size=4, n_epochs=1, seed=21, device="cpu")
        source.learn(8)
        path = tmp_path / "ppo.zip"
        source.save(path)
        loaded = load_execution_policy(
            str(path), algo_name=algo, resource_selection=SB3CheckpointSelection(_pin(path)),
        )
        observation, _ = env.reset()
        assert np.array_equal(
            source.predict(observation, deterministic=True)[0], loaded.predict(observation, deterministic=True)[0],
        )
        assert loaded.num_timesteps == 8
    finally:
        env.close()


def test_trained_resource_drives_actual_world_batch_native_execution_after_source_replacement(tmp_path):
    from python.runtime_bootstrap import ensure_repo_imports

    ensure_repo_imports()
    from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv
    from tests.support._world_batch_vec_env_test_support import _inline_vec_env_scenario

    torch.set_num_threads(1)
    scenario = _inline_vec_env_scenario()
    scenario["meta"]["max_steps"] = 100
    scenario_path = tmp_path / "scenario.json"
    scenario_path.write_text(json.dumps(scenario))
    env = WorldBatchVecEnv(
        scenario_path=str(scenario_path), n_envs=1, action_mode="takeoff4",
        include_visual=False, include_proprio=False,
    )
    try:
        env.seed(31)
        source = PPO(
            "MultiInputPolicy", env, n_steps=4, batch_size=4, n_epochs=1, seed=31,
            policy_kwargs={"net_arch": {"pi": [16], "vf": [16]}}, device="cpu",
        )
        source.learn(8)
        path = tmp_path / "native-trained.zip"
        source.save(path)
        selected = SB3CheckpointSelection(_pin(path))
        loaded = load_execution_policy(str(path), algo_name="PPO", resource_selection=selected)
        observation = env.reset()
        actual = loaded.predict(observation, deterministic=True)[0]
        assert np.array_equal(actual, source.predict(observation, deterministic=True)[0])
        path.write_bytes(b"a different artifact at the same locator")
        with pytest.raises(ValueError, match="model_pin_mismatch"):
            load_execution_policy(str(path), algo_name="PPO", resource_selection=selected)
        assert np.array_equal(actual, loaded.predict(observation, deterministic=True)[0])
        for _ in range(4):
            action = loaded.predict(observation, deterministic=True)[0]
            observation, rewards, _, _ = env.step(action)
            assert np.isfinite(rewards).all()
        assert env.runtime_facade.native_snapshot_facts().step >= 4
    finally:
        env.close()
