"""Physical kill-chain experiments and reusable mechanism/effect reports."""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.content.unit_loadout import station_for
from tools.diagnostics.common import finite_float
import ef_py  # noqa: E402
from tools.diagnostics._air_combat_weapon_employment_process_probe_impl.lethality_abstraction import (  # noqa: E402
  _lethality_chain_decoupling_summary,
  _lethality_chain_stage_abstractions,
)
from tools.diagnostics._air_combat_weapon_employment_process_probe_impl.lethality_chain import (  # noqa: E402
  _lethality_chain_rows,
)
from tools.diagnostics._air_combat_weapon_employment_process_probe_impl.lethality_scalar_ledger import (  # noqa: E402
  SCALAR_LEDGER_SCHEMA_VERSION,
  _effect_summary_scalar_ledger,
  _lethality_chain_scalar_ledger,
  _scalar_coupling_summary,
)

from tools.diagnostics.kill_chain_decoupling_contracts import (
  AGGREGATE_COUPLED_COMPONENT_LOAD_FIELDS,
  DEFAULT_DATABASE_PATH,
  DEFAULT_GUIDANCE_CASES,
  DEFAULT_PROXIMITY_DISTANCES_M,
  DEFAULT_WARHEAD_SPATIAL_PROJECTION,
  FACADE_SCHEMA_VERSION,
  GUIDANCE_MECHANISM_PROFILE_DEFAULTS,
  GUIDANCE_MECHANISM_PROFILE_RANGES,
  GUIDANCE_TUNING_OVERRIDE_FIELDS,
  LOAD_ONLY_COMPONENT_FIELDS,
  RUNTIME_FACADE_SCHEMA_VERSION,
  RUNTIME_PROJECTION_PROFILE_SCHEMA_VERSION,
  SCHEMA_VERSION,
  WARHEAD_SPATIAL_PROJECTION_DEFAULTS,
)

def _finite_or_none(value: Any) -> float | None:
  out = finite_float(value)
  return out if math.isfinite(out) else None

def _apply_guidance_tuning_overrides(
  tuning: Any,
  overrides: dict[str, float | int] | None,
) -> dict[str, float | int]:
  applied: dict[str, float | int] = {}
  for field, raw_value in sorted(dict(overrides or {}).items()):
    if field not in GUIDANCE_TUNING_OVERRIDE_FIELDS:
      raise ValueError(f"unsupported guidance tuning override: {field}")
    if not hasattr(tuning, field):
      raise ValueError(f"runtime MissileTuning lacks field: {field}")
    value: float | int
    if field in {
      "autopilot_order",
      "capture_guidance_mode",
      "pn_los_rate_source",
      "target_kinematics_estimator",
    }:
      value = int(raw_value)
    else:
      value = float(raw_value)
      if not math.isfinite(value):
        raise ValueError(f"guidance tuning override must be finite: {field}")
    setattr(tuning, field, value)
    applied[field] = value
  return applied

def _normalize_guidance_mechanism_profile(
  profile: dict[str, int] | None,
) -> dict[str, int] | None:
  if profile is None:
    return None
  unknown = set(profile) - set(GUIDANCE_MECHANISM_PROFILE_DEFAULTS)
  if unknown:
    raise ValueError(f"unsupported guidance mechanism profile fields: {sorted(unknown)}")
  normalized = dict(GUIDANCE_MECHANISM_PROFILE_DEFAULTS)
  for field, raw_value in profile.items():
    value = int(raw_value)
    if isinstance(raw_value, float) and not raw_value.is_integer():
      raise ValueError(f"guidance mechanism profile field must be an integer: {field}")
    lower, upper = GUIDANCE_MECHANISM_PROFILE_RANGES[field]
    if value < lower or value > upper:
      raise ValueError(
        f"guidance mechanism profile field {field} must be in [{lower}, {upper}]"
      )
    normalized[field] = value
  return normalized

