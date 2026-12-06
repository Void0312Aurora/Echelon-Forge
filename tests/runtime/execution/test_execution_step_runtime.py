from __future__ import annotations

import json
import math
import unittest

from python.runtime_bootstrap import ensure_repo_imports


ensure_repo_imports()

import ef_py # noqa: E402


def _build_execution_runtime_inputs(runtime_type, marker: int):
  inputs = runtime_type()
  (inputs.has_mission_observation, inputs.has_step_info,
   inputs.has_execution_step, inputs.has_flight_shaping) = (
    bool(marker & bit) for bit in (0x1, 0x2, 0x4, 0x8)
  )
  inputs.mission_observation.mode_code = 0
  inputs.mission_observation.command_code = float(marker)
  (inputs.execution_step.safety.finite_state_valid, inputs.execution_step.safety.health,
   inputs.execution_step.safety.survival_reward) = (True, 100.0, 0.01 * marker)
  inputs.flight_shaping.truth_speed_mps = 100.0 + marker
  inputs.flight_shaping.speed_reward_weight = 0.01
  return inputs


def _common_execution_runtime_product_signature(products):
  return (
    tuple(bool(getattr(products, name)) for name in (
      "valid", "mission_observation_evaluated", "step_info_evaluated",
      "execution_step_evaluated", "flight_shaping_evaluated")),
    tuple(float(value) for value in products.mission_observation.values),
    (bool(products.execution_step.valid), float(products.execution_step.compiled_reward_total),
     products.execution_step.reason_code),
    (bool(products.flight_shaping.valid), float(products.flight_shaping.speed_reward)),
  )


