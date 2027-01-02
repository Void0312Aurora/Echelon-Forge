from __future__ import annotations

import io
import json
import unittest
from types import SimpleNamespace

import numpy as np
import pytest

from python.training.cooperative_policy_dispatch import (
    CooperativePolicyDispatchError,
    CooperativeRouteLayout,
    CooperativeRoutePolicyDispatcher,
    resolve_cooperative_policy_loads,
    resolve_cooperative_policy_models,
)


class _FakeEnv:
    def __init__(self, routes):
        self.routes = routes
        self.step_calls = 0
        self.last_actions = None

    def slot_indices_by_policy_route(self):
        return self.routes

    def step(self, actions):
        self.step_calls += 1
        self.last_actions = np.asarray(actions)
        return "obs", np.zeros(self.last_actions.shape[0]), np.zeros(self.last_actions.shape[0], dtype=bool), [{}]


class _FakeModel:
    def __init__(self, value: float):
        self.value = float(value)
        self.calls = []

    def predict(self, obs, deterministic=True):
        array = np.asarray(next(iter(obs.values()))) if isinstance(obs, dict) else np.asarray(obs)
        self.calls.append((array.copy(), bool(deterministic)))
        return np.full((array.shape[0], 2), self.value, dtype=np.float32), None


class CooperativePolicyDispatchTests(unittest.TestCase):
    def test_route_actions_are_scattered_and_world_steps_once(self):
        env = _FakeEnv({"leader": [0], "execution": [1, 2]})
        layout = CooperativeRouteLayout.from_env(env)
        leader = _FakeModel(1.0)
        execution = _FakeModel(2.0)
        dispatcher = CooperativeRoutePolicyDispatcher(
            {"leader": leader, "execution": execution}, layout
        )
        observation = {"state": np.zeros((3, 4), dtype=np.float32)}
        result = dispatcher.step(env, observation)

        self.assertEqual(env.step_calls, 1)
        np.testing.assert_array_equal(
            env.last_actions,
            np.asarray([[1.0, 1.0], [2.0, 2.0], [2.0, 2.0]], dtype=np.float32),
        )
        self.assertEqual(len(leader.calls), 1)
        self.assertEqual(leader.calls[0][0].shape, (1, 4))
        self.assertEqual(len(execution.calls), 1)
        self.assertEqual(execution.calls[0][0].shape, (2, 4))
        self.assertEqual(result[0], "obs")

    def test_route_layout_rejects_overlap_and_missing_slot(self):
        with self.assertRaises(CooperativePolicyDispatchError):
            CooperativeRouteLayout.from_env(_FakeEnv({"a": [0, 1], "b": [1]}))
        with self.assertRaises(CooperativePolicyDispatchError):
            CooperativeRouteLayout.from_env(_FakeEnv({"a": [0], "b": [2]}))

    def test_dispatch_rejects_missing_route_and_bad_action_shape(self):
        env = _FakeEnv({"leader": [0], "execution": [1]})
        layout = CooperativeRouteLayout.from_env(env)
        with self.assertRaises(CooperativePolicyDispatchError):
            CooperativeRoutePolicyDispatcher({"leader": _FakeModel(1.0)}, layout)

        class BadModel:
            def predict(self, obs, deterministic=True):
                return np.zeros((99, 2), dtype=np.float32), None

        dispatcher = CooperativeRoutePolicyDispatcher(
            {"leader": BadModel(), "execution": _FakeModel(2.0)}, layout
        )
        with self.assertRaises(CooperativePolicyDispatchError):
            dispatcher.predict(np.zeros((2, 4), dtype=np.float32))

    def test_policy_model_config_accepts_mapping_and_list(self):
        self.assertEqual(
            resolve_cooperative_policy_models(
                {"cooperative_execution": {"policy_models": {"leader": "a.zip"}}}
            ),
            {"leader": "a.zip"},
        )
        self.assertEqual(
            resolve_cooperative_policy_models(
                {
                    "cooperative_execution": {
                        "policy_models": [
                            {"route": "leader", "model_path": "a.zip"},
                            {"route": "execution", "model_path": "b.zip"},
                        ]
                    }
                }
            ),
            {"leader": "a.zip", "execution": "b.zip"},
        )
        with self.assertRaises(CooperativePolicyDispatchError):
            resolve_cooperative_policy_models(
                {"cooperative_execution": {"policy_models": [{"route": "leader"}]}}
            )