def _guidance_runtime_trace_sample(
  runtime: dict[str, Any],
  *,
  time_s: float,
  truth_distance_m: float,
  transform_heading_deg: float,
  velocity_heading_deg: float,
  missile_position_m: tuple[float, float, float],
  missile_velocity_mps: tuple[float, float, float],
  target_position_m: tuple[float, float, float],
  target_velocity_mps: tuple[float, float, float],
  target_acceleration_mps2: tuple[float, float, float],
) -> dict[str, Any]:
  target_accel = (
    finite_float(runtime.get("target_track_ax_mps2", 0.0), 0.0),
    finite_float(runtime.get("target_track_ay_mps2", 0.0), 0.0),
    finite_float(runtime.get("target_track_az_mps2", 0.0), 0.0),
  )
  commanded = finite_float(runtime.get("commanded_lateral_accel_mps2", 0.0), 0.0)
  max_lateral_g = finite_float(runtime.get("guidance_max_lateral_g", 0.0), 0.0)
  max_lateral_accel = max(0.0, max_lateral_g * 9.80665)
  heading_error_deg = velocity_heading_deg - transform_heading_deg
  while heading_error_deg > 180.0:
    heading_error_deg -= 360.0
  while heading_error_deg < -180.0:
    heading_error_deg += 360.0
  capture = tuple(
    finite_float(runtime.get(f"guidance_capture_accel_{axis}_mps2", 0.0), 0.0)
    for axis in ("x", "y", "z")
  )
  pn = tuple(
    finite_float(runtime.get(f"guidance_pn_accel_{axis}_mps2", 0.0), 0.0)
    for axis in ("x", "y", "z")
  )
  apn = tuple(
    finite_float(runtime.get(f"guidance_apn_accel_{axis}_mps2", 0.0), 0.0)
    for axis in ("x", "y", "z")
  )
  preclamp = tuple(
    finite_float(runtime.get(f"guidance_preclamp_accel_{axis}_mps2", 0.0), 0.0)
    for axis in ("x", "y", "z")
  )
  postclamp = tuple(
    finite_float(runtime.get(f"guidance_postclamp_accel_{axis}_mps2", 0.0), 0.0)
    for axis in ("x", "y", "z")
  )
  component_sum_error = math.sqrt(
    sum(
      (preclamp[index] - capture[index] - pn[index] - apn[index]) ** 2
      for index in range(3)
    )
  )
  estimated_position = tuple(
    finite_float(runtime.get(f"target_track_{axis}_m", 0.0), 0.0)
    for axis in ("x", "y", "z")
  )
  estimated_velocity = tuple(
    finite_float(runtime.get(f"target_track_v{axis}_mps", 0.0), 0.0)
    for axis in ("x", "y", "z")
  )
  position_error = tuple(
    estimated_position[index] - target_position_m[index] for index in range(3)
  )
  velocity_error = tuple(
    estimated_velocity[index] - target_velocity_mps[index] for index in range(3)
  )

  def _los_rate(position: tuple[float, float, float],
                velocity: tuple[float, float, float]) -> tuple[float, float, float]:
    relative_position = tuple(
      position[index] - missile_position_m[index] for index in range(3)
    )
    relative_velocity = tuple(
      velocity[index] - missile_velocity_mps[index] for index in range(3)
    )
    range_sq = sum(value * value for value in relative_position)
    if range_sq <= 1.0e-9:
      return (0.0, 0.0, 0.0)
    return (
      (relative_position[1] * relative_velocity[2]
       - relative_position[2] * relative_velocity[1]) / range_sq,
      (relative_position[2] * relative_velocity[0]
       - relative_position[0] * relative_velocity[2]) / range_sq,
      (relative_position[0] * relative_velocity[1]
       - relative_position[1] * relative_velocity[0]) / range_sq,
    )

  estimated_los_rate = _los_rate(estimated_position, estimated_velocity)
  truth_los_rate = _los_rate(target_position_m, target_velocity_mps)
  los_rate_error = tuple(
    estimated_los_rate[index] - truth_los_rate[index] for index in range(3)
  )
  return {
    "time_s": float(time_s),
    "truth_distance_m": float(truth_distance_m),
    "transform_heading_deg": float(transform_heading_deg),
    "velocity_heading_deg": float(velocity_heading_deg),
    "heading_velocity_error_deg": float(heading_error_deg),
    "filtered_range_m": _finite_or_none(runtime.get("filtered_range_m")),
    "filtered_bearing_deg": _finite_or_none(runtime.get("filtered_bearing_deg")),
    "filtered_elevation_deg": _finite_or_none(runtime.get("filtered_elevation_deg")),
    "filtered_closing_speed_mps": _finite_or_none(
      runtime.get("filtered_closing_speed_mps")
    ),
    "bearing_rate_deg_s": _finite_or_none(runtime.get("bearing_rate_deg_s")),
    "elevation_rate_deg_s": _finite_or_none(runtime.get("elevation_rate_deg_s")),
    "current_speed_mps": _finite_or_none(runtime.get("current_speed_mps")),
    "commanded_lateral_accel_mps2": commanded,
    "achieved_lateral_accel_mps2": finite_float(
      runtime.get("achieved_lateral_accel_mps2", 0.0),
      0.0,
    ),
    "guidance_max_lateral_g": max_lateral_g,
    "command_saturated": bool(
      max_lateral_accel > 0.0 and commanded >= 0.995 * max_lateral_accel
    ),
    "guidance_lead_time_s": _finite_or_none(runtime.get("guidance_lead_time_s")),
    "guidance_lead_blend": _finite_or_none(runtime.get("guidance_lead_blend")),
    "guidance_apn_lateral_accel_mps2": _finite_or_none(
      runtime.get("guidance_apn_lateral_accel_mps2")
    ),
    "target_kinematics_valid": bool(runtime.get("target_kinematics_valid")),
    "target_velocity_valid": bool(runtime.get("target_velocity_valid")),
    "target_acceleration_valid": bool(runtime.get("target_acceleration_valid")),
    "target_acceleration_estimator_sample_count": int(
      runtime.get("target_acceleration_estimator_sample_count", 0) or 0
    ),
    "target_estimator_mode": int(runtime.get("target_kinematics_estimator", 0) or 0),
    "target_measurement_timestamp_s": _finite_or_none(
      runtime.get("target_measurement_timestamp_s")
    ),
    "target_measurement_age_s": _finite_or_none(runtime.get("target_measurement_age_s")),
    "target_measurement_fresh": bool(runtime.get("target_measurement_fresh")),
    "target_measurement_rejected_nonmonotonic": bool(
      runtime.get("target_measurement_rejected_nonmonotonic")
    ),
    "target_duplicate_measurement_count": int(
      runtime.get("target_duplicate_measurement_count", 0) or 0
    ),
    "target_estimator_update_dt_s": _finite_or_none(
      runtime.get("target_estimator_update_dt_s")
    ),
    "target_estimator_sample_count": int(
      runtime.get("target_estimator_sample_count", 0) or 0
    ),
    "target_measurement_xyz_m": [
      _finite_or_none(runtime.get(f"target_measurement_{axis}_m"))
      for axis in ("x", "y", "z")
    ],
    "target_prediction_xyz_m": [
      _finite_or_none(runtime.get(f"target_prediction_{axis}_m"))
      for axis in ("x", "y", "z")
    ],
    "target_residual_xyz_m": [
      finite_float(runtime.get(f"target_residual_{axis}_m", 0.0), 0.0)
      for axis in ("x", "y", "z")
    ],
    "target_residual_norm_m": _finite_or_none(runtime.get("target_residual_norm_m")),
    "target_track_position_xyz_m": list(estimated_position),
    "target_track_velocity_xyz_mps": list(estimated_velocity),
    "target_truth_position_xyz_m": list(target_position_m),
    "target_truth_velocity_xyz_mps": list(target_velocity_mps),
    "target_position_error_xyz_m": list(position_error),
    "target_position_error_m": math.sqrt(sum(value * value for value in position_error)),
    "target_velocity_error_xyz_mps": list(velocity_error),
    "target_velocity_error_mps": math.sqrt(sum(value * value for value in velocity_error)),
    "target_estimated_los_rate_xyz_rad_s": list(estimated_los_rate),
    "target_truth_los_rate_xyz_rad_s": list(truth_los_rate),
    "target_los_rate_error_xyz_rad_s": list(los_rate_error),
    "target_los_rate_error_rad_s": math.sqrt(sum(value * value for value in los_rate_error)),
    "target_track_accel_mps2": math.sqrt(sum(value * value for value in target_accel)),
    "target_track_accel_xyz_mps2": list(target_accel),
    "target_truth_accel_xyz_mps2": list(target_acceleration_mps2),
    "target_accel_error_xyz_mps2": [
      target_accel[index] - target_acceleration_mps2[index] for index in range(3)
    ],
    "target_accel_error_mps2": math.sqrt(
      sum(
        (target_accel[index] - target_acceleration_mps2[index]) ** 2
        for index in range(3)
      )
    ),
    "seeker_mode": int(runtime.get("seeker_mode", 0) or 0),
    "guidance_mechanism_profile_active": bool(
      runtime.get("guidance_mechanism_profile_active")
    ),
    "guidance_mechanism_capture_mode": int(
      runtime.get("guidance_mechanism_capture_mode", 1) or 0
    ),
    "guidance_capture_base_range_mode": int(
      runtime.get("guidance_capture_base_range_mode", 0) or 0
    ),
    "guidance_capture_terminal_weight_mode": int(
      runtime.get("guidance_capture_terminal_weight_mode", 0) or 0
    ),
    "guidance_capture_lead_blend_mode": int(
      runtime.get("guidance_capture_lead_blend_mode", 0) or 0
    ),
    "guidance_mechanism_pn_mode": int(
      runtime.get("guidance_mechanism_pn_mode", 0) or 0
    ),
    "guidance_mechanism_lead_mode": int(
      runtime.get("guidance_mechanism_lead_mode", 2) or 0
    ),
    "guidance_mechanism_kinematics_source": int(
      runtime.get("guidance_mechanism_kinematics_source", 0) or 0
    ),
    "guidance_mechanism_apn_mode": int(
      runtime.get("guidance_mechanism_apn_mode", 1) or 0
    ),
    "guidance_target_kinematics_source_used": int(
      runtime.get("guidance_target_kinematics_source_used", 0) or 0
    ),
    "guidance_pn_source_used": int(runtime.get("guidance_pn_source_used", 0) or 0),
    "guidance_capture_accel_xyz_mps2": list(capture),
    "guidance_capture_accel_mps2": finite_float(
      runtime.get("guidance_capture_accel_mps2", 0.0), 0.0
    ),
    "guidance_capture_lateral_error": finite_float(
      runtime.get("guidance_capture_lateral_error", 0.0), 0.0
    ),
    "guidance_capture_base_range_factor": finite_float(
      runtime.get("guidance_capture_base_range_factor", 0.0), 0.0
    ),
    "guidance_capture_terminal_weight": finite_float(
      runtime.get("guidance_capture_terminal_weight", 0.0), 0.0
    ),
    "guidance_capture_raw_accel_mps2": finite_float(
      runtime.get("guidance_capture_raw_accel_mps2", 0.0), 0.0
    ),
    "guidance_pn_accel_xyz_mps2": list(pn),
    "guidance_pn_accel_mps2": finite_float(
      runtime.get("guidance_pn_accel_mps2", 0.0), 0.0
    ),
    "guidance_apn_accel_xyz_mps2": list(apn),
    "guidance_preclamp_accel_xyz_mps2": list(preclamp),
    "guidance_preclamp_accel_mps2": finite_float(
      runtime.get("guidance_preclamp_accel_mps2", 0.0), 0.0
    ),
    "guidance_postclamp_accel_xyz_mps2": list(postclamp),
    "guidance_postclamp_accel_mps2": finite_float(
      runtime.get("guidance_postclamp_accel_mps2", 0.0), 0.0
    ),
    "guidance_component_sum_error_mps2": component_sum_error,
    "guidance_los_rate_xyz_rad_s": [
      finite_float(runtime.get(f"guidance_los_rate_{axis}_rad_s", 0.0), 0.0)
      for axis in ("x", "y", "z")
    ],
    "guidance_los_rate_rad_s": finite_float(
      runtime.get("guidance_los_rate_rad_s", 0.0), 0.0
    ),
    "guidance_closing_speed_used_mps": finite_float(
      runtime.get("guidance_closing_speed_used_mps", 0.0), 0.0
    ),
    "guidance_achieved_accel_xyz_mps2": [
      finite_float(runtime.get(f"guidance_achieved_accel_{axis}_mps2", 0.0), 0.0)
      for axis in ("x", "y", "z")
    ],
  }

def _runtime_projection_profile(runtime_state: dict[str, Any]) -> dict[str, Any]:
  family = str(runtime_state.get("warhead_family", "") or "blast_fragmentation")
  default_fraction, default_min_radius, default_max_radius = (
    WARHEAD_SPATIAL_PROJECTION_DEFAULTS.get(
      family,
      DEFAULT_WARHEAD_SPATIAL_PROJECTION,
    )
  )
  lethal_radius_m = _finite_or_none(
    runtime_state.get("warhead_lethal_radius_m")
  )
  fuse_distance_m = _finite_or_none(runtime_state.get("fuse_distance_m"))
  authored_fraction = _finite_or_none(
    runtime_state.get("warhead_projection_radius_fraction")
  )
  authored_min_radius = _finite_or_none(
    runtime_state.get("warhead_projection_min_radius_m")
  )
  authored_max_radius = _finite_or_none(
    runtime_state.get("warhead_projection_max_radius_m")
  )
  radius_fraction = min(
    2.0,
    max(0.05, authored_fraction if authored_fraction is not None else default_fraction),
  )
  min_radius_m = min(
    100.0,
    max(0.0, authored_min_radius if authored_min_radius is not None else default_min_radius),
  )
  max_radius_m = min(
    100.0,
    max(
      min_radius_m,
      authored_max_radius if authored_max_radius is not None else default_max_radius,
    ),
  )
  resolved_radius_m = None
  radius_input_m = lethal_radius_m if lethal_radius_m is not None else fuse_distance_m
  if lethal_radius_m is not None:
    radius_input_source = "warhead_lethal_radius_m"
  elif fuse_distance_m is not None:
    radius_input_source = "fuse_distance_m"
  else:
    radius_input_source = "unavailable"
  if radius_input_m is not None:
    resolved_radius_m = min(
      max_radius_m,
      max(min_radius_m, radius_input_m * radius_fraction),
    )
  return {
    "schema_version": RUNTIME_PROJECTION_PROFILE_SCHEMA_VERSION,
    "effect_family": family,
    "lethal_radius_m": lethal_radius_m,
    "fuse_distance_m": fuse_distance_m,
    "radius_input_m": radius_input_m,
    "radius_input_source": radius_input_source,
    "projection_radius_fraction": radius_fraction,
    "projection_min_radius_m": min_radius_m,
    "projection_max_radius_m": max_radius_m,
    "resolved_projection_radius_m": resolved_radius_m,
    "source": "missile_runtime_state",
  }

def _int_attr(obj: Any, name: str, default: int = 0) -> int:
  try:
    return int(getattr(obj, name, default) or default)
  except Exception:
    return int(default)

def _float_attr(obj: Any, name: str, default: float = float("nan")) -> float | None:
  return _finite_or_none(getattr(obj, name, default))

def _str_attr(obj: Any, name: str, default: str = "") -> str:
  return str(getattr(obj, name, default) or default)

def _bool_attr(obj: Any, name: str, default: bool = False) -> bool:
  return bool(getattr(obj, name, default))

def _safe_ratio(numerator: float | None, denominator: float | None) -> float | None:
  if numerator is None or denominator is None:
    return None
  if abs(float(denominator)) <= 1.0e-12:
    return None
  return float(numerator) / float(denominator)

def _product_or_none(values: tuple[float | None, ...]) -> float | None:
  product = 1.0
  for value in values:
    if value is None:
      return None
    product *= float(value)
  return product

def _field_present(value: Any) -> bool:
  if value is None:
    return False
  if isinstance(value, str):
    return bool(value)
  if isinstance(value, bool):
    return True
  if isinstance(value, (int, float)):
    return math.isfinite(float(value))
  return True

