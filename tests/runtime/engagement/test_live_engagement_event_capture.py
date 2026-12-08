from __future__ import annotations

import re
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path


@pytest.fixture
def _native_runtime():
  global ef_py
  ensure_repo_imports()
  import ef_py


_DB_PATH = resolve_repo_path("examples", "config", "database")


def _read(path: str) -> str:
  return Path(resolve_repo_path(path)).read_text(encoding="utf-8")


def _contains_cpp_fragment(text: str, fragment: str) -> bool:
  normalized_text = re.sub(r"\s+", " ", text)
  normalized_fragment = re.sub(r"\s+", " ", fragment)
  return normalized_fragment in normalized_text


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
  raise AssertionError(f"could not extract block for {signature}")


@pytest.mark.static_check
def test_guidance_timeout_records_terminal_negative_event_before_destroying_missile() -> None:
  guidance = _read("src/models/weapons/default_guidance_model.cpp")
  store_impl = _read("src/core/engine/simulation_kernel_engagement_event_store.cpp")

  assert "core/interfaces/engagement_event_recorder.h" in guidance
  assert "void record_missile_timeout_event(" in guidance
  assert _contains_cpp_fragment(guidance, 'constexpr const char *kOutcomeState = "missile_timeout";')
  assert 'nearest.header.reason = kReason;' in guidance
  assert 'fuze.failure_reason = kReason;' in guidance
  assert "effects.trigger_type = std::string(kLethalityReasonMissileTimeout);" in guidance
  assert "effects.outcome_state = kOutcomeState;" in guidance

  timeout_block = _extract_function_block(
    guidance,
    "if (missile.max_flight_time_s > 0.0 &&",
  )
  timeout_call = (
    "record_missile_timeout_event(world, missile_entity, transform, velocity, missile, current_time);"
  )
  assert _contains_cpp_fragment(timeout_block, timeout_call)
  assert "missile_entity.destruct();" in timeout_block
  normalized_timeout_block = re.sub(r"\s+", " ", timeout_block)
  assert normalized_timeout_block.index("record_missile_timeout_event(") < normalized_timeout_block.index(
    "missile_entity.destruct();"
  )

  assert "effects.outcome_state != std::string(kLethalityReasonMissileTimeout)" in store_impl


def _engagement_ref(world_index: int, entity_id: int) -> ef_py.EngagementEntityRef:
  ref = ef_py.EngagementEntityRef()
  ref.world_index = world_index
  ref.entity_id = entity_id
  return ref


def _make_detection(target_id: int, *, range_m: float = 30000.0) -> ef_py.Detection:
  detection = ef_py.Detection()
  detection.target_id = int(target_id)
  detection.range = float(range_m)
  detection.bearing = 0.0
  detection.elevation = 0.0
  detection.closing_speed = 500.0
  detection.signal_strength = 1.0
  detection.detection_prob_used = 0.9
  detection.sensor_type = int(ef_py.SensorType.Radar)
  detection.local_sensor_hit = True
  detection.timestamp = 0.0
  return detection


def _world_ref(world_index: int, entity_id: int) -> ef_py.WorldEntityRef:
  ref = ef_py.WorldEntityRef()
  ref.world_index = int(world_index)
  ref.entity_id = int(entity_id)
  return ref


def _make_spawn_request(
  *,
  world_index: int,
  side: object,
  type_name: str,
  entity_name: str,
  y: float,
  heading: float,
  vy: float,
  is_agent: bool,
) -> ef_py.WorldSpawnRequest:
  spawn = ef_py.WorldSpawnRequest()
  spawn.world_index = int(world_index)
  spawn.side = side
  spawn.type_name = type_name
  spawn.entity_name = entity_name
  spawn.is_agent = bool(is_agent)
  spawn.x = 0.0
  spawn.y = float(y)
  spawn.z = 5000.0
  spawn.heading = float(heading)
  spawn.vy = float(vy)
  spawn.ammo_override_enabled = True
  spawn.missiles_remaining = 4
  spawn.max_missiles = 4
  spawn.weapon_cooldown_override_enabled = True
  spawn.weapon_cooldown_s = 0.0
  spawn.weapon_last_fire_time = -1.0
  return spawn


