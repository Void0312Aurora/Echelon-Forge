from __future__ import annotations


from python.runtime_bootstrap import ensure_repo_imports
from python.runtime_bootstrap import resolve_repo_path


ensure_repo_imports()

import ef_py # noqa: E402




def _make_detection(target_id: int, *, range_m: float = 1500.0) -> ef_py.Detection:
  detection = ef_py.Detection()
  detection.target_id = int(target_id)
  detection.range = float(range_m)
  detection.bearing = 0.0
  detection.elevation = 0.0
  detection.closing_speed = 0.0
  detection.signal_strength = 1.0
  detection.detection_prob_used = 0.9
  detection.sensor_type = int(ef_py.SensorType.Radar)
  detection.local_sensor_hit = True
  detection.timestamp = 0.0
  return detection


def test_recent_effects_damage_and_trace_refs_are_diagnostics_runtime_scoped() -> None:
  runtime = ef_py.WorldBatchRuntime(2)
  assert runtime.load_database(resolve_repo_path("examples", "config", "database"))

  world = runtime.world_raw_quarantine(1)
  attacker_id = int(
    world.spawn_unit(
      ef_py.Side.Blue,
      "Aircraft",
      0.0,
      0.0,
      1000.0,
      0.0,
      0.0,
      0.0,
      0.0,
      100.0,
      0.0,
    )
  )
  target_id = int(
    world.spawn_unit(
      ef_py.Side.Red,
      "DDG-51_Flight_I_USS_Arleigh_Burke",
      0.0,
      1500.0,
      0.0,
      180.0,
      0.0,
      0.0,
      0.0,
      0.0,
      0.0,
    )
  )
  world.set_contact_list(attacker_id, [_make_detection(target_id)])
  assert world.debug_apply_proximity_hit(attacker_id, target_id, 120.0, 80.0)

  recent = world.export_recent_engagement_events()

  assert len(recent.effects_events) == 1
  assert len(recent.damage_reports) == 1
  assert len(recent.diagnostics_traces) == 1
  assert int(recent.effects_events[0].target.entity_id) == target_id
  assert int(recent.damage_reports[0].target.entity_id) == target_id
  assert recent.effects_events[0].producer_node_id == ""
  assert recent.damage_reports[0].producer_node_id == ""
