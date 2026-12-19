from __future__ import annotations

import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
CMAKE_LISTS = REPO_ROOT / "CMakeLists.txt"
BINDINGS_DIR = REPO_ROOT / "src" / "interfaces" / "python"
DEFAULT_EFFECTS_MODEL = REPO_ROOT / "src/models/weapons/default_effects_model.cpp"
DEFAULT_EFFECTS_LEGACY_DETAIL = REPO_ROOT / "src/models/weapons/detail/default_effects_legacy_detail.h"
DEFAULT_EFFECTS_AIR_DOMAIN = REPO_ROOT / "src/models/domains/air/default_effects_air_domain.h"
DEFAULT_EFFECTS_DOMAIN_ROUTING_DETAIL = REPO_ROOT / "src/models/weapons/detail/default_effects_domain_routing_detail.h"

BINDINGS_DIAGNOSTICS_ALLOWLIST = {
  "get_sensor_debug_view",
  "get_track_debug_view",
  "get_tentative_track_debug_view",
  "get_flight_dynamics_debug_view",
  "debug_get_naval_weapon_counts",
  "debug_get_naval_weapon_provenance_state",
  "debug_set_naval_weapon_mount_state",
  "debug_set_naval_weapon_mount_envelope",
  "debug_get_naval_stores",
  "debug_get_logistics_node",
  "debug_get_resupply_state",
  "debug_get_data_link_state",
  "debug_get_ground_contact_state",
  "debug_get_last_scan_time",
  "debug_get_contact_count",
  "debug_get_countermeasure_state",
  "debug_get_mass_state",
  "debug_get_pending_movement_command",
  "debug_get_pending_action_command",
  "debug_get_pending_mission_command_queue",
  "debug_get_embarked_helo",
  "debug_get_missile_runtime_state",
  "debug_get_aircraft_damage_state",
  "debug_get_aircraft_vulnerability_evidence_state",
  "debug_get_aircraft_vulnerability_authority_state",
  "debug_set_unit_truth_state",
  "debug_set_contact_list_preserve_timestamps",
  "set_contact_list",
  "set_missile_guidance_mechanism_profile",
  "set_missile_tuning",
  "get_missile_tuning",
  "debug_apply_proximity_hit",
  "debug_apply_local_proximity_hit",
  "debug_apply_profiled_local_proximity_hit",
  "debug_apply_profiled_local_proximity_hit_with_velocity",
  "debug_apply_profiled_local_proximity_hit_with_velocity_and_attitude",
}

BINDINGS_LEGACY_ALLOWLIST = {
  "debug_set_legacy_movement_command",
  "debug_get_legacy_movement_command",
}

# Ground native-probe surface (`bind_simulation_kernel_diagnostics_ground_native_probe_surface`).
# `native_probe_only` tooling for the bounded single-soldier Ground slice. It is
# deliberately not maintained API: a reviewed Ground owner package must replace it
# with a facade/contract before any of these names is promoted.
BINDINGS_GROUND_NATIVE_PROBE_ALLOWLIST = {
  "load_eastern_plain_terrain_fixture",
  "load_eastern_plain_field_overlay",
  "get_ground_terrain_observation",
  "get_ground_slope_deg",
  "get_ground_movement_effect_observation",
  "get_ground_field_semantic_observation",
  "get_ground_transition_observation",
  "get_ground_transition_movement_observation",
  "fire_ground_weapon",
  "fire_ground_weapon_from_mission_command",
  "get_ground_weapon_state",
  "has_ground_infantry_endurance",
  "get_ground_infantry_endurance_state",
  "get_ground_infantry_work_sample",
}


def _text(path: Path) -> str:
  return path.read_text(encoding="utf-8")


def _python_binding_sources() -> list[str]:
  """File names of EF_PYTHON_BINDING_SOURCES in CMake registration order."""
  lines = _text(CMAKE_LISTS).splitlines()
  start = next(
    index for index, line in enumerate(lines)
    if line.strip().startswith("set(EF_PYTHON_BINDING_SOURCES")
  )
  names: list[str] = []
  for line in lines[start + 1:]:
    stripped = line.strip()
    if stripped == ")":
      break
    match = re.fullmatch(r"src/interfaces/python/(\S+\.cpp)", stripped)
    if match:
      names.append(match.group(1))
  return names


def bindings_core_text() -> str:
  """Join the core binding slices and their shared helper header."""
  parts = [_text(BINDINGS_DIR / "bindings_core_detail.h")]
  parts.extend(
    _text(BINDINGS_DIR / name)
    for name in _python_binding_sources()
    if name == "bindings_core.cpp" or name.startswith("bindings_core_")
  )
  return "\n".join(parts)


def _diagnostics_introspection_text(text: str) -> str:
  """Join the diagnostics introspection sub-surfaces for quarantine checks."""
  return "".join(
    _extract_function_block(
      text, f"void bind_simulation_kernel_diagnostics_{part}("
    )
    for part in (
      "hit_and_view_surface",
      "platform_state_surface",
      "missile_runtime_surface",
    )
  )


def _simulation_kernel_binding_names() -> list[str]:
  text = bindings_core_text()
  start = text.index('nb::class_<SimulationKernel> simulation_kernel(m, "SimulationKernel");')
  names = re.findall(r'\.def\s*\(\s*"([^"]+)"', text[start:])
  return list(dict.fromkeys(names))


def _extract_function_block(text: str, signature: str) -> str:
  start = text.rindex(signature)
  brace_start = text.index("{", start)
  depth = 0
  for idx in range(brace_start, len(text)):
    char = text[idx]
    if char == "{":
      depth += 1
    elif char == "}":
      depth -= 1
      if depth == 0:
        return text[start:idx + 1]
  raise AssertionError("could not extract braced block")


__all__ = tuple(name for name in globals() if not name.startswith("__"))
