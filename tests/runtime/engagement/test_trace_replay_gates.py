from __future__ import annotations

from python.runtime_bootstrap import ensure_repo_imports
from python.runtime_bootstrap import resolve_repo_path


ensure_repo_imports()

import ef_py # noqa: E402


_DB_PATH = resolve_repo_path("examples", "config", "database")


def _engagement_ref(world_index: int, entity_id: int) -> ef_py.EngagementEntityRef:
  ref = ef_py.EngagementEntityRef()
  ref.world_index = int(world_index)
  ref.entity_id = int(entity_id)
  return ref


def _world_ref(world_index: int, entity_id: int) -> ef_py.WorldEntityRef:
  ref = ef_py.WorldEntityRef()
  ref.world_index = int(world_index)
  ref.entity_id = int(entity_id)
  return ref


def _make_spawn_request(
  *,
  side: object,
  type_name: str,
  entity_name: str,
  y: float,
  heading: float,
  vy: float,
  is_agent: bool,
) -> ef_py.WorldSpawnRequest:
  spawn = ef_py.WorldSpawnRequest()
  spawn.world_index = 0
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


def _make_window_launch_packet() -> tuple[ef_py.EngagementEventPacket, int, int, int]:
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
      side=ef_py.Side.Blue,
      type_name="F-16C_Block50",
      entity_name="Blue",
      y=0.0,
      heading=0.0,
      vy=250.0,
      is_agent=True,
    ),
    _make_spawn_request(
      side=ef_py.Side.Red,
      type_name="Aircraft",
      entity_name="Red",
      y=30000.0,
      heading=180.0,
      vy=-250.0,
      is_agent=False,
    )
  ]
  setup.time_steps = [0.05]
  setup_result = facade.apply_world_setup(setup)
  shooter_id = int(setup_result.entity_ids[0])
  target_id = int(setup_result.entity_ids[1])

  for _ in range(80):
    facade.step_batch()
    obs = facade.get_agent_observations_batch([_world_ref(0, shooter_id)])[0]
    if any(int(track.id) == target_id for track in getattr(obs, "contacts", [])):
      break
  else:
    raise AssertionError("expected facade observation helper to expose a target contact")

  request = ef_py.RuntimeWindowRequest()
  request.window_id = f"window:trace_replay:{shooter_id}"
  request.world_id = 0
  request.source_time_s = 10.0
  observation_request = ef_py.ObservationBatchRequest()
  observation_request.refs = [_world_ref(0, shooter_id)]
  observation_request.include_agent_observations = True
  request.observation_request = observation_request
  engagement_request = ef_py.EngagementBatchRequest()
  engagement_request.refs = [_engagement_ref(0, shooter_id)]
  engagement_request.include_track_packets = True
  engagement_request.include_diagnostics_traces = True
  request.engagement_request = engagement_request
  request.export_observation = True
  request.export_engagement = True
  request.export_diagnostics = True

  action_request = ef_py.RuntimeWindowActionRequest()
  action_request.source_layer = "trace_replay_gate_test"
  action_request.input_snapshot_version = f"obs:0:{shooter_id}"
  action_request.action_intent.source_id = f"test:fire:{shooter_id}"
  action_request.action_intent.effective_time_s = request.source_time_s
  action_request.action_intent.valid_until_s = request.source_time_s + 1.0
  action_request.action_intent.target.world_index = 0
  action_request.action_intent.target.entity_id = int(shooter_id)
  action_request.action_intent.action_family = "direct_control"
  action_request.action_intent.merge_policy = "last_write_wins"
  action_request.action_intent.action_interface.kind = "PilotActionAssignment"
  action_request.action_intent.action_interface.payload_type = "pilot_action"
  action_request.action_intent.has_pilot_action = True
  action_request.action_intent.pilot_action = _make_pilot_fire_action()
  action_request.action_intent.has_mission_command = True
  action_request.action_intent.mission_command = _make_authorized_release_command(
    shooter_id,
    target_id,
  )
  request.action_requests = [action_request]

  packet = facade.run_window(request).engagement_packet
  launch = next(event for event in packet.launch_events if int(event.spawned_munition.entity_id) > 0)
  return packet, shooter_id, target_id, int(launch.spawned_munition.entity_id)


def _ids(values: object, attr: str) -> list[int]:
  return [int(getattr(value, attr)) for value in values]


def test_current_trace_ancestry_is_linkable_with_replay_sortable_ids() -> None:
  packet, _, _target_id, missile_id = _make_window_launch_packet()

  launch_ids = _ids(packet.launch_events, "event_id")
  trace_ids = _ids(packet.diagnostics_traces, "trace_id")

  assert launch_ids == sorted(launch_ids)
  assert trace_ids == sorted(trace_ids)

  assert len(packet.launch_events) == 1
  assert len(packet.diagnostics_traces) >= 2

  launch = packet.launch_events[0]
  assert int(launch.event_id) > 0
  assert int(launch.request_id) > 0
  assert bool(launch.accepted)
  assert bool(launch.has_spawned_munition)
  assert int(launch.spawned_munition.entity_id) == missile_id
  assert float(launch.event_time_s) >= 0.0

  launch_trace = next(
    trace
    for trace in packet.diagnostics_traces
    if int(trace.launch_event_id) == int(launch.event_id)
  )
  assert int(launch_trace.trace_id) > 0
  assert int(launch_trace.chain_id) == int(launch.event_id)
  assert int(launch_trace.launch_request_id) == int(launch.request_id)
  assert int(launch_trace.munition.entity_id) == missile_id

  assert packet.track_packets
  assert all(int(track.track_id) > 0 for track in packet.track_packets)
  assert all(int(track.snapshot_version) > 0 for track in packet.track_packets)
  assert all(float(track.source_time_s) >= 0.0 for track in packet.track_packets)


