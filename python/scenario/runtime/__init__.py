from __future__ import annotations

import importlib
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "apply_world_layouts_to_setup_target": (".batch_apply", "apply_world_layouts_to_setup_target"),
    "load_compiled_scenario_for_setup_target": (".batch_apply", "load_compiled_scenario_for_setup_target"),
    "apply_runtime_world_yaw_inplace": (".geometry", "apply_runtime_world_yaw_inplace"),
    "apply_world_yaw_inplace": (".geometry", "apply_world_yaw_inplace"),
    "rotate_xy_clockwise": (".geometry", "rotate_xy_clockwise"),
    "apply_selected_compiled_world": (".kernel_apply", "apply_selected_compiled_world"),
    "apply_world_layout_to_kernel": (".kernel_apply", "apply_world_layout_to_kernel"),
    "build_compiled_world_layout": (".kernel_apply", "build_compiled_world_layout"),
    "prepare_scenario_world_layout": (".kernel_apply", "prepare_scenario_world_layout"),
    "AppliedScenarioRosterMember": (".models", "AppliedScenarioRosterMember"),
    "AppliedScenarioWorld": (".models", "AppliedScenarioWorld"),
    "BatchWorldApplyBuffer": (".models", "BatchWorldApplyBuffer"),
    "PreparedScenarioWorldContext": (".models", "PreparedScenarioWorldContext"),
    "ScenarioRosterMemberLayout": (".models", "ScenarioRosterMemberLayout"),
    "ScenarioSpawnLayout": (".models", "ScenarioSpawnLayout"),
    "ScenarioWorldLayout": (".models", "ScenarioWorldLayout"),
    "ScenarioZoneLayout": (".models", "ScenarioZoneLayout"),
    "active_roster_world_entity_refs": (".roster", "active_roster_world_entity_refs"),
    "find_active_roster_member": (".roster", "find_active_roster_member"),
    "resolve_active_controllable_roster": (".roster", "resolve_active_controllable_roster"),
    "RedScriptedAgent": (".red_scripted_agent", "RedScriptedAgent"),
    "apply_runtime_world_layout_request_maintained": (".world_setup", "apply_runtime_world_layout_request_maintained"),
    "apply_world_setup_payload_maintained": (".world_setup", "apply_world_setup_payload_maintained"),
    "apply_world_setup_request_maintained": (".world_setup", "apply_world_setup_request_maintained"),
    "build_batch_world_setup_request": (".world_setup", "build_batch_world_setup_request"),
    "build_runtime_world_layout_request": (".world_setup", "build_runtime_world_layout_request"),
    "extract_batch_world_setup_entity_ids": (".world_setup", "extract_batch_world_setup_entity_ids"),
    "extract_runtime_world_layout_entity_ids": (".world_setup", "extract_runtime_world_layout_entity_ids"),
    "normalize_world_setup_terrain_assignments": (".world_setup", "normalize_world_setup_terrain_assignments"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    module = importlib.import_module(module_name, __name__)
    value = getattr(module, attr_name)
    globals()[name] = value
    return value