class ExecutionStepRuntimeTests(unittest.TestCase):
  def test_nan_guard_returns_early_failure_and_skips_other_paths(self) -> None:
    inputs = ef_py.ExecutionStepRuntimeInputs()
    inputs.safety.finite_state_valid = False
    inputs.safety.crash_penalty = -321.0
    inputs.has_approach = True
    inputs.approach.valid = True
    inputs.approach.capture_bonus = 5.0
    inputs.has_waypoint = True
    inputs.waypoint.valid = True
    inputs.waypoint.reached_bonus = 10.0
    inputs.has_objectives = True
    inputs.objectives = [ef_py.ConditionalObjectiveSpec()]

    out = ef_py.compute_execution_step_runtime(inputs)
    self.assertTrue(bool(out.valid))
    self.assertTrue(bool(out.terminated))
    self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.NanGuard)
    self.assertEqual(out.final_reason_code, ef_py.TerminationReasonCode.NanGuard)
    self.assertAlmostEqual(float(out.compiled_reward_total), -321.0, places=6)
    self.assertFalse(bool(out.approach_evaluated))
    self.assertFalse(bool(out.waypoint_evaluated))
    self.assertFalse(bool(out.objective_evaluated))

  def test_gear_collapse_excludes_later_runway_terms(self) -> None:
    for penalty in (-500.0, 0.0):
      with self.subTest(gear_collapse_penalty=penalty):
        inputs = ef_py.ExecutionStepRuntimeInputs()
        inputs.safety.survival_reward = 0.02
        inputs.safety.gear_collapsed = True
        inputs.safety.gear_collapse_penalty = penalty
        inputs.safety.runway_surface_phase = True
        inputs.safety.on_runway_task = False
        inputs.safety.off_runway_penalty = -1.0
        inputs.safety.gear_stress = 0.5
        inputs.safety.gear_stress_penalty_weight = -10.0
        inputs.safety.speed_mps = 50.0
        inputs.safety.off_runway_terminate_speed = 40.0
        inputs.safety.off_runway_steps = 3
        inputs.safety.off_runway_terminate_grace_s = 0.10
        inputs.safety.time_step_s = 0.05
        inputs.safety.off_runway_terminate_penalty = -200.0
        inputs.has_waypoint = True
        inputs.waypoint.valid = True
        inputs.waypoint.dist_m = 0.0
        inputs.waypoint.waypoint_radius_m = 100.0
        inputs.waypoint_episode_success = True
        inputs.waypoint_episode_success_bonus = 600.0
        inputs.has_objectives = True

        out = ef_py.compute_execution_step_runtime(inputs)
        self.assertTrue(bool(out.terminated))
        self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.GearCollapse)
        self.assertEqual(out.final_reason_code, ef_py.TerminationReasonCode.GearCollapse)
        self.assertEqual(float(out.status3), -1.0)
        self.assertEqual(float(out.safety.gear_collapse_penalty), penalty)
        self.assertEqual(float(out.safety.off_runway_penalty), 0.0)
        self.assertEqual(float(out.safety.gear_stress_penalty), 0.0)
        self.assertEqual(float(out.safety.off_runway_terminate_penalty), 0.0)
        self.assertFalse(bool(out.waypoint_evaluated))
        self.assertFalse(bool(out.objective_evaluated))
        self.assertAlmostEqual(float(out.compiled_reward_total), penalty + 0.02, places=6)

  def test_off_runway_terms_and_grace_window_survive_composition(self) -> None:
    for penalty in (-200.0, 0.0):
      for steps in (2, 3):
        with self.subTest(off_runway_terminate_penalty=penalty, steps=steps):
          inputs = ef_py.ExecutionStepRuntimeInputs()
          inputs.safety.survival_reward = 0.02
          inputs.safety.runway_surface_phase = True
          inputs.safety.on_runway_task = False
          inputs.safety.off_runway_penalty = -1.0
          inputs.safety.gear_stress = 0.5
          inputs.safety.gear_stress_penalty_weight = -10.0
          inputs.safety.speed_mps = 50.0
          inputs.safety.off_runway_terminate_speed = 40.0
          inputs.safety.off_runway_steps = steps
          inputs.safety.off_runway_terminate_grace_s = 0.10
          inputs.safety.time_step_s = 0.05
          inputs.safety.off_runway_terminate_penalty = penalty

          out = ef_py.compute_execution_step_runtime(inputs)
          terminated = steps > 2
          reason = (ef_py.TerminationReasonCode.OffRunwayTerminate if terminated
                    else ef_py.TerminationReasonCode.Running)
          self.assertEqual(bool(out.terminated), terminated)
          self.assertEqual(out.reason_code, reason)
          self.assertEqual(out.final_reason_code, reason)
          self.assertEqual(float(out.status3), -1.0 if terminated else 0.0)
          self.assertEqual(float(out.safety.off_runway_penalty), -1.0)
          self.assertEqual(float(out.safety.gear_stress_penalty), -5.0)
          self.assertEqual(float(out.safety.off_runway_terminate_penalty),
                           penalty if terminated else 0.0)
          self.assertAlmostEqual(float(out.compiled_reward_total),
                                 -5.98 + (penalty if terminated else 0.0), places=6)

  def test_zero_safety_terminal_penalties_preserve_reason_and_skip_success(self) -> None:
    cases = (
      ("finite_state_valid", False, ef_py.TerminationReasonCode.NanGuard, False),
      ("health", 0.0, ef_py.TerminationReasonCode.CrashHealth, False),
      ("aoa_abs_deg", 60.0, ef_py.TerminationReasonCode.FailfastDeepStall, True),
      ("roll_abs_deg", 140.0, ef_py.TerminationReasonCode.FailfastInvertedLowAlt, True),
      ("pitch_abs_deg", 90.0, ef_py.TerminationReasonCode.FailfastExtremePitch, True),
    )
    for field, value, reason, approach_evaluated in cases:
      with self.subTest(reason=reason):
        inputs = ef_py.ExecutionStepRuntimeInputs()
        inputs.safety.survival_reward = 0.02
        inputs.safety.crash_penalty = 0.0
        inputs.safety.failfast_penalty = 0.0
        inputs.safety.airborne = True
        inputs.safety.aoa_valid = True
        inputs.safety.stall_penalty_weight = 0.0
        setattr(inputs.safety, field, value)
        inputs.has_approach = True
        inputs.approach.valid = True
        inputs.approach.ils_valid = True
        inputs.approach.ils_loc_dev = 0.0
        inputs.approach.ils_gs_dev = 0.0
        inputs.approach.capture_bonus = 5.0
        inputs.approach.capture_localizer_band = 0.2
        inputs.approach.capture_glideslope_band = 0.2
        inputs.has_waypoint = True
        inputs.waypoint.valid = True
        inputs.waypoint.dist_m = 0.0
        inputs.waypoint.waypoint_radius_m = 100.0
        inputs.waypoint_episode_success = True
        inputs.waypoint_episode_success_bonus = 600.0
        inputs.has_objectives = True
        inputs.truncated = True

        out = ef_py.compute_execution_step_runtime(inputs)
        self.assertTrue(bool(out.terminated))
        self.assertEqual(out.reason_code, reason)
        self.assertEqual(out.final_reason_code, reason)
        self.assertEqual(float(out.status3), -1.0)
        self.assertEqual(bool(out.approach_evaluated), approach_evaluated)
        self.assertFalse(bool(out.waypoint_evaluated))
        self.assertFalse(bool(out.objective_evaluated))
        self.assertAlmostEqual(float(out.compiled_reward_total),
                               5.02 if approach_evaluated else 0.0, places=6)

  def test_waypoint_success_has_priority_over_objectives(self) -> None:
    inputs = ef_py.ExecutionStepRuntimeInputs()
    inputs.safety.finite_state_valid = True
    inputs.safety.health = 100.0
    inputs.safety.survival_reward = 0.02

    inputs.has_waypoint = True
    inputs.waypoint.valid = True
    inputs.waypoint.waypoint_index = 1
    inputs.waypoint.waypoint_count = 2
    inputs.waypoint.dist_m = 80.0
    inputs.waypoint.waypoint_radius_m = 100.0
    inputs.waypoint.reached_bonus = 7.0
    inputs.waypoint_episode_success = True
    inputs.waypoint_episode_success_bonus = 600.0

    spec = ef_py.ConditionalObjectiveSpec()
    spec.reward_bonus = 2200.0
    cond = ef_py.ConditionalObjectiveCondition()
    cond.property_code = ef_py.ConditionalObjectiveProperty.OnGround
    cond.op_code = ef_py.ConditionalObjectiveOp.GreaterEqual
    cond.target_kind = ef_py.ConditionalObjectiveTargetKind.Literal
    cond.target_value = 0.5
    spec.conditions = [cond]
    inputs.has_objectives = True
    inputs.objectives = [spec]
    inputs.objective_inputs.on_ground = True

    out = ef_py.compute_execution_step_runtime(inputs)
    self.assertTrue(bool(out.valid))
    self.assertTrue(bool(out.waypoint_evaluated))
    self.assertTrue(bool(out.waypoint.arrived))
    self.assertTrue(bool(out.waypoint_episode_success))
    self.assertTrue(bool(out.terminated))
    self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.SuccessWaypoint)
    self.assertEqual(out.final_reason_code, ef_py.TerminationReasonCode.SuccessWaypoint)
    self.assertEqual(int(out.matched_objective_index), -1)
    self.assertAlmostEqual(float(out.compiled_reward_total), 607.02, places=6)

  def test_objective_match_updates_status_and_aggregates_shaping(self) -> None:
    inputs = ef_py.ExecutionStepRuntimeInputs()
    inputs.safety.finite_state_valid = True
    inputs.safety.health = 100.0
    inputs.safety.survival_reward = 0.02

    inputs.has_approach = True
    inputs.approach.valid = True
    inputs.approach.ils_valid = True
    inputs.approach.ils_loc_dev = 0.1
    inputs.approach.ils_gs_dev = 0.1
    inputs.approach.ils_dme_m = 9000.0
    inputs.approach.has_prev_loc = True
    inputs.approach.prev_loc_abs = 0.3
    inputs.approach.has_prev_gs = True
    inputs.approach.prev_gs_abs = 0.4
    inputs.approach.has_prev_dme = True
    inputs.approach.prev_dme_m = 9100.0
    inputs.approach.localizer_improve_weight = 2.0
    inputs.approach.glideslope_improve_weight = 2.0
    inputs.approach.dme_progress_weight = 1.0
    inputs.approach.dme_progress_localizer_band = 0.2
    inputs.approach.dme_progress_glideslope_band = 0.2
    inputs.approach.capture_bonus = 5.0
    inputs.approach.capture_localizer_band = 0.2
    inputs.approach.capture_glideslope_band = 0.2

    spec = ef_py.ConditionalObjectiveSpec()
    spec.reward_bonus = 2200.0

    cond_alt = ef_py.ConditionalObjectiveCondition()
    cond_alt.property_code = ef_py.ConditionalObjectiveProperty.AltitudeAGL
    cond_alt.op_code = ef_py.ConditionalObjectiveOp.LessEqual
    cond_alt.target_kind = ef_py.ConditionalObjectiveTargetKind.Literal
    cond_alt.target_value = 2.5

    cond_ground = ef_py.ConditionalObjectiveCondition()
    cond_ground.property_code = ef_py.ConditionalObjectiveProperty.OnGround
    cond_ground.op_code = ef_py.ConditionalObjectiveOp.GreaterEqual
    cond_ground.target_kind = ef_py.ConditionalObjectiveTargetKind.Literal
    cond_ground.target_value = 0.5

    cond_speed = ef_py.ConditionalObjectiveCondition()
    cond_speed.property_code = ef_py.ConditionalObjectiveProperty.Speed
    cond_speed.op_code = ef_py.ConditionalObjectiveOp.LessEqual
    cond_speed.target_kind = ef_py.ConditionalObjectiveTargetKind.CommandSpeed
    cond_speed.target_scale = 1.1

    spec.conditions = [cond_alt, cond_ground, cond_speed]
    inputs.has_objectives = True
    inputs.objectives = [spec]
    inputs.objective_inputs.altitude_agl_m = 1.5
    inputs.objective_inputs.on_ground = True
    inputs.objective_inputs.speed_mps = 95.0
    inputs.objective_inputs.target_speed_mps = 100.0
    inputs.objective_inputs.has_runway_cross_m = True
    inputs.objective_inputs.runway_cross_m = 6.0
    inputs.objective_inputs.ground_track_error_deg = 12.0

    inputs.objective_shaping.runway_cross_penalty_weight = -0.5
    inputs.objective_shaping.runway_cross_deadband_m = 2.0
    inputs.objective_shaping.runway_cross_norm_m = 10.0
    inputs.objective_shaping.runway_cross_power = 2.0
    inputs.objective_shaping.ground_track_penalty_weight = -1.0
    inputs.objective_shaping.ground_track_deadband_deg = 5.0
    inputs.objective_shaping.ground_track_norm_deg = 10.0
    inputs.objective_shaping.ground_track_power = 2.0

    out = ef_py.compute_execution_step_runtime(inputs)
    self.assertTrue(bool(out.valid))
    self.assertTrue(bool(out.approach_evaluated))
    self.assertTrue(bool(out.objective_evaluated))
    self.assertTrue(bool(out.terminated))
    self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.SuccessObjective)
    self.assertEqual(out.final_reason_code, ef_py.TerminationReasonCode.SuccessObjective)
    self.assertEqual(int(out.matched_objective_index), 0)
    self.assertAlmostEqual(float(out.status0), 1.5, places=6)
    self.assertAlmostEqual(float(out.status1), 1.0, places=6)
    self.assertAlmostEqual(float(out.status2), 95.0, places=6)
    self.assertTrue(math.isclose(float(out.compiled_reward_total), 2230.45, rel_tol=1.0e-6, abs_tol=1.0e-6))

  def test_truncated_nonterminal_step_finalizes_to_timeout(self) -> None:
    inputs = ef_py.ExecutionStepRuntimeInputs()
    inputs.safety.finite_state_valid = True
    inputs.safety.health = 100.0
    inputs.safety.survival_reward = 0.02
    inputs.truncated = True

    out = ef_py.compute_execution_step_runtime(inputs)
    self.assertTrue(bool(out.valid))
    self.assertFalse(bool(out.terminated))
    self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.Running)
    self.assertEqual(out.final_reason_code, ef_py.TerminationReasonCode.Timeout)
    self.assertAlmostEqual(float(out.compiled_reward_total), 0.02, places=6)

  def test_approach_terms_are_retained_when_safety_failfast_terminates(self) -> None:
    inputs = ef_py.ExecutionStepRuntimeInputs()
    inputs.safety.finite_state_valid = True
    inputs.safety.health = 100.0
    inputs.safety.survival_reward = 0.02
    inputs.safety.airborne = True
    inputs.safety.aoa_valid = True
    inputs.safety.aoa_abs_deg = 55.0
    inputs.safety.failfast_penalty = -50.0
    inputs.has_approach = True
    inputs.approach.valid = True
    inputs.approach.ils_valid = True
    inputs.approach.ils_loc_dev = 0.0
    inputs.approach.ils_gs_dev = 0.0
    inputs.approach.capture_bonus = 5.0
    inputs.approach.capture_localizer_band = 0.2
    inputs.approach.capture_glideslope_band = 0.2

    out = ef_py.compute_execution_step_runtime(inputs)
    self.assertTrue(bool(out.valid))
    self.assertTrue(bool(out.terminated))
    self.assertTrue(bool(out.approach_evaluated))
    self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.FailfastDeepStall)
    self.assertAlmostEqual(float(out.approach.approach_capture_bonus), 5.0, places=6)
    self.assertAlmostEqual(float(out.compiled_reward_total), -84.98, places=6)


