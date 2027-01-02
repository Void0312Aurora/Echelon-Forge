from __future__ import annotations

import unittest

from python.runtime_bootstrap import ensure_repo_imports
from python.runtime_bootstrap import resolve_repo_path


ensure_repo_imports()

import ef_py # noqa: E402
from python.rl.runtime.simulation_provider import create_scenario_runtime_adapter # noqa: E402
from python.rl.runtime.world_batch import RuntimeFacadeAdapter # noqa: E402
from python.scenario.compiler import ScenarioCompiler # noqa: E402
from python.scenario.runtime import active_roster_world_entity_refs # noqa: E402
from python.scenario.runtime import find_active_roster_member # noqa: E402
from python.scenario.runtime import load_compiled_scenario_for_setup_target # noqa: E402
from python.scenario.runtime import resolve_active_controllable_roster # noqa: E402


_RUNTIME_CAPABILITY_EXPECTATIONS = {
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

_RUNTIME_CAPABILITY_METADATA_EXPECTATIONS = {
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


def _entity_ref(world_index: int, entity_id: int) -> ef_py.WorldEntityRef:
  ref = ef_py.WorldEntityRef()
  ref.world_index = int(world_index)
  ref.entity_id = int(entity_id)
  return ref


def _public_observations_for_entity_range(
  facade: ef_py.RuntimeFacade,
  world_index: int,
  start_entity_id: int,
  end_entity_id: int,
) -> list[ef_py.AgentObservation]:
  refs = [
    _entity_ref(world_index, entity_id)
    for entity_id in range(int(start_entity_id), int(end_entity_id))
  ]
  return list(facade.get_agent_observations_batch(refs))


def _has_public_observation_at(
  observations: list[ef_py.AgentObservation],
  *,
  x: float,
  y: float,
  z: float,
) -> bool:
  return any(
    abs(float(observation.x) - x) < 1e-6
    and abs(float(observation.y) - y) < 1e-6
    and abs(float(observation.z) - z) < 1e-6
    for observation in observations
  )


def _default_world_terrain_assignment() -> ef_py.WorldTerrainAssignment:
  terrain = ef_py.WorldTerrainAssignment()
  terrain.world_index = 0
  return terrain


def _make_typed_platform_spawn_request(
  *,
  world_index: int = 0,
  request_id: str = "typed-spawn:lead",
  source_type_name: str = "Aircraft",
  entity_name: str = "TypedLead",
) -> ef_py.TypedPlatformSpawnRequest:
  request = ef_py.TypedPlatformSpawnRequest()
  request.world_index = int(world_index)
  request.side = ef_py.Side.Blue
  request.request_id = request_id
  request.source_type_name = source_type_name
  request.entity_name = entity_name
  request.is_agent = True
  request.x = -1450.0
  request.y = 25.0
  request.z = 1200.0
  request.heading = 90.0
  request.vy = 180.0

  mobility = ef_py.PlatformCapability()
  mobility.capability_id = f"mobility:{source_type_name}"
  mobility.family = "mobility"
  mobility.capability_type = "fixed_wing_flight"
  mobility.implementation_ref = "DefaultUnitFactory"
  mobility.evidence_refs = [f"capability:{source_type_name}:mobility"]

  bundle = ef_py.CapabilityBundle()
  bundle.bundle_id = f"bundle:{source_type_name}"
  bundle.source_type_name = source_type_name
  bundle.capabilities = [mobility]
  bundle.template_evidence_ref = f"template:{source_type_name}"
  bundle.evidence_refs = [
    f"bundle:{source_type_name}:evidence",
    f"shared:{source_type_name}:evidence",
  ]
  bundle.type_name_projection_preserved = True
  request.capability_bundle = bundle

  plan = ef_py.ResolvedPlatformSpawnPlan()
  plan.plan_id = f"plan:{request_id}"
  plan.source_request_kind = "typed_platform_request"
  plan.source_type_name = source_type_name
  plan.capability_bundle_id = bundle.bundle_id
  plan.resolved_platform_definition_ref = f"definition:{source_type_name}"
  plan.materialization_strategy = "resolved_spawn_plan_bridge"
  plan.template_evidence_ref = bundle.template_evidence_ref
  plan.resolution_evidence_ref = f"resolution:{request_id}"
  plan.materialization_evidence_ref = f"materialization:{request_id}"
  plan.evidence_refs = [
    f"plan:{request_id}:evidence",
    f"shared:{source_type_name}:evidence",
  ]
  plan.resolved_capabilities = [mobility]
  plan.type_name_projection_preserved = True
  plan.admitted = True
  request.resolved_spawn_plan = plan
  request.facade_evidence_refs = [
    "BatchWorldSetupRequest.typed_platform_spawn_requests",
    f"facade:{request_id}",
  ]
  request.type_name_projection_preserved = True
  return request


def _make_maintained_typed_platform_spawn_request(
  *,
  world_index: int = 0,
  request_id: str = "typed-spawn:maintained",
  source_type_name: str = "Aircraft",
  entity_name: str = "MaintainedTypedLead",
) -> ef_py.TypedPlatformSpawnRequest:
  request = _make_typed_platform_spawn_request(
    world_index=world_index,
    request_id=request_id,
    source_type_name=source_type_name,
    entity_name=entity_name,
  )
  request.type_name_projection_preserved = False
  request.capability_bundle.type_name_projection_preserved = False
  request.resolved_spawn_plan.type_name_projection_preserved = False
  return request


class RuntimeFacadeCoreTests(unittest.TestCase):
  def test_world_terrain_assignment_defaults_to_non_legacy_mainline(self) -> None:
    terrain = _default_world_terrain_assignment()

    self.assertEqual(int(terrain.world_index), 0)
    self.assertEqual(str(terrain.terrain_type), "flat")

  def test_live_window_requires_a_certified_realized_world_before_injection(self) -> None:
    request = ef_py.RuntimeWindowRequest()
    request.export_engagement = request.export_diagnostics = False
    facade = ef_py.RuntimeFacade(0)
    with self.assertRaisesRegex(ValueError, "realized Worlds"):
      facade.run_window(request)

    development = ef_py.RuntimeFacade.create_development_composition(
      1, domain_profile="core,ground", pipeline_phase_policy="legacy",
    )
    facade.resize(2)

    def setup_pilot(owner):
      setup = ef_py.BatchWorldSetupRequest()
      spawn = ef_py.WorldSpawnRequest()
      spawn.type_name, spawn.entity_name, spawn.z = "Aircraft", "WindowPilot", 1000.0
      setup.spawn_requests = [spawn]
      entity, = owner.apply_world_setup(setup).entity_ids
      ref = ef_py.WorldEntityRef()
      ref.entity_id = entity
      observation = ef_py.ObservationBatchRequest()
      observation.refs = [ref]
      observation.include_agent_observations = True
      action = ef_py.RuntimeWindowActionRequest()
      action.source_layer, action.input_snapshot_version = "policy", "obs:0"
      intent = action.action_intent
      intent.source_id, intent.action_family = "pilot", "direct_control"
      intent.target.entity_id, intent.merge_policy = entity, "last_write_wins"
      intent.has_pilot_action, intent.pilot_action.throttle = True, 0.37
      return ref, observation, action

    ref, observation, action = setup_pilot(development)
    request.observation_request, request.action_requests = observation, [action]
    with self.assertRaisesRegex(RuntimeError, "certified facade"):
      development.run_window(request)
    self.assertEqual(development.get_agent_observations_batch([ref])[0].sim_time, 0.0)

    ref, observation, action = setup_pilot(facade)
    request.observation_request, request.action_requests = observation, [action]
    before = facade.native_snapshot_expectation(0)
    request.world_id = 2
    with self.assertRaisesRegex(ValueError, "realized Worlds"):
      facade.run_window(request)
    request.world_id = 0
    ref.world_index = 2
    observation.refs = [ref]
    request.observation_request = observation
    with self.assertRaisesRegex(ValueError, "realized Worlds"):
      facade.run_window(request)
    missing = ef_py.EngagementEntityRef()
    missing.world_index, missing.entity_id = 2, ref.entity_id
    engagement = ef_py.EngagementBatchRequest()
    engagement.refs = [missing]
    request.engagement_request = engagement
    request.export_observation, request.export_diagnostics = False, True
    with self.assertRaisesRegex(ValueError, "realized Worlds"):
      facade.run_window(request)
    request.export_observation, request.export_diagnostics = True, False
    self.assertTrue(facade.validate_native_snapshot_expectation(0, before).current())
    self.assertEqual(facade.native_snapshot_facts(1).step, 0)
    ref.world_index = 0
    observation.refs = [ref]
    request.observation_request = observation
    result = facade.run_window(request)
    self.assertEqual(len(result.injected_inputs), 1)
    self.assertEqual([facade.native_snapshot_facts(i).step for i in range(2)], [1, 1])

  def test_fidelity_scope_rejects_unknown_duplicate_and_unrelated_evidence(self) -> None:
    from tests.runtime.bindings.event_history_install_probe import exercise_fidelity_admission

    exercise_fidelity_admission()

  def test_fidelity_scope_needs_a_certified_realized_world_before_selecting_an_export(self) -> None:
    from tests.runtime.bindings.event_history_install_probe import fidelity_request

    request = fidelity_request()
    empty = ef_py.RuntimeFacade(0)
    development = ef_py.RuntimeFacade.create_development_composition(
      1, domain_profile="core,ground", pipeline_phase_policy="legacy",
    )
    for facade in (empty, development):
      with self.subTest(composition=facade.composition_certification_status()):
        evidence = facade.export_composition_evidence()
        self.assertFalse(evidence.available)
        result = facade.admit_fidelity_request(request)
        self.assertFalse(result.admitted)
        self.assertFalse(result.baseline_exact_evaluation)
        self.assertEqual(result.rejection_reason, "fidelity_profile_requires_realized_composition")
        self.assertIn(evidence.error_code, result.errors)
        self.assertFalse(result.evidence_refs)
        self.assertEqual((result.selected_provider_family, result.selected_stage_node_id), ("none", ""))
    empty.resize(1)
    self.assertTrue(empty.admit_fidelity_request(request).admitted)
    request.provider_family = "gpu"
    self.assertEqual(development.admit_fidelity_request(request).rejection_reason,
                     "exact_gpu_fidelity_requires_maintained_backend_profile")

  def test_runtime_facade_fidelity_admission_admits_reference_baseline(self) -> None:
    facade = ef_py.RuntimeFacade(1)
    request = ef_py.RuntimeFidelityRequest()
    request.request_label = "exact_evaluation"
    request.backend_profile_id = "cpu_exact.reference"
    request.parity_budget_ref = "parity_budget.cpu_exact.reference.v1"
    request.provider_family = "reference_cpu"
    request.model_family_scope = [
      "P0-P10 semantic lifecycle",
      "observation_packet",
      "diagnostics_trace",
    ]
    request.validation_gate = (
      "WP17-D facade-owned exact-evaluation baseline admission"
    )
    request.facade_evidence_refs = [
      "RuntimeFacade.capabilities",
      "RuntimeFacade.admit_fidelity_request",
    ]

    admission = facade.admit_fidelity_request(request)

    self.assertTrue(bool(admission.admitted))
    self.assertTrue(bool(admission.baseline_exact_evaluation))
    self.assertEqual(admission.requested_provider_family, "reference_cpu")
    self.assertEqual(admission.selected_provider_family, "reference_cpu")
    self.assertEqual(admission.selected_stage_node_id, "observation_export.v1")
    self.assertEqual(admission.rejection_reason, "")
    self.assertIn("RuntimeFacade.capabilities", list(admission.evidence_refs))

  def test_runtime_facade_fidelity_admission_rejects_unmaintained_provider_families(self) -> None:
    facade = ef_py.RuntimeFacade(1)

    for provider_family, rejection in (
      ("gpu", "exact_gpu_fidelity_requires_maintained_backend_profile"),
      ("accelerated_exact", "exact_gpu_fidelity_requires_maintained_backend_profile"),
      ("resident_state", "resident_state_fidelity_requires_maintained_backend_profile"),
      ("shadow", "shadow_fidelity_requires_maintained_backend_profile"),
    ):
      request = ef_py.RuntimeFidelityRequest()
      request.request_label = "exact_evaluation"
      request.backend_profile_id = "cpu_exact.reference"
      request.parity_budget_ref = "parity_budget.cpu_exact.reference.v1"
      request.provider_family = provider_family
      request.model_family_scope = ["P0-P10 semantic lifecycle"]
      request.validation_gate = "WP17-D unsupported-provider fail-closed"
      request.facade_evidence_refs = ["RuntimeFacade.admit_fidelity_request"]

      admission = facade.admit_fidelity_request(request)

      self.assertFalse(bool(admission.admitted), msg=provider_family)
      self.assertEqual(admission.requested_provider_family, provider_family)
      self.assertEqual(admission.selected_provider_family, "none")
      self.assertEqual(admission.selected_stage_node_id, "")
      self.assertEqual(admission.rejection_reason, rejection)


  def test_resolve_active_controllable_roster_returns_active_members(self) -> None:
    scenario = {
      "scenario_name": "roster_resolution",
      "environment": {
        "time_step": 0.05,
        "terrain_type": "legacy",
        "wind": {"speed_mps": 0.0, "dir_from_deg": 0.0, "shear_mps_per_km": 0.0},
        "zones": [],
      },
      "mission_command": {
        "command_code": 2,
        "target_heading": 90.0,
        "target_altitude": 1200.0,
        "target_speed": 180.0,
      },
      "entities": [
        {"name": "Lead", "type": "Aircraft", "side": "Blue", "is_agent": True, "pos": [-1400.0, 0.0, 1200.0], "vel": [0.0, 180.0, 0.0], "heading": 90.0},
        {"name": "Wing", "type": "Aircraft", "side": "Blue", "is_agent": True, "pos": [-1550.0, -120.0, 1200.0], "vel": [0.0, 180.0, 0.0], "heading": 90.0},
      ],
      "cooperative_roster": {
        "team_id": 7001,
        "members": [
          {
            "entity": "Lead",
            "role_code": 21,
            "formation_role_id": "ElementLead",
            "relative_slot_code": 11,
            "policy_route": "shared_execution",
          },
          {
            "entity": "Wing",
            "role_code": 22,
            "formation_role_id": "Wingman",
            "relative_slot_code": 12,
            "reference_entity": "Lead",
            "policy_route": "shared_execution",
          },
        ],
      },
    }

    compiled = ScenarioCompiler.compile_data(scenario)
    adapter = RuntimeFacadeAdapter(1)
    self.assertTrue(adapter.load_database(resolve_repo_path("examples", "config", "database")))
    worlds = load_compiled_scenario_for_setup_target(adapter, compiled, seeds=[123])

    self.assertEqual(len(worlds), 1)
    roster = worlds[0].active_roster
    self.assertEqual(len(roster), 2)
    self.assertEqual({member.entity_name for member in roster}, {"Lead", "Wing"})
    self.assertEqual(int(roster[0].team_id), 7001)
    self.assertEqual(int(roster[0].role_code), 21)
    self.assertEqual(int(roster[1].reference_entity_id), int(worlds[0].entities["Lead"]))

  def test_resolve_active_controllable_roster_falls_back_to_agent_entities(self) -> None:
    scenario = {
      "scenario_name": "roster_fallback",
      "entities": [
        {"name": "Lead", "type": "Aircraft", "side": "Blue", "is_agent": True},
        {"name": "Wing", "type": "Aircraft", "side": "Blue", "is_agent": True},
        {"name": "Observer", "type": "Aircraft", "side": "Blue", "is_agent": False},
      ],
    }
    entities = {"Lead": 101, "Wing": 102, "Observer": 103}

    roster = resolve_active_controllable_roster(scenario, entities, world_index=7)

    self.assertEqual(len(roster), 2)
    self.assertEqual([int(member.world_index) for member in roster], [7, 7])
    self.assertEqual({member.entity_name for member in roster}, {"Lead", "Wing"})
    self.assertTrue(all(bool(member.is_agent) for member in roster))

  def test_active_roster_helpers_find_members_and_build_refs(self) -> None:
    scenario = {
      "scenario_name": "roster_helpers",
      "entities": [
        {"name": "Lead", "type": "Aircraft", "side": "Blue", "is_agent": True},
        {"name": "Wing", "type": "Aircraft", "side": "Blue", "is_agent": True},
      ],
      "cooperative_roster": {
        "team_id": 8001,
        "members": [
          {"entity": "Lead", "role_code": 21, "formation_role_id": "ElementLead"},
          {"entity": "Wing", "role_code": 22, "formation_role_id": "Wingman", "reference_entity": "Lead"},
        ],
      },
    }
    entities = {"Lead": 201, "Wing": 202}
    roster = resolve_active_controllable_roster(scenario, entities, world_index=3)

    wing = find_active_roster_member(roster, entity_name="Wing")
    self.assertIsNotNone(wing)
    self.assertEqual(int(wing.entity_id), 202)
    self.assertEqual(int(wing.reference_entity_id), 201)

    lead = find_active_roster_member(roster, role_code=21)
    self.assertIsNotNone(lead)
    self.assertEqual(str(lead.formation_role_id), "ElementLead")

    refs = active_roster_world_entity_refs(roster)
    self.assertEqual(len(refs), 2)
    self.assertEqual([int(ref.world_index) for ref in refs], [3, 3])
    self.assertEqual([int(ref.entity_id) for ref in refs], [201, 202])

  def test_runtime_facade_exposes_capabilities_and_batch_config(self) -> None:
    config = ef_py.RuntimeBatchConfig()
    config.world_count = 3
    config.worker_threads = 2

    facade = ef_py.RuntimeFacade(config)
    capabilities = facade.capabilities()
    returned = facade.batch_config()

    self.assertEqual(int(facade.world_count()), 3)
    self.assertEqual(int(returned.world_count), 3)
    self.assertEqual(int(returned.worker_threads), 2)
    for field, expected in _RUNTIME_CAPABILITY_EXPECTATIONS.items():
      self.assertTrue(hasattr(capabilities, field), msg=f"missing RuntimeCapabilities.{field}")
      self.assertIs(
        bool(getattr(capabilities, field)),
        expected,
        msg=f"unexpected RuntimeCapabilities.{field}",
      )

    for field, expected in _RUNTIME_CAPABILITY_METADATA_EXPECTATIONS.items():
      self.assertTrue(hasattr(capabilities, field), msg=f"missing RuntimeCapabilities.{field}")
      self.assertEqual(
        getattr(capabilities, field),
        expected,
        msg=f"unexpected RuntimeCapabilities.{field}",
      )

    self.assertFalse(bool(capabilities.supports_resident_state))
    self.assertFalse(bool(capabilities.supports_exact_gpu_backend))
    self.assertFalse(bool(capabilities.supports_shadow_compare))

  def test_explicit_scenario_provider_runs_empty_native_batch_lifecycle(self) -> None:
    # The real owner adapter must work without a domain fixture or learner.
    adapter = create_scenario_runtime_adapter(2)
    self.assertIsInstance(adapter, RuntimeFacadeAdapter)
    self.assertEqual(adapter.world_count(), 2)
    self.assertEqual(adapter.capabilities.missing_required, ())

    def snapshot():
      return [
        (int(facts.episode_seed), int(facts.step), facts.state_digest, facts.rng_digest)
        for index in range(adapter.world_count())
        for facts in [adapter.facade.native_snapshot_facts(index)]
      ]

    seeds = [71, 83]
    adapter.set_worker_threads(2)
    adapter.reset_batch(seeds)
    initial = snapshot()
    self.assertEqual([item[:2] for item in initial], [(71, 0), (83, 0)])
    self.assertTrue(all(len(item[2]) == len(item[3]) == 64 for item in initial))
    generation = int(adapter.batch_failure_status().generation)

    adapter.step_batch()
    adapter.step_batch()
    self.assertEqual([item[:2] for item in snapshot()], [(71, 2), (83, 2)])
    self.assertTrue(adapter.batch_failure_status().healthy)

    adapter.reset_batch(seeds)
    self.assertEqual(snapshot(), initial)
    status = adapter.batch_failure_status()
    self.assertGreater(int(status.generation), generation)
    self.assertTrue(status.healthy)
    self.assertFalse(status.requires_host_recreate)


if __name__ == "__main__":
  unittest.main()
