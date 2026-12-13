from __future__ import annotations

import builtins
from collections import OrderedDict
import importlib.util
from pathlib import Path
import sys
import types
from typing import Any

import gymnasium as gym
import numpy as np
import pytest


MODULE_PATH = Path(__file__).resolve().parents[2] / "python" / "rl" / "support" / "sb3_vec_env_compat.py"


def _load_compat_module(module_name: str) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(module_name, MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_sb3_compat_uses_real_sb3_symbols_when_available(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel_vec_env = type("SentinelSB3VecEnv", (), {})
    sentinel_dict_to_obs = object()
    sentinel_obs_space_info = object()

    sb3_root = types.ModuleType("stable_baselines3")
    sb3_common = types.ModuleType("stable_baselines3.common")
    sb3_vec_env = types.ModuleType("stable_baselines3.common.vec_env")
    sb3_base = types.ModuleType("stable_baselines3.common.vec_env.base_vec_env")
    sb3_util = types.ModuleType("stable_baselines3.common.vec_env.util")

    sb3_base.VecEnv = sentinel_vec_env
    sb3_base.VecEnvIndices = Any
    sb3_base.VecEnvObs = Any
    sb3_base.VecEnvStepReturn = Any
    sb3_util.dict_to_obs = sentinel_dict_to_obs
    sb3_util.obs_space_info = sentinel_obs_space_info

    for name, mod in (
        ("stable_baselines3", sb3_root),
        ("stable_baselines3.common", sb3_common),
        ("stable_baselines3.common.vec_env", sb3_vec_env),
        ("stable_baselines3.common.vec_env.base_vec_env", sb3_base),
        ("stable_baselines3.common.vec_env.util", sb3_util),
    ):
        monkeypatch.setitem(sys.modules, name, mod)

    loaded = _load_compat_module("_test_sb3_compat_installed")
    assert loaded.VecEnv is sentinel_vec_env
    assert loaded.dict_to_obs is sentinel_dict_to_obs
    assert loaded.obs_space_info is sentinel_obs_space_info
    assert set(loaded.__all__) == {
        "VecEnv",
        "VecEnvIndices",
        "VecEnvObs",
        "VecEnvStepReturn",
        "dict_to_obs",
        "obs_space_info",
    }


def test_sb3_compat_falls_back_when_top_level_sb3_is_uninstalled(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def fake_import(name: str, globals=None, locals=None, fromlist=(), level: int = 0):
        if name == "stable_baselines3" or name.startswith("stable_baselines3."):
            raise ModuleNotFoundError("No module named 'stable_baselines3'", name="stable_baselines3")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    loaded = _load_compat_module("_test_sb3_compat_uninstalled")
    obs_space = gym.spaces.Dict(
        {
            "instruments": gym.spaces.Box(low=-1.0, high=1.0, shape=(4,), dtype=np.float32),
            "mission": gym.spaces.Box(low=-1.0, high=1.0, shape=(2,), dtype=np.float32),
        }
    )
    keys, shapes, dtypes = loaded.obs_space_info(obs_space)
    assert keys == ["instruments", "mission"]
    assert shapes == {"instruments": (4,), "mission": (2,)}
    assert dtypes == {"instruments": np.float32, "mission": np.float32}

    raw_obs = OrderedDict(
        [
            ("instruments", np.zeros((2, 4), dtype=np.float32)),
            ("mission", np.ones((2, 2), dtype=np.float32)),
        ]
    )
    out = loaded.dict_to_obs(obs_space, raw_obs)
    assert isinstance(out, dict)
    assert np.array_equal(out["mission"], np.ones((2, 2), dtype=np.float32))

    act_space = gym.spaces.Box(low=-1.0, high=1.0, shape=(3,), dtype=np.float32)
    env = loaded.VecEnv(2, obs_space, act_space)
    assert env.seed(10) == [10, 11]
    assert env._get_indices(None) == [0, 1]
    assert env._get_indices(1) == [1]


@pytest.mark.parametrize(
    ("raised_error", "expected_type", "expected_match"),
    [
        (
            ModuleNotFoundError("No module named 'torch'", name="torch"),
            ModuleNotFoundError,
            "No module named 'torch'",
        ),
        (
            ModuleNotFoundError(
                "No module named 'stable_baselines3.common.vec_env.base_vec_env'",
                name="stable_baselines3.common.vec_env.base_vec_env",
            ),
            ModuleNotFoundError,
            "base_vec_env",
        ),
        (
            ImportError("cannot import name 'VecEnv' from 'stable_baselines3.common.vec_env.base_vec_env'"),
            ImportError,
            "cannot import name 'VecEnv'",
        ),
        (
            RuntimeError("corrupt binary dependency during SB3 import"),
            RuntimeError,
            "corrupt binary dependency",
        ),
    ],
)
def test_sb3_compat_propagates_broken_or_incompatible_sb3_install(
    monkeypatch: pytest.MonkeyPatch,
    raised_error: BaseException,
    expected_type: type[BaseException],
    expected_match: str,
) -> None:
    real_import = builtins.__import__

    def fake_import(name: str, globals=None, locals=None, fromlist=(), level: int = 0):
        if name == "stable_baselines3" or name.startswith("stable_baselines3."):
            raise raised_error
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    with pytest.raises(expected_type, match=expected_match):
        _load_compat_module("_test_sb3_compat_broken")


def test_sb3_compat_real_import_matches_installed_environment() -> None:
    import python.rl.support.sb3_vec_env_compat as compat

    try:
        from stable_baselines3.common.vec_env.base_vec_env import VecEnv as real_vec_env
    except ModuleNotFoundError as exc:
        assert exc.name == "stable_baselines3"
        assert compat.VecEnv.__module__ == "python.rl.support.sb3_vec_env_compat"
    else:
        assert compat.VecEnv is real_vec_env
