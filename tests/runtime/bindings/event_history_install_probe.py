"""Read real window events after single-World restore, from source or an installed wheel."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import zipfile

import ef_py


def engagement_ref(world_index: int, entity_id: int) -> ef_py.EngagementEntityRef:
  ref = ef_py.EngagementEntityRef()
  ref.world_index = world_index
  ref.entity_id = entity_id
  return ref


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


def make_facade_window_launch(*, database: str | None) -> tuple[ef_py.RuntimeFacade, int, int, int]:
  facade = ef_py.RuntimeFacade(1)
  if database is not None and not facade.load_database(database):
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
      type_name="F-16C_Block50" if database is not None else "Aircraft",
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
      y=30000.0 if database is not None else 12000.0,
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
  engagement_request.refs = [engagement_ref(0, blue_id)]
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
  packet = result.engagement_packet
  if database is None:
    # The built-in command link delivers after 0.2 s. Advance the remaining
    # fixed steps without resubmitting the action or editing the recorder.
    for _ in range(3):
      if packet.launch_events:
        break
      facade.step_batch()
      packet = facade.export_engagement_event_packet(engagement_request)
  assert len(packet.launch_events) == 1
  launch = packet.launch_events[0]
  assert launch.has_spawned_munition and int(launch.spawned_munition.entity_id) > 0
  return facade, blue_id, red_id, int(launch.spawned_munition.entity_id)


def fidelity_request(*, families=None, evidence=None):
  baseline = ef_py.make_exact_evaluation_cpu_reference_fidelity_request()
  request = ef_py.RuntimeFidelityRequest()
  request.request_label = baseline.request_label
  request.backend_profile_id = baseline.backend_profile_id
  request.parity_budget_ref = baseline.parity_budget_ref
  request.provider_family = "reference_cpu"
  request.validation_gate = baseline.validation_gate
  request.model_family_scope = baseline.model_family_scope if families is None else families
  request.facade_evidence_refs = baseline.facade_evidence_refs if evidence is None else evidence
  return request


def exercise_fidelity_admission() -> None:
  facade = ef_py.RuntimeFacade(1)
  expected = facade.native_snapshot_expectation(0)
  assert not ef_py.RuntimeFacade(0).maintained_stage_node_manifests()
  stages = {item.node_id: item for item in facade.maintained_stage_node_manifests()}
  assert set(stages) == {"fire_control_launch.v1", "effects_damage.v1", "observation_export.v1"}
  exporter = stages["observation_export.v1"]
  assert isinstance(exporter, ef_py.StageNodeManifest)
  assert exporter.write_state_shards == ["observation"]
  exporter.write_state_shards = ["damage"]
  assert facade.admit_fidelity_request(fidelity_request()).admitted
  fresh = {item.node_id: item for item in facade.maintained_stage_node_manifests()}
  assert fresh[exporter.node_id].write_state_shards == ["observation"]
  cases = [
    (["undeclared.terrain_reconstruction"], None, "model_family_not_maintained"),
    (["observation_packet", "undeclared.terrain_reconstruction"], None, "model_family_not_maintained"),
    (["observation_packet", "observation_packet"], None, "duplicate_model_family"),
    (["observation_packet"], ["RuntimeFacade.not_a_readout"], "evidence_not_maintained"),
    (None, ["RuntimeFacade.capabilities", "RuntimeFacade.not_a_readout"], "evidence_not_maintained"),
    (None, ["RuntimeFacade.capabilities"] * 2, "duplicate_evidence"),
    (["diagnostics_trace"], ["ObservationBatchPacket"], "evidence_outside_model_scope"),
    (["observation_packet"], ["DiagnosticsTrace"], "evidence_outside_model_scope"),
    (["human_readable_diagnostics_prose"], None, "model_family_not_maintained"),
  ]
  for families, refs, reason in cases:
    selection = fidelity_request(families=families, evidence=refs)
    profile = ef_py.make_exact_evaluation_cpu_reference_fidelity_request()
    profile.model_family_scope = selection.model_family_scope
    profile.facade_evidence_refs = selection.facade_evidence_refs
    result = facade.admit_fidelity_request(selection)
    for admission in (ef_py.admit_fidelity_profile_request(profile), result):
      assert not admission.admitted and not admission.baseline_exact_evaluation, (families, refs)
      assert admission.rejection_reason == "fidelity_profile_" + reason, (families, refs, admission.rejection_reason)
      assert admission.errors and not admission.evidence_refs
    assert result.selected_provider_family == "none" and not result.selected_stage_node_id
  assert facade.validate_native_snapshot_expectation(0, expected).current()


def _check_current_export(owner, actor) -> None:
  request = fidelity_request(
    families=["diagnostics_trace", "observation_packet"],
    evidence=["ObservationBatchPacket", "DiagnosticsTrace", "RuntimeFacade.capabilities"],
  )
  before = owner.native_snapshot_expectation(0)
  admitted = owner.admit_fidelity_request(request)
  assert admitted.admitted and admitted.baseline_exact_evaluation
  assert admitted.selected_provider_family == "reference_cpu"
  assert list(admitted.evidence_refs) == list(request.facade_evidence_refs)
  realized = owner.export_composition_evidence()
  assert realized.available and realized.evidence.backend.backend_profile_id == admitted.backend_profile_id
  assert admitted.parity_budget_ref == owner.capabilities().maintained_baseline_parity_budget_ref
  obs = ef_py.ObservationBatchRequest()
  obs.refs = [_world_ref(0, actor)]
  obs.include_agent_observations = True
  published = owner.publish_observation_packet(obs)
  assert published.process_id == admitted.selected_stage_node_id == "observation_export.v1"
  assert published.packet.barrier_id == "export" and published.packet.agent_observations[0].id == actor
  traces = ef_py.EngagementBatchRequest()
  traces.refs = [engagement_ref(0, actor)]
  traces.trace_ids = [91001, 91002]
  traces.include_track_packets = False
  traces.include_diagnostics_traces = True
  rows = owner.export_diagnostics_traces(traces)
  assert rows and all(row.export_node_id == published.process_id and row.barrier_id == "export" for row in rows)
  assert any(row.source_snapshot_version > 0 and row.observation_packet_version > 0 for row in rows)
  assert owner.validate_native_snapshot_expectation(0, before).current()
  assert owner.observation_publication_is_current(published)


def exercise_history() -> None:
  # Keep the legacy database fixture for its own consumers. Only the built-in
  # selection here is admissible for a historical native continuation.
  source, actor, target, item = make_facade_window_launch(database=None)
  selection = [actor, target, item]

  def capture(owner, ids):
    return owner.capture_single_world(owner.native_snapshot_expectation(0), ids)

  def event(owner, ids):
    request = ef_py.EngagementBatchRequest()
    request.refs = [engagement_ref(0, ids[0])]
    request.include_track_packets = False
    request.include_diagnostics_traces = True
    packet = owner.export_engagement_event_packet(request)
    assert len(packet.launch_events) == 1
    row = packet.launch_events[0]
    assert row.has_spawned_munition and row.spawned_munition.entity_id == ids[2]
    traces = [trace for trace in packet.diagnostics_traces if trace.launch_event_id == row.event_id]
    assert traces and all(trace.munition.entity_id == ids[2] for trace in traces)
    return (row.event_id, row.event_time_s, row.selected_launcher, row.selected_munition,
            tuple((trace.trace_id, trace.chain_id, trace.launch_event_id) for trace in traces))

  _check_current_export(source, actor)
  recorded = event(source, selection)
  saved = capture(source, selection)
  del source
  left, left_ids = ef_py.RuntimeFacade.restore_single_world(saved)
  right, right_ids = ef_py.RuntimeFacade.restore_single_world(saved)
  assert left.runtime_world_ref() != right.runtime_world_ref()
  _check_current_export(left, left_ids[0])
  assert saved.same_state_as(capture(left, left_ids))
  assert event(left, left_ids) == recorded == event(right, right_ids)
  left.step_batch()
  assert not saved.same_state_as(capture(left, left_ids))
  assert saved.same_state_as(capture(right, right_ids))
  right.step_batch()
  assert capture(left, left_ids).same_state_as(capture(right, right_ids))
  assert event(left, left_ids) == recorded == event(right, right_ids)


def main(wheel: Path) -> None:
  assert sys.flags.isolated and not sys.flags.optimize and "sitecustomize" not in sys.modules
  module = Path(ef_py.__file__).resolve()
  assert module.is_relative_to(Path(sys.prefix).resolve())
  assert not Path.cwd().resolve().is_relative_to(module.parent)
  assert not hasattr(ef_py, "SimulationKernel") and not hasattr(ef_py, "WorldBatchRuntime")
  with zipfile.ZipFile(wheel) as archive:
    assert archive.read(module.name) == module.read_bytes()
  exercise_fidelity_admission()
  exercise_history()
  print("Installed exact fidelity scope, realized export and structured trace checks passed")
  assert not any(name in sys.modules for name in ("tests", "tools", "torch", "stable_baselines3"))
  print("Installed event history preserved packet, trace ancestry and independent native continuation")


if __name__ == "__main__":
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--wheel", type=Path, required=True)
  main(parser.parse_args().wheel)