def _present_fields(row: dict[str, Any], names: tuple[str, ...]) -> list[str]:
  return [name for name in names if _field_present(row.get(name))]

def _load_row_response_fields(row: dict[str, Any]) -> list[str]:
  fields: list[str] = []
  if (_finite_or_none(row.get("component_threshold_scale")) not in (None, 1.0)):
    fields.append("component_threshold_scale")
  if (_finite_or_none(row.get("component_failure_probability")) not in (None, 0.0)):
    fields.append("component_failure_probability")
  if (_finite_or_none(row.get("component_failure_sample")) not in (None, 1.0)):
    fields.append("component_failure_sample")
  mode = str(row.get("component_failure_primary_mode", "") or "")
  if mode and mode != "none":
    fields.append("component_failure_primary_mode")
  if (_finite_or_none(row.get("component_failure_primary_mode_severity")) not in (None, 0.0)):
    fields.append("component_failure_primary_mode_severity")
  if (_finite_or_none(row.get("component_integrity_before")) not in (None, 1.0)):
    fields.append("component_integrity_before")
  if (_finite_or_none(row.get("component_integrity_after")) not in (None, 1.0)):
    fields.append("component_integrity_after")
  return fields

def _make_kernel(database_path: Path, *, seed: int) -> ef_py.SimulationKernel:
  sim = ef_py.SimulationKernel()
  sim.reset(int(seed))
  if not sim.load_database(str(database_path)):
    raise RuntimeError(f"failed to load database: {database_path}")
  sim.set_time_step(1.0 / 60.0)
  return sim

def _make_detection(
  target_id: int,
  *,
  range_m: float,
  bearing_deg: float,
  elevation_deg: float = 0.0,
  closing_speed_mps: float = 350.0,
  signal_strength: float = 1.0,
  local_sensor_hit: bool = True,
  timestamp: float = 0.0,
) -> ef_py.Detection:
  det = ef_py.Detection()
  det.target_id = int(target_id)
  det.range = float(range_m)
  det.bearing = float(bearing_deg)
  det.elevation = float(elevation_deg)
  det.closing_speed = float(closing_speed_mps)
  det.signal_strength = float(signal_strength)
  det.local_sensor_hit = bool(local_sensor_hit)
  det.timestamp = float(timestamp)
  return det

def _relative_detection_from_truth(
  sim: ef_py.SimulationKernel,
  observer_id: int,
  target_id: int,
  *,
  timestamp: float,
) -> ef_py.Detection:
  ox, oy, oz = (float(value) for value in sim.get_unit_position(int(observer_id)))
  tx, ty, tz = (float(value) for value in sim.get_unit_position(int(target_id)))
  ovx, ovy, ovz = (float(value) for value in sim.get_unit_velocity(int(observer_id)))
  tvx, tvy, tvz = (float(value) for value in sim.get_unit_velocity(int(target_id)))
  dx = tx - ox
  dy = ty - oy
  dz = tz - oz
  horizontal = math.hypot(dx, dy)
  distance = math.sqrt(dx * dx + dy * dy + dz * dz)
  bearing_nav = math.degrees(math.atan2(dx, dy))
  heading = float(sim.get_unit_heading(int(observer_id)))
  relative_bearing = bearing_nav - heading
  while relative_bearing > 180.0:
    relative_bearing -= 360.0
  while relative_bearing < -180.0:
    relative_bearing += 360.0
  elevation = math.degrees(math.atan2(dz, horizontal)) if horizontal > 1.0e-9 else 0.0
  closing = 0.0
  if distance > 1.0e-9:
    ux = dx / distance
    uy = dy / distance
    uz = dz / distance
    rel_vx = tvx - ovx
    rel_vy = tvy - ovy
    rel_vz = tvz - ovz
    closing = -(rel_vx * ux + rel_vy * uy + rel_vz * uz)
  return _make_detection(
    int(target_id),
    range_m=distance,
    bearing_deg=relative_bearing,
    elevation_deg=elevation,
    closing_speed_mps=closing,
    timestamp=timestamp,
  )

def _spawn_geometry_pair(
  sim: ef_py.SimulationKernel,
  *,
  red_x: float,
  red_y: float,
  red_heading: float,
  red_vx: float,
  red_vy: float,
) -> tuple[int, int]:
  blue_id = int(
    sim.spawn_unit(
      ef_py.Side.Blue,
      "F-16C_Block50",
      0.0,
      0.0,
      5000.0,
      0.0,
      0.0,
      0.0,
      0.0,
      250.0,
      0.0,
    )
  )
  red_id = int(
    sim.spawn_unit(
      ef_py.Side.Red,
      "F-16C_Block50",
      red_x,
      red_y,
      5000.0,
      red_heading,
      0.0,
      0.0,
      red_vx,
      red_vy,
      0.0,
    )
  )
  sim.set_unit_ammo(blue_id, 4, 4)
  sim.set_weapon_cooldown(blue_id, 0.0, -1.0)
  sim.set_contact_list(blue_id, [_relative_detection_from_truth(sim, blue_id, red_id, timestamp=0.0)])
  return blue_id, red_id

def _select_weapon_station(sim: ef_py.SimulationKernel, entity_id: int, station_id: int) -> None:
  pilot = ef_py.PilotAction()
  pilot.active = True
  pilot.weapon_select_id = int(station_id)
  sim.set_pilot_action(int(entity_id), pilot)

def _set_unit_truth_state(
  sim: ef_py.SimulationKernel,
  entity_id: int,
  *,
  x: float,
  y: float,
  z: float = 5000.0,
  heading: float,
  vx: float,
  vy: float,
  vz: float = 0.0,
) -> None:
  sim.debug_set_unit_truth_state(
    int(entity_id),
    float(x),
    float(y),
    float(z),
    float(heading),
    0.0,
    0.0,
    float(vx),
    float(vy),
    float(vz),
  )

def _spawn_structured_f16_pair(sim: ef_py.SimulationKernel) -> tuple[int, int]:
  attacker_id = int(
    sim.spawn_unit(
      ef_py.Side.Blue,
      "F-16C_Block50",
      0.0,
      0.0,
      5000.0,
      0.0,
      0.0,
      0.0,
      0.0,
      250.0,
      0.0,
    )
  )
  target_id = int(
    sim.spawn_unit(
      ef_py.Side.Red,
      "F-16C_Block50",
      0.0,
      500.0,
      5000.0,
      180.0,
      0.0,
      0.0,
      0.0,
      -250.0,
      0.0,
    )
  )
  return attacker_id, target_id

def _make_fuze_profile() -> ef_py.FuzeProfile:
  profile = ef_py.FuzeProfile()
  profile.type = "radar_proximity"
  profile.trigger_radius_m = 15.0
  profile.delay_s = 0.0
  profile.reliability = 1.0
  profile.trigger_logic = "nearest_approach"
  profile.synthetic = False
  profile.provenance = "kill_chain_decoupling_probe_aim120_offset"
  return profile

def _make_warhead_profile(
  family: str,
  *,
  damage: float,
  radius: float,
  mass_kg: float,
) -> ef_py.WarheadProfile:
  profile = ef_py.WarheadProfile()
  profile.family = str(family)
  profile.mass_kg = float(mass_kg)
  profile.lethal_radius_m = float(radius)
  profile.damage_scalar = float(damage)
  profile.synthetic = False
  profile.damage_scalar_synthetic = False
  profile.provenance = "kill_chain_decoupling_probe_profile"
  return profile

def missile_velocity_toward_origin(
  local_point_m: tuple[float, float, float],
  *,
  speed_mps: float = 900.0,
) -> tuple[float, float, float]:
  distance_m = math.sqrt(sum(float(value) ** 2 for value in local_point_m))
  if distance_m <= 1.0e-9:
    return (0.0, 0.0, 0.0)
  return tuple(-float(value) / distance_m * float(speed_mps) for value in local_point_m)

