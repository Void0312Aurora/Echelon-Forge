from __future__ import annotations

import copy
from typing import Any

from .common import _SCALAR_TYPES


def _clone_scenario_value(value: Any) -> Any:
    value_type = type(value)
    if value_type in _SCALAR_TYPES:
        return value
    if value_type is dict:
        return {key: _clone_scenario_value(item) for key, item in value.items()}
    if value_type is list:
        return [_clone_scenario_value(item) for item in value]
    if value_type is tuple:
        return tuple(_clone_scenario_value(item) for item in value)

    if isinstance(value, dict):
        return {key: _clone_scenario_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clone_scenario_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_clone_scenario_value(item) for item in value)
    return copy.deepcopy(value)


def _clone_runtime_environment_context(env_cfg: Any) -> Any:
    if not isinstance(env_cfg, dict):
        return _clone_scenario_value(env_cfg)
    cloned: dict[str, Any] = {}
    if "max_steps" in env_cfg:
        cloned["max_steps"] = _clone_scenario_value(env_cfg.get("max_steps"))
    if "time_step" in env_cfg:
        cloned["time_step"] = _clone_scenario_value(env_cfg.get("time_step"))
    return cloned


def _extract_runtime_agent_spawn_context(entities_cfg: Any) -> dict[str, Any] | None:
    if not isinstance(entities_cfg, list) or not entities_cfg:
        return None

    spawn = None
    for ent_cfg in entities_cfg:
        if isinstance(ent_cfg, dict) and bool(ent_cfg.get("is_agent", False)):
            spawn = ent_cfg
            break
    if spawn is None:
        spawn = entities_cfg[0] if isinstance(entities_cfg[0], dict) else None
    if not isinstance(spawn, dict):
        return None

    context: dict[str, Any] = {
        "name": str(spawn.get("name", "")),
        "is_agent": bool(spawn.get("is_agent", False)),
    }
    if "heading" in spawn:
        try:
            context["heading"] = float(spawn.get("heading", 0.0))
        except Exception:
            pass
    if "pos" in spawn:
        pos = _clone_scenario_value(spawn["pos"])
        context["pos"] = list(pos) if isinstance(pos, tuple) else pos
    return context


def _clone_runtime_scenario_data(merged_scenario_data: dict[str, Any]) -> dict[str, Any]:
    # Runtime edits include nested catalog, provenance and task fields.
    # Only scalar leaves can be shared between instances.
    runtime_data = _clone_scenario_value(merged_scenario_data)
    entities = runtime_data.get("entities")
    if isinstance(entities, list):
        for entity in entities:
            if isinstance(entity, dict):
                for field in ("pos", "vel"):
                    if isinstance(entity.get(field), tuple):
                        entity[field] = list(entity[field])
    return runtime_data


def _clone_runtime_context_scenario_data(merged_scenario_data: dict[str, Any]) -> dict[str, Any]:
    runtime_data: dict[str, Any] = {}
    if "environment" in merged_scenario_data:
        runtime_data["environment"] = _clone_runtime_environment_context(merged_scenario_data.get("environment"))
    for key in (
        "mission_command", "task_order", "cooperative_roster", "active_controllable_roster", "meta",
        "domain_profile", "composition_domains", "pipeline_phase_policy", "composition", "rewards", "objectives",
    ):
        if key in merged_scenario_data:
            runtime_data[key] = _clone_scenario_value(merged_scenario_data[key])
    entities_cfg = merged_scenario_data.get("entities", [])
    if isinstance(entities_cfg, list):
        runtime_entities: list[dict[str, Any]] = []
        for ent_cfg in entities_cfg:
            if not isinstance(ent_cfg, dict):
                continue
            scripted_cfg = ent_cfg.get("scripted_agent", None)
            if not isinstance(scripted_cfg, dict):
                continue
            runtime_ent = {
                "name": str(ent_cfg.get("name", "")),
                "is_agent": bool(ent_cfg.get("is_agent", False)),
                "scripted_agent": _clone_scenario_value(scripted_cfg),
            }
            runtime_entities.append(runtime_ent)
        if runtime_entities:
            runtime_data["entities"] = runtime_entities

    agent_spawn = _extract_runtime_agent_spawn_context(merged_scenario_data.get("entities"))
    if agent_spawn is not None:
        runtime_data["_runtime_agent_spawn"] = agent_spawn
    return runtime_data


__all__ = [
    "_clone_scenario_value",
    "_clone_runtime_environment_context",
    "_extract_runtime_agent_spawn_context",
    "_clone_runtime_scenario_data",
    "_clone_runtime_context_scenario_data",
]
