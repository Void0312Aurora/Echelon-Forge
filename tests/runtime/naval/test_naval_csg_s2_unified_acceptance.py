from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path

ensure_repo_imports()

import ef_py  # noqa: E402
from gym_envs.scenario_loader import ScenarioLoader  # noqa: E402
from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv  # noqa: E402
from python.rl.runtime.cooperative_world_batch_vec_env import CooperativeWorldBatchVecEnv  # noqa: E402


_SCENARIO = resolve_repo_path("scenarios", "naval", "csg", "csg_s2_unified_acceptance_v1.json")
_DB = resolve_repo_path("examples", "config", "database")


class NavalCsgS2UnifiedAcceptanceTests(unittest.TestCase):
  def _load(self) -> tuple[ef_py.SimulationKernel, ScenarioLoader]:
    kernel = ef_py.SimulationKernel()
    kernel.reset(20261240)
    self.assertTrue(kernel.load_database(_DB))
    loader = ScenarioLoader(kernel)
    loader.load_scenario(_SCENARIO, seed=20261240)
    return kernel, loader

  def test_unified_fixture_contains_all_required_domains_and_loads(self) -> None:
    data = json.loads(Path(_SCENARIO).read_text(encoding="utf-8"))
    self.assertEqual(data["stage"], "CSG-S2")
    self.assertEqual(
      set(data["acceptance"]["required_domains"]),
      {"AAW", "ASuW", "ASW", "EW", "CEC", "carrier_air", "commander", "replay"},
    )
    kernel, loader = self._load()
    self.assertEqual(set(loader.entities), {
      "Blue_HVU_CVN78", "Blue_AAW_DDG", "Blue_CEC_DDG", "Blue_SSN_Virginia",
      "Blue_EW_Growler", "Red_Surface_Raid", "Red_Submarine_Raid", "Red_Air_Raid",
    })
    self.assertEqual(len(loader.active_roster), 3)
    self.assertGreater(int(loader.entities["Blue_HVU_CVN78"]), 0)
    self.assertGreater(int(loader.entities["Blue_AAW_DDG"]), 0)
    self.assertGreater(int(loader.entities["Blue_SSN_Virginia"]), 0)
    self.assertEqual(float(kernel.get_time_step()), 0.5)
    self.assertEqual(tuple(float(v) for v in kernel.get_maritime_state()), (2.0, 90.0, 7.0))

  def test_unified_fixture_executes_aaw_asuw_asw_ew_and_replay_evidence(self) -> None:
    kernel, loader = self._load()
    ddg = int(loader.entities["Blue_AAW_DDG"])
    cec = int(loader.entities["Blue_CEC_DDG"])
    surface = int(loader.entities["Red_Surface_Raid"])
    submarine = int(loader.entities["Red_Submarine_Raid"])
    submarine_shooter = int(loader.entities["Blue_SSN_Virginia"])
    air = int(loader.entities["Red_Air_Raid"])

    def detection(target: int, range_m: float, sensor: int = int(ef_py.SensorType.Radar)):
      d = ef_py.Detection()
      d.target_id = target; d.range = range_m; d.bearing = 0.0; d.elevation = 0.0
      d.closing_speed = 250.0; d.signal_strength = 1.0; d.sensor_type = sensor
      d.local_sensor_hit = True; d.timestamp = 0.0
      return d

    kernel.set_contact_list(ddg, [detection(air, 50000.0)])
    kernel.set_contact_list(cec, [detection(air, 50000.0)])
    before = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(ddg))
    self.assertTrue(bool(kernel.fire_naval_weapon(ddg, air, 1)))
    after = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(ddg))
    self.assertEqual(after[1], before[1] - 1.0)
    self.assertGreater(len(kernel.export_recent_engagement_events().launch_events), 0)

    # CEC-like relay: the escort sees the air picture while the firing DDG has
    # no local contact list; the maintained track must arrive as a tactical
    # datalink track before the next command phase.
    relay_kernel, relay_loader = self._load()
    relay_ddg = int(relay_loader.entities["Blue_AAW_DDG"])
    relay_sensor = int(relay_loader.entities["Blue_CEC_DDG"])
    relay_air = int(relay_loader.entities["Red_Air_Raid"])
    relay_detection = detection(relay_air, 50000.0)
    for index in range(4):
      relay_detection.timestamp = float(index) * float(relay_kernel.get_time_step())
      relay_kernel.set_contact_list(relay_sensor, [relay_detection])
      relay_kernel.step()
    relay_tracks = [
      track for track in relay_kernel.get_track_debug_view(relay_ddg)
      if int(track.entity_id) == relay_air
    ]
    self.assertTrue(relay_tracks)
    self.assertEqual(int(relay_tracks[0].usability), 2)
    self.assertEqual(int(relay_tracks[0].source), 4)

    kernel.set_contact_list(ddg, [detection(surface, 8000.0)])
    surface_before = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(ddg))
    self.assertTrue(bool(kernel.fire_naval_weapon(ddg, surface, 2)))
    surface_after = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(ddg))
    self.assertEqual(surface_after[2], surface_before[2] - 1.0)

    sonar = detection(submarine, 12000.0, int(ef_py.SensorType.Sonar))
    kernel.set_contact_list(submarine_shooter, [sonar])
    for index in range(3):
      sonar.timestamp = float(index) * float(kernel.get_time_step())
      kernel.set_contact_list(submarine_shooter, [sonar]); kernel.step()
    torp_before = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(submarine_shooter))
    self.assertTrue(bool(kernel.fire_naval_weapon(submarine_shooter, submarine, 4)))
    torp_after = tuple(float(v) for v in kernel.debug_get_naval_weapon_counts(submarine_shooter))
    self.assertEqual(torp_after[4], torp_before[4] - 1.0)

    action = ef_py.PilotAction(); action.active = True; action.jammer_transmit = True; action.jammer_mode = 1
    growler = int(loader.entities["Blue_EW_Growler"])
    kernel.set_pilot_action(growler, action); kernel.step()
    self.assertTrue(bool(kernel.get_instrument_state(growler).jammer_transmitting))
    events = kernel.export_recent_engagement_events()
    self.assertGreaterEqual(len(events.launch_events), 3)

    # Carrier-air phase: the authored Ford record exposes one embarked helo;
    # launch/recovery and the turnaround gate must remain deterministic inside
    # the same unified acceptance fixture.
    carrier_kernel, carrier_loader = self._load()
    carrier = int(carrier_loader.entities["Blue_HVU_CVN78"])
    helo = int(carrier_kernel.debug_get_embarked_helo(carrier))
    self.assertGreater(helo, 0)
    launch = ef_py.MissionCommand(); launch.active = True; launch.command_code = 31
    launch.embarked_helo_entity_id = helo; launch.launch_helo = True; launch.cmd_speed_mps = 55.0
    carrier_kernel.set_mission_command(carrier, launch); carrier_kernel.step()
    self.assertGreater(float(carrier_kernel.get_unit_position(helo)[2]), 100.0)
    recover = ef_py.MissionCommand(); recover.active = True; recover.command_code = 32
    recover.embarked_helo_entity_id = helo; recover.recover_helo = True
    carrier_kernel.set_mission_command(carrier, recover); carrier_kernel.step()
    self.assertLessEqual(float(carrier_kernel.get_unit_position(helo)[2]), 1.0)
    carrier_kernel.set_mission_command(carrier, launch); carrier_kernel.step()
    self.assertLessEqual(float(carrier_kernel.get_unit_position(helo)[2]), 1.0)
    carrier_kernel.set_time_step(1800.0)
    carrier_kernel.set_mission_command(carrier, launch); carrier_kernel.step()
    self.assertGreater(float(carrier_kernel.get_unit_position(helo)[2]), 100.0)

  def test_unified_fixture_preserves_commander_tasking_and_replay_metadata(self) -> None:
    kernel, loader = self._load()
    commander = int(loader.entities["Blue_AAW_DDG"])
    task = kernel.get_task_order(commander)
    self.assertTrue(bool(task.active))
    self.assertEqual(task.naval_station_type, ef_py.NavalStationType.Screen)
    self.assertEqual(int(task.task_group_id), 9201)
    self.assertEqual(int(task.supporting_node_id), 9201)
    data = json.loads(Path(_SCENARIO).read_text(encoding="utf-8"))
    self.assertIn("deterministic_trace", data["acceptance"]["required_evidence"])
    self.assertEqual(int(data["environment"]["seed"]), 20261240)

  def test_unified_fixture_drives_cooperative_commander_loop(self) -> None:
    env = CooperativeWorldBatchVecEnv(
      scenario_path=_SCENARIO,
      n_envs=1,
      worker_threads=1,
      include_visual=False,
      include_proprio=True,
      action_mode="naval_station3",
      mission_obs_mode="naval_screen_station_v1",
    )
    try:
      env.reset()
      self.assertEqual(len(env._slots), 1)
      slot = env._slots[0]
      self.assertIsNotNone(slot)
      assert slot is not None
      commander = int(slot.loader.entities["Blue_AAW_DDG"])
      target = int(slot.loader.entities["Red_Air_Raid"])
      env.set_leader_overrides({
        "assigned_target_name": "Red_Air_Raid",
        "threat_state": 3,
        "authorization_to_fire": True,
        "engagement_authority_holder_id": commander,
        "engagement_authority_grantor_id": commander,
      })
      import numpy as np
      _obs, rewards, dones, infos = env.step(np.zeros((1, 3), dtype=np.float32))
      self.assertEqual(len(rewards), 1)
      self.assertFalse(bool(dones[0]))
      self.assertEqual(int(slot.loader.mission_cmd["assigned_target_id"]), target)
      self.assertTrue(bool(slot.loader.mission_cmd["authorization_to_fire"]))
      self.assertEqual(int(slot.loader.mission_cmd["engagement_authority_holder_id"]), commander)
      self.assertIn("reward_terms", infos[0])
    finally:
      env.close()

  def test_unified_fixture_replay_digest_is_deterministic(self) -> None:
    def run_trace() -> str:
      kernel, loader = self._load()
      frame_rows = []
      for _ in range(4):
        kernel.step()
        frame_rows.append({
          name: tuple(round(float(value), 6) for value in kernel.get_unit_position(int(entity_id)))
          for name, entity_id in sorted(loader.entities.items())
        })
      payload = json.dumps(frame_rows, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
      return hashlib.sha256(payload.encode("utf-8")).hexdigest()
    self.assertEqual(run_trace(), run_trace())

  def test_unified_fixture_drives_naval_rl_station_action_loop(self) -> None:
    env = WorldBatchVecEnv(
      scenario_path=_SCENARIO,
      n_envs=1,
      worker_threads=1,
      include_visual=False,
      include_proprio=True,
      action_mode="naval_station3",
      mission_obs_mode="naval_screen_station_v1",
    )
    try:
      observation = env.reset()
      self.assertIsNotNone(observation)
      import numpy as np
      action = np.zeros((1, 3), dtype=np.float32)
      _next_observation, rewards, dones, infos = env.step(action)
      self.assertEqual(len(rewards), 1)
      self.assertFalse(bool(dones[0]))
      info = dict(infos[0])
      self.assertIn("reward_terms", info)
      self.assertIn("survival", info["reward_terms"])
      self.assertIn("total", info["reward_terms"])
      self.assertTrue(np.isfinite(float(rewards[0])))
    finally:
      env.close()


if __name__ == "__main__":
  unittest.main()