class ExecutionEpisodeRuntimeTests(unittest.TestCase):
  def test_frame_compatibility_runtime_matches_episode_owner_across_batch_boundaries(self) -> None:
    self.assertNotIsInstance(ef_py.ExecutionEpisodeRuntimeInputs(), ef_py.ExecutionFrameRuntimeInputs)
    for marker in range(16):
      frame_inputs = _build_execution_runtime_inputs(ef_py.ExecutionFrameRuntimeInputs, marker)
      episode_inputs = _build_execution_runtime_inputs(ef_py.ExecutionEpisodeRuntimeInputs, marker)
      frame_products = ef_py.compute_execution_frame_runtime(frame_inputs)
      episode_products = ef_py.compute_execution_episode_runtime(episode_inputs)
      frame_signature = _common_execution_runtime_product_signature(frame_products)
      episode_signature = _common_execution_runtime_product_signature(episode_products)
      with self.subTest(kind="scalar", marker=marker):
        self.assertEqual(frame_signature, episode_signature)
        self.assertEqual(frame_signature[0], (True, *(bool(marker & bit) for bit in (1, 2, 4, 8))))
        self.assertEqual(bool(episode_products.outcome_evaluated), bool(marker & 0xC))

    for batch_size in (0, 1, 63, 64, 65):
      frame_inputs = [_build_execution_runtime_inputs(ef_py.ExecutionFrameRuntimeInputs, i)
                      for i in range(batch_size)]
      episode_inputs = [_build_execution_runtime_inputs(ef_py.ExecutionEpisodeRuntimeInputs, i)
                        for i in range(batch_size)]
      frame_batch = ef_py.compute_execution_frame_runtime_batch(frame_inputs)
      episode_batch = ef_py.compute_execution_episode_runtime_batch(episode_inputs)
      self.assertEqual((len(frame_batch), len(episode_batch)), (batch_size, batch_size))

      for marker, (frame_products, episode_products) in enumerate(zip(frame_batch, episode_batch)):
        expected = _common_execution_runtime_product_signature(ef_py.compute_execution_frame_runtime(frame_inputs[marker]))
        with self.subTest(batch_size=batch_size, marker=marker):
          self.assertEqual(_common_execution_runtime_product_signature(frame_products), expected)
          self.assertEqual(_common_execution_runtime_product_signature(episode_products), expected)

  def test_frame_and_episode_batches_rethrow_parallel_eligible_domain_errors(self) -> None:
    for runtime_type, compute_batch in (
      (ef_py.ExecutionFrameRuntimeInputs, ef_py.compute_execution_frame_runtime_batch),
      (ef_py.ExecutionEpisodeRuntimeInputs, ef_py.compute_execution_episode_runtime_batch),
    ):
      inputs_batch = [_build_execution_runtime_inputs(runtime_type, marker) for marker in range(65)]
      inputs_batch[63].has_mission_observation = True
      inputs_batch[63].mission_observation.mode_code = 999
      with self.subTest(runtime_type=runtime_type.__name__):
        with self.assertRaisesRegex(ValueError, "^Unknown mission observation mode code$"):
          compute_batch(inputs_batch)

  def test_episode_runtime_aggregates_shaping_and_populates_waypoint_status(self) -> None:
    inputs = ef_py.ExecutionEpisodeRuntimeInputs()
    inputs.has_execution_step = True
    inputs.execution_step.safety.finite_state_valid = True
    inputs.execution_step.safety.health = 100.0
    inputs.execution_step.safety.survival_reward = 0.02
    inputs.execution_step.has_waypoint = True
    inputs.execution_step.waypoint.valid = True
    inputs.execution_step.waypoint.waypoint_index = 1
    inputs.execution_step.waypoint.waypoint_count = 3
    inputs.execution_step.waypoint.dist_m = 123.0
    inputs.has_flight_shaping = True
    inputs.flight_shaping.truth_speed_mps = 100.0
    inputs.flight_shaping.speed_reward_weight = 0.5

    out = ef_py.compute_execution_episode_runtime(inputs)
    self.assertTrue(bool(out.valid))
    self.assertTrue(bool(out.execution_step_evaluated))
    self.assertTrue(bool(out.flight_shaping_evaluated))
    self.assertTrue(bool(out.outcome_evaluated))
    self.assertAlmostEqual(float(out.compiled_reward_total), 50.02, places=6)

  def test_episode_reward_breakdown_builder_matches_reward_total_and_terms(self) -> None:
    inputs = ef_py.ExecutionEpisodeRuntimeInputs()
    inputs.has_execution_step = True
    inputs.execution_step.safety.finite_state_valid = True
    inputs.execution_step.safety.health = 100.0
    inputs.execution_step.safety.survival_reward = 0.02
    inputs.execution_step.has_waypoint = True
    inputs.execution_step.waypoint.valid = True
    inputs.execution_step.waypoint.waypoint_index = 0
    inputs.execution_step.waypoint.waypoint_count = 1
    inputs.execution_step.waypoint.dist_m = 50.0
    inputs.execution_step.waypoint.waypoint_radius_m = 1200.0
    inputs.execution_step.waypoint.has_prev_dist = True
    inputs.execution_step.waypoint.prev_dist_m = 120.0
    inputs.execution_step.waypoint.progress_weight = 0.1
    inputs.execution_step.waypoint.distance_weight = -0.001
    inputs.execution_step.waypoint.reached_bonus = 20.0

    out = ef_py.compute_execution_episode_runtime(inputs)
    breakdown = json.loads(
      ef_py.build_episode_reward_breakdown_json(
        inputs,
        out,
        float(out.compiled_reward_total) + 123.0,
        True,
        True,
        123.0,
      )
    )

    self.assertAlmostEqual(float(breakdown["survival"]), 0.02, places=6)
    self.assertAlmostEqual(float(breakdown["waypoint_progress"]), 7.0, places=6)
    self.assertAlmostEqual(float(breakdown["waypoint_distance"]), -0.05, places=6)
    self.assertAlmostEqual(float(breakdown["waypoint_reached_bonus"]), 20.0, places=6)
    self.assertAlmostEqual(float(breakdown["phase_transition_bonus"]), 123.0, places=6)
    self.assertAlmostEqual(float(breakdown["tracked_total"]), float(breakdown["total"]), places=6)
    self.assertAlmostEqual(float(breakdown["untracked"]), 0.0, places=6)
    self.assertFalse(bool(out.terminated))
    self.assertEqual(out.final_reason_code, ef_py.TerminationReasonCode.Running)