def _event_effect_summary(effect: Any | None) -> dict[str, Any]:
  if effect is None:
    return {}
  response_rows = list(getattr(effect, "component_response_rows", []) or [])
  max_probability_row = None
  max_probability_effect_scale = None
  if response_rows:
    max_probability_row = max(
      response_rows,
      key=lambda row: finite_float(
        getattr(row, "failure_probability", float("nan")),
        -1.0,
      ),
    )
    source_row_index = _int_attr(max_probability_row, "source_row_index", -1)
    rows = list(getattr(effect, "component_mechanism_load_rows", []) or [])
    if 0 <= source_row_index < len(rows):
      max_probability_effect_scale = _float_attr(rows[source_row_index], "effect_scale")
  return {
    "event_id": _int_attr(effect, "event_id"),
    "trigger_type": _str_attr(effect, "trigger_type"),
    "outcome_state": _str_attr(effect, "outcome_state"),
    "effect_family": _str_attr(effect, "effect_family"),
    "miss_distance_m": _float_attr(effect, "miss_distance_m"),
    "closure_mps": _float_attr(effect, "closure_mps"),
    "quality": _float_attr(effect, "quality"),
    "confidence": _float_attr(effect, "confidence"),
    "spatial_effect_scale": _float_attr(effect, "spatial_effect_scale"),
    "mechanism_armor_scale": _float_attr(effect, "mechanism_armor_scale"),
    "mechanism_exposure_scale": _float_attr(effect, "mechanism_exposure_scale"),
    "mechanism_effect_scale": _float_attr(effect, "mechanism_effect_scale"),
    "component_threshold_scale": _float_attr(effect, "component_threshold_scale"),
    "projected_hitbox_count": _int_attr(effect, "projected_hitbox_count"),
    "warhead_spatial_hit_estimate": _float_attr(effect, "warhead_spatial_hit_estimate"),
    "warhead_spatial_hit_fraction": _float_attr(effect, "warhead_spatial_hit_fraction"),
    "warhead_spatial_energy_scale": _float_attr(effect, "warhead_spatial_energy_scale"),
    "warhead_spatial_pattern_scale": _float_attr(effect, "warhead_spatial_pattern_scale"),
    "warhead_orientation_pattern_scale": _float_attr(
      effect,
      "warhead_orientation_pattern_scale",
    ),
    "component_hit_count": _int_attr(effect, "component_hit_count"),
    "component_failure_count": _int_attr(effect, "component_failure_count"),
    "component_response_row_count": len(response_rows),
    "component_failure_probability": _float_attr(effect, "component_failure_probability"),
    "component_primary_name": _str_attr(effect, "component_primary_name"),
    "component_primary_system": _str_attr(effect, "component_primary_system"),
    "component_primary_integrity": _float_attr(effect, "component_primary_integrity"),
    "component_max_failure_probability": (
      _float_attr(max_probability_row, "failure_probability")
      if max_probability_row is not None
      else None
    ),
    "component_max_failure_probability_component_name": (
      _str_attr(max_probability_row, "component_name")
      if max_probability_row is not None
      else ""
    ),
    "component_max_failure_probability_effect_scale": max_probability_effect_scale,
    "fragment_energy_j": _float_attr(effect, "mechanism_fragment_energy_j"),
    "fragment_density_per_m2": _float_attr(
      effect,
      "mechanism_fragment_areal_density_per_m2",
    ),
    "blast_overpressure_kpa": _float_attr(effect, "mechanism_blast_overpressure_kpa"),
    "blast_impulse_kpa_ms": _float_attr(effect, "mechanism_blast_impulse_kpa_ms"),
    "penetration_margin": _float_attr(effect, "mechanism_penetration_margin"),
    "rod_cut_margin": _float_attr(effect, "mechanism_rod_cut_margin"),
    "vulnerability_family_scale": _float_attr(effect, "vulnerability_family_scale"),
    "vulnerability_aspect_scale": _float_attr(effect, "vulnerability_aspect_scale"),
    "vulnerability_closure_scale": _float_attr(effect, "vulnerability_closure_scale"),
    "vulnerability_miss_distance_scale": _float_attr(
      effect,
      "vulnerability_miss_distance_scale",
    ),
    "vulnerability_effect_scale": _float_attr(effect, "vulnerability_effect_scale"),
  }

def _component_load_factor_rows(
  effect: Any | None,
  effect_summary: dict[str, Any],
  *,
  case_id: str,
) -> list[dict[str, Any]]:
  if effect is None:
    return []
  rows = list(getattr(effect, "component_mechanism_load_rows", []) or [])
  case_spatial = _finite_or_none(effect_summary.get("spatial_effect_scale"))
  case_armor = _finite_or_none(effect_summary.get("mechanism_armor_scale"))
  case_exposure = _finite_or_none(effect_summary.get("mechanism_exposure_scale"))
  case_mechanism = _finite_or_none(effect_summary.get("mechanism_effect_scale"))
  load_factor_product = _product_or_none((case_spatial, case_armor, case_exposure))

  out: list[dict[str, Any]] = []
  for index, row in enumerate(rows):
    effect_scale = _float_attr(row, "effect_scale")
    residual_to_product = (
      float(effect_scale) - float(load_factor_product)
      if effect_scale is not None and load_factor_product is not None
      else None
    )
    residual_to_spatial = (
      float(effect_scale) - float(case_spatial)
      if effect_scale is not None and case_spatial is not None
      else None
    )
    factor_row = {
      "case_id": str(case_id),
      "row_index": int(index),
      "component_name": _str_attr(row, "component_name"),
      "component_system": _str_attr(row, "component_system"),
      "direct_hit": _bool_attr(row, "direct_hit"),
      "distance_m": _float_attr(row, "distance_m"),
      "effect_scale": effect_scale,
      "fragment_energy_j": _float_attr(row, "mechanism_fragment_energy_j"),
      "fragment_density_per_m2": _float_attr(
        row,
        "mechanism_fragment_areal_density_per_m2",
      ),
      "penetration_margin": _float_attr(row, "mechanism_penetration_margin"),
      "blast_overpressure_kpa": _float_attr(row, "mechanism_blast_overpressure_kpa"),
      "blast_impulse_kpa_ms": _float_attr(row, "mechanism_blast_impulse_kpa_ms"),
      "blast_scaled_distance_m_kg13": _float_attr(
        row,
        "mechanism_blast_scaled_distance_m_kg13",
      ),
      "rod_cut_margin": _float_attr(row, "mechanism_rod_cut_margin"),
      "surface_incidence_cos": _float_attr(row, "mechanism_surface_incidence_cos"),
      "case_spatial_effect_scale": case_spatial,
      "case_mechanism_armor_scale": case_armor,
      "case_mechanism_exposure_scale": case_exposure,
      "case_mechanism_effect_scale": case_mechanism,
      "load_factor_product_proxy": load_factor_product,
      "effect_scale_minus_load_factor_product_proxy": residual_to_product,
      "effect_scale_ratio_to_load_factor_product_proxy": _safe_ratio(
        effect_scale,
        load_factor_product,
      ),
      "effect_scale_minus_case_spatial_effect_scale": residual_to_spatial,
      "effect_scale_ratio_to_case_spatial_effect_scale": _safe_ratio(
        effect_scale,
        case_spatial,
      ),
      "residual_proxy_formula": "effect_scale - spatial_effect_scale * mechanism_armor_scale * mechanism_exposure_scale",
      "authority_boundary": {
        "runtime_parameter_retuning": False,
        "calibration_authority": False,
      },
    }
    factor_row["load_only_fields"] = _present_fields(
      factor_row,
      LOAD_ONLY_COMPONENT_FIELDS,
    )
    factor_row["response_fields"] = _load_row_response_fields(factor_row)
    factor_row["aggregate_coupled_load_fields"] = _present_fields(
      factor_row,
      AGGREGATE_COUPLED_COMPONENT_LOAD_FIELDS,
    )
    factor_row["response_owner_violation_fields"] = list(factor_row["response_fields"])
    factor_row["field_boundary_status"] = "diagnostic_boundary_only"
    out.append(factor_row)
  return out

def _component_load_factor_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
  def finite_values(field: str) -> list[float]:
    values: list[float] = []
    for row in rows:
      value = _finite_or_none(row.get(field))
      if value is not None:
        values.append(float(value))
    return values

  def max_row(field: str) -> dict[str, Any] | None:
    candidates = [
      row for row in rows if _finite_or_none(row.get(field)) is not None
    ]
    if not candidates:
      return None
    return max(candidates, key=lambda row: float(row[field]))

  residuals = [abs(value) for value in finite_values("effect_scale_minus_load_factor_product_proxy")]
  effect_scales = finite_values("effect_scale")
  response_violation_counts: dict[str, int] = {}
  for row in rows:
    for field in list(row.get("response_owner_violation_fields", []) or []):
      key = str(field)
      response_violation_counts[key] = response_violation_counts.get(key, 0) + 1
  max_effect_row = max_row("effect_scale")
  max_residual_row = max(
    (
      row
      for row in rows
      if _finite_or_none(row.get("effect_scale_minus_load_factor_product_proxy")) is not None
    ),
    key=lambda row: abs(float(row["effect_scale_minus_load_factor_product_proxy"])),
    default=None,
  )
  return {
    "row_count": len(rows),
    "effect_scale_min": min(effect_scales) if effect_scales else None,
    "effect_scale_max": max(effect_scales) if effect_scales else None,
    "load_only_field_names_present": sorted(
      {
        str(field)
        for row in rows
        for field in list(row.get("load_only_fields", []) or [])
      }
    ),
    "response_field_names_present_on_load_rows": sorted(
      {
        str(field)
        for row in rows
        for field in list(row.get("response_fields", []) or [])
      }
    ),
    "aggregate_coupled_load_field_names_present": sorted(
      {
        str(field)
        for row in rows
        for field in list(row.get("aggregate_coupled_load_fields", []) or [])
      }
    ),
    "rows_with_response_fields_on_load_row": int(
      sum(1 for row in rows if list(row.get("response_fields", []) or []))
    ),
    "response_owner_violation_field_counts": dict(sorted(response_violation_counts.items())),
    "field_boundary_status": "diagnostic_boundary_only",
    "mean_abs_effect_scale_residual_to_load_factor_product_proxy": (
      sum(residuals) / len(residuals) if residuals else None
    ),
    "max_abs_effect_scale_residual_to_load_factor_product_proxy": (
      max(residuals) if residuals else None
    ),
    "max_effect_scale_component_name": (
      str(max_effect_row.get("component_name", "") or "")
      if max_effect_row is not None
      else ""
    ),
    "max_residual_component_name": (
      str(max_residual_row.get("component_name", "") or "")
      if max_residual_row is not None
      else ""
    ),
    "residual_proxy_formula": "effect_scale - spatial_effect_scale * mechanism_armor_scale * mechanism_exposure_scale",
    "authority_boundary": {
      "runtime_parameter_retuning": False,
      "calibration_authority": False,
      "real_world_pk": False,
    },
  }

def _stage_observed(
  stage_diagnostics: dict[str, Any],
  abstraction_stage: str,
) -> dict[str, Any]:
  for row in list(stage_diagnostics.get("stage_abstractions", []) or []):
    if str(row.get("abstraction_stage", "") or "") == str(abstraction_stage):
      return dict(row.get("observed", {}) or {})
  return {}

