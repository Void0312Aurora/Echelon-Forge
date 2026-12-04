"""Shared read-only accessors for scenario mission configuration."""

from __future__ import annotations

from typing import Any


def scenario_task_order_cfg(loader: Any) -> dict[str, Any] | None:
    scenario_data = getattr(loader, "scenario_data", {}) or {}
    if not isinstance(scenario_data, dict):
        return None
    value = scenario_data.get("task_order")
    return value if isinstance(value, dict) else None


def scenario_mission_cfg(loader: Any) -> dict[str, Any] | None:
    scenario_data = getattr(loader, "scenario_data", {}) or {}
    if not isinstance(scenario_data, dict):
        return None
    value = scenario_data.get("mission_command")
    return value if isinstance(value, dict) else None


def post_transition_cfg(loader: Any) -> dict[str, Any] | None:
    value = getattr(loader, "post_waypoint_transition", None)
    if isinstance(value, dict) and value:
        return value
    mission = scenario_mission_cfg(loader)
    value = mission.get("post_waypoint_transition") if mission else None
    return value if isinstance(value, dict) and value else None