if __name__ == "__main__":
    unittest.main()


class _EntryEnv(_FakeEnv):
    def __init__(self):
        super().__init__({"leader": [0], "execution": [1, 2]})
        self._slots = [SimpleNamespace(control_slot=None, max_steps=1) for _ in range(3)]
        self.closed = False

    def seed(self, seed):
        self.last_seed = seed

    def reset(self):
        return {"state": np.zeros((3, 4), dtype=np.float32)}

    def step(self, actions):
        super().step(actions)
        return self.reset(), np.zeros(3), np.ones(3, dtype=bool), [{} for _ in range(3)]

    def slot_control_slots(self):
        return [None] * 3

    def close(self):
        self.closed = True


def test_train_test_only_accepts_route_models_without_shared_checkpoint(tmp_path, monkeypatch):
    import train

    config = {
        "cooperative_execution": {
            "policy_models": {"leader": "leader.zip", "execution": "execution.zip"}
        }
    }
    bootstrap = SimpleNamespace(
        train_config=config,
        agent_layer="cooperative_execution",
        env_settings={},
        scenario_path="scene.json",
        train_cfg_path=str(tmp_path / "config.json"),
        exp_dir=str(tmp_path),
        run_name="routes",
        ckpt_dir=str(tmp_path),
        log_dir=str(tmp_path),
        training_seed=1,
        n_envs=1,
    )
    args = SimpleNamespace(test_only=True, resume_path=None)
    env = _EntryEnv()
    loaded_paths = []

    def load(path, **kwargs):
        loaded_paths.append(path)
        return _FakeModel(1.0 if path.endswith("leader.zip") else 2.0)

    monkeypatch.setattr(train, "build_train_arg_parser", lambda: SimpleNamespace(parse_args=lambda: args))
    monkeypatch.setattr(train, "prepare_training_bootstrap", lambda _args: bootstrap)
    monkeypatch.setattr(train, "print_training_bootstrap_summary", lambda _bootstrap: None)
    monkeypatch.setattr(train, "warn_execution_visual_rollout_memory", lambda _bootstrap: None)
    monkeypatch.setattr(train, "load_training_dependencies", lambda: SimpleNamespace(PPO=object()))
    monkeypatch.setattr(train, "build_cooperative_world_batch_vec_env", lambda _bootstrap: env)
    monkeypatch.setattr(train, "apply_initial_curriculum_stage", lambda *args, **kwargs: None)
    monkeypatch.setattr(train, "load_sb3_policy", load)

    assert train.main() == 0
    assert loaded_paths == [str(tmp_path / "leader.zip"), str(tmp_path / "execution.zip")]
    assert env.step_calls == 1000
    np.testing.assert_array_equal(env.last_actions[:, 0], [1.0, 2.0, 2.0])


def test_cooperative_eval_keeps_shared_model_and_supports_route_only_config(tmp_path, monkeypatch):
    from tools.eval import policy_execution_eval as evaluation

    monkeypatch.setattr(evaluation, "make_env_settings", lambda *args, **kwargs: {})
    monkeypatch.setattr(evaluation, "_apply_curriculum_stage", lambda *args: {"stage_index": None})
    monkeypatch.setattr(evaluation, "_cooperative_action_wrapper_kwargs", lambda _config: None)
    monkeypatch.setattr(evaluation, "write_json_output", lambda *args: None)
    for route_models in ({}, {"leader": "leader.zip", "execution": "execution.zip"}):
        env = _EntryEnv()
        config = {"cooperative_execution": {"policy_models": route_models}} if route_models else {}
        (tmp_path / "config.json").write_text(json.dumps(config), encoding="utf-8")
        monkeypatch.setattr(evaluation, "create_cooperative_backend", lambda **kwargs: env)
        monkeypatch.setattr(
            evaluation, "load_sb3_policy",
            lambda path, **kwargs: _FakeModel(1.0 if path.endswith("leader.zip") else 2.0),
        )
        argv = ["--mode", "cooperative", "--scenario", "scene.json", "--train_config",
                str(tmp_path / "config.json"), "--episodes", "1"]
        if not route_models:
            argv += ["--model", "shared.zip"]
        assert evaluation._run_cooperative_eval(evaluation.parse_args(argv)) == 0
        assert env.step_calls == 1
        assert env.closed
        np.testing.assert_array_equal(
            env.last_actions[:, 0], [1.0, 2.0, 2.0] if route_models else [2.0, 2.0, 2.0]
        )


