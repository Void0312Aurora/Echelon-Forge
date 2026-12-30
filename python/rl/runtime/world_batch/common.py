from __future__ import annotations

from typing import Any, NamedTuple
import json
import math
import os

import numpy as np

from python.rl.tasking.bridge import resolve_tasking_profile, tasking_profile_for_loader
from python.scenario.compiler import CompiledScenario, ScenarioCompiler


def select_batch_scenario(scenario_path: str, admitted: CompiledScenario | None) -> CompiledScenario:
    """Select once, or validate a training handoff without re-entering the path cache."""
    if admitted is None:
        return ScenarioCompiler.compile_path(scenario_path)
    if not isinstance(admitted, CompiledScenario):
        raise TypeError("compiled_scenario must be a CompiledScenario")
    if os.path.realpath(admitted.source_path) != os.path.realpath(scenario_path):
        raise ValueError("compiled_scenario source does not match scenario_path")
    if not admitted.is_fresh(require_exact_resources=True):
        raise ValueError("admitted compiled_scenario is stale before runtime construction")
    return admitted


def bind_batch_scenario_resources(adapter, compiled: CompiledScenario, database_path, default_database: str) -> None:
    """Respect explicit catalog selection, independently of terrain admission."""
    if compiled.unit_catalog is not None:
        if database_path is not None:
            raise ValueError("WorldBatch compiled unit catalog conflicts with explicit database_path")
    elif not adapter.load_database(default_database):
        raise RuntimeError(f"failed to load database into RuntimeFacade: {default_database}")
    if compiled.unit_catalog is not None or compiled.terrain_resource is not None:
        adapter.bind_compiled_resources(compiled)


class InitialAgentConditions(NamedTuple):
    """First authored agent, before per-episode randomization; not live World state."""

    command_code: int
    altitude_m: float
    speed_mps: float

    @classmethod
    def from_scenario(cls, scenario: CompiledScenario) -> InitialAgentConditions:
        metadata = scenario.runtime_metadata
        agent = next((row for row in metadata.layout_template.spawns if row.is_agent), None)
        return cls(
            metadata.mission_command_template.get("command_code", 0),
            agent.z if agent is not None else 0.0,
            math.hypot(agent.vx, agent.vy, agent.vz) if agent is not None else 0.0,
        )


def copy_obs(obs: Any) -> Any:
    if isinstance(obs, dict):
        return {key: copy_obs(value) for key, value in obs.items()}
    if isinstance(obs, tuple):
        return tuple(copy_obs(value) for value in obs)
    return np.array(obs, copy=True)


def copy_obs_batch_item(obs_batch: dict[str, Any], env_idx: int) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    for key, value in obs_batch.items():
        out[key] = np.array(value[int(env_idx)], copy=True)
    return out


def parse_reward_terms_json(raw: Any) -> dict[str, float] | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        data = json.loads(raw)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    out: dict[str, float] = {}
    for key, value in data.items():
        try:
            out[str(key)] = float(value)
        except Exception:
            continue
    return out if out else None


def step_info_products_to_info_fields(step_info: Any, *, loader: Any | None = None) -> dict[str, float]:
    if loader is not None and tasking_profile_for_loader(loader) is resolve_tasking_profile("naval"):
        return {}
    fields: dict[str, float] = {}
    try:
        fields["on_runway"] = float(bool(getattr(step_info, "on_runway", True)))
        fields["gear_collapsed"] = float(bool(getattr(step_info, "gear_collapsed", False)))
        fields["gear_stress"] = float(getattr(step_info, "gear_stress", 0.0))
        fields["on_ground"] = float(bool(getattr(step_info, "on_ground", False)))
        if bool(getattr(step_info, "has_runway_frame", False)):
            fields["on_runway_geom"] = float(bool(getattr(step_info, "on_runway_geom", False)))
            fields["runway_cross_m"] = float(getattr(step_info, "runway_cross_m", 0.0))
            fields["runway_along_m"] = float(getattr(step_info, "runway_along_m", 0.0))
    except Exception:
        return {}
    return fields


def observation_timing_snapshot(timing: Any) -> dict[str, float]:
    if not isinstance(timing, dict):
        return {}
    return {
        f"obs_{str(key)}": float(value)
        for key, value in timing.items()
        if isinstance(value, (int, float))
    }


__all__ = [
    "InitialAgentConditions",
    "bind_batch_scenario_resources",
    "copy_obs",
    "copy_obs_batch_item",
    "observation_timing_snapshot",
    "parse_reward_terms_json",
    "select_batch_scenario",
    "step_info_products_to_info_fields",
]
