"""Shared observation, visual, and action transforms for world-model training and evaluation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    import torch


def downsample_visual(visual: np.ndarray, factor: int) -> np.ndarray:
    if factor <= 1:
        return visual
    h, w, c = visual.shape
    if h % factor != 0 or w % factor != 0:
        raise ValueError(f"visual shape {visual.shape} not divisible by downsample factor {factor}")
    nh, nw = h // factor, w // factor
    return visual.reshape(nh, factor, nw, factor, c).mean(axis=(1, 3))


def flatten_obs(obs: Mapping[str, Any]) -> np.ndarray:
    # Strict realism: only include pilot-observable avionics + mission command.
    # Do NOT include contacts/rwr arrays here until they are implemented as real sensor fusion outputs.
    inst = np.asarray(obs["instruments"], dtype=np.float32).reshape(-1)
    mission = np.asarray(obs["mission"], dtype=np.float32).reshape(-1)
    proprio = np.asarray(obs.get("proprio", []), dtype=np.float32).reshape(-1)
    if proprio.size > 0:
        return np.concatenate([inst, mission, proprio], axis=0).astype(np.float32, copy=False)
    return np.concatenate([inst, mission], axis=0).astype(np.float32, copy=False)


def normalize_action(action: np.ndarray, low: np.ndarray, high: np.ndarray) -> np.ndarray:
    action = np.asarray(action, dtype=np.float32).reshape(-1)
    low = np.asarray(low, dtype=np.float32).reshape(-1)
    high = np.asarray(high, dtype=np.float32).reshape(-1)
    denom = high - low
    denom = np.where(np.abs(denom) < 1e-8, 1.0, denom)
    out = 2.0 * (action - low) / denom - 1.0
    return np.clip(out, -1.0, 1.0).astype(np.float32, copy=False)


def unnormalize_action(action: np.ndarray, low: np.ndarray, high: np.ndarray) -> np.ndarray:
    action = np.asarray(action, dtype=np.float32).reshape(-1)
    low = np.asarray(low, dtype=np.float32).reshape(-1)
    high = np.asarray(high, dtype=np.float32).reshape(-1)
    out = low + 0.5 * (action + 1.0) * (high - low)
    return np.clip(out, low, high).astype(np.float32, copy=False)


def apply_norm_clip(t: torch.Tensor, clip: float | None) -> torch.Tensor:
    if clip is None:
        return t
    import torch

    return torch.clamp(t, -float(clip), float(clip))


__all__ = [
    "apply_norm_clip",
    "downsample_visual",
    "flatten_obs",
    "normalize_action",
    "unnormalize_action",
]
