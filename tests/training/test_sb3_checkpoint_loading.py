"""Actual maintained SB3 producers/loaders; requires the training dependencies.

No trained artifacts are checked in or redistributed. Tests train tiny local
models to exercise exact byte consumption, not flight quality or admission.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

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
    LaunchDecisionMigrationError, initialize_sb3_policy_parameters,
    launch_decision_config_fingerprint, load_sb3_policy,
    write_sb3_launch_decision_sidecar,
)
from python.rl.runtime.simulation_provider import load_execution_policy
from python.rl.sb3_checkpoint_resource import SB3CheckpointReceipt, SB3CheckpointSelection, receipt_path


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


def test_parameter_initialization_retains_weights_but_not_source_optimizer_or_history(tmp_path, monkeypatch):
    from python.rl import policy_checkpoint

    torch.set_num_threads(1)
    env = _TrainingEnv()
    try:
        source = PPO("MlpPolicy", env, n_steps=4, batch_size=4, n_epochs=1, seed=17, device="cpu")
        target = PPO("MlpPolicy", env, n_steps=4, batch_size=4, n_epochs=1, seed=29, device="cpu")
        source.learn(8)
        target.learn(4)
        path = tmp_path / "parameters.zip"
        source.save(path)
        selection = SB3CheckpointSelection(_pin(path))
        optimizer = target.policy.optimizer
        steps = [state["step"].clone() for state in optimizer.state.values()]
        moments = [state["exp_avg"].clone() for state in optimizer.state.values()]
        capture = policy_checkpoint._capture_sb3_checkpoint

        def replace_after_read(*args, **kwargs):
            retained = capture(*args, **kwargs)
            path.write_bytes(b"a new release after the single owner read")
            return retained

        monkeypatch.setattr(policy_checkpoint, "_capture_sb3_checkpoint", replace_after_read)
        initialize_sb3_policy_parameters(
            target, str(path), algo="PPO", device="cpu", resource_selection=selection,
        )
        assert target.num_timesteps == 4 and source.num_timesteps == 8
        assert target.policy.optimizer is optimizer
        assert all(torch.equal(expected, state["step"]) for expected, state in zip(steps, optimizer.state.values()))
        assert all(torch.equal(expected, state["exp_avg"]) for expected, state in zip(moments, optimizer.state.values()))
        for name, parameter in source.policy.state_dict().items():
            actual = target.policy.state_dict()[name]
            assert torch.equal(parameter, actual)
            assert parameter.data_ptr() != actual.data_ptr()
        with pytest.raises(ValueError, match="model_pin_mismatch"):
            initialize_sb3_policy_parameters(
                target, str(path), algo="PPO", device="cpu", resource_selection=selection,
            )
    finally:
        env.close()


def test_parameter_shape_conflict_rejects_before_any_target_weight_changes(tmp_path):
    torch.set_num_threads(1)
    env = _TrainingEnv()
    try:
        source = PPO("MlpPolicy", env, n_steps=4, batch_size=4, policy_kwargs={"net_arch": [8]}, device="cpu")
        target = PPO("MlpPolicy", env, n_steps=4, batch_size=4, policy_kwargs={"net_arch": [16]}, device="cpu")
        path = tmp_path / "different-architecture.zip"
        source.save(path)
        before = {name: value.clone() for name, value in target.policy.state_dict().items()}
        with pytest.raises(ValueError, match="policy_parameter_incompatible"):
            initialize_sb3_policy_parameters(target, str(path), algo="PPO", device="cpu")
        assert all(torch.equal(before[name], value) for name, value in target.policy.state_dict().items())
        assert not target.policy.optimizer.state
    finally:
        env.close()


def test_launch_parameter_import_checks_the_selected_pair_before_target_mutation(tmp_path):
    from python.rl.policy_algo.policies import HierarchicalMoEExecutionPolicy
    from python.rl.policy_algo.ppo_adaptive_kl import AdaptiveKLPPO

    torch.set_num_threads(1)
    env, source, path, sidecar, config = _train_pair(tmp_path)
    try:
        target = AdaptiveKLPPO(
            HierarchicalMoEExecutionPolicy, env, n_steps=4, batch_size=4, n_epochs=1,
            policy_kwargs=config["hyperparameters"]["policy_kwargs"], seed=7, device="cpu",
        )
        selected = SB3CheckpointSelection(_pin(path), _pin(sidecar))
        initialize_sb3_policy_parameters(
            target, str(path), algo="AdaptiveKLPPO", device="cpu", expected_config=config,
            resource_selection=selected,
        )
        before = {name: value.clone() for name, value in target.policy.state_dict().items()}
        assert all(torch.equal(before[name], value) for name, value in source.policy.state_dict().items())
        assert target.num_timesteps == 0 and not target.policy.optimizer.state
        body = json.loads(sidecar.read_text())
        body["optimizer_manifest"] = {"wrong": "independently pinned but invalid"}
        sidecar.write_text(json.dumps(body))
        with pytest.raises(LaunchDecisionMigrationError, match="optimizer_manifest differs"):
            initialize_sb3_policy_parameters(
                target, str(path), algo="AdaptiveKLPPO", device="cpu", expected_config=config,
                resource_selection=SB3CheckpointSelection(_pin(path), _pin(sidecar)),
            )
        assert all(torch.equal(before[name], value) for name, value in target.policy.state_dict().items())
        assert target.num_timesteps == 0 and not target.policy.optimizer.state
    finally:
        env.close()


def _configure_training_entry(tmp_path, monkeypatch, *, early_stop=None, init_from=None):
    import train
    from stable_baselines3.common.callbacks import CallbackList, CheckpointCallback
    from stable_baselines3.common.vec_env import DummyVecEnv
    from python.training_callbacks import RewardPlateauEarlyStopCallback

    torch.set_num_threads(1)
    vec = DummyVecEnv([_TrainingEnv])
    config = {
        "algo": "PPO", "policy": "MlpPolicy", "total_timesteps": 8,
        "hyperparameters": {"n_steps": 4, "batch_size": 4, "n_epochs": 1, "device": "cpu"},
    }
    if early_stop is not None:
        config["early_stop"] = {"enabled": True, "min_timesteps": 0, **early_stop}
    args = SimpleNamespace(
        test_only=False, resume_path=None, init_from=init_from,
        no_init_safe_action_bias=True, nonfinite_probe=False, nonfinite_probe_report=None,
        nonfinite_probe_history=None, diagnostics=False,
    )
    bootstrap = SimpleNamespace(
        train_config=config, agent_layer="execution", env_settings={}, scenario_path="scene.json",
        train_cfg_path=str(tmp_path / "config.json"), exp_dir=str(tmp_path), run_name="training",
        ckpt_dir=str(tmp_path), log_dir=None, training_seed=23, n_envs=1,
    )
    monkeypatch.setattr(train, "build_train_arg_parser", lambda: SimpleNamespace(parse_args=lambda: args))
    monkeypatch.setattr(train, "prepare_training_bootstrap", lambda _: bootstrap)
    monkeypatch.setattr(train, "print_training_bootstrap_summary", lambda _: None)
    monkeypatch.setattr(train, "warn_execution_visual_rollout_memory", lambda _: None)
    monkeypatch.setattr(train, "build_execution_world_batch_vec_env", lambda _: vec)
    monkeypatch.setattr(train, "load_training_dependencies", lambda: SimpleNamespace(
        PPO=PPO, CallbackList=CallbackList, CheckpointCallback=CheckpointCallback,
        RewardPlateauEarlyStopCallback=RewardPlateauEarlyStopCallback, NonFiniteProbeError=FloatingPointError,
    ))
    return train, vec, config


@pytest.mark.parametrize("route", ["init_from", "best_ema"])
def test_training_entry_initialization_and_best_ema_use_retained_owner(tmp_path, monkeypatch, route):
    path = tmp_path / "initial.zip"
    train, vec, _ = _configure_training_entry(
        tmp_path, monkeypatch, early_stop={"check_every_timesteps": 4} if route == "best_ema" else None,
        init_from=str(path) if route == "init_from" else None,
    )
    PPO("MlpPolicy", vec, n_steps=4, batch_size=4, device="cpu").save(path)
    seen = []
    if route == "init_from":
        actual = train.initialize_sb3_policy_parameters

        def initialize(model, *args, **kwargs):
            actual(model, *args, **kwargs)
            assert model.num_timesteps == 0 and not model.policy.optimizer.state
            path.write_bytes(b"replacement after initialization")
            seen.append(model)

        monkeypatch.setattr(train, "initialize_sb3_policy_parameters", initialize)
    else:
        actual = train.load_sb3_policy

        def load(selected, **kwargs):
            model = actual(selected, **kwargs)
            assert Path(selected).name == "best_ema_model.zip"
            Path(selected).write_bytes(b"replacement after best-EMA owner load")
            seen.append(model)
            return model

        monkeypatch.setattr(train, "load_sb3_policy", load)
    assert train.main() == 0
    assert len(seen) == 1
    final = load_sb3_policy(str(tmp_path / "final_model.zip"), algo="PPO", device="cpu")
    assert final.num_timesteps == (8 if route == "init_from" else seen[0].num_timesteps)


@pytest.mark.parametrize("change", ["historical", "removed", "substituted", "disabled"])
def test_best_export_uses_only_this_training_invocations_successful_selection(tmp_path, monkeypatch, change):
    train, vec, _ = _configure_training_entry(tmp_path, monkeypatch, early_stop={
        "check_every_timesteps": 100 if change == "historical" else 4,
        "export_best_as_final": change != "disabled",
    })
    best = tmp_path / "best_ema_model.zip"
    final = tmp_path / "final_model.zip"
    prior = PPO("MlpPolicy", vec, n_steps=4, batch_size=4, seed=7, device="cpu")
    prior.save(best)
    history = best.read_bytes()
    final.write_bytes(b"previous final")
    learn = PPO.learn

    def finish(model, *args, **kwargs):
        result = learn(model, *args, **kwargs)
        if change == "historical":
            assert best.read_bytes() == history
        else:
            assert best.read_bytes() != history
            if change == "removed":
                best.unlink()
            else:
                # Another valid same-shape checkpoint, not a corrupt ZIP.
                best.write_bytes(history)
        return result

    monkeypatch.setattr(PPO, "learn", finish)
    if change in {"removed", "substituted"}:
        with pytest.raises(FileNotFoundError if change == "removed" else ValueError,
                           match="best_ema_model" if change == "removed" else "model_pin_mismatch"):
            train.main()
        assert final.read_bytes() == b"previous final"
    else:
        assert train.main() == 0
        assert load_sb3_policy(str(final), algo="PPO", device="cpu").num_timesteps == 8
        assert best.read_bytes() == history


@pytest.mark.parametrize("spelling", ["parent", "symlink"])
def test_training_save_accepts_selected_output_directory(tmp_path, monkeypatch, spelling):
    import train

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    runs = tmp_path / "runs"
    (runs / "experiment").mkdir(parents=True)
    output = Path("..") / "runs"
    if spelling == "symlink":
        output = workspace / "run-link"
        output.symlink_to(runs, target_is_directory=True)

    torch.set_num_threads(1)
    env, model, _, _, config = _train_pair(tmp_path)
    try:
        selected = train._save_training_checkpoint(str(output / "experiment" / "final_model"), model, config)
        saved = runs / "experiment" / "final_model.zip"
        assert selected == SB3CheckpointSelection(_pin(saved), _pin(saved.with_suffix(".launch_decision.json")))
    finally:
        env.close()


@pytest.mark.parametrize("route", ["periodic", "best"])
@pytest.mark.parametrize("fault", ["zip", "sidecar", "install"])
def test_failed_training_replacement_preserves_both_previous_members(tmp_path, monkeypatch, route, fault):
    import train
    import os
    from stable_baselines3.common.callbacks import CheckpointCallback
    from python.training_callbacks import RewardPlateauEarlyStopCallback

    torch.set_num_threads(1)
    env, model, path, sidecar, config = _train_pair(tmp_path)
    try:
        saved = tmp_path / ("model_12_steps.zip" if route == "periodic" else "best_ema_model.zip")
        companion = saved.with_suffix(".launch_decision.json")
        saved.write_bytes(path.read_bytes())
        companion.write_bytes(sidecar.read_bytes())
        previous = SB3CheckpointSelection(_pin(saved), _pin(companion))
        model.learn(4, reset_num_timesteps=False)
        deps = SimpleNamespace(CheckpointCallback=CheckpointCallback,
                               RewardPlateauEarlyStopCallback=RewardPlateauEarlyStopCallback)
        if route == "periodic":
            callback = train._build_launch_decision_checkpoint_callback(
                deps, save_freq=1, save_path=str(tmp_path), train_config=config,
            )
            save = callback.on_step
        else:
            callback = train._build_reward_plateau_checkpoint_callback(
                deps, train_config=config, best_model_path=str(saved),
            )
            save = callback._save_best_model
        callback.init_callback(model)

        def fail_after_zip(self, destination, *args, **kwargs):
            actual_save(self, destination, *args, **kwargs)
            raise OSError("failed ZIP close")

        def fail_manifest(*args, **kwargs):
            raise OSError("failed sidecar construction")

        def fail_install(src, dst):
            if Path(dst) == companion and Path(src).parent.name == "stage":
                assert _pin(saved) != previous.model_pin
                raise OSError("failed second member installation")
            return replace(src, dst)

        actual_save = type(model).save
        replace = os.replace
        with monkeypatch.context() as patch:
            if fault == "zip":
                patch.setattr(type(model), "save", fail_after_zip)
            elif fault == "install":
                patch.setattr(os, "replace", fail_install)
            else:
                patch.setattr("python.rl.policy_checkpoint.build_launch_decision_checkpoint_envelope", fail_manifest)
            with pytest.raises(OSError, match="failed"):
                save()
        if route == "best":
            assert callback.best_selection is None
        assert SB3CheckpointSelection(_pin(saved), _pin(companion)) == previous
        assert load_sb3_policy(str(saved), algo="AdaptiveKLPPO", device="cpu", expected_config=config,
                               resource_selection=previous).num_timesteps == 8
        save()
        assert load_sb3_policy(str(saved), algo="AdaptiveKLPPO", device="cpu", expected_config=config).num_timesteps == 12
        if route == "best":
            current = callback.best_selection
            assert current == SB3CheckpointSelection(_pin(saved), _pin(companion))
            companion.write_bytes(companion.read_bytes() + b"\n")
            with pytest.raises(ValueError, match="sidecar_pin_mismatch"):
                load_sb3_policy(str(saved), algo="AdaptiveKLPPO", device="cpu", expected_config=config,
                                resource_selection=current)
            callback.on_training_start({}, {})
            assert callback.best_selection is None
        assert not list(tmp_path.glob(".runtime-artifacts-*"))
    finally:
        env.close()


def test_best_ema_producer_writes_required_pair_and_propagates_member_failure(tmp_path, monkeypatch):
    import train
    from python.training_callbacks import RewardPlateauEarlyStopCallback

    torch.set_num_threads(1)
    env, source, _path, _sidecar, config = _train_pair(tmp_path)
    try:
        selected = tmp_path / "best_ema_model.zip"
        callback = train._build_reward_plateau_checkpoint_callback(
            SimpleNamespace(RewardPlateauEarlyStopCallback=RewardPlateauEarlyStopCallback),
            train_config=config, best_model_path=str(selected),
        )
        callback.init_callback(source)
        callback._save_best_model()
        assert not receipt_path(str(selected)).exists()
        sidecar = selected.with_suffix(".launch_decision.json")
        loaded = load_sb3_policy(
            str(selected), algo="AdaptiveKLPPO", device="cpu", expected_config=config,
            resource_selection=SB3CheckpointSelection(_pin(selected), _pin(sidecar)),
        )
        assert loaded.num_timesteps == source.num_timesteps
        assert sidecar.read_bytes() == _sidecar.read_bytes()
        first = callback.best_selection
        assert first == SB3CheckpointSelection(_pin(selected), _pin(sidecar))
        sidecar.unlink()
        with pytest.raises(LaunchDecisionMigrationError, match="missing launch-decision"):
            load_sb3_policy(str(selected), algo="AdaptiveKLPPO", device="cpu", expected_config=config)

        def failed_write(*args, **kwargs):
            raise OSError("selected checkpoint member write failed")

        with monkeypatch.context() as patch:
            patch.setattr(source, "save", failed_write)
            with pytest.raises(OSError, match="member write failed"):
                callback._save_best_model()
        with monkeypatch.context() as patch:
            patch.setattr("python.rl.policy_checkpoint.build_launch_decision_checkpoint_envelope", failed_write)
            with pytest.raises(OSError, match="member write failed"):
                callback._save_best_model()
        assert callback.best_selection == first
    finally:
        env.close()


@pytest.mark.parametrize("outcome", ["final", "interrupt", "probe"])
def test_periodic_and_exit_checkpoints_keep_their_own_names_and_cadence(tmp_path, monkeypatch, outcome):
    train, vec, config = _configure_training_entry(tmp_path, monkeypatch)
    config["save_freq"] = 3
    learn = PPO.learn
    closed = []
    close = vec.close

    def close_once():
        closed.append(True)
        close()

    def finish(model, *args, **kwargs):
        result = learn(model, *args, **kwargs)
        if outcome == "interrupt":
            raise KeyboardInterrupt
        if outcome == "probe":
            raise FloatingPointError("injected training probe")
        return result

    monkeypatch.setattr(PPO, "learn", finish)
    monkeypatch.setattr(vec, "close", close_once)
    if outcome == "probe":
        with pytest.raises(FloatingPointError, match="injected training probe"):
            train.main()
    else:
        assert train.main() == (130 if outcome == "interrupt" else 0)
    assert closed == [True]
    exit_name = {"final": "final_model", "interrupt": "interrupted_model", "probe": "nonfinite_probe_abort_model"}[outcome]
    paths = {p.stem: p for p in tmp_path.glob("*.zip")}
    assert set(paths) == {"model_3_steps", "model_6_steps", exit_name}
    assert not list(tmp_path.glob("*.launch_decision.json"))
    for name, steps in (("model_3_steps", 3), ("model_6_steps", 6), (exit_name, 8)):
        path = paths[name]
        receipt = receipt_path(str(path))
        if outcome == "probe" and name == exit_name:
            # The diagnostic abort remains explicitly ineligible for resume.
            pin = _pin(receipt).digest
            recorded = SB3CheckpointReceipt.read(str(path), sha256=pin)
            assert recorded.save_kind == "nonfinite_probe_abort" and recorded.num_timesteps == steps
            assert recorded.algorithm == "PPO" and recorded.selection == SB3CheckpointSelection(_pin(path))
            with pytest.raises(ValueError, match="diagnostic_only"):
                load_sb3_policy(str(path), algo="auto", device="cpu", receipt_sha256=pin)
            assert path.stat().st_size > 0
            continue
        assert not receipt.exists()
        assert load_sb3_policy(str(path), algo="PPO", device="cpu").num_timesteps == steps
        strict = load_sb3_policy(str(path), algo="PPO", device="cpu",
                                 resource_selection=SB3CheckpointSelection(_pin(path)))
        assert type(strict) is PPO and strict.num_timesteps == steps


@pytest.mark.parametrize("pinned", [False, True])
@pytest.mark.parametrize("test_only", [False, True])
def test_training_entry_test_and_resume_consume_the_real_retained_loader(tmp_path, monkeypatch, test_only, pinned):
    import train
    from stable_baselines3.common.callbacks import CheckpointCallback
    from stable_baselines3.common.vec_env import DummyVecEnv

    torch.set_num_threads(1)
    vec = DummyVecEnv([_TrainingEnv])
    source = PPO("MlpPolicy", vec, n_steps=4, batch_size=4, n_epochs=1, seed=23, device="cpu")
    source.learn(8)
    path = tmp_path / "resume.zip"
    config = {"algo": "PPO", "total_timesteps": 4, "hyperparameters": {}}
    if pinned:
        train._save_training_checkpoint(str(path), source, config, save_kind="interrupted")
    else:
        source.save(path)
    args = SimpleNamespace(
        checkpoint_receipt_sha256=_pin(receipt_path(str(path))).digest if pinned else None,
        test_only=test_only, resume_path=str(path), init_from=None, nonfinite_probe=False,
        nonfinite_probe_report=None, nonfinite_probe_history=None, diagnostics=False,
    )
    bootstrap = SimpleNamespace(
        train_config=config, agent_layer="execution", env_settings={}, scenario_path="scene.json",
        train_cfg_path=str(tmp_path / "config.json"), exp_dir=str(tmp_path), run_name="retained",
        ckpt_dir=str(tmp_path), log_dir=None, training_seed=23, n_envs=1,
    )
    monkeypatch.setattr(train, "build_train_arg_parser", lambda: SimpleNamespace(parse_args=lambda: args))
    monkeypatch.setattr(train, "prepare_training_bootstrap", lambda _: bootstrap)
    monkeypatch.setattr(train, "print_training_bootstrap_summary", lambda _: None)
    monkeypatch.setattr(train, "warn_execution_visual_rollout_memory", lambda _: None)
    monkeypatch.setattr(train, "load_training_dependencies", lambda: SimpleNamespace(PPO=PPO, CheckpointCallback=CheckpointCallback))
    monkeypatch.setattr(train, "build_execution_world_batch_vec_env", lambda _: vec)
    actual_load = train.load_sb3_policy
    loaded = []

    def load(*args, **kwargs):
        assert kwargs.get("receipt_sha256") == (_pin(receipt_path(str(path))).digest if pinned else None)
        model = actual_load(*args, **kwargs)
        loaded.append(model)
        # Replace the path after owner publication. Neither inference nor resume
        # may subsequently consume this replacement as the original checkpoint.
        path.write_bytes(b"no longer the selected source ZIP")
        return model

    monkeypatch.setattr(train, "load_sb3_policy", load)
    assert train.main() == 0
    assert len(loaded) == 1
    assert loaded[0].num_timesteps == (8 if test_only else 12)
    if not test_only:
        saved = load_sb3_policy(str(tmp_path / "final_model.zip"), algo="PPO", device="cpu")
        assert saved.num_timesteps == 12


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


def test_launch_weight_transfer_accepts_new_run_config_but_resume_requires_source_config(tmp_path):
    from dataclasses import replace

    torch.set_num_threads(1)
    env, source, path, sidecar, config = _train_pair(tmp_path)
    try:
        receiving = dict(config, runtime={"observation_return_mode": "view"})
        target = type(source)(
            type(source.policy), env, n_steps=4, batch_size=4, n_epochs=1,
            policy_kwargs=receiving["hyperparameters"]["policy_kwargs"], seed=23, device="cpu",
        )
        receipt = SB3CheckpointReceipt(
            "final", "AdaptiveKLPPO", source.num_timesteps, launch_decision_config_fingerprint(config),
            SB3CheckpointSelection(_pin(path), _pin(sidecar)),
        )
        options = dict(algo="AdaptiveKLPPO", device="cpu", expected_config=receiving)
        with pytest.raises(LaunchDecisionMigrationError, match="source configuration"):
            load_sb3_policy(str(path), resource_selection=receipt, **options)
        wrong = replace(receipt, source_config_fingerprint=launch_decision_config_fingerprint(receiving))
        with pytest.raises(LaunchDecisionMigrationError, match="receipt_configuration_mismatch"):
            initialize_sb3_policy_parameters(target, str(path), resource_selection=wrong, **options)

        initialize_sb3_policy_parameters(target, str(path), resource_selection=receipt, **options)
        assert all(torch.equal(target.policy.state_dict()[k], v) for k, v in source.policy.state_dict().items())
        assert target.num_timesteps == 0 and not target.policy.optimizer.state
    finally:
        env.close()


def test_launch_initialization_requires_the_receivers_own_contract_before_weight_copy(tmp_path):
    from python.rl.policy_algo.policies import HierarchicalMoEExecutionPolicy
    from python.rl.policy_algo.ppo_adaptive_kl import AdaptiveKLPPO

    torch.set_num_threads(1)
    env, source, path, sidecar, config = _train_pair(tmp_path)
    try:
        kwargs = dict(config["hyperparameters"]["policy_kwargs"], launch_decision_mode="governed_composed_v1",
                      hmoe_residual_scale=0.25, hmoe_head_lr_scale=0.35)
        target = AdaptiveKLPPO(HierarchicalMoEExecutionPolicy, env, n_steps=4, batch_size=4, n_epochs=1,
                               policy_kwargs=kwargs, seed=23, device="cpu")
        assert target.policy.get_launch_decision_owner_contract() != source.policy.get_launch_decision_owner_contract()
        before = {name: tensor.clone() for name, tensor in target.policy.state_dict().items()}
        assert before.keys() == source.policy.state_dict().keys()
        with pytest.raises(LaunchDecisionMigrationError, match="policy owner contract"):
            initialize_sb3_policy_parameters(target, str(path), algo="AdaptiveKLPPO", device="cpu",
                                             expected_config=config,
                                             resource_selection=SB3CheckpointSelection(_pin(path), _pin(sidecar)))
        assert all(torch.equal(before[name], value) for name, value in target.policy.state_dict().items())
        assert target.num_timesteps == 0 and not target.policy.optimizer.state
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


@pytest.mark.parametrize("entry", ["train", "eval"])
@pytest.mark.parametrize("edit", ["none", "model", "sidecar", "config", "receipt", "wrong-receipt"])
def test_cooperative_routes_consume_the_selected_trained_pair(tmp_path, monkeypatch, entry, edit):
    import train
    from tests.training.test_cooperative_policy_dispatch import _EntryEnv
    from tools.eval import policy_execution_eval as evaluation

    torch.set_num_threads(1)
    env, source, path, sidecar, expected_config = _train_pair(tmp_path)
    try:
        selected = {"model_path": path.name, "model_pin": vars(_pin(path)),
                    "sidecar_pin": vars(_pin(sidecar)), "expected_config": expected_config}
        if edit in ("receipt", "wrong-receipt"):
            train._save_training_checkpoint(str(path), source, expected_config, save_kind="best_ema")
            selected = {"model_path": path.name, "expected_config": expected_config,
                        "receipt_sha256": _pin(receipt_path(str(path))).digest if edit == "receipt" else "0" * 64}
        if edit == "model":
            selected["model_pin"]["digest"] = "0" * 64
        elif edit == "sidecar":
            sidecar.write_bytes(sidecar.read_bytes() + b" ")
        elif edit == "config":
            selected["expected_config"] = dict(expected_config, seed=987)
        config = {"algo": "auto", "hyperparameters": {"device": "cpu"},
                  "cooperative_execution": {"policy_models": {"leader": selected, "execution": selected}}}
        cfg = tmp_path / "dispatch.json"
        cfg.write_text(json.dumps(config), encoding="utf-8")
        vec = _EntryEnv()
        obs, _ = env.reset()
        observation = {k: np.stack([v] * 3) for k, v in obs.items()}
        expected = np.concatenate([source.predict({k: v[slots] for k, v in observation.items()},
                                                   deterministic=True)[0] for slots in ([0], [1, 2])])
        monkeypatch.setattr(vec, "reset", lambda: observation)
        seen = []

        def load(*args, **kwargs):
            child = load_sb3_policy(*args, **kwargs)
            seen.append(child)
            if len(seen) == 2:
                path.write_bytes(b"post-load replacement")
                sidecar.write_text("{}")
            return child

        if entry == "eval":
            monkeypatch.setattr(evaluation, "make_env_settings", lambda *a, **kw: {})
            monkeypatch.setattr(evaluation, "_apply_curriculum_stage", lambda *a: {"stage_index": None})
            monkeypatch.setattr(evaluation, "_cooperative_action_wrapper_kwargs", lambda _: None)
            monkeypatch.setattr(evaluation, "create_cooperative_backend", lambda **kw: vec)
            monkeypatch.setattr(evaluation, "write_json_output", lambda *a, **kw: None)
            monkeypatch.setattr(evaluation, "load_sb3_policy", load)
            args = evaluation.parse_args(["--mode", "cooperative", "--scenario", "scene.json",
                                          "--train_config", str(cfg), "--episodes", "1", "--device", "cpu"])

            def run():
                return evaluation._run_cooperative_eval(args)
        else:
            args = SimpleNamespace(test_only=True, resume_path=None, init_from=None)
            bootstrap = SimpleNamespace(
                train_config=config, agent_layer="cooperative_execution", env_settings={},
                scenario_path="scene.json", train_cfg_path=str(cfg), exp_dir=str(tmp_path), run_name="routes",
                ckpt_dir=str(tmp_path), log_dir=None, training_seed=1, n_envs=1,
            )
            monkeypatch.setattr(train, "build_train_arg_parser", lambda: SimpleNamespace(parse_args=lambda: args))
            monkeypatch.setattr(train, "prepare_training_bootstrap", lambda _: bootstrap)
            monkeypatch.setattr(train, "print_training_bootstrap_summary", lambda _: None)
            monkeypatch.setattr(train, "warn_execution_visual_rollout_memory", lambda _: None)
            monkeypatch.setattr(train, "load_training_dependencies", lambda: SimpleNamespace(PPO=PPO))
            monkeypatch.setattr(train, "build_cooperative_world_batch_vec_env", lambda _: vec)
            monkeypatch.setattr(train, "apply_initial_curriculum_stage", lambda *a, **kw: None)
            monkeypatch.setattr(train, "load_sb3_policy", load)
            run = train.main
        if edit in ("none", "receipt"):
            assert run() == 0
            assert vec.step_calls == (1000 if entry == "train" else 1) and vec.closed
            assert len(seen) == 2 and seen[0].policy is not seen[1].policy
            np.testing.assert_array_equal(expected, vec.last_actions)
        else:
            with pytest.raises(ValueError, match="pin_mismatch|source configuration"):
                run()
            assert not seen and not vec.step_calls
            if entry == "train":
                assert vec.closed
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


@pytest.mark.parametrize("route", ["single", "batched", "replaced-before-worker", "replaced-before-batch",
                                   "wrong-spaces", "pair", "missing-pin", "replaced-sidecar",
                                   "receipt:single", "receipt:batched", "receipt:pair", "receipt:replaced-sidecar",
                                   "receipt:replaced-before-batch", "receipt:conflicting", "receipt:stale",
                                   "receipt:diagnostic", "receipt:algorithm"])
def test_locked_frozen_leader_consumes_trained_model_and_rechecks_each_loader(tmp_path, monkeypatch, route):
    from copy import deepcopy
    from dataclasses import asdict

    import train
    from python.env_config import resolve_env_settings
    from python.experiment.resolved_input_lock import InputLockError
    from python.rl.policy_algo.policies import HierarchicalMoEExecutionPolicy
    from python.rl.policy_algo.ppo_adaptive_kl import AdaptiveKLPPO
    from python.rl.runtime.leader_batched_vec_env import LeaderBatchedVecEnv
    from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv
    from tests.training.test_train_entry_test_only_smoke import SMOKE_TRAIN_CONFIG
    from tests.training.test_training_input_lock import _file_pin, _leader_factory, _leader_lock, _training_handoff_inputs

    torch.set_num_threads(1)
    scenario, _ = _training_handoff_inputs(tmp_path, monkeypatch, False)
    config = deepcopy(SMOKE_TRAIN_CONFIG)
    policy_kwargs = {"net_arch": {"pi": [16], "vf": [16]}}
    receipt_mode = route.startswith("receipt:")
    route = route.removeprefix("receipt:")
    pair = route in ("pair", "missing-pin", "replaced-sidecar")
    if pair:
        scenario.write_text(json.dumps({**json.loads(scenario.read_bytes()), "domain": "air_combat"}))
        config["env"].update(action_mode="air_combat_hybrid_v1", include_proprio=False)
        config.update(algo="AdaptiveKLPPO", policy="HierarchicalMoEExecutionPolicy")
        policy_kwargs.update(hybrid_action_spec="air_combat_hybrid_v1", hybrid_event_head_lr_scale=1.0,
                             launch_decision_contract_version="launch_decision_owner_v1",
                             launch_decision_mode="direct_boundary_v1_strict")
    config["hyperparameters"]["policy_kwargs"] = policy_kwargs
    path = tmp_path / "leader-execution.zip"
    source_env = WorldBatchVecEnv(scenario_path=str(scenario), n_envs=1,
                                  **resolve_env_settings(config, SimpleNamespace()))
    try:
        algo = AdaptiveKLPPO if pair else PPO
        model = algo(HierarchicalMoEExecutionPolicy if pair else "MultiInputPolicy", source_env,
                     n_steps=2, batch_size=2, n_epochs=1, seed=53, policy_kwargs=policy_kwargs, device="cpu")
        model.learn(4)
        kind = "nonfinite_probe_abort" if route == "diagnostic" else "final"
        produced = train._save_training_checkpoint(str(path), model, config, save_kind=kind)
    finally:
        source_env.close()
    if route == "wrong-spaces":
        config["env"]["action_mode"] = "takeoff4"
    execution = tmp_path / "execution.json"
    execution.write_text(json.dumps(config))
    pins = {"config_pin": _file_pin(execution), "model_pin": asdict(produced.model_pin)}
    if pair and route != "missing-pin":
        pins["sidecar_pin"] = asdict(produced.sidecar_pin)
    receipt = receipt_path(str(path))
    if receipt_mode:
        pins = {"config_pin": _file_pin(execution), "receipt_pin": _file_pin(receipt)}
        if route == "conflicting":
            pins["model_pin"] = asdict(produced.model_pin)
        if route == "stale":
            receipt.write_bytes(receipt.read_bytes() + b" ")
    backend = "batched" if route in ("batched", "replaced-before-batch", "pair") else "single"
    boot, compiled = _leader_lock(tmp_path, scenario, execution, backend=backend, model=path, pins=pins,
                                  algo=("AdaptiveKLPPO" if route == "algorithm" else "auto")
                                  if receipt_mode else config["algo"])
    errors = {"conflicting": "pin_inventory", "stale": "receipt_pin_mismatch",
              "diagnostic": "diagnostic_only", "algorithm": "receipt_algorithm_mismatch"}
    if route in errors:
        with pytest.raises(InputLockError, match=errors[route]):
            _leader_factory(tmp_path, monkeypatch, boot)
        return

    def replace():
        path.write_bytes(b"no longer the admitted model")

    if route == "replaced-before-batch":
        original = LeaderBatchedVecEnv._build_batch_predictor

        def replace_before_predictor(env):
            replace()
            return original(env)

        monkeypatch.setattr(LeaderBatchedVecEnv, "_build_batch_predictor", replace_before_predictor)
    if route == "missing-pin":
        with pytest.raises(InputLockError, match="execution_pin_inventory"):
            _leader_factory(tmp_path, monkeypatch, boot)
        return
    if route == "wrong-spaces":
        with pytest.raises(ValueError, match="selected runtime spaces"):
            _leader_factory(tmp_path, monkeypatch, boot)
        return
    if route == "replaced-sidecar":
        with pytest.raises(ValueError, match="sidecar_pin_mismatch"):
            _leader_factory(tmp_path, monkeypatch, boot, after_admission=lambda: (
                path.with_suffix(".launch_decision.json").write_bytes(b"changed after preflight")
            ))
        return
    if route.startswith("replaced-"):
        with pytest.raises(ValueError, match="model_pin_mismatch"):
            _leader_factory(tmp_path, monkeypatch, boot,
                            after_admission=replace if route == "replaced-before-worker" else None)
        return
    env = _leader_factory(tmp_path, monkeypatch, boot, after_admission=receipt.unlink if receipt_mode else None)
    try:
        if receipt_mode:
            assert not receipt.exists()  # Workers receive detached producer facts, not the locator.
        replace()
        if pair:
            path.with_suffix(".launch_decision.json").unlink()
        execution.unlink()
        scenario.unlink()
        env.reset()
        if backend == "batched":
            assert env._batch_predictor is not None
            world = env._shared_execution_group.world_vec
            loaded = env._batch_predictor.model
        else:
            world = env.envs[0].env._exec_runtime.world_vec
            loaded = env.envs[0].env._exec_policy.model
        assert world._compiled_scenario is compiled
        if receipt_mode:
            assert type(loaded) is type(model) and loaded.num_timesteps == 4
        for key, value in model.policy.state_dict().items():
            assert torch.equal(value, loaded.policy.state_dict()[key])
        _, rewards, _, _ = env.step(np.zeros((boot.n_envs, *env.action_space.shape), dtype=np.float32))
        assert np.isfinite(rewards).all()
        assert world.runtime_facade.native_snapshot_facts().step >= 1
    finally:
        env.close()


def test_leader_training_entry_uses_locked_world_without_an_explicit_backend_flag(tmp_path, monkeypatch):
    import sys
    from copy import deepcopy

    import train
    from python.training import vec_env_factory
    from python.training.input_lock import admit_training_input_lock
    from tests.training.test_train_entry_test_only_smoke import SMOKE_TRAIN_CONFIG
    from tests.training.test_training_input_lock import _file_pin, _lock_handoff_config, _training_handoff_inputs

    scenario, _ = _training_handoff_inputs(tmp_path, monkeypatch, "retained-world")
    execution = tmp_path / "execution.json"
    execution.write_text(json.dumps(SMOKE_TRAIN_CONFIG))
    config = deepcopy(SMOKE_TRAIN_CONFIG)
    config.pop("env")
    config.update(agent_layer="leader", runtime={}, leader_env={
        "execution_train_config": str(execution), "decision_interval_steps": 1,
    })
    compiled = _lock_handoff_config(tmp_path, scenario, config, extra_dependencies={
        "leader_execution": {"config_pin": _file_pin(execution)},
    })
    config_path = tmp_path / "leader.json"
    config_path.write_text(json.dumps(config))
    monkeypatch.setattr(sys, "argv", ["train.py", "--train_config", str(config_path), "--scenario", str(scenario),
                                     "--seed", "239", "--run_name", "entry", "--output_base", str(tmp_path)])
    prepare = train.prepare_training_bootstrap
    learn = PPO.learn
    seen = []

    def bootstrap(args):
        value = prepare(args)
        value.log_dir = None
        return value

    def observe(model, *args, **kwargs):
        leader = model.get_env().envs[0].env
        assert leader._exec_runtime.world_vec._compiled_scenario is compiled
        execution.unlink()
        result = learn(model, *args, **kwargs)
        seen.append(model.num_timesteps)
        return result

    monkeypatch.setattr(vec_env_factory, "admit_training_input_lock",
                        lambda value: admit_training_input_lock(value, repo_root=tmp_path))
    monkeypatch.setattr(train, "prepare_training_bootstrap", bootstrap)
    monkeypatch.setattr(PPO, "learn", observe)
    assert train.main() == 0
    assert seen == [2]
    assert load_execution_policy(str(tmp_path / "entry" / "final_model.zip"), algo_name="PPO").num_timesteps == 2


def test_receipt_last_member_failure_restores_previous_model_sidecar_and_receipt(tmp_path, monkeypatch):
    import os
    import train

    torch.set_num_threads(1)
    env, model, path, sidecar, config = _train_pair(tmp_path)
    try:
        name = str(path)
        receipt = receipt_path(name)
        selection = train._save_training_checkpoint(name, model, config, save_kind="best_ema")
        before = tuple(p.read_bytes() for p in (path, sidecar, receipt))
        pin = _pin(receipt).digest
        previous = SB3CheckpointReceipt.read(name, sha256=pin)
        assert previous.save_kind == "best_ema" and previous.selection == selection
        assert previous.source_config_fingerprint == launch_decision_config_fingerprint(config)
        model.learn(4, reset_num_timesteps=False)
        install = os.replace

        def reject_receipt(src, dst):
            if Path(dst) == receipt and Path(src).parent.name == "stage":
                assert _pin(path) != selection.model_pin and _pin(sidecar) != selection.sidecar_pin
                raise OSError("receipt install failed")
            return install(src, dst)

        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", reject_receipt)
            with pytest.raises(OSError, match="receipt install failed"):
                train._save_training_checkpoint(name, model, config, save_kind="final")
        assert tuple(p.read_bytes() for p in (path, sidecar, receipt)) == before
        loaded = load_sb3_policy(name, algo="PPO_AdaptiveKL", device="cpu", expected_config=config, receipt_sha256=pin)
        assert loaded.num_timesteps == 8
        train._save_training_checkpoint(name, model, config, save_kind="final")
        with pytest.raises(ValueError, match="receipt_pin_mismatch"):
            load_sb3_policy(name, algo="auto", device="cpu", expected_config=config, receipt_sha256=pin)
        replacement = load_sb3_policy(name, algo="auto", device="cpu", expected_config=config,
                                      receipt_sha256=_pin(receipt).digest)
        assert replacement.num_timesteps == 12 and loaded.num_timesteps == 8
        observation, _ = env.reset()
        path.unlink()
        sidecar.unlink()
        receipt.unlink()
        for current in (loaded, replacement):
            assert np.isfinite(current.predict(observation, deterministic=True)[0]).all()
    finally:
        env.close()


def test_train_init_from_consumes_receipt_and_rejects_substituted_source(tmp_path, monkeypatch):
    path = tmp_path / "source.zip"
    train, vec, config = _configure_training_entry(tmp_path, monkeypatch, init_from=str(path))
    source = PPO("MlpPolicy", vec, n_steps=4, batch_size=4, n_epochs=1, seed=93, device="cpu")
    source.learn(4)
    train._save_training_checkpoint(str(path), source, config, save_kind="final")
    args = train.build_train_arg_parser().parse_args()
    args.checkpoint_receipt_sha256 = _pin(receipt_path(str(path))).digest
    actual = train.initialize_sb3_policy_parameters
    seen = []

    def initialize(target, *paths, **options):
        assert options["receipt_sha256"] == args.checkpoint_receipt_sha256
        actual(target, *paths, **options)
        assert target.num_timesteps == 0 and not target.policy.optimizer.state
        assert all(torch.equal(value, target.policy.state_dict()[k]) for k, value in source.policy.state_dict().items())
        seen.append(True)

    monkeypatch.setattr(train, "initialize_sb3_policy_parameters", initialize)
    assert train.main() == 0 and seen == [True]
    path.write_bytes((tmp_path / "final_model.zip").read_bytes())
    with pytest.raises(ValueError, match="model_pin_mismatch"):
        load_sb3_policy(str(path), algo="PPO", device="cpu", receipt_sha256=args.checkpoint_receipt_sha256)


def test_independent_receipt_drives_both_single_model_evaluators_on_world_batch(tmp_path, monkeypatch):
    import sys
    import evaluate
    import train
    from python.env_config import resolve_env_settings
    from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv
    from tests.training.test_train_entry_test_only_smoke import SMOKE_SCENARIO, SMOKE_TRAIN_CONFIG
    from tools.eval import policy_execution_eval as execution

    torch.set_num_threads(1)
    scene, config, path = tmp_path / "scene.json", tmp_path / "training.json", tmp_path / "selected.zip"
    scene.write_text(json.dumps(SMOKE_SCENARIO), encoding="utf8")
    config.write_text(json.dumps(SMOKE_TRAIN_CONFIG), encoding="utf8")
    source = WorldBatchVecEnv(scenario_path=str(scene), n_envs=1,
                              **resolve_env_settings(SMOKE_TRAIN_CONFIG, SimpleNamespace()))
    try:
        model = PPO("MultiInputPolicy", source, n_steps=2, batch_size=2, n_epochs=1, device="cpu", seed=35)
        model.learn(2)
        train._save_training_checkpoint(str(path), model, SMOKE_TRAIN_CONFIG, save_kind="final")
    finally:
        source.close()
    pin = _pin(receipt_path(str(path))).digest
    report = tmp_path / "evaluation.json"
    shared = ["--model", str(path), "--scenario", str(scene), "--train_config", str(config), "--episodes", "1"]
    args = execution.parse_args(["--mode", "single", *shared, "--device", "cpu", "--max_steps", "2",
                                 "--checkpoint-receipt-sha256", pin, "--json_out", str(report)])
    assert execution._run_single_eval(args) == 0
    measured = json.loads(report.read_bytes())
    assert measured["checkpoint_receipt_sha256"] == pin and measured["rows"][0]["steps"] > 0
    monkeypatch.setattr(sys, "argv", ["evaluate.py", *shared, "--checkpoint_receipt_sha256", pin])
    assert evaluate.main() == 0
    path.write_bytes(b"substitution at the original path")
    with pytest.raises(ValueError, match="model_pin_mismatch"):
        execution._run_single_eval(args)
    assert evaluate.main() == 1