class ObjectiveRuntimeTests(unittest.TestCase):
  def test_conditional_objective_supports_dynamic_targets_and_success_shaping(self) -> None:
    spec = ef_py.ConditionalObjectiveSpec()
    spec.reward_bonus = 2200.0

    cond_alt = ef_py.ConditionalObjectiveCondition()
    cond_alt.property_code = ef_py.ConditionalObjectiveProperty.AltitudeAGL
    cond_alt.op_code = ef_py.ConditionalObjectiveOp.LessEqual
    cond_alt.target_kind = ef_py.ConditionalObjectiveTargetKind.Literal
    cond_alt.target_value = 2.5

    cond_ground = ef_py.ConditionalObjectiveCondition()
    cond_ground.property_code = ef_py.ConditionalObjectiveProperty.OnGround
    cond_ground.op_code = ef_py.ConditionalObjectiveOp.GreaterEqual
    cond_ground.target_kind = ef_py.ConditionalObjectiveTargetKind.Literal
    cond_ground.target_value = 0.5

    cond_speed = ef_py.ConditionalObjectiveCondition()
    cond_speed.property_code = ef_py.ConditionalObjectiveProperty.Speed
    cond_speed.op_code = ef_py.ConditionalObjectiveOp.LessEqual
    cond_speed.target_kind = ef_py.ConditionalObjectiveTargetKind.CommandSpeed
    cond_speed.target_scale = 1.1

    spec.conditions = [cond_alt, cond_ground, cond_speed]

    inputs = ef_py.ConditionalObjectiveInputs()
    inputs.altitude_agl_m = 1.5
    inputs.on_ground = True
    inputs.speed_mps = 95.0
    inputs.target_speed_mps = 100.0
    inputs.has_runway_cross_m = True
    inputs.runway_cross_m = 6.0
    inputs.ground_track_error_deg = 12.0

    shaping = ef_py.ObjectiveShapingConfig()
    shaping.runway_cross_penalty_weight = -0.5
    shaping.runway_cross_deadband_m = 2.0
    shaping.runway_cross_norm_m = 10.0
    shaping.runway_cross_power = 2.0
    shaping.ground_track_penalty_weight = -1.0
    shaping.ground_track_deadband_deg = 5.0
    shaping.ground_track_norm_deg = 10.0
    shaping.ground_track_power = 2.0

    products = ef_py.evaluate_conditional_objective(spec, inputs, shaping)
    self.assertTrue(bool(products.valid))
    self.assertTrue(bool(products.matched))
    self.assertAlmostEqual(float(products.status0), 1.5, places=6)
    self.assertAlmostEqual(float(products.status1), 1.0, places=6)
    self.assertAlmostEqual(float(products.status2), 95.0, places=6)
    self.assertEqual(int(products.status_count), 3)
    self.assertAlmostEqual(float(products.success_runway_cross_penalty), -0.08, places=6)
    self.assertAlmostEqual(float(products.success_ground_track_error_penalty), -0.49, places=6)
    self.assertAlmostEqual(float(products.objective_bonus), 2200.0, places=6)

  def test_conditional_objective_supports_combat_target_active_property(self) -> None:
    spec = ef_py.ConditionalObjectiveSpec()
    spec.reward_bonus = 1500.0

    cond = ef_py.ConditionalObjectiveCondition()
    cond.property_code = ef_py.ConditionalObjectiveProperty.TargetActive
    cond.op_code = ef_py.ConditionalObjectiveOp.LessEqual
    cond.target_kind = ef_py.ConditionalObjectiveTargetKind.Literal
    cond.target_value = 0.0
    spec.conditions = [cond]

    inputs = ef_py.ConditionalObjectiveInputs()
    inputs.target_active = False

    products = ef_py.evaluate_conditional_objective(spec, inputs, ef_py.ObjectiveShapingConfig())
    self.assertTrue(bool(products.valid))
    self.assertTrue(bool(products.matched))
    self.assertAlmostEqual(float(products.status0), 0.0, places=6)
    self.assertEqual(int(products.status_count), 1)
    self.assertAlmostEqual(float(products.objective_bonus), 1500.0, places=6)

  def test_conditional_objective_fails_closed_on_unknown_property(self) -> None:
    spec = ef_py.ConditionalObjectiveSpec()
    cond = ef_py.ConditionalObjectiveCondition()
    cond.property_code = ef_py.ConditionalObjectiveProperty.Unknown
    cond.op_code = ef_py.ConditionalObjectiveOp.GreaterEqual
    cond.target_value = 0.0
    spec.conditions = [cond]

    inputs = ef_py.ConditionalObjectiveInputs()
    shaping = ef_py.ObjectiveShapingConfig()
    products = ef_py.evaluate_conditional_objective(spec, inputs, shaping)
    self.assertTrue(bool(products.valid))
    self.assertFalse(bool(products.matched))
    self.assertTrue(bool(products.unknown_property))
    self.assertEqual(int(products.status_count), 0)

  def test_empty_conditional_objective_is_inactive(self) -> None:
    spec = ef_py.ConditionalObjectiveSpec()
    spec.reward_bonus = 1500.0

    products = ef_py.evaluate_conditional_objective(
      spec, ef_py.ConditionalObjectiveInputs(), ef_py.ObjectiveShapingConfig())
    self.assertTrue(bool(products.valid))
    self.assertFalse(bool(products.matched))
    self.assertEqual(int(products.status_count), 0)
    self.assertAlmostEqual(float(products.objective_bonus), 0.0, places=6)

  def test_empty_conditional_objective_does_not_terminate_execution_step(self) -> None:
    inputs = ef_py.ExecutionStepRuntimeInputs()
    inputs.safety.finite_state_valid = True
    inputs.safety.health = 100.0
    inputs.safety.survival_reward = 0.02
    inputs.has_objectives = True
    spec = ef_py.ConditionalObjectiveSpec()
    spec.reward_bonus = 1500.0
    inputs.objectives = [spec]

    out = ef_py.compute_execution_step_runtime(inputs)
    self.assertTrue(bool(out.objective_evaluated))
    self.assertFalse(bool(out.terminated))
    self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.Running)
    self.assertAlmostEqual(float(out.compiled_reward_total), 0.02, places=6)


