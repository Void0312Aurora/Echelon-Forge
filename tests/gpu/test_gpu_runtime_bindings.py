from __future__ import annotations

import gc
import math
import unittest

import numpy as np

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path


ensure_repo_imports()

try:
  import torch
except Exception: # pragma: no cover - torch is expected in the maintained runtime env
  torch = None

import ef_py # noqa: E402


_RUNTIME_CAPABILITY_FIELDS = (
  "supports_batch_runtime",
  "supports_compiled_episode_controller",
  "supports_compiled_execution_step",
  "supports_gpu_visual",
  "supports_gpu_observation",
  "supports_gpu_flight_shaping",
  "supports_device_observation_view",
  "supports_resident_state",
  "supports_exact_gpu_backend",
  "supports_shadow_compare",
)

_RUNTIME_CAPABILITY_METADATA_FIELDS = (
  "maintained_baseline_backend_profile_id",
  "maintained_baseline_parity_budget_ref",
  "maintained_baseline_profile_status",
  "device_observation_view_candidate_profile_id",
  "device_observation_view_rejection_reason",
  "exact_gpu_backend_candidate_profile_id",
  "exact_gpu_backend_rejection_reason",
  "resident_state_candidate_profile_id",
  "resident_state_candidate_parity_budget_ref",
  "resident_state_rejection_reason",
  "shadow_compare_candidate_profile_id",
  "shadow_compare_candidate_parity_budget_ref",
  "shadow_compare_rejection_reason",
  "multi_fidelity_rejection_reason",
)

_RUNTIME_CAPABILITY_DEFAULTS = {
  "supports_batch_runtime": False,
  "supports_compiled_episode_controller": False,
  "supports_compiled_execution_step": False,
  "supports_gpu_visual": False,
  "supports_gpu_observation": False,
  "supports_gpu_flight_shaping": False,
  "supports_device_observation_view": False,
  "supports_resident_state": False,
  "supports_exact_gpu_backend": False,
  "supports_shadow_compare": False,
}

_RUNTIME_CAPABILITY_METADATA_DEFAULTS = {
  "maintained_baseline_backend_profile_id": "",
  "maintained_baseline_parity_budget_ref": "",
  "maintained_baseline_profile_status": "",
  "device_observation_view_candidate_profile_id": "",
  "device_observation_view_rejection_reason": "",
  "exact_gpu_backend_candidate_profile_id": "",
  "exact_gpu_backend_rejection_reason": "",
  "resident_state_candidate_profile_id": "",
  "resident_state_candidate_parity_budget_ref": "",
  "resident_state_rejection_reason": "",
  "shadow_compare_candidate_profile_id": "",
  "shadow_compare_candidate_parity_budget_ref": "",
  "shadow_compare_rejection_reason": "",
  "multi_fidelity_rejection_reason": "",
}

_RUNTIME_FACADE_CAPABILITY_EXPECTATIONS = {
  "supports_batch_runtime": True,
  "supports_compiled_episode_controller": False,
  "supports_compiled_execution_step": True,
  "supports_gpu_visual": False,
  "supports_gpu_observation": False,
  "supports_gpu_flight_shaping": False,
  "supports_device_observation_view": False,
  "supports_resident_state": False,
  "supports_exact_gpu_backend": False,
  "supports_shadow_compare": False,
}

_RUNTIME_FACADE_CAPABILITY_METADATA_EXPECTATIONS = {
  "maintained_baseline_backend_profile_id": "cpu_exact.reference",
  "maintained_baseline_parity_budget_ref": "parity_budget.cpu_exact.reference.v1",
  "maintained_baseline_profile_status": "maintained_exact_baseline",
  "device_observation_view_candidate_profile_id": "gpu_helpers.diagnostics_only",
  "device_observation_view_rejection_reason": (
    "gpu_helpers_diagnostics_only_is_not_a_maintained_device_observation_view_profile"
  ),
  "exact_gpu_backend_candidate_profile_id": "gpu_exact.unmaintained_candidate",
  "exact_gpu_backend_rejection_reason": "gpu_exact.unmaintained_candidate_is_not_maintained",
  "resident_state_candidate_profile_id": "resident_state.unmaintained_candidate",
  "resident_state_candidate_parity_budget_ref": (
    "parity_budget.resident_state.unmaintained_candidate.v1"
  ),
  "resident_state_rejection_reason": (
    "resident_state.unmaintained_candidate_is_not_maintained"
  ),
  "shadow_compare_candidate_profile_id": "shadow_compare.unmaintained_candidate",
  "shadow_compare_candidate_parity_budget_ref": (
    "parity_budget.shadow_compare.unmaintained_candidate.v1"
  ),
  "shadow_compare_rejection_reason": (
    "shadow_compare.unmaintained_candidate_is_not_maintained"
  ),
  "multi_fidelity_rejection_reason": (
    "multi_fidelity_profiles_require_a_maintained_registry_revision_and_acceptance_gate"
  ),
}