def _runtime_component_load_rows(runtime_facade: Any) -> list[dict[str, Any]]:
  warhead_load = getattr(runtime_facade, "warhead_load_field", None)
  rows = list(getattr(warhead_load, "component_loads", []) or [])
  return [
    {
      "owner_stage": _str_attr(row, "owner_stage", "warhead_load_field"),
      "source_current_owner_stage": "component_load_row",
      "source_row_index": int(index),
      "component_name": _str_attr(row, "component_name"),
      "component_system": _str_attr(row, "component_system"),
      "component_redundancy_group_id": _str_attr(
        row,
        "component_redundancy_group_id",
      ),
      "direct_hit": _bool_attr(row, "direct_hit"),
      "distance_m": _float_attr(row, "distance_m"),
      "effect_scale": _float_attr(row, "effect_scale"),
      "spatial_intersection_fraction": _float_attr(
        row,
        "spatial_intersection_fraction",
      ),
      "pattern_weight": _float_attr(row, "pattern_weight"),
      "orientation_weight": _float_attr(row, "orientation_weight"),
      "receiver_exposure_fraction": _float_attr(
        row,
        "receiver_exposure_fraction",
      ),
      "armor_transmission": _float_attr(row, "armor_transmission"),
      "sampling_confidence": _float_attr(row, "sampling_confidence"),
      "load_intensity_scale": _float_attr(row, "load_intensity_scale"),
      "fragment_energy_j": _float_attr(row, "fragment_energy_j"),
      "fragment_areal_density_per_m2": _float_attr(
        row,
        "fragment_areal_density_per_m2",
      ),
      "penetration_margin": _float_attr(row, "penetration_margin"),
      "blast_overpressure_kpa": _float_attr(row, "blast_overpressure_kpa"),
      "blast_impulse_kpa_ms": _float_attr(row, "blast_impulse_kpa_ms"),
      "blast_scaled_distance_m_kg13": _float_attr(
        row,
        "blast_scaled_distance_m_kg13",
      ),
      "rod_cut_margin": _float_attr(row, "rod_cut_margin"),
      "surface_incidence_cos": _float_attr(row, "surface_incidence_cos"),
    }
    for index, row in enumerate(rows)
  ]

def _runtime_component_response_rows(runtime_facade: Any) -> list[dict[str, Any]]:
  rows = list(getattr(runtime_facade, "component_responses", []) or [])
  out: list[dict[str, Any]] = []
  for index, row in enumerate(rows):
    before = _float_attr(row, "integrity_before")
    after = _float_attr(row, "integrity_after")
    integrity_delta = (
      float(after) - float(before)
      if before is not None and after is not None
      else None
    )
    out.append(
      {
        "owner_stage": _str_attr(row, "owner_stage", "component_response"),
        "source_current_owner_stage": _str_attr(
          row,
          "source_current_owner_stage",
          "component_response_row",
        ),
        "source_row_index": _int_attr(row, "source_row_index", index),
        "component_name": _str_attr(row, "component_name"),
        "component_system": _str_attr(row, "component_system"),
        "component_redundancy_group_id": _str_attr(
          row,
          "component_redundancy_group_id",
        ),
        "component_threshold_scale": _float_attr(row, "threshold_scale"),
        "failure_probability": _float_attr(row, "failure_probability"),
        "failure_sample": _float_attr(row, "failure_sample"),
        "failure_probability_source": _str_attr(row, "failure_probability_source"),
        "failure_probability_calibrated": _bool_attr(
          row,
          "failure_probability_calibrated",
        ),
        "failure_mode": _str_attr(row, "failure_mode"),
        "failure_severity": _float_attr(row, "failure_severity"),
        "integrity_before": before,
        "integrity_after": after,
        "integrity_delta": integrity_delta,
        "owner_boundary_status": "runtime_dto_owner",
      }
    )
  return out

def _runtime_component_response_scalar_ledger(
  runtime_facade: dict[str, Any] | None,
  *,
  episode: int,
  chain_id: int,
) -> list[dict[str, Any]]:
  if not runtime_facade:
    return []
  rows = list(runtime_facade.get("component_responses", []) or [])
  out: list[dict[str, Any]] = []
  for row in rows:
    probability = _finite_or_none(row.get("failure_probability"))
    if probability is not None:
      out.append(
        {
          "schema_version": SCALAR_LEDGER_SCHEMA_VERSION,
          "episode": int(episode),
          "chain_id": int(chain_id),
          "scalar_id": "component_response.failure_probability",
          "current_owner_stage": "component_response",
          "intended_owner_stage": "component_response",
          "producer_stage": "component_response",
          "producer_field": "failure_probability",
          "observed_value": float(probability),
          "observed_value_kind": "float",
          "semantic_role": "runtime component response-row failure probability",
          "consumer_fields": [
            "component_response.sampled_failure",
            "consequence_projection.system_delta",
          ],
          "coupling_flags": [],
          "migration_hint": "runtime owner row; do not infer from component load row",
          "calibration_ready": True,
        }
      )
    before = _finite_or_none(row.get("integrity_before"))
    after = _finite_or_none(row.get("integrity_after"))
    if before is not None and after is not None:
      out.append(
        {
          "schema_version": SCALAR_LEDGER_SCHEMA_VERSION,
          "episode": int(episode),
          "chain_id": int(chain_id),
          "scalar_id": "component_response.integrity_delta",
          "current_owner_stage": "component_response",
          "intended_owner_stage": "component_response",
          "producer_stage": "component_response",
          "producer_field": "integrity_after-before",
          "observed_value": float(after) - float(before),
          "observed_value_kind": "float",
          "semantic_role": "runtime component response-row integrity state change",
          "consumer_fields": ["consequence_projection.system_delta"],
          "coupling_flags": [],
          "migration_hint": "runtime owner row; retain as response state fact",
          "calibration_ready": True,
        }
      )
  return out

def _runtime_facade(effect: Any | None) -> dict[str, Any]:
  base = {
    "schema_name": RUNTIME_FACADE_SCHEMA_VERSION,
    "schema_version": 1,
    "runtime_dto_available": False,
    "runtime_dto_authority": False,
    "runtime_parameter_retuning": False,
    "calibration_authority": False,
    "real_world_pk": False,
    "component_load_row_count": 0,
    "component_response_row_count": 0,
  }
  if effect is None or not hasattr(ef_py, "make_kill_chain_runtime_facade"):
    return base

  facade = ef_py.make_kill_chain_runtime_facade(effect)
  approach = getattr(facade, "approach_fact", None)
  fuze = getattr(facade, "fuze_decision", None)
  warhead = getattr(facade, "warhead_load_field", None)
  susceptibility = getattr(facade, "target_susceptibility", None)
  consequence = getattr(facade, "consequence_projection", None)
  component_loads = _runtime_component_load_rows(facade)
  component_responses = _runtime_component_response_rows(facade)

  return {
    **base,
    "schema_name": _str_attr(facade, "schema_name", RUNTIME_FACADE_SCHEMA_VERSION),
    "schema_version": _int_attr(facade, "schema_version", 1),
    "runtime_dto_available": True,
    "runtime_dto_authority": _bool_attr(facade, "runtime_dto_authority", True),
    "runtime_parameter_retuning": _bool_attr(facade, "runtime_parameter_retuning"),
    "calibration_authority": _bool_attr(facade, "calibration_authority"),
    "real_world_pk": _bool_attr(facade, "real_world_pk"),
    "component_load_row_count": len(component_loads),
    "component_response_row_count": len(component_responses),
    "approach_fact": {
      "owner_stage": _str_attr(approach, "owner_stage", "approach"),
      "closest_distance_m": _float_attr(approach, "closest_distance_m"),
      "closest_point_local_forward_m": _float_attr(
        approach,
        "closest_point_local_forward_m",
      ),
      "closest_point_local_right_m": _float_attr(
        approach,
        "closest_point_local_right_m",
      ),
      "closest_point_local_up_m": _float_attr(
        approach,
        "closest_point_local_up_m",
      ),
      "closure_mps": _float_attr(approach, "closure_mps"),
      "nearest_approach_time_s": _float_attr(approach, "nearest_approach_time_s"),
    },
    "fuze_decision": {
      "owner_stage": _str_attr(fuze, "owner_stage", "fuze_decision"),
      "fuze_type": _str_attr(fuze, "fuze_type"),
      "detonated": _bool_attr(fuze, "detonated"),
      "outcome_state": _str_attr(fuze, "outcome_state"),
      "detonation_time_s": _float_attr(fuze, "detonation_time_s"),
      "detonation_probability": _float_attr(fuze, "detonation_probability"),
      "fuze_quality": _float_attr(fuze, "fuze_quality"),
      "sensor_opportunity_score": _float_attr(fuze, "sensor_opportunity_score"),
      "terminal_track_valid": _bool_attr(fuze, "terminal_track_valid"),
      "target_detected": _bool_attr(fuze, "target_detected"),
      "target_detection_confidence": _float_attr(
        fuze,
        "target_detection_confidence",
      ),
      "target_detection_threshold": _float_attr(
        fuze,
        "target_detection_threshold",
      ),
      "detonation_point_source": _str_attr(fuze, "detonation_point_source"),
    },
    "warhead_load_field": {
      "owner_stage": _str_attr(warhead, "owner_stage", "warhead_load_field"),
      "effect_family": _str_attr(warhead, "effect_family"),
      "warhead_mass_kg": _float_attr(warhead, "warhead_mass_kg"),
      "lethal_radius_m": _float_attr(warhead, "lethal_radius_m"),
      "spatial_effect_scale": _float_attr(warhead, "spatial_effect_scale"),
      "armor_transmission": _float_attr(warhead, "armor_transmission"),
      "receiver_exposure_fraction": _float_attr(
        warhead,
        "receiver_exposure_fraction",
      ),
      "mechanism_effect_scale": _float_attr(warhead, "mechanism_effect_scale"),
      "projected_hitbox_count": _int_attr(warhead, "projected_hitbox_count"),
      "spatial_sample_count": _int_attr(warhead, "spatial_sample_count"),
      "spatial_hit_estimate": _float_attr(warhead, "spatial_hit_estimate"),
      "spatial_hit_fraction": _float_attr(warhead, "spatial_hit_fraction"),
      "spatial_energy_scale": _float_attr(warhead, "spatial_energy_scale"),
      "spatial_pattern_scale": _float_attr(warhead, "spatial_pattern_scale"),
      "orientation_pattern_scale": _float_attr(
        warhead,
        "orientation_pattern_scale",
      ),
      "fragment_energy_j": _float_attr(warhead, "fragment_energy_j"),
      "fragment_areal_density_per_m2": _float_attr(
        warhead,
        "fragment_areal_density_per_m2",
      ),
      "penetration_margin": _float_attr(warhead, "penetration_margin"),
      "blast_overpressure_kpa": _float_attr(warhead, "blast_overpressure_kpa"),
      "blast_impulse_kpa_ms": _float_attr(warhead, "blast_impulse_kpa_ms"),
      "blast_scaled_distance_m_kg13": _float_attr(
        warhead,
        "blast_scaled_distance_m_kg13",
      ),
      "rod_cut_margin": _float_attr(warhead, "rod_cut_margin"),
      "surface_incidence_cos": _float_attr(warhead, "surface_incidence_cos"),
      "component_loads": component_loads,
    },
    "target_susceptibility": {
      "owner_stage": _str_attr(
        susceptibility,
        "owner_stage",
        "target_susceptibility",
      ),
      "vulnerability_profile_present": _bool_attr(
        susceptibility,
        "vulnerability_profile_present",
      ),
      "vulnerability_profile_synthetic": _bool_attr(
        susceptibility,
        "vulnerability_profile_synthetic",
        True,
      ),
      "calibrated_evidence": _bool_attr(susceptibility, "calibrated_evidence"),
      "pk_authority": _bool_attr(susceptibility, "pk_authority"),
      "deterministic_fuze_authority": _bool_attr(
        susceptibility,
        "deterministic_fuze_authority",
      ),
      "calibration_status": _str_attr(susceptibility, "calibration_status"),
      "aspect_bucket": _str_attr(susceptibility, "aspect_bucket"),
      "family_scale": _float_attr(susceptibility, "family_scale"),
      "aspect_scale": _float_attr(susceptibility, "aspect_scale"),
      "closure_scale": _float_attr(susceptibility, "closure_scale"),
      "miss_distance_scale": _float_attr(susceptibility, "miss_distance_scale"),
      "effect_scale": _float_attr(susceptibility, "effect_scale"),
    },
    "component_responses": component_responses,
    "component_response": {
      "owner_stage": "component_response",
      "rows": component_responses,
      "row_count": len(component_responses),
      "probability_owner_source": "effects_event_component_response_rows",
    },
    "consequence_projection": {
      "owner_stage": _str_attr(
        consequence,
        "owner_stage",
        "consequence_projection",
      ),
      "outcome_state": _str_attr(consequence, "outcome_state"),
      "component_hit_count": _int_attr(consequence, "component_hit_count"),
      "component_failure_count": _int_attr(consequence, "component_failure_count"),
      "primary_component_name": _str_attr(consequence, "primary_component_name"),
      "primary_component_system": _str_attr(consequence, "primary_component_system"),
      "primary_component_integrity": _float_attr(
        consequence,
        "primary_component_integrity",
      ),
      "redundancy_group_availability": _float_attr(
        consequence,
        "redundancy_group_availability",
      ),
      "air_system_hit_flags": _str_attr(consequence, "air_system_hit_flags"),
      "air_system_spatial_scales": _str_attr(
        consequence,
        "air_system_spatial_scales",
      ),
      "vulnerability_scale_trace": _str_attr(
        consequence,
        "vulnerability_scale_trace",
      ),
    },
  }