@pytest.mark.parametrize("models", [
    None, [{"model_path": "a.zip"}], [{"route": None, "path": "a.zip"}],
    [{"route": 1, "path": "a.zip"}], {"leader": {"path": None}},
    {"leader": {"path": "a.zip", "model_path": "b.zip"}},
    {"leader": {"route": "other", "path": "a.zip"}},
    {"leader": {"path": "a.zip", "model_pinn": {}}},
    {"leader": {"path": "a.zip", "model_pin": {"profile": "wrong", "digest": "0" * 64}}},
    {"leader": {"path": "a.zip", "sidecar_pin": {"profile": "raw-file-sha256.v1", "digest": "0" * 64}}},
])
def test_route_declaration_never_coerces_or_discards_a_selection(models):
    config = {"cooperative_execution": {"policy_models": models}}
    with pytest.raises(CooperativePolicyDispatchError):
        resolve_cooperative_policy_loads(config)
    with pytest.raises(CooperativePolicyDispatchError):
        resolve_cooperative_policy_models(config)


def test_list_routes_keep_independent_pins_and_detach_the_expected_config(tmp_path):
    pin = {"profile": "raw-file-sha256.v1", "digest": "a" * 64}
    producer = {"hyperparameters": {"policy_kwargs": {"hybrid_action_spec": "air_combat_hybrid_v1"}}}
    items = [
        {"route": "leader", "path": "leader", "model_pin": pin},
        {"route": "execution", "model_path": "pair.zip", "expected_config": producer,
         "model_pin": dict(pin, digest="b" * 64), "sidecar_pin": dict(pin, digest="c" * 64)},
    ]
    config = {"cooperative_execution": {"policy_models": items}}
    loads = resolve_cooperative_policy_loads(config, train_config_path=str(tmp_path / "run.json"))
    with pytest.raises(CooperativePolicyDispatchError, match="resolve_cooperative_policy_loads"):
        resolve_cooperative_policy_models(config)
    pin.clear()
    producer["hyperparameters"].clear()
    assert loads["leader"].model_path == str(tmp_path / "leader.zip")
    assert loads["leader"].resource_selection.model_pin.digest == "a" * 64
    assert loads["leader"].resource_selection.sidecar_pin is None
    assert loads["execution"].resource_selection.model_pin.digest == "b" * 64
    assert loads["execution"].resource_selection.sidecar_pin.digest == "c" * 64
    assert loads["execution"].expected_config["hyperparameters"]["policy_kwargs"]


def test_routes_never_silently_skip_an_explicit_empty_expected_config():
    model = {"path": "model.zip", "expected_config": {}}
    with pytest.raises(CooperativePolicyDispatchError, match="expected_config"):
        resolve_cooperative_policy_loads({"cooperative_execution": {"policy_models": {"leader": model}}})


