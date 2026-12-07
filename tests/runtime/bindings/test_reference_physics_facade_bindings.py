"""Real authoring -> typed DTO -> closed-plan native facade execution proof."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from python.mechanisms.ports import MechanismBindingReference  # noqa: E402
from python.mechanisms.reference_physics import linear_drag_graph  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
PLAN_PATH = ROOT / "tests/fixtures/mechanisms/mechanism_reference_execution_plan.v1.json"


def _request(world: int, drag: float) -> object:
    # Produce graph/parameter/binding identities with the actual Python author,
    # not a C++ test helper or hardcoded digest surrogate.
    authored = MechanismBindingReference.from_graph(
        f"python.drag.{world}.{drag}",
        linear_drag_graph(),
        {"linear_drag_force": {"drag_coefficient_kg_per_s": drag}},
    )
    descriptor = ef_py.MechanismBindingDescriptor()
    for key, value in authored.as_dict().items():
        setattr(descriptor, key, value)

    capability = ef_py.PlatformCapability()
    capability.capability_id = "python.reference.health"
    capability.family = "survivability"
    capability.capability_type = "health_and_damage_model"
    capability.implementation_ref = "platform.definition.referencephysicsbody"
    capability.required = True
    capability.supported = True
    capability.evidence_refs = ["fixture.python.reference.health"]

    bundle = ef_py.CapabilityBundle()
    bundle.bundle_id = "python.reference.body"
    bundle.source_type_name = "ReferencePhysicsBody"
    bundle.capabilities = [capability]
    bundle.template_evidence_ref = "fixture.python.reference.template"
    bundle.evidence_refs = ["fixture.python.reference.bundle"]
    bundle.type_name_projection_preserved = False

    plan = ef_py.ResolvedPlatformSpawnPlan()
    plan.plan_id = f"python.reference.{world}.{drag}"
    plan.source_request_kind = "typed_platform_request"
    plan.source_type_name = "ReferencePhysicsBody"
    plan.capability_bundle_id = bundle.bundle_id
    plan.resolved_platform_definition_ref = capability.implementation_ref
    plan.materialization_strategy = "resolved_spawn_plan_bridge"
    plan.template_evidence_ref = bundle.template_evidence_ref
    plan.resolution_evidence_ref = "fixture.python.reference.resolution"
    plan.materialization_evidence_ref = "fixture.python.reference.materialization"
    plan.evidence_refs = ["fixture.python.reference.plan"]
    plan.resolved_capabilities = [capability]
    plan.mechanism_bindings = [descriptor]
    plan.type_name_projection_preserved = False
    plan.admitted = True

    request = ef_py.TypedPlatformSpawnRequest()
    request.world_index = world
    request.side = ef_py.Side.Blue
    request.request_id = f"python.reference.{world}.{drag}"
    request.source_type_name = "ReferencePhysicsBody"
    request.vx = 10.0
    request.z = 100.0
    request.capability_bundle = bundle
    request.resolved_spawn_plan = plan
    request.type_name_projection_preserved = False
    request.facade_evidence_refs = ["fixture.python.reference.facade"]
    return request


def _setup(drag: float = 2.0) -> object:
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds = [42, 43]
    setup.time_steps = [0.25, 0.25]
    winds = []
    for world in (0, 1):
        wind = ef_py.WorldWindAssignment()
        wind.world_index = world
        wind.speed_mps = 0.0
        wind.shear_mps_per_km = 0.0
        winds.append(wind)
    setup.wind_assignments = winds
    setup.typed_platform_spawn_requests = [_request(0, drag), _request(0, 4.0), _request(1, drag)]
    return setup


def test_python_graph_binding_executes_native_selected_facade_not_default() -> None:
    closed_bytes = PLAN_PATH.read_text(encoding="utf-8")
    closed_plan = json.loads(closed_bytes)
    runtime = ef_py.RuntimeFacade(2, closed_bytes)
    result = runtime.apply_world_setup(_setup())
    assert not list(result.entity_ids)  # This field projects only legacy spawns.
    assert len(result.typed_platform_spawn_results) == 3
    refs = []
    for world, admitted in zip((0, 0, 1), result.typed_platform_spawn_results, strict=True):
        assert admitted.materialized and admitted.admitted and not admitted.fail_closed
        assert admitted.setup_surface == "maintained_typed_setup"
        ref = ef_py.WorldEntityRef()
        ref.world_index = world
        ref.entity_id = admitted.entity_id
        refs.append(ref)
    runtime.step_batch()
    observed = runtime.get_agent_observations_batch(refs)
    assert [value.vx for value in observed] == pytest.approx([9.5, 9.0, 9.5])
    assert [value.x for value in observed] == pytest.approx([2.375, 2.25, 2.375])
    assert runtime.batch_failure_status().healthy
    identity = runtime.export_composition_evidence()
    assert identity.available
    assert identity.evidence.requested_profile_id == "builtin.mechanism_reference.v1"
    assert identity.evidence.backend.backend_profile_id == "cpu_exact.reference"
    assert identity.evidence.catalog_lock_sha256 == closed_plan["input_bindings"]["catalog_lock_sha256"]
    assert identity.evidence.runtime_request_sha256 == closed_plan["input_bindings"]["request_sha256"]
    baseline = ef_py.RuntimeFacade(2)
    rejected = baseline.apply_world_setup(_setup())
    assert not list(rejected.entity_ids)
    assert all(value.fail_closed and not value.materialized for value in rejected.typed_platform_spawn_results)
    assert baseline.batch_failure_status().healthy


def test_python_closed_plan_selection_survives_zero_world_resize() -> None:
    runtime = ef_py.RuntimeFacade(0, PLAN_PATH.read_text(encoding="utf-8"))
    assert not runtime.export_composition_evidence().available
    runtime.resize(2)
    before = runtime.export_composition_evidence()
    assert before.available
    runtime.resize(0)
    runtime.resize(1)
    after = runtime.export_composition_evidence()
    assert after.available
    assert after.evidence.requested_profile_id == "builtin.mechanism_reference.v1"
    assert after.evidence.resolved_manifest_sha256 == before.evidence.resolved_manifest_sha256
    assert after.evidence.world_instances[0].scope_generations[0].instance_id != (
        before.evidence.world_instances[0].scope_generations[0].instance_id
    )


def test_python_finite_admitted_model_runtime_failure_closes_batch_until_reset() -> None:
    runtime = ef_py.RuntimeFacade(2, PLAN_PATH.read_text(encoding="utf-8"))
    spawned = runtime.apply_world_setup(_setup(100.0))
    assert not list(spawned.entity_ids)
    assert len(spawned.typed_platform_spawn_results) == 3
    assert all(value.materialized and value.admitted for value in spawned.typed_platform_spawn_results)
    assert runtime.batch_failure_status().healthy
    with pytest.raises(RuntimeError, match="stability contract"):
        runtime.step_batch()
    assert not runtime.batch_failure_status().healthy
    with pytest.raises(RuntimeError):
        runtime.step_batch()
    runtime.reset_batch()
    assert runtime.batch_failure_status().healthy
    runtime.step_batch()
    assert runtime.export_composition_evidence().available


@pytest.mark.parametrize("change", ["provider_configuration", "compatibility_claim"])
def test_fully_rehashed_default_closure_with_owner_drift_is_rejected(change: str) -> None:
    from tools.maintenance import runtime_profile_projection_contract as profile
    from tools.maintenance import runtime_resolved_plan_contract as closed
    from tools.maintenance import simulation_composition_contract as composition

    request, lock, _, backend, requested, _ = closed._default_inputs()
    if change == "provider_configuration":
        provider = next(row for row in requested["providers"] if row["provider_id"] == "builtin.unit_factory.default")
        provider["configuration"] = {"unowned_configuration": "different"}
    else:
        requested["compatibility_claims"].append("unowned.extra_claim")
    requested = composition.normalize_manifest(requested)
    resolved = composition.resolve_manifest(requested)
    projected = profile.build_profile_projection(request, lock, requested, resolved)
    plan = closed.build_closed_plan(request, lock, projected, backend, requested, resolved)
    closed.validate_closed_plan(plan, request, lock, projected, backend, requested, resolved)
    canonical_bytes = composition.canonical_json_bytes(plan).decode("utf-8")
    for worlds in (0, 1):
        with pytest.raises(ValueError, match="exact owner manifest"):
            ef_py.RuntimeFacade(worlds, canonical_bytes)
