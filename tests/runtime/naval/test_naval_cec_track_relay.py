from __future__ import annotations

import math
import unittest

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path


ensure_repo_imports()

import ef_py  # noqa: E402


_DB_PATH = resolve_repo_path("examples", "config", "database")
_REPORT_TRACK_MSG_TYPE = int(
  getattr(ef_py.CommMsgType, "ReportTrack", getattr(ef_py.CommMsgType, "ReportContact"))
)
_TRACK_SOURCE_DATALINK = 3
_TRACK_STATUS_CONFIRMED = 1
_TRACK_USABILITY_TACTICAL = 2


def _detection(target_id: int, range_m: float, timestamp: float) -> ef_py.Detection:
  detection = ef_py.Detection()
  detection.target_id = int(target_id)
  detection.range = float(range_m)
  detection.bearing = 0.0
  detection.elevation = 0.0
  detection.closing_speed = 250.0
  detection.signal_strength = 1.0
  detection.sensor_type = int(ef_py.SensorType.Radar)
  detection.local_sensor_hit = True
  detection.timestamp = float(timestamp)
  return detection


class NavalCecLikeTrackRelayTests(unittest.TestCase):
  def _prepare_remote_track(self, seed: int, shooter_x_m: float = 30_000.0,
                            require_remote_track: bool = True) -> dict[str, object]:
    kernel = ef_py.SimulationKernel()
    kernel.reset(seed)
    kernel.set_time_step(0.5)
    self.assertTrue(kernel.load_database(_DB_PATH))

    sensor_ddg = int(kernel.spawn_unit(
      ef_py.Side.Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 0.0, 0.0,
      heading=0.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    shooter_ddg = int(kernel.spawn_unit(
      ef_py.Side.Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", shooter_x_m, 0.0, 0.0,
      heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    red_ddg = int(kernel.spawn_unit(
      ef_py.Side.Red, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 55_000.0, 0.0,
      heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))

    kernel.set_contact_list(red_ddg, [_detection(sensor_ddg, 55_000.0, 0.0)])
    inbound_missile = int(kernel.fire_missile(red_ddg, sensor_ddg))
    self.assertGreater(inbound_missile, 0)

    # Let the sea-skimming threat fly from standoff (beyond shooter's ESM horizon)
    # into shooter's 60 km VLS envelope while staying below shooter's local horizon.
    warmup_steps = 10
    for _ in range(warmup_steps):
      kernel.step()

    datalink_report_steps: list[int] = []
    remote_track = None
    relay_steps_taken = 0
    for step in range(4):
      relay_steps_taken = step + 1
      kernel.set_contact_list(
        sensor_ddg,
        [_detection(inbound_missile, 10_000.0 - step * 100.0, (warmup_steps + step) * 0.5)],
      )
      kernel.step()
      tracks = [
        track for track in kernel.get_track_debug_view(shooter_ddg)
        if int(getattr(track, "entity_id", 0)) == inbound_missile
      ]
      reports = [
        message
        for message in kernel.get_unit_messages(shooter_ddg)
        if int(getattr(message, "type", 0)) == _REPORT_TRACK_MSG_TYPE
        and int(getattr(message, "entity_ref", 0)) == inbound_missile
      ]
      if reports:
        datalink_report_steps.append(step)
      if tracks and int(getattr(tracks[0], "source", 0)) == _TRACK_SOURCE_DATALINK:
        remote_track = tracks[0]
        break

    if require_remote_track:
      self.assertIsNotNone(remote_track)
      assert remote_track is not None
      self.assertEqual(int(remote_track.status), _TRACK_STATUS_CONFIRMED)
      self.assertEqual(int(remote_track.usability), _TRACK_USABILITY_TACTICAL)
      self.assertEqual(int(remote_track.entity_id), inbound_missile)
      self.assertEqual(len(kernel.get_detections(shooter_ddg)), 0)
      self.assertTrue(datalink_report_steps)
    return {
      "kernel": kernel,
      "sensor": sensor_ddg,
      "shooter": shooter_ddg,
      "target": inbound_missile,
      "track": remote_track,
      "report_steps": tuple(datalink_report_steps),
      "sim_time_s": float(warmup_steps + relay_steps_taken) * float(kernel.get_time_step()),
    }

  def _mission(self, context: dict[str, object], *, holder: int | None = None,
               roe_state: int = 2, authorized: bool = True) -> ef_py.MissionCommand:
    mission = ef_py.MissionCommand()
    mission.active = True
    mission.command_code = 36
    mission.roe_state = int(roe_state)
    mission.authorization_to_fire = bool(authorized)
    mission.assigned_target_id = int(context["target"])
    track = context["track"]
    if track is not None:
      mission.assigned_target_track_id = int(track.id)
    mission.assigned_target_source_id = int(context["sensor"])
    mission.engagement_authority_holder_id = int(
      context["shooter"] if holder is None else holder
    )
    mission.engagement_authority_grantor_id = int(context["sensor"])
    mission.warfare_role_code = int(ef_py.NavalWarfareRole.AirDefenseCommander)
    mission.officer_in_tactical_command = int(context["shooter"])
    mission.assigned_target_snapshot_time_s = float(context["sim_time_s"])
    return mission

  def _release_once(self, context: dict[str, object], mission: ef_py.MissionCommand) -> tuple[tuple[float, ...], tuple[float, ...]]:
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    kernel.set_mission_command(shooter, mission)
    before = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    kernel.step()
    after = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    return before, after

  def _run_remote_vls_release(self, seed: int) -> dict[str, object]:
    context = self._prepare_remote_track(seed)
    kernel = context["kernel"]
    before, after = self._release_once(context, self._mission(context))
    self.assertEqual(before[0], 4.0)
    self.assertEqual(after[0], before[0])
    self.assertEqual(after[1], before[1] - 1.0)
    self.assertEqual(after[2:], before[2:])
    return {
      "report_steps": context["report_steps"],
      "track": (
        int(context["track"].id), int(context["track"].entity_id),
        int(context["track"].source), int(context["track"].status),
        int(context["track"].usability), round(float(context["track"].quality), 6),
      ),
      "before": before, "after": after,
      "shooter_has_local_contact": bool(kernel.get_detections(int(context["shooter"]))),
    }

  def test_growler_ew_jammer_mode_projection(self) -> None:
    kernel = ef_py.SimulationKernel()
    kernel.reset(20261231)
    kernel.set_time_step(0.5)
    self.assertTrue(kernel.load_database(_DB_PATH))
    growler = int(kernel.spawn_unit(
      ef_py.Side.Blue, "CSG_US_EA-18G_Growler", 0.0, 0.0, 5000.0,
      heading=0.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    action = ef_py.PilotAction()
    action.active = True
    action.jammer_transmit = True
    action.jammer_mode = 1
    kernel.set_pilot_action(growler, action)
    kernel.step()
    transmitting = kernel.get_instrument_state(growler)
    self.assertTrue(bool(transmitting.jammer_transmitting))
    self.assertEqual(int(transmitting.jammer_mode), 1)
    self.assertGreater(float(transmitting.jammer_transmit_start_time_s), -1.0)
    action.jammer_mode = 2
    kernel.set_pilot_action(growler, action)
    kernel.step()
    deception = kernel.get_instrument_state(growler)
    self.assertTrue(bool(deception.jammer_transmitting))
    self.assertEqual(int(deception.jammer_mode), 2)

  def test_naval_platform_without_authored_ew_suite_rejects_jammer_command(self) -> None:
    kernel = ef_py.SimulationKernel()
    kernel.reset(20261229)
    kernel.set_time_step(0.05)
    self.assertTrue(kernel.load_database(_DB_PATH))
    ddg = int(kernel.spawn_unit(
      ef_py.Side.Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 0.0, 0.0,
      heading=0.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    before = kernel.get_instrument_state(ddg)
    self.assertFalse(bool(before.jammer_transmitting))
    action = ef_py.PilotAction()
    action.active = True
    action.jammer_transmit = True
    action.jammer_mode = 0
    kernel.set_pilot_action(ddg, action)
    kernel.step()
    transmitting = kernel.get_instrument_state(ddg)
    self.assertFalse(bool(transmitting.jammer_transmitting))
    self.assertEqual(int(transmitting.jammer_mode), -1)
    action.jammer_transmit = False
    kernel.set_pilot_action(ddg, action)
    kernel.step()
    held = kernel.get_instrument_state(ddg)
    self.assertFalse(bool(held.jammer_transmitting))

  def test_remote_vls_launch_exposes_native_fuze_and_warhead_runtime(self) -> None:
    context = self._prepare_remote_track(20261228)
    kernel = context["kernel"]
    target = int(context["target"])
    _, after = self._release_once(context, self._mission(context))
    self.assertLess(after[1], 90.0)
    launched = [
      int(unit.id) for unit in kernel.get_all_units()
      if int(unit.id) not in {int(context["shooter"]), target}
      and int(kernel.get_unit_type(int(unit.id))) == int(ef_py.UnitType.Missile)
      and kernel.is_unit_active(int(unit.id))
    ]
    self.assertEqual(len(launched), 1)
    runtime = kernel.debug_get_missile_runtime_state(launched[0])
    self.assertGreater(float(runtime["fuze_trigger_radius_m"]), 0.0)
    self.assertGreater(float(runtime["fuze_reliability"]), 0.0)
    self.assertGreater(float(runtime["warhead_damage_scalar"]), 0.0)
    self.assertIn(str(runtime["fuze_type"]), {"radar_proximity", "proximity"})

  def test_remote_vls_launch_consumes_mount_guidance_and_fuze_parameters(self) -> None:
    context = self._prepare_remote_track(20261230)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    target = int(context["target"])
    kernel.debug_set_naval_weapon_mount_envelope(shooter, 0, 60_000.0)
    self._release_once(context, self._mission(context))
    launched = [
      int(unit.id) for unit in kernel.get_all_units()
      if int(unit.id) not in {shooter, target}
      and int(kernel.get_unit_type(int(unit.id))) == int(ef_py.UnitType.Missile)
      and kernel.is_unit_active(int(unit.id))
    ]
    self.assertEqual(len(launched), 1)
    runtime = kernel.debug_get_missile_runtime_state(launched[0])
    self.assertEqual(float(runtime["max_speed_mps"]), 900.0)
    self.assertEqual(float(runtime["seeker_lock_range_m"]), 60_000.0)
    self.assertEqual(float(runtime["guidance_update_period_s"]), 0.2)
    self.assertEqual(float(runtime["fuze_trigger_radius_m"]), 120.0)
    self.assertEqual(float(runtime["warhead_damage_scalar"]), 180.0)

  def test_remote_vls_launch_carries_seeker_activation_and_guidance_runtime(self) -> None:
    context = self._prepare_remote_track(20261227)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    target = int(context["target"])
    _, after = self._release_once(context, self._mission(context))
    self.assertLess(after[1], 90.0)
    launched = [
      int(unit.id) for unit in kernel.get_all_units()
      if int(unit.id) not in {shooter, target}
      and int(kernel.get_unit_type(int(unit.id))) == int(ef_py.UnitType.Missile)
      and kernel.is_unit_active(int(unit.id))
    ]
    self.assertEqual(len(launched), 1)
    runtime = kernel.debug_get_missile_runtime_state(launched[0])
    self.assertGreater(float(runtime["seeker_lock_range_m"]), 0.0)
    self.assertGreater(float(runtime["guidance_update_period_s"]), 0.0)
    self.assertTrue(bool(runtime["terminal_seeker_active"]))

  def test_remote_vls_shooter_releases_from_confirmed_datalink_track(self) -> None:
    trace = self._run_remote_vls_release(20261205)
    self.assertEqual(trace["shooter_has_local_contact"], False)
    self.assertEqual(trace["after"][1], trace["before"][1] - 1.0)

  def test_remote_vls_track_relay_is_same_seed_deterministic(self) -> None:
    self.assertEqual(self._run_remote_vls_release(20261205), self._run_remote_vls_release(20261205))

  def test_active_mission_command_is_one_shot_until_resent(self) -> None:
    context = self._prepare_remote_track(20261219)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    kernel.set_mission_command(shooter, self._mission(context))
    kernel.step()
    after_first_release = tuple(
      float(value) for value in kernel.debug_get_naval_weapon_counts(shooter)
    )
    kernel.step()
    after_duplicate_tick = tuple(
      float(value) for value in kernel.debug_get_naval_weapon_counts(shooter)
    )
    self.assertEqual(after_duplicate_tick, after_first_release)
    self.assertTrue(bool(kernel.get_mission_command(shooter).weapon_release_consumed))

    # A newly delivered pulse clears the latch. The second VLS mount is ready,
    # so this verifies re-arming independently of the first mount's cooldown.
    kernel.set_mission_command(shooter, self._mission(context))
    kernel.step()
    after_resent_pulse = tuple(
      float(value) for value in kernel.debug_get_naval_weapon_counts(shooter)
    )
    self.assertEqual(after_resent_pulse[1], after_first_release[1] - 1.0)

  def test_area_aaw_assignment_prefers_critical_threat_band(self) -> None:
    kernel = ef_py.SimulationKernel()
    kernel.reset(20261220)
    kernel.set_time_step(0.5)
    self.assertTrue(kernel.load_database(_DB_PATH))
    shooter = int(kernel.spawn_unit(
      ef_py.Side.Blue, "DDG-51_Flight_I_USS_Arleigh_Burke", 0.0, 0.0, 0.0,
      heading=0.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    nearer = int(kernel.spawn_unit(
      ef_py.Side.Red, "Aircraft", 0.0, 2_000.0, 1_000.0,
      heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    better_supported = int(kernel.spawn_unit(
      ef_py.Side.Red, "Aircraft", 0.0, 9_000.0, 1_000.0,
      heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    detections = [
      _detection(nearer, 2_000.0, 0.0),
      _detection(better_supported, 9_000.0, 0.0),
    ]
    detections[0].signal_strength = 0.65
    detections[1].signal_strength = 1.0
    for index in range(3):
      for detection in detections:
        detection.timestamp = float(index) * kernel.get_time_step()
      kernel.set_contact_list(shooter, detections)
      kernel.step()
    kernel.debug_set_naval_weapon_mount_state(shooter, 1, 0, -1.0)
    mission = ef_py.MissionCommand()
    mission.active = True
    mission.command_code = 36
    mission.roe_state = 2
    mission.authorization_to_fire = True
    mission.engagement_authority_holder_id = shooter
    kernel.set_mission_command(shooter, mission)
    kernel.set_contact_list(shooter, detections)
    kernel.step()
    assigned = kernel.get_mission_command(shooter)
    self.assertEqual(int(assigned.assigned_target_id), nearer)
    self.assertEqual(int(assigned.threat_state), 3)

  def test_remote_vls_launch_reaches_native_lethality_events(self) -> None:
    context = self._prepare_remote_track(20261217)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    target = int(context["target"])
    self._release_once(context, self._mission(context))
    for _ in range(220):
      kernel.step()
      events = kernel.export_recent_engagement_events()
      if events.damage_reports:
        break
    events = kernel.export_recent_engagement_events()
    launches = [event for event in events.launch_events if str(event.selected_munition) == "naval:vls_sam"]
    self.assertTrue(launches)
    self.assertTrue(any(bool(event.accepted) for event in launches))
    self.assertTrue(events.nearest_approach_events)
    self.assertTrue(events.fuze_evaluation_events)
    self.assertTrue(events.effects_events)
    self.assertTrue(events.damage_reports)
    effects = events.effects_events[-1]
    self.assertIn(str(effects.trigger_type), {"proximity_fuze", "missile_timeout"})
    self.assertEqual(str(effects.effect_family), "blast_fragmentation")
    self.assertGreater(float(effects.fuze_trigger_radius_m), 0.0)
    self.assertGreater(float(effects.warhead_lethal_radius_m), 0.0)
    self.assertTrue(math.isfinite(float(effects.fuze_mechanism_coverage_score)))
    self.assertGreaterEqual(float(effects.fuze_mechanism_coverage_score), 0.0)
    # The standoff geometry exercises the leaker/miss-through branch: the remote
    # VLS launch is accepted on the shooter, while the inbound Red missile reaches
    # the sensor DDG and emits the native effects/damage report chain there.
    self.assertEqual(int(events.effects_events[-1].target.entity_id), int(context["sensor"]))
    self.assertEqual(int(events.damage_reports[-1].target.entity_id), int(context["sensor"]))
    self.assertLessEqual(float(events.damage_reports[-1].hp_delta), 0.0)
    self.assertFalse(kernel.is_unit_active(target))
    self.assertTrue(kernel.is_unit_active(shooter))

  def test_area_aaw_layer_selection_records_ready_mount_in_deterministic_order(self) -> None:
    context = self._prepare_remote_track(20261227)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    kernel.debug_set_naval_weapon_mount_envelope(shooter, 0, 5_000.0)
    kernel.debug_set_naval_weapon_mount_envelope(shooter, 1, 60_000.0)
    self._release_once(context, self._mission(context))
    events = kernel.export_recent_engagement_events()
    launches = [event for event in events.launch_events if str(event.selected_munition) == "naval:vls_sam"]
    self.assertTrue(launches)
    self.assertEqual(str(launches[-1].selected_launcher), "aft_vls_sam")

  def test_area_aaw_rejects_shared_track_outside_vls_envelope(self) -> None:
    context = self._prepare_remote_track(20261225)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    track = context["track"]
    assert track is not None
    # Inject a fresh out-of-envelope contact for the explicit target beyond the
    # authored 60 km VLS engagement envelope.
    kernel.set_contact_list(
      shooter,
      [_detection(int(context["target"]), 70_000.0, float(context["sim_time_s"]))],
    )
    before = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    _, after = self._release_once(context, self._mission(context))
    self.assertEqual(after, before)

  def test_area_aaw_rejects_when_all_vls_layers_are_out_of_range(self) -> None:
    context = self._prepare_remote_track(20261226)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    kernel.debug_set_naval_weapon_mount_envelope(shooter, 0, 5_000.0)
    kernel.debug_set_naval_weapon_mount_envelope(shooter, 1, 5_000.0)
    before = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    _, after = self._release_once(context, self._mission(context))
    self.assertEqual(after, before)

  def test_area_aaw_falls_back_to_next_vls_layer_when_first_range_is_short(self) -> None:
    context = self._prepare_remote_track(20261225)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    kernel.debug_set_naval_weapon_mount_envelope(shooter, 0, 5_000.0)
    kernel.debug_set_naval_weapon_mount_envelope(shooter, 1, 60_000.0)
    before = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    _, after = self._release_once(context, self._mission(context))
    self.assertEqual(after[1], before[1] - 1.0)

  def test_command_link_drop_preserves_weapon_inventory(self) -> None:
    context = self._prepare_remote_track(20261224)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    kernel.set_command_link(shooter, 0.5, 1.0)
    before = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    kernel.set_mission_command(shooter, self._mission(context))
    for _ in range(4):
      kernel.step()
    after = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    self.assertEqual(after, before)
    self.assertFalse(bool(kernel.get_mission_command(shooter).active))

  def test_delayed_command_link_preserves_shared_track_until_release(self) -> None:
    context = self._prepare_remote_track(20261223)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    kernel.set_command_link(shooter, 1.5, 0.0)
    mission = self._mission(context)
    before = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    kernel.set_mission_command(shooter, mission)
    self.assertFalse(bool(kernel.get_mission_command(shooter).active))
    kernel.step()
    kernel.step()
    during_link_latency = tuple(
      float(value) for value in kernel.debug_get_naval_weapon_counts(shooter)
    )
    self.assertEqual(during_link_latency, before)
    kernel.step()
    after_delivery = tuple(
      float(value) for value in kernel.debug_get_naval_weapon_counts(shooter)
    )
    self.assertEqual(after_delivery[1], before[1] - 1.0)
    self.assertTrue(bool(kernel.get_mission_command(shooter).active))

  def test_scheduler_authority_gate_rejects_non_holder_before_target_assignment(self) -> None:
    context = self._prepare_remote_track(20261223)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    sensor = int(context["sensor"])
    mission = self._mission(context, holder=sensor)
    mission.engagement_authority_grantor_id = sensor
    before = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    kernel.set_mission_command(shooter, mission)
    kernel.step()
    after = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    assigned = kernel.get_mission_command(shooter)
    self.assertEqual(after, before)
    self.assertEqual(int(assigned.assigned_target_id), int(context["target"]))
    self.assertEqual(int(assigned.threat_state), 0)

  def test_explicit_friendly_assignment_is_rejected(self) -> None:
    context = self._prepare_remote_track(20261222)
    kernel = context["kernel"]
    shooter = int(context["shooter"])
    friendly_aircraft = int(kernel.spawn_unit(
      ef_py.Side.Blue, "Aircraft", 0.0, 8_000.0, 1_000.0,
      heading=180.0, pitch=0.0, roll=0.0, vx=0.0, vy=0.0, vz=0.0,
    ))
    detection = _detection(friendly_aircraft, 8_000.0, 0.0)
    for index in range(3):
      detection.timestamp = float(index) * kernel.get_time_step()
      kernel.set_contact_list(shooter, [detection])
      kernel.step()
    before = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    mission = self._mission(context)
    mission.assigned_target_id = friendly_aircraft
    kernel.set_mission_command(shooter, mission)
    kernel.set_contact_list(shooter, [detection])
    kernel.step()
    after = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    self.assertEqual(after, before)
    self.assertEqual(int(kernel.get_mission_command(shooter).assigned_target_id), friendly_aircraft)
    # Explicit friendly assignment must stay rejected on subsequent ticks rather
    # than clearing assigned_target_id and auto-retargeting the remote hostile track.
    kernel.step()
    after_second_tick = tuple(float(value) for value in kernel.debug_get_naval_weapon_counts(shooter))
    self.assertEqual(after_second_tick, before)
    self.assertEqual(int(kernel.get_mission_command(shooter).assigned_target_id), friendly_aircraft)

  def test_stale_shared_track_is_advisory_and_cannot_release(self) -> None:
    context = self._prepare_remote_track(20261206)
    kernel = context["kernel"]
    sensor = int(context["sensor"])
    shooter = int(context["shooter"])
    target = int(context["target"])
    kernel.set_contact_list(sensor, [])
    for _ in range(15):
      kernel.step()
    tracks = [track for track in kernel.get_track_debug_view(shooter) if int(track.entity_id) == target]
    self.assertEqual(len(tracks), 1)
    self.assertEqual(int(tracks[0].usability), 1)
    before, after = self._release_once(context, self._mission(context))
    self.assertEqual(after, before)

  def test_remote_release_requires_holder_and_engage_roe(self) -> None:
    context = self._prepare_remote_track(20261207)
    shooter = int(context["shooter"])
    sensor = int(context["sensor"])
    before = tuple(float(value) for value in context["kernel"].debug_get_naval_weapon_counts(shooter))
    _, after_wrong_holder = self._release_once(context, self._mission(context, holder=sensor))
    self.assertEqual(after_wrong_holder, before)
    _, after_hold = self._release_once(context, self._mission(context, roe_state=1))
    self.assertEqual(after_hold, before)
    _, after_unspecified_roe = self._release_once(context, self._mission(context, roe_state=0))
    self.assertEqual(after_unspecified_roe, before)
    all_zero_authority = self._mission(context, holder=0, roe_state=2)
    all_zero_authority.engagement_authority_grantor_id = 0
    all_zero_authority.officer_in_tactical_command = 0
    _, after_all_zero = self._release_once(context, all_zero_authority)
    self.assertEqual(after_all_zero, before)
    _, after_unauthorized = self._release_once(context, self._mission(context, authorized=False))
    self.assertEqual(after_unauthorized, before)

  def test_empty_and_cooldown_vls_mounts_reject_remote_release(self) -> None:
    empty_context = self._prepare_remote_track(20261208)
    empty_kernel = empty_context["kernel"]
    empty_shooter = int(empty_context["shooter"])
    empty_kernel.debug_set_naval_weapon_mount_state(empty_shooter, 1, 0, -1.0)
    before_empty, after_empty = self._release_once(empty_context, self._mission(empty_context))
    self.assertEqual(after_empty, before_empty)

    cooldown_context = self._prepare_remote_track(20261209)
    cooldown_kernel = cooldown_context["kernel"]
    cooldown_shooter = int(cooldown_context["shooter"])
    cooldown_kernel.debug_set_naval_weapon_mount_state(
      cooldown_shooter, 1, 90, float(cooldown_context["sim_time_s"]) - 0.5
    )
    before_cooldown, after_cooldown = self._release_once(cooldown_context, self._mission(cooldown_context))
    self.assertEqual(after_cooldown, before_cooldown)

  def test_out_of_range_data_link_does_not_create_remote_track(self) -> None:
    context = self._prepare_remote_track(20261210, shooter_x_m=600_000.0, require_remote_track=False)
    shooter = int(context["shooter"])
    target = int(context["target"])
    tracks = [track for track in context["kernel"].get_track_debug_view(shooter) if int(track.entity_id) == target]
    self.assertEqual(tracks, [])
    self.assertEqual(context["kernel"].get_detections(shooter), [])


if __name__ == "__main__":
  unittest.main()