@pytest.mark.parametrize("issue", ["conflict", "ambient", "duplicate", "missing-config"])
def test_eval_preflights_route_identity_and_keeps_the_loaded_locator(tmp_path, monkeypatch, issue):
    from tools.eval import policy_execution_eval as evaluation

    cfg_dir = tmp_path / "selected"
    cfg_dir.mkdir()
    cfg = cfg_dir / "run.json"
    route_paths = {"leader": "leader.zip", "execution": "execution.zip"}
    config = {"cooperative_execution": {"policy_models": route_paths}}
    if issue == "missing-config":
        config["hyperparameters"] = {"policy_kwargs": {"hybrid_action_spec": "air_combat_hybrid_v1"}}
    text = json.dumps(config)
    if issue == "duplicate":
        text = text.replace('"leader":', '"leader":"other.zip","leader":')
    cfg.write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "leader.zip").write_bytes(b"unselected CWD file")
    env = _EntryEnv()
    calls, reports = [], []

    def load(path, **kwargs):
        calls.append(path)
        # A second path lookup after publication would report a different model.
        (cfg_dir / "leader.zip").write_bytes(b"published after lookup")
        return _FakeModel(1.0)

    monkeypatch.setattr(evaluation, "make_env_settings", lambda *a, **kw: {})
    monkeypatch.setattr(evaluation, "_apply_curriculum_stage", lambda *a: {"stage_index": None})
    monkeypatch.setattr(evaluation, "_cooperative_action_wrapper_kwargs", lambda _: None)
    monkeypatch.setattr(evaluation, "create_cooperative_backend", lambda **kw: env)
    monkeypatch.setattr(evaluation, "write_json_output", lambda path, payload: reports.append(payload))
    monkeypatch.setattr(evaluation, "load_sb3_policy", load)
    argv = ["--mode", "cooperative", "--scenario", "scene.json", "--train_config", str(cfg), "--episodes", "1"]
    if issue == "conflict":
        argv += ["--model", "shared.zip"]
    args = evaluation.parse_args(argv)
    if issue == "ambient":
        assert evaluation._run_cooperative_eval(args) == 0
        assert reports[0]["policy_models"] == dict(zip(route_paths, calls))
        assert calls == [str(cfg_dir / path) for path in route_paths.values()]
        assert env.closed and env.step_calls == 1
    else:
        with pytest.raises(ValueError, match="duplicate|policy_models|expected_config"):
            evaluation._run_cooperative_eval(args)
        assert not calls and env.step_calls == 0


@pytest.mark.parametrize("issue", ["resume", "init", "missing-name"])
def test_route_test_only_releases_experiment_lock_on_selection_failure(tmp_path, monkeypatch, issue):
    import train

    lock = io.StringIO()
    routes = [{"model_path": "a.zip"}] if issue == "missing-name" else {"leader": "a.zip"}
    bootstrap = SimpleNamespace(
        train_config={"cooperative_execution": {"policy_models": routes}},
        agent_layer="cooperative_execution", env_settings={}, scenario_path="scene.json", exp_lock=lock,
        train_cfg_path=str(tmp_path / "config.json"), exp_dir=str(tmp_path), run_name="routes",
        ckpt_dir=str(tmp_path), log_dir=None, training_seed=1, n_envs=1,
    )
    args = SimpleNamespace(test_only=True, resume_path="shared.zip" if issue == "resume" else None,
                           init_from="shared.zip" if issue == "init" else None)
    monkeypatch.setattr(train, "build_train_arg_parser", lambda: SimpleNamespace(parse_args=lambda: args))
    monkeypatch.setattr(train, "prepare_training_bootstrap", lambda _: bootstrap)
    monkeypatch.setattr(train, "print_training_bootstrap_summary", lambda _: None)
    monkeypatch.setattr(train, "warn_execution_visual_rollout_memory", lambda _: None)
    monkeypatch.setattr(train, "load_training_dependencies", lambda: pytest.fail("selection reached construction"))
    with pytest.raises(CooperativePolicyDispatchError):
        train.main()
    assert lock.closed


def test_cooperative_receipts_cannot_be_downgraded_or_mixed_with_raw_selections():
    item = {"model_path": "pilot.zip", "receipt_sha256": "b" * 64}
    config = {"cooperative_execution": {"policy_models": {"pilot": item}}}
    assert resolve_cooperative_policy_loads(config)["pilot"].receipt_sha256 == "b" * 64
    with pytest.raises(CooperativePolicyDispatchError, match="use resolve_cooperative_policy_loads"):
        resolve_cooperative_policy_models(config)
    item["model_pin"] = {"profile": "raw-file-sha256.v1", "digest": "c" * 64}
    with pytest.raises(CooperativePolicyDispatchError, match="conflicting"):
        resolve_cooperative_policy_loads(config)
    del item["model_pin"]
    for invalid in (None, "", True, "B" * 64):
        item["receipt_sha256"] = invalid
        with pytest.raises(CooperativePolicyDispatchError, match="invalid receipt pin"):
            resolve_cooperative_policy_loads(config)
