from __future__ import annotations

import unittest
import numpy as np

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path


ensure_repo_imports()

import ef_py # noqa: E402
from gym_envs.scenario_loader import ScenarioLoader # noqa: E402
from gym_envs.universal_env_parts.observations import build_universal_observation # noqa: E402
from python.mission_obs_taxonomy import mission_observation_dim # noqa: E402
from python.rl.runtime.world_batch.vec_env import WorldBatchVecEnv # noqa: E402
from python.tasking_contracts.common.bridge_views import LoaderOwnedScriptedOpponentKernelView # noqa: E402
from python.tasking_contracts.air.ew.model import AirScriptedEWActionModel # noqa: E402


_SCENARIO_PATH = resolve_repo_path(
  "scenarios",
  "air_combat",
  "air_combat_1v1_headon_sensor_smoke_v1.json",
)
_STAGE0_SCENARIO_PATH = resolve_repo_path(
  "scenarios",
  "air_combat",
  "1v1",
  "air_combat_1v1_stage0_drone_weapon_employment_v1.json",
)
_DB_PATH = resolve_repo_path("examples", "config", "database")


class AirCombat1v1FixtureTests(unittest.TestCase):
  def test_native_ew_countermeasure_release_consumes_component_inventory(self) -> None:
    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(_DB_PATH))
    sim.set_time_step(0.05)

    loader = ScenarioLoader(sim)
    agent_id = int(loader.load_scenario(_SCENARIO_PATH, seed=20260516))

    before = [float(value) for value in sim.debug_get_countermeasure_state(agent_id)]
    self.assertEqual(len(before), 5)
    self.assertGreaterEqual(before[0], 1.0)
    self.assertGreaterEqual(before[1], 1.0)
    self.assertGreater(before[2], 0.0)

    chaff = ef_py.PilotAction()
    chaff.active = True
    chaff.program_chaff = True
    sim.set_pilot_action(agent_id, chaff)
    for _ in range(20):
      sim.step()
      current = [float(value) for value in sim.debug_get_countermeasure_state(agent_id)]
      if current[0] < before[0]:
        break
    self.assertEqual(current[0], before[0] - 1.0)
    self.assertEqual(current[1], before[1])

    flare = ef_py.PilotAction()
    flare.active = True
    flare.program_flare = True
    sim.set_pilot_action(agent_id, flare)
    for _ in range(20):
      sim.step()
      current = [float(value) for value in sim.debug_get_countermeasure_state(agent_id)]
      if current[1] < before[1]:
        break
    self.assertEqual(current[0], before[0] - 1.0)
    self.assertEqual(current[1], before[1] - 1.0)

  def test_loader_fixture_exposes_hostile_contact_and_weapon_state(self) -> None:
    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(_DB_PATH))

    loader = ScenarioLoader(sim)
    agent_id = int(loader.load_scenario(_SCENARIO_PATH, seed=20260516))
    self.assertGreater(agent_id, 0)
    self.assertEqual(agent_id, int(loader.entities["Blue_Fighter"]))
    self.assertIn("Red_Fighter", loader.entities)
    red_id = int(loader.entities["Red_Fighter"])
    self.assertEqual(int(loader.primary_target_id or 0), red_id)
    self.assertEqual(str(loader.primary_target_name), "Red_Fighter")

    obs = None
    saw_contact = False
    hostile_track = None
    for _ in range(120):
      sim.step()
      obs = sim.get_agent_observation(agent_id)
      hostile_track = next(
        (track for track in getattr(obs, "contacts", []) if int(getattr(track, "id", 0)) == red_id),
        None,
      )
      if hostile_track is None:
        continue
      saw_contact = True
      if int(getattr(hostile_track, "classification", 0)) == 2:
        break

    self.assertIsNotNone(obs)
    self.assertTrue(saw_contact)
    self.assertEqual(int(getattr(obs, "missiles_remaining", -1)), 4)
    self.assertTrue(bool(getattr(obs, "can_fire", False)))
    self.assertIsNotNone(hostile_track)
    self.assertEqual(int(getattr(hostile_track, "classification", 0)), 2)
    self.assertIn(int(getattr(hostile_track, "source", 0)), {1, 3})

  def test_native_maws_marks_inbound_missile_as_rwr_launch_warning(self) -> None:
    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(_DB_PATH))
    sim.set_time_step(0.05)
    loader = ScenarioLoader(sim)
    blue_id = int(loader.load_scenario(_SCENARIO_PATH, seed=20260516))
    red_id = int(loader.entities["Red_Fighter"])

    for _ in range(80):
      sim.step()
    missile_id = int(sim.fire_missile(red_id, blue_id))
    self.assertGreater(missile_id, 0)

    launch_rows = []
    for _ in range(5):
      sim.step()
      launch_rows = [
        row for row in getattr(sim.get_agent_observation(blue_id), "rwr_warnings", [])
        if bool(getattr(row, "is_launch", False))
      ]
      if launch_rows:
        break
    self.assertTrue(launch_rows)
    self.assertTrue(any(int(getattr(row, "source_id", 0)) == red_id for row in launch_rows))

  def test_world_batch_vec_env_loads_fixture_with_execution_observation_contract(self) -> None:
    env = WorldBatchVecEnv(
      scenario_path=_SCENARIO_PATH,
      n_envs=1,
      include_visual=False,
      include_proprio=False,
      action_mode="full",
      mission_obs_mode="basic",
      worker_threads=1,
    )
    try:
      env.seed(20260516)
      obs = env.reset()
      self.assertEqual(obs["contacts"].shape, (1, env.max_contacts, 5))
      self.assertEqual(obs["rwr"].shape, (1, env.max_rwr, 4))
      self.assertEqual(obs["mission"].shape, (1, mission_observation_dim("basic")))
    finally:
      env.close()

  def test_maintained_ew_action_mode_consumes_native_chaff_after_launch_warning(self) -> None:
    env = WorldBatchVecEnv(
      scenario_path=_SCENARIO_PATH,
      n_envs=1,
      include_visual=False,
      include_proprio=False,
      action_mode="air_ew_hybrid_v1",
      mission_obs_mode="basic",
      execution_step_runtime_mode="compiled",
      flight_shaping_backend="compiled",
      worker_threads=1,
    )
    model = AirScriptedEWActionModel(dt=0.05)
    try:
      env.seed(20260516)
      observation_batch = env.reset()
      observation = {key: np.asarray(value)[0] for key, value in observation_batch.items()}
      model.reset(
        context={
          "observation": observation,
          "phase_name": "stable_flight",
          "response_doctrine": "countermeasure_ready",
        }
      )
      initial_chaff = -1

      launch_warning_steps = []
      request_steps = []
      consumed_step = None
      for step in range(1, 121):
        observation = {key: np.asarray(value)[0] for key, value in observation_batch.items()}
        rwr = np.asarray(observation.get("rwr", []), dtype=np.float32).reshape(-1, 4)
        if rwr.size and bool(np.any(rwr[:, 3] > 0.5)):
          launch_warning_steps.append(step)
        action = model.decide(
          observation=observation,
          context={
            "phase_name": "stable_flight",
            "response_doctrine": "countermeasure_ready",
          },
          dt=0.05,
        )
        if bool(np.any(np.asarray(action[12:14]) > 0.5)):
          request_steps.append(step)
        observation_batch, _rewards, dones, _infos = env.step(
          np.asarray(action, dtype=np.float32).reshape(1, -1)
        )
        current = env.envs[0].last_inst
        current_chaff = int(getattr(current, "countermeasure_chaff_remaining", -1))
        if initial_chaff < 0 and current_chaff >= 0:
          initial_chaff = current_chaff
          self.assertGreater(initial_chaff, 0)
        if initial_chaff >= 0 and current_chaff < initial_chaff:
          consumed_step = step
          break
        if bool(dones[0]):
          break

      self.assertTrue(launch_warning_steps)
      self.assertTrue(request_steps)
      self.assertIsNotNone(consumed_step)
      self.assertGreater(initial_chaff, 0)
      self.assertLess(
        int(getattr(env.envs[0].last_inst, "countermeasure_chaff_remaining", -1)),
        initial_chaff,
      )
      self.assertEqual(env.envs[0].last_inst.countermeasure_snapshot_producer, "countermeasure_release_projection")
      self.assertTrue(bool(getattr(env.envs[0].last_inst, "countermeasure_snapshot_post_ew", False)))
      self.assertGreaterEqual(float(getattr(env.envs[0].last_inst, "countermeasure_snapshot_time_s", -1.0)), 0.0)
    finally:
      model.close()
      env.close()

  def test_loader_registers_red_scripted_opponent_from_scenario(self) -> None:
    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(_DB_PATH))

    loader = ScenarioLoader(sim)
    _agent_id = int(loader.load_scenario(_SCENARIO_PATH, seed=20260516))
    red_id = int(loader.entities["Red_Fighter"])
    blue_id = int(loader.entities["Blue_Fighter"])

    self.assertIn(red_id, loader.scripted_opponents)
    controller = loader.scripted_opponents[red_id]
    self.assertEqual(int(getattr(controller, "target_id", 0)), blue_id)
    self.assertEqual(int(loader.scripted_opponent_reports[red_id]["target_id"]), blue_id)
    self.assertIsInstance(getattr(controller, "kernel", None), LoaderOwnedScriptedOpponentKernelView)

  def test_loader_compute_full_step_reports_combat_win_after_red_destroyed(self) -> None:
    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(_DB_PATH))

    loader = ScenarioLoader(sim)
    agent_id = int(loader.load_scenario(_SCENARIO_PATH, seed=20260516))
    red_id = int(loader.entities["Red_Fighter"])

    for _ in range(10):
      self.assertTrue(
        bool(
          sim.debug_apply_local_proximity_hit(
            agent_id,
            red_id,
            0.0,
            0.0,
            0.3,
            240.0,
            80.0,
          )
        )
      )
      sim.step()
      if not bool(sim.is_unit_active(red_id)):
        break
    self.assertFalse(bool(sim.is_unit_active(red_id)))

    terminated = False
    truncated = False
    reward = 0.0
    for step in range(1, 280):
      sim.step()
      truth = sim.get_agent_observation(agent_id)
      inst = sim.get_instrument_state(agent_id)
      obs = build_universal_observation(
        loader,
        inst,
        truth,
        mission_obs_mode="basic",
        max_contacts=10,
        max_rwr=4,
        include_proprio=False,
        last_action=None,
        action_space=None,
        steps=step,
        max_steps=loader.get_max_steps(),
      )
      reward, terminated, truncated, _status = loader.compute_full_step(
        obs,
        sim,
        step,
        loader.get_max_steps(),
        truth=truth,
        inst_state=inst,
      )
      if terminated or truncated:
        break

    self.assertTrue(bool(terminated))
    self.assertFalse(bool(truncated))
    self.assertEqual(str(loader.last_termination_reason), "combat_win")
    self.assertNotIn("objective_bonus", loader.last_reward_breakdown)
    self.assertGreater(float(loader.last_reward_breakdown.get("combat_win_bonus", 0.0)), 0.0)
    self.assertAlmostEqual(float(loader.last_reward_breakdown.get("total", 0.0)), 1500.0, places=6)
    self.assertGreater(float(reward), 0.0)

  def test_loader_compute_full_step_consumes_structured_damage_report_for_combat_win(self) -> None:
    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(_DB_PATH))

    loader = ScenarioLoader(sim)
    agent_id = int(loader.load_scenario(_SCENARIO_PATH, seed=20260516))
    red_id = int(loader.entities["Red_Fighter"])

    health_before = [float(value) for value in sim.get_unit_health(red_id)]
    self.assertTrue(bool(sim.is_unit_active(red_id)))

    report = None
    for _ in range(4):
      self.assertTrue(
        bool(
          sim.debug_apply_local_proximity_hit(
            agent_id,
            red_id,
            0.0,
            0.0,
            0.3,
            # This fixture requires a nonterminal mobility kill, not a heavy
            # fallback hit that can destroy the aircraft before that state.
            100.0,
            80.0,
          )
        )
      )
      events = sim.export_recent_engagement_events()
      self.assertGreaterEqual(len(events.damage_reports), 1)
      report = events.damage_reports[-1]
      if bool(report.mobility_kill):
        break

    self.assertIsNotNone(report)
    self.assertTrue(bool(report.mobility_kill))
    self.assertEqual(str(report.loss_state_to), "mobility_kill")
    self.assertFalse(bool(report.destroyed))
    self.assertTrue(bool(sim.is_unit_active(red_id)))
    self.assertEqual([float(value) for value in sim.get_unit_health(red_id)], health_before)

    truth = sim.get_agent_observation(agent_id)
    inst = sim.get_instrument_state(agent_id)
    obs = build_universal_observation(
      loader,
      inst,
      truth,
      mission_obs_mode="basic",
      max_contacts=10,
      max_rwr=4,
      include_proprio=False,
      last_action=None,
      action_space=None,
      steps=1,
      max_steps=loader.get_max_steps(),
    )
    reward, terminated, truncated, _status = loader.compute_full_step(
      obs,
      sim,
      1,
      loader.get_max_steps(),
      truth=truth,
      inst_state=inst,
    )

    self.assertTrue(bool(terminated))
    self.assertFalse(bool(truncated))
    self.assertEqual(str(loader.last_termination_reason), "combat_win")
    self.assertNotIn("objective_bonus", loader.last_reward_breakdown)
    self.assertGreater(float(loader.last_reward_breakdown.get("combat_win_bonus", 0.0)), 0.0)
    self.assertAlmostEqual(float(loader.last_reward_breakdown.get("total", 0.0)), 1500.0, places=6)
    self.assertGreater(float(reward), 0.0)

  def test_loader_damage_report_shaping_consumes_nonterminal_structured_damage_once(self) -> None:
    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(_DB_PATH))

    loader = ScenarioLoader(sim)
    agent_id = int(loader.load_scenario(_SCENARIO_PATH, seed=20260516))
    red_id = int(loader.entities["Red_Fighter"])

    self.assertTrue(
      bool(
        sim.debug_apply_local_proximity_hit(
          agent_id,
          red_id,
          0.0,
          0.0,
          0.3,
          80.0,
          40.0,
        )
      )
    )
    events = sim.export_recent_engagement_events()
    self.assertEqual(len(events.damage_reports), 1)
    report = events.damage_reports[0]
    self.assertLess(float(report.system_health_delta), 0.0)
    self.assertEqual(str(report.loss_state_to), "combat_capable")
    self.assertTrue(bool(sim.is_unit_active(red_id)))

    truth = sim.get_agent_observation(agent_id)
    inst = sim.get_instrument_state(agent_id)
    obs = build_universal_observation(
      loader,
      inst,
      truth,
      mission_obs_mode="basic",
      max_contacts=10,
      max_rwr=4,
      include_proprio=False,
      last_action=None,
      action_space=None,
      steps=1,
      max_steps=loader.get_max_steps(),
    )
    reward, terminated, truncated, _status = loader.compute_full_step(
      obs,
      sim,
      1,
      loader.get_max_steps(),
      truth=truth,
      inst_state=inst,
    )

    self.assertFalse(bool(terminated))
    self.assertFalse(bool(truncated))
    self.assertGreater(float(loader.last_reward_breakdown.get("air_combat_target_system_damage_progress", 0.0)), 0.0)
    self.assertGreater(float(loader.last_reward_breakdown.get("air_combat_target_mission_capability_progress", 0.0)), 0.0)
    self.assertAlmostEqual(float(loader.last_reward_breakdown.get("total", 0.0)), float(reward), places=6)
    self.assertGreater(float(reward), 0.0)

    truth = sim.get_agent_observation(agent_id)
    inst = sim.get_instrument_state(agent_id)
    obs = build_universal_observation(
      loader,
      inst,
      truth,
      mission_obs_mode="basic",
      max_contacts=10,
      max_rwr=4,
      include_proprio=False,
      last_action=None,
      action_space=None,
      steps=2,
      max_steps=loader.get_max_steps(),
    )
    reward2, terminated2, truncated2, _status2 = loader.compute_full_step(
      obs,
      sim,
      2,
      loader.get_max_steps(),
      truth=truth,
      inst_state=inst,
    )

    self.assertFalse(bool(terminated2))
    self.assertFalse(bool(truncated2))
    self.assertNotIn("air_combat_target_system_damage_progress", loader.last_reward_breakdown)
    self.assertAlmostEqual(float(loader.last_reward_breakdown.get("total", 0.0)), float(reward2), places=6)

  def test_loader_scripted_red_opponent_updates_command_and_can_fire(self) -> None:
    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(_DB_PATH))

    loader = ScenarioLoader(sim)
    _agent_id = int(loader.load_scenario(_SCENARIO_PATH, seed=20260516))
    red_id = int(loader.entities["Red_Fighter"])

    red_obs0 = sim.get_agent_observation(red_id)
    initial_missiles = int(getattr(red_obs0, "missiles_remaining", -1))
    self.assertEqual(initial_missiles, 4)

    saw_behavior = False
    red_fired = False
    for step in range(1, 220):
      sim.step()
      blue_truth = sim.get_agent_observation(int(loader.agent_id))
      blue_inst = sim.get_instrument_state(int(loader.agent_id))
      loader.steps = step
      loader.update_behaviors(step * sim.get_time_step(), truth=blue_truth, inst=blue_inst)

      report = loader.scripted_opponent_reports.get(red_id, {})
      if bool(report.get("active", False)):
        saw_behavior = True
      if bool(report.get("fired", False)):
        red_fired = True
        break

    self.assertTrue(saw_behavior)
    self.assertTrue(red_fired)

    red_obs1 = sim.get_agent_observation(red_id)
    self.assertLess(int(getattr(red_obs1, "missiles_remaining", -1)), initial_missiles)

  def test_world_batch_drone_weapon_employment_fixed_fire_smoke_reaches_weapon_release(self) -> None:
    env = WorldBatchVecEnv(
      scenario_path=_STAGE0_SCENARIO_PATH,
      n_envs=1,
      include_visual=False,
      include_proprio=True,
      action_mode="full",
      mission_obs_mode="basic",
      step_info_mode="full",
      execution_step_runtime_mode="compiled",
      flight_shaping_backend="compiled",
      worker_threads=1,
    )
    try:
      env.seed(20260525)
      env.reset()

      action = np.zeros((1, 17), dtype=np.float32)
      action[0, 0] = 0.02
      action[0, 3] = 0.65
      action[0, 9] = 1.0
      action[0, 13] = 1.0
      action[0, 14] = 1.0
      action[0, 16] = 1.0 / 7.0

      initial_missiles = int(getattr(env.envs[0].last_truth, "missiles_remaining", -1))
      self.assertEqual(initial_missiles, 4)
      fired = False
      info: dict[str, object] = {}
      done = False
      for _ in range(int(env.envs[0].max_steps)):
        _obs, _rewards, dones, infos = env.step(action)
        info = infos[0]
        done = bool(dones[0])
        missiles_remaining = int(
          getattr(env.envs[0].last_truth, "missiles_remaining", -1)
        )
        if missiles_remaining < initial_missiles:
          fired = True
        if done:
          break

      self.assertTrue(fired)
      self.assertIn(str(info.get("termination_reason")), {"combat_win", "combat_timeout"})
      if not bool(info.get("TimeLimit.truncated", False)):
        self.assertEqual(str(info.get("termination_reason")), "combat_win")
      else:
        self.assertEqual(str(info.get("termination_reason")), "combat_timeout")
      reward_terms = info.get("reward_terms", {})
      self.assertIsInstance(reward_terms, dict)
      if str(info.get("termination_reason")) == "combat_win":
        self.assertGreater(float(reward_terms.get("combat_win_bonus", 0.0)), 0.0)
    finally:
      env.close()


def test_countermeasure_semantic_producer_preserves_legacy_integer_api():
  instrument = ef_py.InstrumentState()
  assert instrument.countermeasure_snapshot_producer == "instrument_projection"
  assert instrument.countermeasure_snapshot_stage == 24
  instrument.countermeasure_snapshot_stage = 31
  assert instrument.countermeasure_snapshot_producer == "countermeasure_release_projection"
  instrument.countermeasure_snapshot_stage = 99
  assert instrument.countermeasure_snapshot_producer == "unknown"
