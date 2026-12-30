from __future__ import annotations

import copy
import json
import unittest

import numpy as np

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path


ensure_repo_imports()

from tests.support.world_batch_fixtures import (
  _assert_gpu_helper_capabilities_remain_fail_closed,
  _inline_batch_scenario,
  _inline_route_scenario,
  _make_detection,
  _spawn_request,
)


import ef_py # noqa: E402

from gym_envs.scenario_loader import ScenarioLoader # noqa: E402
from python.rl.runtime.world_batch import RuntimeFacadeAdapter # noqa: E402
from python.rl.tasking.leader_tasking import infer_route_ref_id # noqa: E402
from python.scenario.compiler import ( # noqa: E402
  DEFAULT_TERRAIN_TYPE,
  ScenarioCompiler,
  TERRAIN_TYPE_SOURCE_COMPATIBILITY,
  TERRAIN_TYPE_SOURCE_DEFAULT,
  _clone_scenario_value,
)
from python.scenario.runtime import ( # noqa: E402
  BatchWorldApplyBuffer,
  build_compiled_world_layout,
  load_compiled_scenario_for_setup_target,
  prepare_scenario_world_layout,
)


def _entity_ref(world_index: int, entity_id: int) -> ef_py.WorldEntityRef:
  ref = ef_py.WorldEntityRef()
  ref.world_index = int(world_index)
  ref.entity_id = int(entity_id)
  return ref


def _mission_assignment(world_index: int, entity_id: int, command) -> object:
  assignment = ef_py.WorldMissionCommandMaintainedAssignment()
  assignment.world_index = int(world_index)
  assignment.entity_id = int(entity_id)
  assignment.mission_command = ef_py.mission_command_maintained_batch_contract(command)
  return assignment


def _leader_intent_assignment(world_index: int, entity_id: int, intent) -> object:
  assignment = ef_py.WorldLeaderIntentMaintainedAssignment()
  assignment.world_index = int(world_index)
  assignment.entity_id = int(entity_id)
  assignment.leader_intent = ef_py.leader_intent_maintained_batch_contract(intent)
  return assignment


def _pilot_report_assignment(world_index: int, entity_id: int, report) -> object:
  assignment = ef_py.WorldPilotReportMaintainedAssignment()
  assignment.world_index = int(world_index)
  assignment.entity_id = int(entity_id)
  assignment.pilot_report = ef_py.pilot_report_maintained_batch_contract(report)
  return assignment












def _inline_route_template_scenario() -> dict:
  scenario = _inline_batch_scenario()
  scenario["environment"]["randomization"] = {
    "world_yaw_range": [20.0, 20.0],
    "world_yaw_origin": [0.0, 0.0],
    "rotate_mission_heading_with_world": True,
  }
  scenario["mission_command"] = {
    "command_code": 3,
    "target_heading": 90.0,
    "target_altitude": 1200.0,
    "target_speed": 180.0,
    "waypoint_mode": "flyby",
    "randomization": {
      "waypoint_templates": [
        [
          {"x": 500.0, "y": 0.0, "altitude_m": 1200.0, "speed_mps": 180.0, "radius_m": 700.0},
          {"x": 2000.0, "y": 1000.0, "altitude_m": 1200.0, "speed_mps": 180.0, "radius_m": 700.0},
        ]
      ]
    },
  }
  return scenario


def _inline_route_generator_scenario() -> dict:
  scenario = _inline_batch_scenario()
  scenario["mission_command"] = {
    "command_code": 3,
    "target_heading": 90.0,
    "target_altitude": 1200.0,
    "target_speed": 180.0,
    "waypoint_mode": "flyby",
    "randomization": {
      "route_generator": {
        "enabled": True,
        "waypoint_count_range": [3, 3],
        "first_leg_length_m_range": [4000.0, 4000.0],
        "subsequent_leg_length_m_range": [5000.0, 5000.0],
        "waypoint_radius_m_range": [700.0, 700.0],
        "speed_mps_range": [180.0, 180.0],
        "altitude_m_range": [1200.0, 1200.0],
        "turn_angle_deg_range": [20.0, 20.0],
        "min_turn_abs_deg": 5.0,
        "max_turn_abs_deg": 30.0,
      }
    },
  }
  return scenario