def _make_pilot_fire_action() -> ef_py.PilotAction:
  action = ef_py.PilotAction()
  action.active = True
  action.master_arm = True
  action.fire_weapon = True
  action.throttle = 0.8
  return action


def _make_authorized_release_command(shooter_id: int, target_id: int) -> ef_py.MissionCommand:
  command = ef_py.MissionCommand()
  command.active = True
  command.authorization_to_fire = True
  command.assigned_target_id = int(target_id)
  command.engagement_authority_holder_id = int(shooter_id)
  return command


def _make_research_warhead_profile(
  family: str = "blast_fragmentation",
  *,
  damage: float = 90.0,
  radius: float = 35.0,
) -> ef_py.WarheadProfile:
  profile = ef_py.WarheadProfile()
  profile.family = family
  profile.mass_kg = 12.0
  profile.lethal_radius_m = float(radius)
  profile.damage_scalar = float(damage)
  profile.synthetic = False
  profile.damage_scalar_synthetic = False
  profile.provenance = "test_generic_research_profile"
  return profile


def _make_facade_window_launch() -> tuple[ef_py.RuntimeFacade, int, int, int]:
  facade = ef_py.RuntimeFacade(1)
  if not facade.load_database(_DB_PATH):
    raise AssertionError("failed to load runtime database")

  setup = ef_py.BatchWorldSetupRequest()
  setup.seeds = [123]
  terrain = ef_py.WorldTerrainAssignment()
  terrain.world_index = 0
  terrain.terrain_type = "flat"
  wind = ef_py.WorldWindAssignment()
  wind.world_index = 0
  setup.terrain_assignments = [terrain]
  setup.wind_assignments = [wind]
  setup.spawn_requests = [
    _make_spawn_request(
      world_index=0,
      side=ef_py.Side.Blue,
      type_name="F-16C_Block50",
      entity_name="Blue",
      y=0.0,
      heading=0.0,
      vy=250.0,
      is_agent=True,
    ),
    _make_spawn_request(
      world_index=0,
      side=ef_py.Side.Red,
      type_name="Aircraft",
      entity_name="Red",
      y=30000.0,
      heading=180.0,
      vy=-250.0,
      is_agent=False,
    ),
  ]
  setup.time_steps = [0.05]
  setup_result = facade.apply_world_setup(setup)
  blue_id = int(setup_result.entity_ids[0])
  red_id = int(setup_result.entity_ids[1])

  for _ in range(80):
    facade.step_batch()
    obs = facade.get_agent_observations_batch([_world_ref(0, blue_id)])[0]
    if any(int(track.id) == red_id for track in getattr(obs, "contacts", [])):
      break
  else:
    raise AssertionError("expected facade observation helper to expose a target contact")

  request = ef_py.RuntimeWindowRequest()
  request.window_id = f"window:live_engagement:{blue_id}"
  request.world_id = 0
  request.source_time_s = 10.0
  observation_request = ef_py.ObservationBatchRequest()
  observation_request.refs = [_world_ref(0, blue_id)]
  observation_request.include_agent_observations = True
  request.observation_request = observation_request
  engagement_request = ef_py.EngagementBatchRequest()
  engagement_request.refs = [_engagement_ref(0, blue_id)]
  engagement_request.trace_ids = [95001, 95002]
  engagement_request.include_track_packets = False
  engagement_request.include_diagnostics_traces = True
  request.engagement_request = engagement_request
  request.export_observation = True
  request.export_engagement = True
  request.export_diagnostics = True

  action_request = ef_py.RuntimeWindowActionRequest()
  action_request.source_layer = "live_engagement_event_capture_test"
  action_request.input_snapshot_version = f"obs:0:{blue_id}"
  action_request.action_intent.source_id = f"test:fire:{blue_id}"
  action_request.action_intent.effective_time_s = request.source_time_s
  action_request.action_intent.valid_until_s = request.source_time_s + 1.0
  action_request.action_intent.target.world_index = 0
  action_request.action_intent.target.entity_id = int(blue_id)
  action_request.action_intent.action_family = "direct_control"
  action_request.action_intent.merge_policy = "last_write_wins"
  action_request.action_intent.action_interface.kind = "PilotActionAssignment"
  action_request.action_intent.action_interface.payload_type = "pilot_action"
  action_request.action_intent.has_pilot_action = True
  action_request.action_intent.pilot_action = _make_pilot_fire_action()
  action_request.action_intent.has_mission_command = True
  action_request.action_intent.mission_command = _make_authorized_release_command(
    blue_id,
    red_id,
  )
  request.action_requests = [action_request]

  result = facade.run_window(request)
  launch = next(
    event for event in result.engagement_packet.launch_events if int(event.spawned_munition.entity_id) > 0
  )
  return facade, blue_id, red_id, int(launch.spawned_munition.entity_id)