def _make_naval_window_launch_packet() -> tuple[ef_py.EngagementEventPacket, int, int, int]:
  kernel = ef_py.SimulationKernel()
  kernel.reset(20261261)
  kernel.set_time_step(0.5)
  assert kernel.load_database(_DB_PATH)
  ddg = int(kernel.spawn_unit(
    ef_py.Side.Blue,
    "DDG-51_Flight_I_USS_Arleigh_Burke",
    0.0,
    0.0,
    0.0,
    heading=0.0,
    pitch=0.0,
    roll=0.0,
    vx=0.0,
    vy=0.0,
    vz=0.0,
  ))
  red_air = int(kernel.spawn_unit(
    ef_py.Side.Red,
    "Aircraft",
    0.0,
    25_000.0,
    2_000.0,
    heading=180.0,
    pitch=0.0,
    roll=0.0,
    vx=0.0,
    vy=-200.0,
    vz=0.0,
  ))
  det = ef_py.Detection()
  det.target_id = red_air
  det.range = 25_000.0
  det.bearing = 0.0
  det.elevation = 4.0
  det.closing_speed = 200.0
  det.signal_strength = 1.0
  det.sensor_type = int(ef_py.SensorType.Radar)
  det.local_sensor_hit = True
  for index in range(3):
    det.timestamp = float(index) * 0.5
    kernel.set_contact_list(ddg, [det])
    kernel.step()
  mission = ef_py.MissionCommand()
  mission.active = True
  mission.command_code = 36
  mission.roe_state = 2
  mission.authorization_to_fire = True
  mission.assigned_target_id = red_air
  mission.engagement_authority_holder_id = ddg
  kernel.set_mission_command(ddg, mission)
  det.timestamp = 1.5
  kernel.set_contact_list(ddg, [det])
  kernel.step()
  packet = kernel.export_recent_engagement_events()
  launch = next(
    event for event in packet.launch_events
    if str(event.selected_munition) == "naval:vls_sam" and int(event.spawned_munition.entity_id) > 0
  )
  return packet, ddg, red_air, int(launch.spawned_munition.entity_id)


def test_naval_trace_replay_is_deterministic_for_same_seed_and_window() -> None:
  first_packet, first_shooter, first_target, first_missile = _make_naval_window_launch_packet()
  second_packet, second_shooter, second_target, second_missile = _make_naval_window_launch_packet()
  assert first_shooter == second_shooter
  assert first_target == second_target
  assert first_missile == second_missile
  assert len(first_packet.launch_events) >= 1
  assert _ids(first_packet.launch_events, "event_id") == _ids(second_packet.launch_events, "event_id")
  assert _ids(first_packet.diagnostics_traces, "trace_id") == _ids(second_packet.diagnostics_traces, "trace_id")
  assert [str(event.selected_munition) for event in first_packet.launch_events] == [
    str(event.selected_munition) for event in second_packet.launch_events
  ]


def test_current_trace_replay_gates_observation_packet_metadata_stays_explicit_and_separate() -> None:
  engagement_packet = ef_py.EngagementEventPacket()
  observation_packet = ef_py.ObservationBatchPacket()
  diagnostics_trace = ef_py.DiagnosticsTrace()
  facade = ef_py.RuntimeFacade(1)

  for field in (
    "snapshot_version",
    "barrier_id",
    "barrier_sequence",
    "barrier_detail",
    "source_time_s",
    "producer_node_id",
  ):
    assert hasattr(engagement_packet, field)

  for field in ("snapshot_version", "barrier_id", "source_time_s"):
    assert hasattr(observation_packet, field)

  for field in (
    "observation_packet_version",
    "source_snapshot_version",
    "barrier_id",
    "barrier_detail",
    "source_time_s",
    "source_node_id",
    "export_node_id",
  ):
    assert hasattr(diagnostics_trace, field)

  assert observation_packet.barrier_id == "export"
  assert int(observation_packet.snapshot_version) == 0
  assert float(observation_packet.source_time_s) == 0.0
  assert engagement_packet.barrier_id == "export"
  assert int(engagement_packet.barrier_sequence) == 0
  assert engagement_packet.barrier_detail == "maintained_facade_export"
  assert diagnostics_trace.barrier_id == "export"

  assert hasattr(engagement_packet, "diagnostics_traces")
  for method in (
    "export_diagnostics_packet",
    "export_diagnostics_trace_packet",
    "get_diagnostics_traces",
  ):
    assert not hasattr(facade, method)

  assert hasattr(facade, "export_diagnostics_traces")