_RUNTIME_FIDELITY_BINDING_FIELDS = (
  "admitted",
  "backend_profile_id",
  "baseline_exact_evaluation",
  "errors",
  "evidence_refs",
  "parity_budget_ref",
  "rejection_reason",
  "request_label",
  "requested_provider_family",
  "selected_provider_family",
  "selected_stage_node_id",
)

_GPU_HELPER_BINDINGS = (
  "probe_gpu_device",
  "last_visual_experiment_stats",
  "last_execution_observation_stats",
  "last_flight_shaping_stats",
  "compute_flight_shaping_batch",
  "compute_execution_observation_batch_export",
  "compute_world_batch_visual_observation_batch_numpy",
  "compute_world_batch_visual_observation_batch_export",
)

_NON_PROMOTABLE_GPU_SUPPORT_FIELDS = (
  "supports_gpu_visual",
  "supports_gpu_observation",
  "supports_gpu_flight_shaping",
  "supports_device_observation_view",
  "supports_resident_state",
  "supports_exact_gpu_backend",
  "supports_shadow_compare",
)

_GPU_PROBE_FACT_FIELDS = (
  "cuda_runtime_built",
  "cuda_runtime_available",
  "device_count",
  "active_device",
  "compute_major",
  "compute_minor",
  "runtime_version",
  "total_global_mem_bytes",
  "free_global_mem_bytes",
  "device_name",
  "error_message",
)

_GPU_DIAGNOSTIC_STAT_FIELDS = (
  "used_cuda",
  "host_to_device_ms",
  "kernel_ms",
  "device_to_host_ms",
  "total_ms",
)


def _entity_ref(world_index: int, entity_id: int) -> ef_py.WorldEntityRef:
  ref = ef_py.WorldEntityRef()
  ref.world_index = int(world_index)
  ref.entity_id = int(entity_id)
  return ref