def _decoupled_facade(
  *,
  stage_diagnostics: dict[str, Any],
  effect_summary: dict[str, Any],
  component_load_factor_rows: list[dict[str, Any]],
  runtime_facade: dict[str, Any],
) -> dict[str, Any]:
  runtime_available = bool(runtime_facade.get("runtime_dto_available"))
  component_response_rows = list(runtime_facade.get("component_responses", []) or [])
  component_load_rows = list(
    runtime_facade.get("warhead_load_field", {}).get("component_loads", []) or []
  )
  return {
    "schema_version": FACADE_SCHEMA_VERSION,
    "facade_status": (
      "runtime_dto_backed"
      if runtime_available
      else "runtime_dto_unavailable"
    ),
    "runtime_facade_schema_name": runtime_facade.get("schema_name"),
    "runtime_facade_schema_version": runtime_facade.get("schema_version"),
    "authority_boundary": {
      "runtime_dto_authority": bool(runtime_facade.get("runtime_dto_authority")),
      "runtime_parameter_retuning": False,
      "calibration_authority": False,
      "real_world_pk": False,
    },
    "approach_fact": {
      "owner_stage": "approach",
      "observed": _stage_observed(stage_diagnostics, "approach"),
    },
    "fuze_decision": {
      "owner_stage": "fuze_decision",
      "observed": _stage_observed(stage_diagnostics, "fuze_decision"),
    },
    "warhead_load_field": {
      "owner_stage": "warhead_load_field",
      "observed": _stage_observed(stage_diagnostics, "warhead_load_field"),
      "runtime_component_loads": component_load_rows,
      "runtime_component_load_row_count": len(component_load_rows),
      "component_load_factor_row_count": len(component_load_factor_rows),
      "aggregate_effect_scale_available": True,
      "load_only_field_names_present": sorted(
        {
          str(field)
          for row in component_load_factor_rows
          for field in list(row.get("load_only_fields", []) or [])
        }
      ),
    },
    "component_response": {
      "owner_stage": "component_response",
      "rows": component_response_rows,
      "row_count": len(component_response_rows),
      "probability_owner_source": "effects_event_component_response_rows",
      "runtime_dto_authority": bool(runtime_facade.get("runtime_dto_authority")),
    },
    "consequence_projection": {
      "owner_stage": "consequence_projection",
      "observed": _stage_observed(stage_diagnostics, "consequence_projection"),
    },
    "effect_summary_event_id": effect_summary.get("event_id"),
  }

def _facade_summary(cases: list[dict[str, Any]]) -> dict[str, Any]:
  component_response_rows = [
    row
    for case in cases
    for row in list(
      case.get("decoupled_facade", {})
      .get("component_response", {})
      .get("rows", [])
      or []
    )
  ]
  runtime_facades = [
    dict(case.get("runtime_facade", {}) or {})
    for case in cases
    if dict(case.get("runtime_facade", {}) or {}).get("runtime_dto_available")
  ]
  runtime_facades_with_response_rows = [
    facade
    for facade in runtime_facades
    if int(facade.get("component_response_row_count", 0) or 0) > 0
  ]
  return {
    "schema_version": FACADE_SCHEMA_VERSION,
    "runtime_facade_schema_version": RUNTIME_FACADE_SCHEMA_VERSION,
    "case_count": len(cases),
    "component_response_row_count": len(component_response_rows),
    "runtime_facade_case_count": len(runtime_facades),
    "runtime_response_rows_available": bool(runtime_facades_with_response_rows),
    "facade_status": (
      "runtime_dto_backed"
      if cases and len(runtime_facades) == len(cases)
      else "runtime_dto_unavailable"
    ),
    "authority_boundary": {
      "runtime_dto_authority": bool(runtime_facades),
      "runtime_parameter_retuning": False,
      "calibration_authority": False,
    },
  }

def _stage_diagnostics_from_events(
  events: Any,
  *,
  sim_time_s: float,
  step: int,
  effect_summary: dict[str, Any] | None = None,
  runtime_facade: dict[str, Any] | None = None,
) -> dict[str, Any]:
  rows = _lethality_chain_rows(
    episode=0,
    step=int(step),
    sim_time_s=float(sim_time_s),
    engagement_events=events,
  )
  abstractions = _lethality_chain_stage_abstractions(rows)
  scalar_ledger = _lethality_chain_scalar_ledger(rows)
  if effect_summary:
    chain_id = 0
    if scalar_ledger:
      chain_id = int(scalar_ledger[0].get("chain_id", 0) or 0)
    scalar_ledger.extend(
      _effect_summary_scalar_ledger(
        effect_summary=effect_summary,
        episode=0,
        chain_id=chain_id,
      )
    )
    scalar_ledger.extend(
      _runtime_component_response_scalar_ledger(
        runtime_facade,
        episode=0,
        chain_id=chain_id,
      )
    )
  return {
    "row_count": len(rows),
    "source_stages": sorted({str(row.get("stage", "") or "") for row in rows}),
    "stage_abstractions": abstractions,
    "decoupling_summary": _lethality_chain_decoupling_summary(abstractions),
    "scalar_coupling_ledger": scalar_ledger,
    "scalar_coupling_summary": _scalar_coupling_summary(scalar_ledger),
  }

def _last_or_none(items: Any) -> Any | None:
  values = list(items or [])
  return values[-1] if values else None