class TerminationRuntimeTests(unittest.TestCase):
  def test_nan_guard_returns_early_failure(self) -> None:
    inputs = ef_py.SafetyRuntimeInputs()
    inputs.finite_state_valid = False
    inputs.crash_penalty = -321.0

    out = ef_py.compute_safety_runtime(inputs)
    self.assertTrue(bool(out.valid))
    self.assertTrue(bool(out.early_return))
    self.assertTrue(bool(out.terminated))
    self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.NanGuard)
    self.assertAlmostEqual(float(out.status_flag), -1.0, places=6)
    self.assertAlmostEqual(float(out.crash_penalty), -321.0, places=6)
    self.assertAlmostEqual(float(out.nan_guard_marker), 1.0, places=6)

  def test_first_terminal_reason_and_penalty_win_on_same_tick(self) -> None:
    inputs = ef_py.SafetyRuntimeInputs()
    inputs.finite_state_valid = True
    inputs.health = 100.0
    inputs.survival_reward = 0.02
    inputs.airborne = True
    inputs.aoa_valid = True
    inputs.aoa_abs_deg = 60.0
    inputs.failfast_penalty = -50.0
    inputs.gear_collapsed = True
    inputs.gear_collapse_penalty = -500.0
    inputs.runway_surface_phase = True
    inputs.on_runway_task = False
    inputs.off_runway_penalty = -1.0
    inputs.gear_stress = 0.5
    inputs.gear_stress_penalty_weight = -10.0
    inputs.off_runway_terminate_speed = 40.0
    inputs.speed_mps = 50.0
    inputs.off_runway_steps = 3
    inputs.off_runway_terminate_grace_s = 0.10
    inputs.time_step_s = 0.05
    inputs.off_runway_terminate_penalty = -200.0

    out = ef_py.compute_safety_runtime(inputs)
    self.assertTrue(bool(out.valid))
    self.assertTrue(bool(out.terminated))
    self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.FailfastDeepStall)
    self.assertAlmostEqual(float(out.failfast_penalty), -50.0, places=6)
    self.assertAlmostEqual(float(out.gear_collapse_penalty), 0.0, places=6)
    self.assertAlmostEqual(float(out.off_runway_penalty), 0.0, places=6)
    self.assertAlmostEqual(float(out.gear_stress_penalty), 0.0, places=6)
    self.assertAlmostEqual(float(out.off_runway_terminate_penalty), 0.0, places=6)
    self.assertAlmostEqual(float(out.survival), 0.02, places=6)

  def test_execution_step_applies_only_first_terminal_penalty(self) -> None:
    inputs = ef_py.ExecutionStepRuntimeInputs()
    inputs.safety.finite_state_valid = True
    inputs.safety.health = 100.0
    inputs.safety.airborne = True
    inputs.safety.aoa_valid = True
    inputs.safety.aoa_abs_deg = 60.0
    inputs.safety.stall_penalty_weight = 0.0
    inputs.safety.off_runway_penalty = -1.0
    inputs.safety.gear_stress = 0.5
    inputs.safety.gear_stress_penalty_weight = -10.0
    inputs.safety.failfast_penalty = -50.0
    inputs.safety.gear_collapsed = True
    inputs.safety.gear_collapse_penalty = -500.0
    inputs.safety.runway_surface_phase = True
    inputs.safety.on_runway_task = False
    inputs.safety.off_runway_terminate_speed = 40.0
    inputs.safety.speed_mps = 50.0
    inputs.safety.off_runway_steps = 3
    inputs.safety.off_runway_terminate_grace_s = 0.10
    inputs.safety.time_step_s = 0.05
    inputs.safety.off_runway_terminate_penalty = -200.0

    out = ef_py.compute_execution_step_runtime(inputs)
    self.assertTrue(bool(out.terminated))
    self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.FailfastDeepStall)
    self.assertAlmostEqual(float(out.compiled_reward_total), -49.99, places=6)

  def test_stall_and_overload_clips_are_symmetric(self) -> None:
    inputs = ef_py.SafetyRuntimeInputs()
    inputs.finite_state_valid = True
    inputs.health = 100.0
    inputs.airborne = True
    inputs.aoa_valid = True
    inputs.aoa_abs_deg = 25.0
    inputs.stall_threshold_deg = 15.0
    inputs.stall_penalty_weight = 2.0
    inputs.stall_penalty_clip = 3.0
    inputs.curr_alt_agl_m = 10.0
    inputs.g_abs = 10.0
    inputs.overload_g_threshold = 6.0
    inputs.overload_penalty_weight = 2.0
    inputs.overload_penalty_clip = 4.0

    out = ef_py.compute_safety_runtime(inputs)
    self.assertAlmostEqual(float(out.stall_penalty), 3.0, places=6)
    self.assertAlmostEqual(float(out.overload_penalty), 4.0, places=6)

    inputs.stall_penalty_weight = -2.0
    inputs.overload_penalty_weight = -2.0
    out = ef_py.compute_safety_runtime(inputs)
    self.assertAlmostEqual(float(out.stall_penalty), -3.0, places=6)
    self.assertAlmostEqual(float(out.overload_penalty), -4.0, places=6)

  def test_off_runway_termination_respects_grace_window(self) -> None:
    inputs = ef_py.SafetyRuntimeInputs()
    inputs.finite_state_valid = True
    inputs.health = 100.0
    inputs.runway_surface_phase = True
    inputs.on_runway_task = False
    inputs.gear_stress = 0.5
    inputs.gear_stress_penalty_weight = -10.0
    inputs.off_runway_penalty = -1.0
    inputs.speed_mps = 50.0
    inputs.off_runway_steps = 3
    inputs.off_runway_terminate_speed = 40.0
    inputs.off_runway_terminate_grace_s = 0.10
    inputs.time_step_s = 0.05
    inputs.off_runway_terminate_penalty = -200.0

    out = ef_py.compute_safety_runtime(inputs)
    self.assertTrue(bool(out.terminated))
    self.assertEqual(out.reason_code, ef_py.TerminationReasonCode.OffRunwayTerminate)
    self.assertAlmostEqual(float(out.off_runway_penalty), -1.0, places=6)
    self.assertAlmostEqual(float(out.gear_stress_penalty), -5.0, places=6)
    self.assertAlmostEqual(float(out.off_runway_terminate_penalty), -200.0, places=6)

  def test_finalize_reason_maps_running_to_timeout_and_success(self) -> None:
    success = ef_py.finalize_termination_reason(
      ef_py.TerminationReasonCode.Running,
      True,
      False,
      1.0,
    )
    timeout = ef_py.finalize_termination_reason(
      ef_py.TerminationReasonCode.Running,
      False,
      True,
      0.0,
    )
    self.assertEqual(ef_py.termination_reason_name(success), "success")
    self.assertEqual(ef_py.termination_reason_name(timeout), "timeout")


if __name__ == "__main__":
  unittest.main()
