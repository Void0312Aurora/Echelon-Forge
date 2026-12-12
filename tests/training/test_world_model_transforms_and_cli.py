from __future__ import annotations

import importlib
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from python.world_model.transforms import (
    apply_norm_clip,
    downsample_visual,
    flatten_obs,
    normalize_action,
    unnormalize_action,
)


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_downsample_visual_identity_mean_and_divisibility_error() -> None:
    visual = np.arange(4 * 4 * 2, dtype=np.float32).reshape(4, 4, 2)
    same = downsample_visual(visual, 1)
    assert same is visual

    down = downsample_visual(visual, 2)
    assert down.shape == (2, 2, 2)
    assert down.dtype == np.float32
    expected_00 = visual[0:2, 0:2, :].mean(axis=(0, 1))
    np.testing.assert_allclose(down[0, 0], expected_00)

    with pytest.raises(ValueError, match="not divisible by downsample factor"):
        downsample_visual(visual, 3)


def test_flatten_obs_with_and_without_proprio_excludes_contacts_and_rwr() -> None:
    obs_basic = {
        "instruments": np.array([[1.0, 2.0]], dtype=np.float64),
        "mission": np.array([3.0, 4.0], dtype=np.float32),
        "contacts": np.array([99.0], dtype=np.float32),
        "rwr": np.array([88.0], dtype=np.float32),
    }
    vec_basic = flatten_obs(obs_basic)
    assert vec_basic.dtype == np.float32
    np.testing.assert_array_equal(vec_basic, np.array([1.0, 2.0, 3.0, 4.0], dtype=np.float32))

    obs_with_proprio = dict(obs_basic)
    obs_with_proprio["proprio"] = np.array([5.0, 6.0], dtype=np.float64)
    vec_proprio = flatten_obs(obs_with_proprio)
    assert vec_proprio.dtype == np.float32
    np.testing.assert_array_equal(vec_proprio, np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0], dtype=np.float32))


def test_action_normalization_roundtrip_clipping_and_degenerate_bounds() -> None:
    low = np.array([-1.0, 0.0, 2.0], dtype=np.float32)
    high = np.array([1.0, 10.0, 2.0], dtype=np.float32)
    raw = np.array([0.5, 2.5, 2.0], dtype=np.float32)

    norm = normalize_action(raw, low, high)
    assert norm.dtype == np.float32
    np.testing.assert_allclose(norm, np.array([0.5, -0.5, -1.0], dtype=np.float32))

    restored = unnormalize_action(norm, low, high)
    assert restored.dtype == np.float32
    np.testing.assert_allclose(restored, raw)

    clipped = unnormalize_action(np.array([-5.0, 5.0, 0.0], dtype=np.float32), low, high)
    np.testing.assert_allclose(clipped, np.array([-1.0, 10.0, 2.0], dtype=np.float32))


def test_apply_norm_clip_preserves_none_and_clamps_tensor() -> None:
    torch = pytest.importorskip("torch")
    tensor = torch.tensor([-5.0, -0.5, 0.5, 7.0], dtype=torch.float32)
    assert apply_norm_clip(tensor, None) is tensor
    clipped = apply_norm_clip(tensor, 2.0)
    assert clipped.dtype == torch.float32
    assert torch.equal(clipped, torch.tensor([-2.0, -0.5, 0.5, 2.0], dtype=torch.float32))


def test_world_model_train_and_train_entrypoints_drop_retired_compat_exports() -> None:
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("_world_model_train_impl.bootstrap")

    import train
    import world_model_train

    assert list(train.__all__) == ["main"]
    for retired in (
        "_load_training_dependencies",
        "apply_global_seed",
        "get_policy_kwargs",
        "infer_full_action_safe_defaults",
        "resolve_vec_env_spec",
    ):
        assert not hasattr(train, retired), f"retired export still present on train: {retired}"

    assert list(world_model_train.__all__) == ["main"]
    for retired in (
        "collect_dataset",
        "train_world_model",
        "online_train",
        "rollout_policy",
        "_apply_env_overrides",
        "_apply_norm_clip",
        "_apply_preset",
        "_build_world_model",
        "_downsample_visual",
        "_flatten_obs",
        "_format_metrics",
        "_get_stage_overrides",
        "_load_curriculum",
        "_no_randomization_overrides",
        "_normalize_action",
        "_parse_angle_deg_indices",
        "_resolve_visual_encoder_settings",
        "_select_curriculum_stage",
        "_unnormalize_action",
    ):
        assert not hasattr(world_model_train, retired), (
            f"retired export still present on world_model_train: {retired}"
        )


@pytest.mark.parametrize(
    "argv",
    [
        ["train.py", "--help"],
        ["world_model_train.py", "--help"],
        ["world_model_train.py", "collect", "--help"],
        ["world_model_train.py", "train", "--help"],
        ["world_model_train.py", "online", "--help"],
        ["world_model_train.py", "rollout", "--help"],
    ],
)
def test_maintained_training_clis_expose_help_cleanly(argv: list[str]) -> None:
    result = subprocess.run(
        [sys.executable, *argv],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout.lower()


def test_world_model_rollout_cli_retires_deprecated_deterministic_flag() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "world_model_train.py",
            "rollout",
            "--scenario",
            "scene.json",
            "--checkpoint",
            "ckpt.pt",
            "--deterministic",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "unrecognized arguments: --deterministic" in result.stderr