def _make_air_fixture() -> tuple[ef_py.SimulationKernel, int, int]:
  sim = ef_py.SimulationKernel()
  if not sim.load_database(_DB_PATH):
    raise AssertionError("failed to load runtime database")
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
      "Aircraft",
      0.0,
      30000.0,
      5000.0,
      180.0,
      0.0,
      0.0,
      0.0,
      -250.0,
      0.0,
    )
  )
  sim.set_unit_ammo(blue_id, 4, 4)
  sim.set_weapon_cooldown(blue_id, 0.0, -1.0)
  sim.set_contact_list(blue_id, [_make_detection(red_id)])
  return sim, blue_id, red_id


@pytest.mark.usefixtures("_native_runtime")
def test_recent_engagement_events_are_exported_and_reset_clears_them() -> None:
  sim, blue_id, red_id = _make_air_fixture()

  missile_id = int(sim.fire_missile(blue_id, red_id))
  assert missile_id > 0

  events = sim.export_recent_engagement_events()
  assert len(events.launch_events) == 1
  assert events.launch_events[0].accepted
  assert int(events.launch_events[0].spawned_munition.entity_id) == missile_id
  assert int(events.launch_events[0].ammo_delta) == -1
  assert len(events.diagnostics_traces) >= 1
  assert int(events.diagnostics_traces[0].launch_event_id) == int(events.launch_events[0].event_id)

  sim.reset(999)
  cleared = sim.export_recent_engagement_events()
  assert list(cleared.launch_events) == []
  assert list(cleared.effects_events) == []
  assert list(cleared.damage_reports) == []
  assert list(cleared.diagnostics_traces) == []