class BatchScenarioRuntimeTests(unittest.TestCase):
  def test_load_compiled_scenario_batch_reuses_apply_buffer(self) -> None:
    compiled = ScenarioCompiler.compile_data(_inline_batch_scenario())
    adapter = RuntimeFacadeAdapter(2)
    self.assertTrue(adapter.load_database(resolve_repo_path("examples", "config", "database")))
    apply_buffer = BatchWorldApplyBuffer(2)

    worlds_a = load_compiled_scenario_for_setup_target(
      adapter,
      compiled,
      seeds=[11, 17],
      apply_buffer=apply_buffer,
    )
    worlds_b = load_compiled_scenario_for_setup_target(
      adapter,
      compiled,
      seeds=[21, 27],
      apply_buffer=apply_buffer,
    )

    self.assertEqual(len(worlds_a), 2)
    self.assertEqual(len(worlds_b), 2)
    self.assertEqual(len(apply_buffer.terrain_assignments), 2)
    self.assertEqual(len(apply_buffer.wind_assignments), 2)
    self.assertEqual(len(apply_buffer.zone_defs), 2)
    self.assertEqual(len(apply_buffer.spawn_requests), 4)
    self.assertNotEqual(float(worlds_a[0].layout.world_yaw_deg), float(worlds_b[0].layout.world_yaw_deg))
    self.assertIsNotNone(worlds_b[0].agent_id)
    self.assertEqual(len(worlds_b[0].active_roster), 2)
    self.assertEqual(len(worlds_b[1].active_roster), 2)
    self.assertEqual([int(member.world_index) for member in worlds_b[0].active_roster], [0, 0])
    self.assertEqual([int(member.world_index) for member in worlds_b[1].active_roster], [1, 1])
    obs = adapter.get_agent_observation(0, int(worlds_b[0].agent_id))
    self.assertEqual(int(obs.id), int(worlds_b[0].agent_id))

  def test_load_compiled_scenario_batch_spawns_worlds(self) -> None:
    compiled = ScenarioCompiler.compile_data(_inline_batch_scenario())
    batch = ef_py.WorldBatchRuntime(2)
    self.assertTrue(batch.load_database(resolve_repo_path("examples", "config", "database")))

    with self.assertRaisesRegex(RuntimeError, "maintained facade setup target"):
      load_compiled_scenario_for_setup_target(batch, compiled, seeds=[11, 17])

    adapter = RuntimeFacadeAdapter(2)
    self.assertTrue(adapter.load_database(resolve_repo_path("examples", "config", "database")))
    worlds = load_compiled_scenario_for_setup_target(adapter, compiled, seeds=[11, 17])
    self.assertEqual(len(worlds), 2)
    self.assertIsNotNone(worlds[0].agent_id)
    self.assertIsNotNone(worlds[1].agent_id)
    self.assertIn("Lead", worlds[0].entities)
    self.assertIn("Wing", worlds[1].entities)
    self.assertNotEqual(float(worlds[0].layout.world_yaw_deg), float(worlds[1].layout.world_yaw_deg))

    refs = []
    for world_index, applied in enumerate(worlds):
      ref = ef_py.WorldEntityRef()
      ref.world_index = int(world_index)
      ref.entity_id = int(applied.agent_id)
      refs.append(ref)

    observations = adapter.get_agent_observations_batch(refs)
    self.assertEqual(len(observations), 2)
    self.assertNotEqual(float(observations[0].x), float(observations[1].x))

  def test_scenario_loader_and_batch_runtime_share_setup_semantics(self) -> None:
    compiled = ScenarioCompiler.compile_data(_inline_batch_scenario())

    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(resolve_repo_path("examples", "config", "database")))
    loader = ScenarioLoader(sim)
    loader_agent_id = loader.load_compiled_scenario(compiled, seed=23)
    loader_obs = sim.get_agent_observation(int(loader_agent_id))

    adapter = RuntimeFacadeAdapter(1)
    self.assertTrue(adapter.load_database(resolve_repo_path("examples", "config", "database")))
    worlds = load_compiled_scenario_for_setup_target(adapter, compiled, seeds=[23])
    self.assertEqual(len(worlds), 1)
    batch_obs = adapter.get_agent_observation(0, int(worlds[0].agent_id))

    self.assertAlmostEqual(float(loader.world_yaw_deg), float(worlds[0].layout.world_yaw_deg), places=6)
    self.assertAlmostEqual(float(loader_obs.x), float(batch_obs.x), places=6)
    self.assertAlmostEqual(float(loader_obs.y), float(batch_obs.y), places=6)
    self.assertAlmostEqual(float(loader_obs.z), float(batch_obs.z), places=6)
    self.assertEqual(set(loader.entities.keys()), set(worlds[0].entities.keys()))

  def test_route_ref_id_is_cached_after_waypoint_parse(self) -> None:
    compiled = ScenarioCompiler.compile_data(_inline_route_scenario())

    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(resolve_repo_path("examples", "config", "database")))
    loader = ScenarioLoader(sim)
    agent_id = loader.load_compiled_scenario(compiled, seed=31)

    self.assertIsNotNone(agent_id)
    cached_before = loader._cached_route_ref_id
    route_ref_id_1 = infer_route_ref_id(loader)
    route_ref_id_2 = infer_route_ref_id(loader)

    self.assertGreater(int(route_ref_id_1), 0)
    self.assertEqual(int(route_ref_id_1), int(route_ref_id_2))
    if cached_before is not None:
      self.assertEqual(int(cached_before), int(route_ref_id_1))
    self.assertEqual(int(loader._cached_route_ref_id), int(route_ref_id_1))

  def test_compiled_route_metadata_materializes_runtime_waypoint_cache(self) -> None:
    compiled = ScenarioCompiler.compile_data(_inline_route_scenario())

    self.assertEqual(len(compiled.runtime_metadata.normalized_route_waypoints), 2)
    self.assertGreater(int(compiled.runtime_metadata.mission_command_template.get("route_ref_id", 0)), 0)

    layout = build_compiled_world_layout(compiled, seed=41)
    mission_cmd = layout.scenario_data.get("mission_command", {})
    self.assertIsInstance(mission_cmd.get("_normalized_waypoints"), list)
    self.assertEqual(len(mission_cmd.get("_normalized_waypoints", [])), 2)
    self.assertEqual(
      int(mission_cmd.get("route_ref_id", 0)),
      int(compiled.runtime_metadata.mission_command_template.get("route_ref_id", 0)),
    )

  def test_compiled_layout_template_matches_legacy_layout_build(self) -> None:
    compiled = ScenarioCompiler.compile_data(_inline_batch_scenario())

    layout_compiled = build_compiled_world_layout(compiled, seed=41, use_compiled_template=True)
    legacy_data = compiled.instantiate_runtime()
    legacy_data["mission_command"] = _clone_scenario_value(compiled.runtime_metadata.mission_command_template)
    legacy_layout = prepare_scenario_world_layout(
      legacy_data,
      seed=41,
      rng=np.random.RandomState(41),
      compiled_template=None,
    )

    self.assertAlmostEqual(float(layout_compiled.world_yaw_deg), float(legacy_layout.world_yaw_deg), places=6)
    self.assertEqual(len(layout_compiled.zones), len(legacy_layout.zones))
    self.assertEqual(len(layout_compiled.spawns), len(legacy_layout.spawns))
    self.assertAlmostEqual(float(layout_compiled.wind_speed_mps), float(legacy_layout.wind_speed_mps), places=6)
    self.assertAlmostEqual(float(layout_compiled.wind_dir_from_deg), float(legacy_layout.wind_dir_from_deg), places=6)
    self.assertAlmostEqual(float(layout_compiled.spawns[0].x), float(legacy_layout.spawns[0].x), places=6)
    self.assertAlmostEqual(float(layout_compiled.spawns[0].y), float(legacy_layout.spawns[0].y), places=6)
    self.assertAlmostEqual(float(layout_compiled.spawns[0].heading), float(legacy_layout.spawns[0].heading), places=6)

  def test_compiled_layout_template_defaults_missing_terrain_type_to_non_legacy_mainline(self) -> None:
    scenario = _inline_batch_scenario()
    scenario["environment"].pop("terrain_type", None)
    compiled = ScenarioCompiler.compile_data(scenario)

    layout_compiled = build_compiled_world_layout(compiled, seed=41, use_compiled_template=True)
    legacy_data = compiled.instantiate_runtime()
    legacy_data["mission_command"] = _clone_scenario_value(compiled.runtime_metadata.mission_command_template)
    legacy_layout = prepare_scenario_world_layout(
      legacy_data,
      seed=41,
      rng=np.random.RandomState(41),
      compiled_template=None,
    )

    self.assertEqual(compiled.runtime_metadata.layout_template.terrain_type, DEFAULT_TERRAIN_TYPE)
    self.assertEqual(compiled.runtime_metadata.layout_template.terrain_type_source, TERRAIN_TYPE_SOURCE_DEFAULT)
    self.assertEqual(layout_compiled.terrain_type, DEFAULT_TERRAIN_TYPE)
    self.assertEqual(layout_compiled.terrain_type_source, TERRAIN_TYPE_SOURCE_DEFAULT)
    self.assertEqual(legacy_layout.terrain_type, DEFAULT_TERRAIN_TYPE)
    self.assertEqual(legacy_layout.terrain_type_source, TERRAIN_TYPE_SOURCE_DEFAULT)

  def test_compiled_layout_template_marks_explicit_legacy_terrain_as_compatibility(self) -> None:
    compiled = ScenarioCompiler.compile_data(_inline_batch_scenario())

    layout = build_compiled_world_layout(compiled, seed=41, use_compiled_template=True)

    self.assertEqual(compiled.runtime_metadata.layout_template.terrain_type, "legacy")
    self.assertEqual(
      compiled.runtime_metadata.layout_template.terrain_type_source,
      TERRAIN_TYPE_SOURCE_COMPATIBILITY,
    )
    self.assertEqual(layout.terrain_type, "legacy")
    self.assertEqual(layout.terrain_type_source, TERRAIN_TYPE_SOURCE_COMPATIBILITY)

  def test_worlds_do_not_share_nested_routes_rewards_or_native_objectives(self) -> None:
    raw = _inline_route_template_scenario()
    raw["rewards"] = {"test": {"weights": [1]}, "success_ground_track_error_power": 3}
    raw["meta"] = {"case": {"labels": ["retained"]}}
    raw["objectives"] = [{"type": "conditional", "reward": 12, "conditions": [{"property": "speed", "value": 1}]}]
    compiled = ScenarioCompiler.compile_data(raw)
    adapter = RuntimeFacadeAdapter(2)
    self.assertTrue(adapter.load_database(resolve_repo_path("examples", "config", "database")))
    worlds = load_compiled_scenario_for_setup_target(adapter, compiled, seeds=[41, 41])
    left, right = [world.layout.scenario_data["mission_command"]["randomization"] for world in worlds]
    left["waypoint_templates"][0][0]["x"] = 8000.0
    self.assertEqual(right["waypoint_templates"][0][0]["x"], 500.0)
    loaders = [adapter.make_scenario_loader(i) for i in range(2)]
    for loader, world in zip(loaders, worlds):
      loader._compiled_scenario = compiled
      loader.load_prepared_world(world, seed=41, sync_to_kernel=False)
    a, b = loaders
    a.get_rewards_config()["test"]["weights"].clear()
    a._compiled_meta_cfg["case"]["labels"].clear()
    a._compiled_conditional_objectives[0].reward_bonus = 100
    a._compiled_conditional_objectives[0].conditions = []
    a._objective_shaping_cfg.ground_track_power = 5
    self.assertEqual(b.get_rewards_config()["test"]["weights"], [1])
    self.assertEqual(b._compiled_meta_cfg["case"]["labels"], ["retained"])
    self.assertEqual(b._compiled_conditional_objectives[0].reward_bonus, 12)
    self.assertEqual(len(b._compiled_conditional_objectives[0].conditions), 1)
    self.assertEqual(b._objective_shaping_cfg.ground_track_power, 3)
    self.assertTrue(compiled.is_fresh())
    self.assertEqual(compiled.instantiate_runtime()["meta"]["case"]["labels"], ["retained"])

  def test_batch_loaded_route_template_preserves_rotated_waypoint_cache(self) -> None:
    compiled = ScenarioCompiler.compile_data(_inline_route_template_scenario())
    adapter = RuntimeFacadeAdapter(1)
    self.assertTrue(adapter.load_database(resolve_repo_path("examples", "config", "database")))

    worlds = load_compiled_scenario_for_setup_target(adapter, compiled, seeds=[41])
    loader = adapter.make_scenario_loader(0)
    loader._compiled_scenario = compiled
    loader._compiled_runtime_metadata = compiled.runtime_metadata
    loader.load_prepared_world(worlds[0], seed=41, sync_to_kernel=False)

    cached = loader.mission_cmd.get("_normalized_waypoints", None)
    self.assertTrue(bool(loader.mission_cmd.get("_runtime_waypoint_cache_valid", False)))
    self.assertIsInstance(cached, list)
    self.assertEqual(len(cached), 2)
    self.assertGreater(int(loader.mission_cmd.get("route_ref_id", 0)), 0)
    self.assertEqual(
      int(loader.mission_cmd.get("route_ref_id", 0)),
      int(compiled.runtime_metadata.waypoint_template_route_ref_ids[0]),
    )
    self.assertAlmostEqual(float(cached[0]["x"]), float(loader.mission_cmd["waypoints"][0]["x"]), places=6)
    self.assertAlmostEqual(float(cached[0]["y"]), float(loader.mission_cmd["waypoints"][0]["y"]), places=6)

  def test_batch_loaded_route_generator_uses_runtime_agent_spawn_context(self) -> None:
    compiled = ScenarioCompiler.compile_data(_inline_route_generator_scenario())
    adapter = RuntimeFacadeAdapter(1)
    self.assertTrue(adapter.load_database(resolve_repo_path("examples", "config", "database")))

    worlds = load_compiled_scenario_for_setup_target(adapter, compiled, seeds=[53])
    loader = adapter.make_scenario_loader(0)
    loader._compiled_scenario = compiled
    loader._compiled_runtime_metadata = compiled.runtime_metadata
    loader.load_prepared_world(worlds[0], seed=53, sync_to_kernel=False)

    self.assertEqual(len(loader.waypoints), 3)
    self.assertTrue(bool(loader.mission_cmd.get("_route_generator_used", False)))
    self.assertGreater(int(loader.mission_cmd.get("route_ref_id", 0)), 0)
    self.assertNotIn("entities", worlds[0].layout.scenario_data)
    self.assertIn("_runtime_agent_spawn", worlds[0].layout.scenario_data)

  def test_world_batch_runtime_live_candidate_helpers_cover_sensor_visual_and_comm(self) -> None:
    batch = ef_py.WorldBatchRuntime(1)
    self.assertTrue(batch.load_database(resolve_repo_path("examples", "config", "database")))
    batch.reset_batch([17])

    lead = batch.world_raw_quarantine(0).spawn_unit(ef_py.Side.Blue, "Aircraft", 0.0, 0.0, 1200.0, 0.0, 0.0, 0.0, 0.0, 180.0, 0.0)
    friend = batch.world_raw_quarantine(0).spawn_unit(ef_py.Side.Blue, "Aircraft", 0.0, 1200.0, 1200.0, 0.0, 0.0, 0.0, 0.0, 180.0, 0.0)
    foe_close = batch.world_raw_quarantine(0).spawn_unit(ef_py.Side.Red, "Aircraft", 2000.0, 0.0, 1200.0, 180.0, 0.0, 0.0, 0.0, 180.0, 0.0)
    foe_far = batch.world_raw_quarantine(0).spawn_unit(ef_py.Side.Red, "Aircraft", 60000.0, 0.0, 1200.0, 180.0, 0.0, 0.0, 0.0, 180.0, 0.0)

    refs = [_entity_ref(0, int(lead))]
    expected_sensor_and_visual = [int(friend), int(foe_close)]
    expected_comm = [int(friend)]

    for use_gpu in (False, True):
      sensor_ids = [int(v) for v in batch.get_sensor_candidate_ids_batch(refs, use_gpu)[0]]
      visual_ids = [int(v) for v in batch.get_visual_candidate_ids_batch(refs, 25000.0, use_gpu)[0]]
      comm_ids = [int(v) for v in batch.get_comm_candidate_ids_batch(refs, use_gpu)[0]]

      for ids in (sensor_ids, visual_ids, comm_ids):
        self.assertEqual(ids, sorted(ids))
        self.assertNotIn(int(lead), ids)
        self.assertNotIn(int(foe_far), ids)

      self.assertEqual(sensor_ids, expected_sensor_and_visual)
      self.assertEqual(visual_ids, expected_sensor_and_visual)
      self.assertEqual(comm_ids, expected_comm)

    _assert_gpu_helper_capabilities_remain_fail_closed(self)

if __name__ == "__main__":
  unittest.main()