class GpuRuntimeBindingTests(unittest.TestCase):
  def _assert_gpu_helper_signals_do_not_promote_capabilities(
    self,
    capabilities: ef_py.RuntimeCapabilities,
  ) -> None:
    for field in _NON_PROMOTABLE_GPU_SUPPORT_FIELDS:
      self.assertFalse(
        bool(getattr(capabilities, field)),
        msg=f"{field} must remain false until a maintained backend profile promotes it",
      )
    self.assertEqual(
      capabilities.device_observation_view_candidate_profile_id,
      _RUNTIME_FACADE_CAPABILITY_METADATA_EXPECTATIONS[
        "device_observation_view_candidate_profile_id"
      ],
    )
    self.assertEqual(
      capabilities.device_observation_view_rejection_reason,
      _RUNTIME_FACADE_CAPABILITY_METADATA_EXPECTATIONS[
        "device_observation_view_rejection_reason"
      ],
    )
    self.assertEqual(
      capabilities.multi_fidelity_rejection_reason,
      _RUNTIME_FACADE_CAPABILITY_METADATA_EXPECTATIONS[
        "multi_fidelity_rejection_reason"
      ],
    )

  def test_runtime_capabilities_binding_exposes_all_fields(self) -> None:
    capabilities = ef_py.RuntimeCapabilities()

    for field, expected in _RUNTIME_CAPABILITY_DEFAULTS.items():
      self.assertTrue(hasattr(capabilities, field), msg=f"missing RuntimeCapabilities.{field}")
      self.assertIsInstance(getattr(capabilities, field), bool)
      self.assertIs(
        bool(getattr(capabilities, field)),
        expected,
        msg=f"unexpected default RuntimeCapabilities.{field}",
      )

      original = bool(getattr(capabilities, field))
      setattr(capabilities, field, not original)
      self.assertIs(bool(getattr(capabilities, field)), not original)
      setattr(capabilities, field, original)

    self.assertEqual(len(_RUNTIME_CAPABILITY_FIELDS), len(_RUNTIME_CAPABILITY_DEFAULTS))

    for field, expected in _RUNTIME_CAPABILITY_METADATA_DEFAULTS.items():
      self.assertTrue(hasattr(capabilities, field), msg=f"missing RuntimeCapabilities.{field}")
      self.assertEqual(getattr(capabilities, field), expected)

      setattr(capabilities, field, field)
      self.assertEqual(getattr(capabilities, field), field)
      setattr(capabilities, field, expected)

    self.assertEqual(
      len(_RUNTIME_CAPABILITY_METADATA_FIELDS),
      len(_RUNTIME_CAPABILITY_METADATA_DEFAULTS),
    )

  def test_runtime_facade_capabilities_project_backend_semantics(self) -> None:
    capabilities = ef_py.RuntimeFacade(1).capabilities()

    for helper in _GPU_HELPER_BINDINGS:
      self.assertTrue(hasattr(ef_py, helper), msg=f"missing GPU helper/probe binding {helper}")

    for field, expected in _RUNTIME_FACADE_CAPABILITY_EXPECTATIONS.items():
      self.assertTrue(hasattr(capabilities, field), msg=f"missing RuntimeCapabilities.{field}")
      self.assertIs(
        bool(getattr(capabilities, field)),
        expected,
        msg=f"unexpected RuntimeCapabilities.{field}",
      )

    for field, expected in _RUNTIME_FACADE_CAPABILITY_METADATA_EXPECTATIONS.items():
      self.assertTrue(hasattr(capabilities, field), msg=f"missing RuntimeCapabilities.{field}")
      self.assertEqual(
        getattr(capabilities, field),
        expected,
        msg=f"unexpected RuntimeCapabilities.{field}",
      )

    info = ef_py.probe_gpu_device()
    self.assertIsInstance(bool(info.cuda_runtime_available), bool)
    self._assert_gpu_helper_signals_do_not_promote_capabilities(capabilities)

  def test_gpu_probe_and_helper_stats_remain_diagnostics_only_for_capabilities(self) -> None:
    info = ef_py.probe_gpu_device()
    for field in _GPU_PROBE_FACT_FIELDS:
      self.assertTrue(hasattr(info, field), msg=f"missing GpuDeviceInfo.{field}")

    for field in (
      "supports_device_observation_view",
      "supports_resident_state",
      "supports_exact_gpu_backend",
      "supports_shadow_compare",
      "multi_fidelity_rejection_reason",
    ):
      self.assertFalse(
        hasattr(info, field),
        msg=f"GpuDeviceInfo.{field} would blur diagnostics facts with capability projection",
      )

    for stats in (
      ef_py.last_visual_experiment_stats(),
      ef_py.last_execution_observation_stats(),
      ef_py.last_flight_shaping_stats(),
    ):
      for field in _GPU_DIAGNOSTIC_STAT_FIELDS:
        self.assertTrue(
          hasattr(stats, field),
          msg=f"missing GPU diagnostics stats field {field}",
        )
      self.assertFalse(
        hasattr(stats, "supports_exact_gpu_backend"),
        msg="GPU helper stats must not masquerade as maintained support evidence",
      )

    self._assert_gpu_helper_signals_do_not_promote_capabilities(
      ef_py.RuntimeFacade(1).capabilities()
    )

  def test_runtime_facade_fidelity_binding_projects_provider_admission_surface(self) -> None:
    facade = ef_py.RuntimeFacade(1)
    request = ef_py.RuntimeFidelityRequest()
    request.request_label = "exact_evaluation"
    request.backend_profile_id = "cpu_exact.reference"
    request.parity_budget_ref = "parity_budget.cpu_exact.reference.v1"
    request.provider_family = "reference_cpu"
    request.model_family_scope = ["P0-P10 semantic lifecycle"]
    request.validation_gate = "WP17-D binding admission"
    request.facade_evidence_refs = ["RuntimeFacade.capabilities"]

    admission = facade.admit_fidelity_request(request)

    for field in _RUNTIME_FIDELITY_BINDING_FIELDS:
      self.assertTrue(hasattr(admission, field), msg=f"missing RuntimeFidelityAdmission.{field}")
    self.assertTrue(bool(admission.admitted))
    self.assertEqual(admission.selected_provider_family, "reference_cpu")
    self.assertEqual(admission.selected_stage_node_id, "observation_export.v1")

  def test_runtime_facade_fidelity_binding_rejects_gpu_claim_without_fallback(self) -> None:
    facade = ef_py.RuntimeFacade(1)
    request = ef_py.RuntimeFidelityRequest()
    request.request_label = "exact_evaluation"
    request.backend_profile_id = "cpu_exact.reference"
    request.parity_budget_ref = "parity_budget.cpu_exact.reference.v1"
    request.provider_family = "gpu"
    request.model_family_scope = ["P0-P10 semantic lifecycle"]
    request.validation_gate = "WP17-D binding fail-closed"
    request.facade_evidence_refs = ["RuntimeFacade.admit_fidelity_request"]

    admission = facade.admit_fidelity_request(request)

    self.assertFalse(bool(admission.admitted))
    self.assertEqual(
      admission.rejection_reason,
      "exact_gpu_fidelity_requires_maintained_backend_profile",
    )
    self.assertEqual(admission.selected_provider_family, "none")
    self.assertEqual(admission.selected_stage_node_id, "")

  def test_visual_runtime_probe_bindings_are_available(self) -> None:
    info = ef_py.probe_gpu_device()
    self.assertTrue(hasattr(info, "cuda_runtime_built"))
    self.assertTrue(hasattr(info, "cuda_runtime_available"))
    self.assertTrue(hasattr(info, "device_count"))
    self.assertTrue(hasattr(info, "device_name"))

    stats = ef_py.last_visual_experiment_stats()
    self.assertTrue(hasattr(stats, "used_cuda"))
    self.assertTrue(hasattr(stats, "total_ms"))

    obs_stats = ef_py.last_execution_observation_stats()
    self.assertTrue(hasattr(obs_stats, "used_cuda"))
    self.assertTrue(hasattr(obs_stats, "total_ms"))

    shaping_stats = ef_py.last_flight_shaping_stats()
    self.assertTrue(hasattr(shaping_stats, "used_cuda"))
    self.assertTrue(hasattr(shaping_stats, "total_ms"))

  def test_flight_shaping_batch_binding_matches_reference(self) -> None:
    inputs = ef_py.FlightShapingRuntimeInputs()
    inputs.truth_altitude_m = 120.0
    inputs.truth_speed_mps = 95.0
    inputs.prev_altitude_m = 100.0
    inputs.prev_ias_mps = 80.0
    inputs.curr_ias_mps = 100.0
    inputs.curr_alt_baro_m = 120.0
    inputs.curr_alt_agl_m = 4.0
    inputs.curr_gear_fraction = 0.5
    inputs.curr_roll_deg = 2.0
    inputs.curr_pitch_deg = 10.0
    inputs.curr_beta_deg = 0.0
    inputs.curr_yaw_rate_deg_s = 0.0
    inputs.curr_g_load = 1.0
    inputs.step_count = 30
    inputs.target_altitude_m = 500.0
    inputs.target_speed_mps = 150.0
    inputs.heading_error_deg = 2.0
    inputs.ground_track_error_deg = 0.0
    inputs.preliftoff = True
    inputs.on_runway_task = True
    inputs.airborne = False
    inputs.liftoff_awarded = False
    inputs.gear_bonus_awarded = False
    inputs.altitude_progress_weight = 0.05
    inputs.speed_progress_weight = 0.02
    inputs.liftoff_bonus = 5.0
    inputs.liftoff_speed_threshold_mps = 80.0
    inputs.liftoff_alt_threshold_m = 3.0
    inputs.rotation_reward_weight = 0.5
    inputs.rotation_speed_threshold_mps = 80.0
    inputs.rotation_alt_threshold_m = 5.0
    inputs.rotation_pitch_cap_deg = 15.0
    inputs.heading_error_weight = -0.1
    inputs.heading_hold_deadband_deg = 3.0
    inputs.heading_hold_bonus = 1.0
    inputs.speed_reward_weight = 0.01

    reference = ef_py.compute_flight_shaping_terms(inputs)
    compiled_batch = ef_py.compute_flight_shaping_batch([inputs], False)
    gpu_batch = ef_py.compute_flight_shaping_batch([inputs], True)

    self.assertEqual(len(compiled_batch), 1)
    self.assertEqual(len(gpu_batch), 1)
    for got in (compiled_batch[0], gpu_batch[0]):
      self.assertAlmostEqual(float(reference.altitude_progress), float(got.altitude_progress), places=6)
      self.assertAlmostEqual(float(reference.speed_progress), float(got.speed_progress), places=6)
      self.assertAlmostEqual(float(reference.liftoff_bonus), float(got.liftoff_bonus), places=6)
      self.assertEqual(bool(reference.next_liftoff_awarded), bool(got.next_liftoff_awarded))
      self.assertAlmostEqual(float(reference.rotation_reward), float(got.rotation_reward), places=6)
      self.assertAlmostEqual(float(reference.heading_error_penalty), float(got.heading_error_penalty), places=6)
      self.assertAlmostEqual(float(reference.heading_hold_bonus), float(got.heading_hold_bonus), places=6)
      self.assertAlmostEqual(float(reference.speed_reward), float(got.speed_reward), places=6)

  def test_flight_shaping_extreme_finite_power_saturates_before_float_pack(self) -> None:
    inputs = ef_py.FlightShapingRuntimeInputs()
    inputs.airborne = True
    inputs.curr_alt_baro_m = 1.0e6
    inputs.altitude_error_weight = 1.0
    inputs.altitude_error_power = 8.0
    inputs.altitude_error_norm_m = 1.0
    inputs.altitude_error_clip = 0.0
    inputs.liftoff_bonus = 5.0
    inputs.liftoff_speed_threshold_mps = 80.0
    inputs.liftoff_alt_threshold_m = 3.0
    inputs.curr_ias_mps = 100.0
    inputs.curr_alt_agl_m = 4.0
    inputs.liftoff_awarded = False
    inputs.gear_bonus_awarded = True

    reference = ef_py.compute_flight_shaping_terms(inputs)
    cpu = ef_py.compute_flight_shaping_batch([inputs], False)[0]
    gpu = ef_py.compute_flight_shaping_batch([inputs], True)[0]

    for product in (reference, cpu, gpu):
      self.assertTrue(bool(product.valid))
      self.assertAlmostEqual(
        float(product.altitude_error_penalty), np.finfo(np.float32).max, delta=1.0e34
      )
      self.assertAlmostEqual(float(product.liftoff_bonus), 5.0, places=6)
      self.assertTrue(bool(product.next_liftoff_awarded))
      self.assertTrue(bool(product.next_gear_bonus_awarded))

  def test_interaction_broadphase_binding_matches_reference_superset(self) -> None:
    config = ef_py.InteractionBroadphaseConfig()
    config.cell_size_m = 5000.0
    config.max_entity_radius_m = 250.0
    config.entities_per_world = 8
    config.hash_bucket_count = 256
    config.bucket_capacity = 16

    entities = []
    for idx in range(8):
      entity = ef_py.InteractionEntityPacked()
      entity.world_index = 0
      entity.local_index = idx
      entity.x = float(idx * 1000.0)
      entity.y = 0.0
      entity.z = 1000.0
      entity.bounding_radius_m = 50.0
      entities.append(entity)

    query = ef_py.InteractionQueryPacked()
    query.world_index = 0
    query.x = 1500.0
    query.y = 0.0
    query.z = 1000.0
    query.range_m = 2500.0

    reference = np.asarray(
      ef_py.build_interaction_broadphase_batch_numpy(entities, [query], config, False)
    )
    experiment = np.asarray(
      ef_py.build_interaction_broadphase_batch_numpy(entities, [query], config, True)
    )
    self.assertEqual(reference.shape, experiment.shape)
    self.assertTrue(np.all((reference.astype(np.uint32) & ~experiment.astype(np.uint32)) == 0))

  def test_interaction_broadphase_rejects_nonfinite_and_invalid_config(self) -> None:
    config = ef_py.InteractionBroadphaseConfig()
    for field, value in (
      ("cell_size_m", math.nan),
      ("cell_size_m", math.inf),
      ("cell_size_m", -math.inf),
      ("cell_size_m", 0.0),
      ("cell_size_m", -1.0),
      ("max_entity_radius_m", math.nan),
      ("max_entity_radius_m", math.inf),
      ("max_entity_radius_m", -math.inf),
      ("max_entity_radius_m", -1.0),
    ):
      setattr(config, field, value)
      for use_gpu in (False, True):
        with self.assertRaises(ValueError):
          ef_py.build_interaction_broadphase_batch_numpy([], [], config, use_gpu)

    config.cell_size_m = 1.0
    config.max_entity_radius_m = 0.0
    result = np.asarray(ef_py.build_interaction_broadphase_batch_numpy([], [], config, False))
    self.assertEqual(result.shape, (0, 32))

  def test_interaction_broadphase_rejects_signed_cuda_index_overflow(self) -> None:
    config = ef_py.InteractionBroadphaseConfig()
    config.cell_size_m = 1.0
    config.max_entity_radius_m = 0.0
    config.entities_per_world = 1
    config.hash_bucket_count = 46341
    config.bucket_capacity = 46341
    # 46341**2 is larger than INT_MAX. The validator must reject this before
    # any CUDA bucket allocation, so an empty workload is sufficient.
    for use_gpu in (False, True):
      with self.assertRaises(ValueError):
        ef_py.build_interaction_broadphase_batch_numpy([], [], config, use_gpu)

  def test_interaction_broadphase_preserves_candidates_for_radius_above_250m(self) -> None:
    config = ef_py.InteractionBroadphaseConfig()
    config.cell_size_m = 1000.0
    config.max_entity_radius_m = 250.1
    config.entities_per_world = 1
    config.hash_bucket_count = 256
    config.bucket_capacity = 16

    entity = ef_py.InteractionEntityPacked()
    entity.world_index = 0
    entity.local_index = 0
    entity.x = 1000.01
    entity.bounding_radius_m = 250.1

    query = ef_py.InteractionQueryPacked()
    query.world_index = 0
    query.x = 749.99

    reference = np.asarray(
      ef_py.build_interaction_broadphase_batch_numpy([entity], [query], config, False)
    )
    experiment = np.asarray(
      ef_py.build_interaction_broadphase_batch_numpy([entity], [query], config, True)
    )
    self.assertEqual(int(reference[0, 0] & 1), 1)
    self.assertEqual(int(experiment[0, 0] & 1), 1)

  def test_execution_observation_export_dlpack_matches_host(self) -> None:
    if torch is None:
      self.skipTest("torch is not available")
    if not hasattr(ef_py, "compute_execution_observation_batch_export"):
      self.skipTest("execution observation export binding is not available")

    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(resolve_repo_path("examples", "config", "database")))
    entity_id = sim.spawn_unit(
      ef_py.Side.Blue,
      "F-16C_Block50",
      0.0,
      0.0,
      1200.0,
      90.0,
      0.0,
      0.0,
      190.0,
      0.0,
      0.0,
    )
    inst = sim.get_instrument_state(int(entity_id))
    truth = sim.get_agent_observation(int(entity_id))

    mission_inputs = ef_py.MissionObservationInputs()
    mission_inputs.mode_code = 2
    mission_inputs.command_code = 3.0
    mission_inputs.target_heading_deg = 90.0
    mission_inputs.target_altitude_m = 1200.0
    mission_inputs.target_speed_mps = 190.0

    ils_batch = np.zeros((2, 4), dtype=np.float32)
    inst_out, contacts_out, rwr_out, mission_out, device_view = ef_py.compute_execution_observation_batch_export(
      [inst, inst],
      [truth, truth],
      [mission_inputs, mission_inputs],
      ils_batch,
      10,
      4,
      True,
    )

    info = ef_py.probe_gpu_device()
    if not bool(info.cuda_runtime_available):
      self.assertIsNone(device_view)
      self._assert_gpu_helper_signals_do_not_promote_capabilities(
        ef_py.RuntimeFacade(1).capabilities()
      )
      return

    self.assertIsNotNone(device_view)
    tensor = torch.from_dlpack(device_view)
    host_flat = np.concatenate(
      [
        np.asarray(inst_out, dtype=np.float32).reshape(2, -1),
        np.asarray(contacts_out, dtype=np.float32).reshape(2, -1),
        np.asarray(rwr_out, dtype=np.float32).reshape(2, -1),
        np.asarray(mission_out, dtype=np.float32).reshape(2, -1),
      ],
      axis=1,
    )
    self.assertEqual(tuple(tensor.shape), tuple(host_flat.shape))
    self.assertTrue(np.allclose(tensor.detach().cpu().numpy(), host_flat, atol=1.0e-6))
    del device_view
    gc.collect()
    mission_inputs.target_heading_deg = 123.0
    second_inst, second_contacts, second_rwr, second_mission, _second_device_view = (
      ef_py.compute_execution_observation_batch_export(
        [inst, inst],
        [truth, truth],
        [mission_inputs, mission_inputs],
        ils_batch,
        10,
        4,
        True,
      )
    )
    second_host_flat = np.concatenate(
      [
        np.asarray(second_inst, dtype=np.float32).reshape(2, -1),
        np.asarray(second_contacts, dtype=np.float32).reshape(2, -1),
        np.asarray(second_rwr, dtype=np.float32).reshape(2, -1),
        np.asarray(second_mission, dtype=np.float32).reshape(2, -1),
      ],
      axis=1,
    )
    self.assertFalse(
      np.allclose(second_host_flat, host_flat, atol=1.0e-6),
      "the second export must change so the snapshot-retention assertion is meaningful",
    )
    self.assertTrue(
      np.allclose(
        tensor.detach().cpu().numpy(),
        host_flat,
        atol=1.0e-6,
      ),
      "an exported DLPack tensor must outlive its producer view and retain its snapshot",
    )
    self._assert_gpu_helper_signals_do_not_promote_capabilities(
      ef_py.RuntimeFacade(1).capabilities()
    )

  def test_visual_export_does_not_publish_device_view_for_non_batchable_scenes(self) -> None:
    if not hasattr(ef_py, "compute_world_batch_visual_observation_batch_export"):
      self.skipTest("world batch visual export binding is not available")

    runtime = ef_py.WorldBatchRuntime(2)
    self.assertTrue(runtime.load_database(resolve_repo_path("examples", "config", "database")))
    refs = []
    for world_index, terrain in enumerate(("flat", "mountain")):
      world = runtime.world_raw_quarantine(world_index)
      world.set_terrain_type(terrain)
      entity_id = world.spawn_unit(
        ef_py.Side.Blue,
        "F-16C_Block50",
        0.0,
        float(world_index * 100.0),
        1200.0,
        90.0,
        0.0,
        0.0,
        190.0,
        0.0,
        0.0,
      )
      ref = ef_py.WorldEntityRef()
      ref.world_index = int(world_index)
      ref.entity_id = int(entity_id)
      refs.append(ref)

    visual_out, device_view = ef_py.compute_world_batch_visual_observation_batch_export(
      runtime,
      refs,
      2,
      True,
    )

    self.assertEqual(int(np.asarray(visual_out).shape[0]), 2)
    self.assertIsNone(device_view)

  def test_execution_observation_batch_export_supports_nav_v2_formation_v1_shape(self) -> None:
    if not hasattr(ef_py, "compute_execution_observation_batch_export"):
      self.skipTest("execution observation export binding is not available")

    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(resolve_repo_path("examples", "config", "database")))
    entity_id = sim.spawn_unit(
      ef_py.Side.Blue,
      "F-16C_Block50",
      0.0,
      0.0,
      1200.0,
      90.0,
      0.0,
      0.0,
      190.0,
      0.0,
      0.0,
    )
    inst = sim.get_instrument_state(int(entity_id))
    truth = sim.get_agent_observation(int(entity_id))

    mission_inputs = ef_py.MissionObservationInputs()
    mission_inputs.mode_code = 3
    mission_inputs.command_code = 2.0
    mission_inputs.target_heading_deg = 45.0
    mission_inputs.target_altitude_m = 1300.0
    mission_inputs.target_speed_mps = 195.0
    mission_inputs.form_offset_x = 250.0
    mission_inputs.form_offset_y = -75.0
    mission_inputs.form_offset_z = 15.0

    ils_batch = np.zeros((1, 4), dtype=np.float32)
    _, _, _, mission_out, _ = ef_py.compute_execution_observation_batch_export(
      [inst],
      [truth],
      [mission_inputs],
      ils_batch,
      10,
      4,
      False,
    )

    mission_arr = np.asarray(mission_out, dtype=np.float32)
    self.assertEqual(mission_arr.shape, (1, 17))
    self.assertTrue(np.allclose(mission_arr[0, 4:14], 0.0, atol=1.0e-6))
    self.assertAlmostEqual(float(mission_arr[0, 14]), 250.0, places=6)
    self.assertAlmostEqual(float(mission_arr[0, 15]), -75.0, places=6)
    self.assertAlmostEqual(float(mission_arr[0, 16]), 15.0, places=6)

  def test_execution_observation_batch_export_supports_nav_v2_cooperative_takeoff_v1_shape(self) -> None:
    if not hasattr(ef_py, "compute_execution_observation_batch_export"):
      self.skipTest("execution observation export binding is not available")

    sim = ef_py.SimulationKernel()
    self.assertTrue(sim.load_database(resolve_repo_path("examples", "config", "database")))
    entity_id = sim.spawn_unit(
      ef_py.Side.Blue,
      "F-16C_Block50",
      0.0,
      0.0,
      1200.0,
      90.0,
      0.0,
      0.0,
      190.0,
      0.0,
      0.0,
    )
    inst = sim.get_instrument_state(int(entity_id))
    truth = sim.get_agent_observation(int(entity_id))

    mission_inputs = ef_py.MissionObservationInputs()
    mission_inputs.mode_code = 5
    mission_inputs.command_code = 1.0
    mission_inputs.target_heading_deg = 90.0
    mission_inputs.target_altitude_m = 500.0
    mission_inputs.target_speed_mps = 180.0
    mission_inputs.takeoff_procedure_code = 2.0
    mission_inputs.takeoff_clearance_code = 3.0
    mission_inputs.takeoff_interval_s = 5.0
    mission_inputs.runway_slot_code = 2.0
    mission_inputs.form_offset_x = 250.0
    mission_inputs.form_offset_y = -75.0
    mission_inputs.form_offset_z = 15.0
    mission_inputs.self_role_code = 22.0
    mission_inputs.self_formation_role_code = float(int(ef_py.FormationRole.Wingman))
    mission_inputs.relative_slot_code = 12.0
    mission_inputs.reference_relative_slot_code = 11.0

    ils_batch = np.zeros((1, 4), dtype=np.float32)
    _, _, _, mission_out, _ = ef_py.compute_execution_observation_batch_export(
      [inst],
      [truth],
      [mission_inputs],
      ils_batch,
      10,
      4,
      False,
    )

    mission_arr = np.asarray(mission_out, dtype=np.float32)
    self.assertEqual(mission_arr.shape, (1, 25))
    self.assertTrue(np.allclose(mission_arr[0, 4:14], 0.0, atol=1.0e-6))
    self.assertAlmostEqual(float(mission_arr[0, 14]), 2.0, places=6)
    self.assertAlmostEqual(float(mission_arr[0, 15]), 3.0, places=6)
    self.assertAlmostEqual(float(mission_arr[0, 16]), 5.0, places=6)
    self.assertAlmostEqual(float(mission_arr[0, 17]), 2.0, places=6)
    self.assertAlmostEqual(float(mission_arr[0, 24]), 11.0, places=6)

  def test_world_batch_visual_export_dlpack_matches_host(self) -> None:
    if torch is None:
      self.skipTest("torch is not available")
    if not hasattr(ef_py, "compute_world_batch_visual_observation_batch_export"):
      self.skipTest("world batch visual export binding is not available")

    runtime = ef_py.WorldBatchRuntime(2)
    self.assertTrue(runtime.load_database(resolve_repo_path("examples", "config", "database")))

    refs = []
    for world_index in range(2):
      world = runtime.world_raw_quarantine(world_index)
      world.set_terrain_type("flat")
      entity_id = world.spawn_unit(
        ef_py.Side.Blue,
        "F-16C_Block50",
        0.0,
        float(world_index * 100.0),
        1200.0,
        90.0,
        0.0,
        0.0,
        190.0,
        0.0,
        0.0,
      )
      ref = ef_py.WorldEntityRef()
      ref.world_index = int(world_index)
      ref.entity_id = int(entity_id)
      refs.append(ref)

    visual_out, device_view = ef_py.compute_world_batch_visual_observation_batch_export(
      runtime,
      refs,
      2,
      True,
    )

    info = ef_py.probe_gpu_device()
    if not bool(info.cuda_runtime_available):
      self.assertIsNone(device_view)
      self._assert_gpu_helper_signals_do_not_promote_capabilities(
        ef_py.RuntimeFacade(1).capabilities()
      )
      return

    self.assertIsNotNone(device_view)
    tensor = torch.from_dlpack(device_view)
    del device_view
    gc.collect()
    host_visual = np.asarray(visual_out, dtype=np.float32)
    self.assertEqual(tuple(tensor.shape), tuple(host_visual.shape))
    self.assertTrue(np.allclose(tensor.detach().cpu().numpy(), host_visual, atol=1.0e-6))
    self._assert_gpu_helper_signals_do_not_promote_capabilities(
      ef_py.RuntimeFacade(1).capabilities()
    )

  def test_runtime_facade_visual_export_dlpack_matches_host(self) -> None:
    if torch is None:
      self.skipTest("torch is not available")
    if not hasattr(ef_py, "compute_world_batch_visual_observation_batch_export"):
      self.skipTest("world batch visual export binding is not available")

    facade = ef_py.RuntimeFacade(2)
    self.assertTrue(facade.load_database(resolve_repo_path("examples", "config", "database")))

    spawns = []
    refs = []
    for world_index in range(2):
      spawn = ef_py.WorldSpawnRequest()
      spawn.world_index = int(world_index)
      spawn.side = ef_py.Side.Blue
      spawn.type_name = "F-16C_Block50"
      spawn.x = 0.0
      spawn.y = float(world_index * 100.0)
      spawn.z = 1200.0
      spawn.heading = 90.0
      spawn.pitch = 0.0
      spawn.roll = 0.0
      spawn.vx = 190.0
      spawn.vy = 0.0
      spawn.vz = 0.0
      spawns.append(spawn)

    entity_ids = facade.apply_world_setup_batch(
      [42, 43],
      [],
      [],
      [],
      spawns,
      [],
    )
    for world_index, entity_id in enumerate(entity_ids):
      ref = ef_py.WorldEntityRef()
      ref.world_index = int(world_index)
      ref.entity_id = int(entity_id)
      refs.append(ref)

    visual_out, device_view = ef_py.compute_world_batch_visual_observation_batch_export(
      facade,
      refs,
      2,
      True,
    )

    info = ef_py.probe_gpu_device()
    if not bool(info.cuda_runtime_available):
      self.assertIsNone(device_view)
      return

    self.assertIsNotNone(device_view)
    tensor = torch.from_dlpack(device_view)
    del device_view
    gc.collect()
    host_visual = np.asarray(visual_out, dtype=np.float32)
    self.assertEqual(tuple(tensor.shape), tuple(host_visual.shape))
    self.assertTrue(np.allclose(tensor.detach().cpu().numpy(), host_visual, atol=1.0e-6))

  def test_runtime_facade_visual_candidate_helper_stays_available_for_visual_exports(self) -> None:
    facade = ef_py.RuntimeFacade(1)
    self.assertTrue(facade.load_database(resolve_repo_path("examples", "config", "database")))

    spawns = []
    for side, x in (
      (ef_py.Side.Blue, 0.0),
      (ef_py.Side.Blue, 0.0),
      (ef_py.Side.Red, 2000.0),
      (ef_py.Side.Red, 60000.0),
    ):
      spawn = ef_py.WorldSpawnRequest()
      spawn.world_index = 0
      spawn.side = side
      spawn.type_name = "Aircraft"
      spawn.x = float(x)
      spawn.y = 0.0 if float(x) != 0.0 else float(len(spawns) * 1200.0)
      spawn.z = 1200.0
      spawn.heading = 90.0
      spawn.pitch = 0.0
      spawn.roll = 0.0
      spawn.vx = 180.0
      spawn.vy = 0.0
      spawn.vz = 0.0
      spawns.append(spawn)

    entity_ids = [int(v) for v in facade.apply_world_setup_batch([17], [], [], [], spawns, [])]
    refs = [_entity_ref(0, entity_ids[0])]
    expected_visual_ids = sorted([entity_ids[1], entity_ids[2]])

    for use_gpu in (False, True):
      visual_ids = [
        int(v) for v in facade.get_visual_candidate_ids_batch(refs, 25000.0, use_gpu)[0]
      ]
      self.assertEqual(visual_ids, expected_visual_ids)

    visuals = ef_py.compute_world_batch_visual_observation_batch_numpy(
      facade,
      refs,
      2,
      False,
    )
    visual_arr = np.asarray(visuals, dtype=np.float32)
    self.assertEqual(int(visual_arr.shape[0]), 1)
    self.assertGreater(int(visual_arr.shape[1]), 0)
    self.assertGreater(int(visual_arr.shape[2]), 0)
    self.assertGreater(int(visual_arr.shape[3]), 0)
    self._assert_gpu_helper_signals_do_not_promote_capabilities(facade.capabilities())


if __name__ == "__main__":
  unittest.main()