@pytest.mark.usefixtures("_native_runtime")
def test_debug_damage_records_effects_damage_and_trace_reports() -> None:
  sim = ef_py.SimulationKernel()
  sim.reset(770)
  if not sim.load_database(_DB_PATH):
    raise AssertionError("failed to load runtime database")

  attacker_id = int(
    sim.spawn_unit(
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
    sim.spawn_unit(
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

  assert sim.debug_apply_proximity_hit(attacker_id, target_id, 120.0, 80.0)
  events = sim.export_recent_engagement_events()
  assert len(events.effects_events) == 1
  assert len(events.warhead_mechanism_events) == 1
  assert len(events.spatial_coverage_events) == 1
  assert list(events.component_load_events) == []
  assert len(events.damage_reports) == 1
  assert len(events.diagnostics_traces) == 1
  effects = events.effects_events[0]
  warhead = events.warhead_mechanism_events[0]
  spatial = events.spatial_coverage_events[0]
  assert int(effects.target.entity_id) == target_id
  assert str(effects.outcome_state) == "hit"
  assert int(warhead.header.parent_event_id) == int(effects.event_id)
  assert int(spatial.header.parent_event_id) == int(effects.event_id)
  assert str(warhead.header.stage) == "warhead_mechanism"
  assert str(spatial.header.stage) == "spatial_coverage"
  assert str(warhead.header.fidelity_mode) == "research_runtime"
  assert str(warhead.header.evidence_level) == "engineering_assumption"
  assert str(warhead.header.reason).startswith("generic_research_")
  assert str(spatial.header.reason) == "generic_research_spatial_projection"
  assert float(warhead.fragment_energy_j) == float(effects.mechanism_fragment_energy_j)
  assert float(warhead.blast_overpressure_kpa) == float(effects.mechanism_blast_overpressure_kpa)
  assert int(spatial.sample_count) == int(effects.warhead_spatial_sample_count)
  assert int(spatial.projected_hitbox_count) == int(effects.projected_hitbox_count)
  assert int(events.damage_reports[0].target.entity_id) == target_id
  assert int(events.damage_reports[0].source_event_id) == int(effects.event_id)
  assert float(events.damage_reports[0].hp_delta) < 0.0
  assert int(events.diagnostics_traces[0].effects_event_id) == int(effects.event_id)
  assert int(events.diagnostics_traces[0].damage_report_id) == int(events.damage_reports[0].report_id)


@pytest.mark.usefixtures("_native_runtime")
def test_profiled_air_hit_records_standard_component_load_events() -> None:
  sim = ef_py.SimulationKernel()
  sim.reset(771)
  if not sim.load_database(_DB_PATH):
    raise AssertionError("failed to load runtime database")

  attacker_id = int(
    sim.spawn_unit(
      ef_py.Side.Blue,
      "Aircraft",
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
      1000.0,
      5000.0,
      180.0,
      0.0,
      0.0,
      0.0,
      -200.0,
      0.0,
    )
  )

  assert sim.debug_apply_profiled_local_proximity_hit_with_velocity(
    attacker_id,
    target_id,
    -0.8,
    6.0,
    0.0,
    _make_research_warhead_profile(),
    900.0,
    -250.0,
    0.0,
  )
  events = sim.export_recent_engagement_events()
  assert len(events.effects_events) == 1
  effects = events.effects_events[0]
  source_rows = [
    row
    for row in effects.component_mechanism_load_rows
    if str(row.component_name) or str(row.component_system)
  ]
  component_loads = list(events.component_load_events)
  assert source_rows
  assert len(component_loads) == len(source_rows)

  first_row = source_rows[0]
  first_load = component_loads[0]
  assert int(first_load.header.parent_event_id) == int(effects.event_id)
  assert int(first_load.header.chain_id) == int(effects.event_id)
  assert str(first_load.header.stage) == "component_load"
  assert str(first_load.header.fidelity_mode) == "research_runtime"
  assert str(first_load.header.evidence_level) == "engineering_assumption"
  assert str(first_load.header.reason) == "generic_research_component_load_projection"
  assert str(first_load.component_name) == str(first_row.component_name)
  assert str(first_load.component_system) == str(first_row.component_system)
  assert bool(first_load.direct_hit) == bool(first_row.direct_hit)
  assert float(first_load.distance_m) == float(first_row.distance_m)
  assert float(first_load.effect_scale) == float(first_row.effect_scale)
  assert float(first_load.fragment_energy_j) == float(first_row.mechanism_fragment_energy_j)
  assert float(first_load.blast_overpressure_kpa) == float(
    first_row.mechanism_blast_overpressure_kpa
  )
  assert str(first_load.load_source) in {"direct_component_hit", "spatial_component_projection"}


@pytest.mark.usefixtures("_native_runtime")
def test_facade_exports_recent_live_engagement_events_from_maintained_window_path() -> None:
  facade, blue_id, _, missile_id = _make_facade_window_launch()
  request = ef_py.EngagementBatchRequest()
  request.refs = [_engagement_ref(0, blue_id)]
  request.include_track_packets = False
  request.include_diagnostics_traces = True
  packet = facade.export_engagement_event_packet(request)

  assert len(packet.launch_events) == 1
  assert int(packet.launch_events[0].spawned_munition.entity_id) == missile_id
  assert len(packet.diagnostics_traces) >= 1
  assert any(
    int(trace.launch_event_id) == int(packet.launch_events[0].event_id)
    for trace in packet.diagnostics_traces
  )


@pytest.mark.usefixtures("_native_runtime")
def test_facade_dedicated_diagnostics_surface_exports_recent_and_observation_trace_rows() -> None:
  facade, blue_id, red_id, missile_id = _make_facade_window_launch()
  request = ef_py.EngagementBatchRequest()
  request.refs = [_engagement_ref(0, blue_id)]
  request.trace_ids = [95001, 95002]
  request.include_track_packets = False
  request.include_diagnostics_traces = True
  traces = facade.export_diagnostics_traces(request)

  assert len(traces) >= 2
  assert any(int(trace.launch_event_id) > 0 for trace in traces)
  assert any(int(trace.track_id) == red_id for trace in traces)
  assert any(int(trace.munition.entity_id) == missile_id for trace in traces)