def run_guidance_case(
  *,
  database_path: Path = DEFAULT_DATABASE_PATH,
  case_id: str,
  range_m: float,
  bearing_deg: float,
  seed: int = 20260621,
  max_steps: int = 4200,
  guidance_tuning_overrides: dict[str, float | int] | None = None,
  guidance_mechanism_profile: dict[str, int] | None = None,
  collect_guidance_runtime_trace: bool = False,
  guidance_trace_stride: int = 1,
  guidance_measurement_period_s: float = 0.0,
  guidance_bearing_noise_std_deg: float = 0.0,
  guidance_range_noise_std_m: float = 0.0,
  target_acceleration_mps2: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> dict[str, Any]:
  sim = _make_kernel(database_path, seed=seed)
  tuning = ef_py.MissileTuning()
  tuning.sensor_scan_period = 1.0e9
  tuning.sensor_detection_prob = 0.0
  tuning.sensor_track_memory_s = 0.0
  tuning.seeker_fov_deg = 180.0
  tuning.seeker_lock_range = 1.0e6
  tuning.fuse_distance = 15.0
  tuning.max_flight_time_s = 45.0
  tuning.fuze_profile = _make_fuze_profile()
  tuning.has_fuze_profile = True
  applied_guidance_tuning_overrides = _apply_guidance_tuning_overrides(
    tuning,
    guidance_tuning_overrides,
  )
  applied_guidance_mechanism_profile = _normalize_guidance_mechanism_profile(
    guidance_mechanism_profile
  )
  sim.set_missile_tuning(tuning)

  bearing_rad = math.radians(float(bearing_deg))
  initial_x = float(range_m) * math.sin(bearing_rad)
  initial_y = float(range_m) * math.cos(bearing_rad)
  target_vx = 0.0
  target_vy = -250.0
  target_ax, target_ay, target_az = (
    float(value) for value in target_acceleration_mps2
  )
  if not all(math.isfinite(value) for value in (target_ax, target_ay, target_az)):
    raise ValueError("target_acceleration_mps2 must contain finite values")
  blue_id, red_id = _spawn_geometry_pair(
    sim,
    red_x=initial_x,
    red_y=initial_y,
    red_heading=180.0,
    red_vx=target_vx,
    red_vy=target_vy,
  )
  _select_weapon_station(sim, blue_id, station_for("F-16C_Block50", "AIM-120C-7"))
  missile_id = int(sim.fire_missile(blue_id, red_id))
  if missile_id <= 0:
    raise RuntimeError(f"missile launch failed for {case_id}")
  if applied_guidance_mechanism_profile is not None:
    sim.set_missile_guidance_mechanism_profile(
      missile_id,
      applied_guidance_mechanism_profile["capture_mode"],
      applied_guidance_mechanism_profile["pn_mode"],
      applied_guidance_mechanism_profile["lead_mode"],
      applied_guidance_mechanism_profile["kinematics_source"],
      applied_guidance_mechanism_profile["apn_mode"],
      applied_guidance_mechanism_profile["capture_base_range_mode"],
      applied_guidance_mechanism_profile["capture_terminal_weight_mode"],
      applied_guidance_mechanism_profile["capture_lead_blend_mode"],
    )
  initial_missile_runtime = dict(sim.debug_get_missile_runtime_state(missile_id))
  missile_runtime_projection = _runtime_projection_profile(initial_missile_runtime)
  seeker_fov_deg = finite_float(initial_missile_runtime.get("seeker_fov_deg", 0.0), 0.0)
  seeker_fov_half_angle_deg = max(0.0, 0.5 * seeker_fov_deg)
  resolved_guidance_runtime = {
    key: initial_missile_runtime.get(key)
    for key in (
      "nav_gain",
      "pn_los_rate_source",
      "target_kinematics_estimator",
      "capture_guidance_mode",
      "target_tracker_alpha",
      "target_tracker_beta",
      "target_tracker_gamma",
      "apn_target_accel_gain",
      "guidance_max_lateral_g",
    )
  }

  dt = float(sim.get_time_step())
  min_truth_distance_m = math.inf
  max_achieved_lateral_g = 0.0
  max_capture_component_g = 0.0
  max_preclamp_command_g = 0.0
  max_postclamp_command_g = 0.0
  guidance_runtime_observation_count = 0
  guidance_runtime_missing_acceleration_diagnostics_count = 0
  guidance_saturated_sample_count = 0
  guidance_runtime_trace: list[dict[str, Any]] = []
  seeker_mode_sample_counts = {"track": 0, "memory": 0, "ballistic": 0}
  first_memory_time_s: float | None = None
  first_ballistic_time_s: float | None = None
  first_detection_outside_fov_time_s: float | None = None
  max_abs_detection_bearing_deg = 0.0
  max_abs_filtered_bearing_deg = 0.0
  last_runtime_observation: dict[str, Any] = {}
  trace_stride = max(1, int(guidance_trace_stride))
  step_idx = 0
  time_s = 0.0
  measurement_period_s = max(0.0, float(guidance_measurement_period_s))
  bearing_noise_std_deg = max(0.0, float(guidance_bearing_noise_std_deg))
  range_noise_std_m = max(0.0, float(guidance_range_noise_std_m))
  measurement_rng = random.Random(int(seed) ^ 0x5A17C0DE)
  held_detection: Any | None = None
  last_measurement_time_s = -math.inf
  for step_idx in range(int(max_steps)):
    time_s = step_idx * dt
    _set_unit_truth_state(
      sim,
      red_id,
      x=initial_x + target_vx * time_s + 0.5 * target_ax * time_s * time_s,
      y=initial_y + target_vy * time_s + 0.5 * target_ay * time_s * time_s,
      z=5000.0 + 0.5 * target_az * time_s * time_s,
      heading=180.0,
      vz=target_az * time_s,
      vx=target_vx + target_ax * time_s,
      vy=target_vy + target_ay * time_s,
    )
    if not sim.is_unit_active(missile_id):
      break
    missile_pos = tuple(float(value) for value in sim.get_unit_position(missile_id))
    target_pos = tuple(float(value) for value in sim.get_unit_position(red_id))
    min_truth_distance_m = min(min_truth_distance_m, math.dist(missile_pos, target_pos))
    measurement_due = (
      held_detection is None
      or measurement_period_s <= 0.0
      or time_s - last_measurement_time_s >= measurement_period_s - 1.0e-9
    )
    if measurement_due:
      held_detection = _relative_detection_from_truth(
        sim, missile_id, red_id, timestamp=time_s
      )
      if bearing_noise_std_deg > 0.0:
        held_detection.bearing += measurement_rng.gauss(0.0, bearing_noise_std_deg)
      if range_noise_std_m > 0.0:
        held_detection.range = max(
          0.0,
          held_detection.range + measurement_rng.gauss(0.0, range_noise_std_m),
        )
      last_measurement_time_s = time_s
    detection_bearing_deg = finite_float(getattr(held_detection, "bearing", 0.0), 0.0)
    max_abs_detection_bearing_deg = max(
      max_abs_detection_bearing_deg,
      abs(detection_bearing_deg),
    )
    if (
      seeker_fov_half_angle_deg > 0.0
      and abs(detection_bearing_deg) > seeker_fov_half_angle_deg
      and first_detection_outside_fov_time_s is None
    ):
      first_detection_outside_fov_time_s = time_s
    if measurement_period_s > 0.0:
      sim.debug_set_contact_list_preserve_timestamps(missile_id, [held_detection])
    else:
      sim.set_contact_list(missile_id, [held_detection])
    sim.step()
    if sim.is_unit_active(missile_id):
      runtime = dict(sim.debug_get_missile_runtime_state(missile_id))
      observation_time_s = (step_idx + 1) * dt
      seeker_mode = int(runtime.get("seeker_mode", 0) or 0)
      seeker_mode_name = {0: "track", 1: "memory", 2: "ballistic"}.get(
        seeker_mode,
        "ballistic",
      )
      seeker_mode_sample_counts[seeker_mode_name] += 1
      if seeker_mode == 1 and first_memory_time_s is None:
        first_memory_time_s = observation_time_s
      if seeker_mode == 2 and first_ballistic_time_s is None:
        first_ballistic_time_s = observation_time_s
      filtered_bearing_deg = finite_float(runtime.get("filtered_bearing_deg", 0.0), 0.0)
      max_abs_filtered_bearing_deg = max(
        max_abs_filtered_bearing_deg,
        abs(filtered_bearing_deg),
      )
      last_runtime_observation = {
        "time_s": observation_time_s,
        "seeker_mode": seeker_mode,
        "seeker_mode_name": seeker_mode_name,
        "seeker_has_valid_track": bool(runtime.get("seeker_has_valid_track")),
        "terminal_seeker_active": bool(runtime.get("terminal_seeker_active")),
        "target_kinematics_valid": bool(runtime.get("target_kinematics_valid")),
        "target_measurement_fresh": bool(runtime.get("target_measurement_fresh")),
        "target_measurement_age_s": _finite_or_none(
          runtime.get("target_measurement_age_s")
        ),
        "filtered_bearing_deg": filtered_bearing_deg,
        "filtered_range_m": _finite_or_none(runtime.get("filtered_range_m")),
      }
      max_achieved_lateral_g = max(
        max_achieved_lateral_g,
        finite_float(runtime.get("achieved_lateral_accel_mps2", 0.0), 0.0) / 9.80665,
      )
      guidance_runtime_observation_count += 1
      acceleration_diagnostic_fields = (
        "guidance_capture_accel_mps2",
        "guidance_preclamp_accel_mps2",
        "guidance_postclamp_accel_mps2",
      )
      if all(field in runtime for field in acceleration_diagnostic_fields):
        capture_g = finite_float(runtime["guidance_capture_accel_mps2"], 0.0) / 9.80665
        preclamp_g = finite_float(runtime["guidance_preclamp_accel_mps2"], 0.0) / 9.80665
        postclamp_g = finite_float(runtime["guidance_postclamp_accel_mps2"], 0.0) / 9.80665
        max_capture_component_g = max(max_capture_component_g, capture_g)
        max_preclamp_command_g = max(max_preclamp_command_g, preclamp_g)
        max_postclamp_command_g = max(max_postclamp_command_g, postclamp_g)
        resolved_limit_g = finite_float(runtime.get("guidance_max_lateral_g", 0.0), 0.0)
        if resolved_limit_g > 0.0 and preclamp_g > resolved_limit_g + 1.0e-9:
          guidance_saturated_sample_count += 1
      else:
        guidance_runtime_missing_acceleration_diagnostics_count += 1
      if collect_guidance_runtime_trace and step_idx % trace_stride == 0:
        missile_pos = tuple(float(value) for value in sim.get_unit_position(missile_id))
        target_pos = tuple(float(value) for value in sim.get_unit_position(red_id))
        missile_velocity = tuple(float(value) for value in sim.get_unit_velocity(missile_id))
        target_velocity = tuple(float(value) for value in sim.get_unit_velocity(red_id))
        velocity_heading_deg = math.degrees(
          math.atan2(missile_velocity[0], missile_velocity[1])
        )
        guidance_runtime_trace.append(
          _guidance_runtime_trace_sample(
            runtime,
            time_s=(step_idx + 1) * dt,
            truth_distance_m=math.dist(missile_pos, target_pos),
            transform_heading_deg=float(sim.get_unit_heading(missile_id)),
            velocity_heading_deg=velocity_heading_deg,
            missile_position_m=missile_pos,
            missile_velocity_mps=missile_velocity,
            target_position_m=target_pos,
            target_velocity_mps=target_velocity,
            target_acceleration_mps2=(target_ax, target_ay, target_az),
          )
        )

  events = sim.export_recent_engagement_events()
  effect = _last_or_none(getattr(events, "effects_events", []))
  effect_summary = _event_effect_summary(effect)
  runtime_facade = _runtime_facade(effect)
  component_load_factor_rows = _component_load_factor_rows(
    effect,
    effect_summary,
    case_id=str(case_id),
  )
  nearest = _last_or_none(getattr(events, "nearest_approach_events", []))
  fuze = _last_or_none(getattr(events, "fuze_evaluation_events", []))
  stage_diagnostics = _stage_diagnostics_from_events(
    events,
    sim_time_s=time_s,
    step=step_idx,
    effect_summary=effect_summary,
    runtime_facade=runtime_facade,
  )
  decoupled_facade = _decoupled_facade(
    stage_diagnostics=stage_diagnostics,
    effect_summary=effect_summary,
    component_load_factor_rows=component_load_factor_rows,
    runtime_facade=runtime_facade,
  )
  guidance_runtime_summary = {
    "schema_version": "a2.guidance_runtime_summary.v1",
    "observation_count": guidance_runtime_observation_count,
    "seeker_fov_deg": seeker_fov_deg,
    "seeker_fov_half_angle_deg": seeker_fov_half_angle_deg,
    "track_memory_timeout_s": _finite_or_none(
      initial_missile_runtime.get("track_memory_timeout_s")
    ),
    "seeker_mode_sample_counts": seeker_mode_sample_counts,
    "first_memory_time_s": first_memory_time_s,
    "first_ballistic_time_s": first_ballistic_time_s,
    "first_detection_outside_fov_time_s": first_detection_outside_fov_time_s,
    "max_abs_detection_bearing_deg": max_abs_detection_bearing_deg,
    "max_detection_fov_excess_deg": max(
      0.0,
      max_abs_detection_bearing_deg - seeker_fov_half_angle_deg,
    ),
    "max_abs_filtered_bearing_deg": max_abs_filtered_bearing_deg,
    "max_seeker_fov_excess_deg": max(
      0.0,
      max_abs_filtered_bearing_deg - seeker_fov_half_angle_deg,
    ),
    "last_runtime_observation": last_runtime_observation,
  }
  result = {
    "case_id": str(case_id),
    "case_type": "aim120_offset_guidance",
    "range_m": float(range_m),
    "bearing_deg": float(bearing_deg),
    "seed": int(seed),
    "guidance_tuning_overrides": applied_guidance_tuning_overrides,
    "guidance_mechanism_profile": applied_guidance_mechanism_profile,
    "guidance_measurement_model": {
      "period_s": measurement_period_s,
      "bearing_noise_std_deg": bearing_noise_std_deg,
      "range_noise_std_m": range_noise_std_m,
    },
    "target_motion": {
      "model": "constant_acceleration",
      "initial_velocity_mps": [target_vx, target_vy, 0.0],
      "acceleration_mps2": [target_ax, target_ay, target_az],
      "acceleration_magnitude_mps2": math.sqrt(
        target_ax * target_ax + target_ay * target_ay + target_az * target_az
      ),
    },
    "missile_id": int(missile_id),
    "missile_runtime_projection": missile_runtime_projection,
    "resolved_guidance_runtime": resolved_guidance_runtime,
    "target_id": int(red_id),
    "target_active": bool(sim.is_unit_active(red_id)),
    "missile_active": bool(sim.is_unit_active(missile_id)),
    "sim_time_s": float(time_s),
    "step": int(step_idx),
    "truth_min_distance_m": _finite_or_none(min_truth_distance_m),
    "nearest_miss_distance_m": _float_attr(nearest, "miss_distance_m"),
    "nearest_reason": _str_attr(getattr(nearest, "header", None), "reason"),
    "fuze_reason": _str_attr(getattr(fuze, "header", None), "reason"),
    "fuze_triggered": _bool_attr(fuze, "triggered"),
    "fuze_expected_detonation_probability": _float_attr(
      fuze,
      "expected_detonation_probability",
    ),
    "max_achieved_lateral_g": max_achieved_lateral_g,
    "max_capture_component_g": max_capture_component_g,
    "max_preclamp_command_g": max_preclamp_command_g,
    "max_postclamp_command_g": max_postclamp_command_g,
    "guidance_runtime_observation_count": guidance_runtime_observation_count,
    "guidance_runtime_summary": guidance_runtime_summary,
    "guidance_runtime_missing_acceleration_diagnostics_count": (
      guidance_runtime_missing_acceleration_diagnostics_count
    ),
    "guidance_saturated_sample_count": guidance_saturated_sample_count,
    "guidance_saturation_fraction": (
      guidance_saturated_sample_count / guidance_runtime_observation_count
      if guidance_runtime_observation_count > 0
      else 0.0
    ),
    "effect": effect_summary,
    "runtime_facade": runtime_facade,
    "component_load_factor_rows": component_load_factor_rows,
    "component_load_factor_summary": _component_load_factor_summary(
      component_load_factor_rows
    ),
    "decoupled_facade": decoupled_facade,
    **stage_diagnostics,
  }
  if collect_guidance_runtime_trace:
    result["guidance_runtime_trace"] = guidance_runtime_trace
  return result

def run_proximity_case(
  *,
  database_path: Path = DEFAULT_DATABASE_PATH,
  distance_m: float,
  family: str = "blast_fragmentation",
  damage: float = 180.0,
  radius: float = 15.0,
  mass_kg: float = 18.144,
  seed: int = 20260621,
) -> dict[str, Any]:
  sim = _make_kernel(database_path, seed=seed)
  attacker_id, target_id = _spawn_structured_f16_pair(sim)
  local_point = (0.0, float(distance_m), 0.0)
  velocity = missile_velocity_toward_origin(local_point)
  ok = sim.debug_apply_profiled_local_proximity_hit_with_velocity(
    attacker_id,
    target_id,
    float(local_point[0]),
    float(local_point[1]),
    float(local_point[2]),
    _make_warhead_profile(family, damage=damage, radius=radius, mass_kg=mass_kg),
    float(velocity[0]),
    float(velocity[1]),
    float(velocity[2]),
  )
  if not ok:
    raise RuntimeError(f"profiled proximity hit failed at {distance_m} m")

  # Let consequence/structural systems consume the immediate component state.
  sim.step()
  events = sim.export_recent_engagement_events()
  effect = _last_or_none(getattr(events, "effects_events", []))
  effect_summary = _event_effect_summary(effect)
  runtime_facade = _runtime_facade(effect)
  component_load_factor_rows = _component_load_factor_rows(
    effect,
    effect_summary,
    case_id=f"{family}_{distance_m:g}m",
  )
  stage_diagnostics = _stage_diagnostics_from_events(
    events,
    sim_time_s=float(sim.get_time_step()),
    step=1,
    effect_summary=effect_summary,
    runtime_facade=runtime_facade,
  )
  decoupled_facade = _decoupled_facade(
    stage_diagnostics=stage_diagnostics,
    effect_summary=effect_summary,
    component_load_factor_rows=component_load_factor_rows,
    runtime_facade=runtime_facade,
  )
  return {
    "case_id": f"{family}_{distance_m:g}m",
    "case_type": "profiled_local_proximity",
    "distance_m": float(distance_m),
    "family": str(family),
    "damage": float(damage),
    "radius_m": float(radius),
    "mass_kg": float(mass_kg),
    "seed": int(seed),
    "target_active": bool(sim.is_unit_active(target_id)),
    "effect": effect_summary,
    "runtime_facade": runtime_facade,
    "component_load_factor_rows": component_load_factor_rows,
    "component_load_factor_summary": _component_load_factor_summary(
      component_load_factor_rows
    ),
    "decoupled_facade": decoupled_facade,
    **stage_diagnostics,
  }

def generate_physical_report(
  *,
  database_path: Path = DEFAULT_DATABASE_PATH,
  guidance_cases: tuple[dict[str, Any], ...] = DEFAULT_GUIDANCE_CASES,
  proximity_distances_m: tuple[float, ...] = DEFAULT_PROXIMITY_DISTANCES_M,
  include_guidance: bool = True,
  include_proximity: bool = True,
  seed: int = 20260621,
) -> dict[str, Any]:
  """Run physical experiments without reading evidence or projecting study status."""
  guidance_results = [
    run_guidance_case(
      database_path=database_path,
      case_id=str(case["case_id"]),
      range_m=float(case["range_m"]),
      bearing_deg=float(case["bearing_deg"]),
      seed=seed,
      target_acceleration_mps2=tuple(
        float(value)
        for value in case.get("target_acceleration_mps2", (0.0, 0.0, 0.0))
      ),
    )
    for case in tuple(guidance_cases)
  ] if include_guidance else []
  proximity_results = [
    run_proximity_case(
      database_path=database_path,
      distance_m=float(distance),
      seed=seed,
    )
    for distance in tuple(proximity_distances_m)
  ] if include_proximity else []
  scalar_ledger = [
    row
    for case in [*guidance_results, *proximity_results]
    for row in list(case.get("scalar_coupling_ledger", []) or [])
  ]
  component_load_factor_rows = [
    row
    for case in [*guidance_results, *proximity_results]
    for row in list(case.get("component_load_factor_rows", []) or [])
  ]
  all_cases = [*guidance_results, *proximity_results]
  scalar_summary = _scalar_coupling_summary(scalar_ledger)
  component_load_factor_summary = _component_load_factor_summary(component_load_factor_rows)
  decoupled_facade_summary = _facade_summary(all_cases)
  report = {
    "schema_version": SCHEMA_VERSION,
    "status": "generated",
    "database_path": str(database_path),
    "seed": int(seed),
    "authority_boundary": {
      "runtime_dto_authority": True,
      "runtime_parameter_retuning": False,
      "default_database_modified": False,
      "real_world_pk": False,
      "deterministic_fuze_authority": False,
      "calibration_authority": False,
    },
    "guidance_case_count": len(guidance_results),
    "proximity_case_count": len(proximity_results),
    "scalar_coupling_summary": scalar_summary,
    "component_load_factor_summary": component_load_factor_summary,
    "decoupled_facade_summary": decoupled_facade_summary,
    "guidance_cases": guidance_results,
    "proximity_sweep": proximity_results,
  }
  return report
