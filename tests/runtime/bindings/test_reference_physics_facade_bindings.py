"""Real authoring -> typed DTO -> closed-plan native facade execution proof."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from python.mechanisms.ports import MechanismBindingReference, MechanismGraphError  # noqa: E402
from python.mechanisms.reference_physics import (  # noqa: E402
    DRAG_NATIVE_STAGE_BINDINGS,
    ROOM_NATIVE_STAGE_BINDINGS,
    heated_room_graph,
    linear_drag_graph,
    project_reference_physics_qualification,
    room_temperature_graph,
)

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

    return _request_for_descriptor(world, descriptor, f"{world}.{drag}")


def _request_for_descriptor(world: int, descriptor: object, label: str) -> object:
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
    plan.plan_id = f"python.reference.{label}"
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
    request.request_id = f"python.reference.{label}"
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


def _ordinary_room_descriptor() -> tuple[MechanismBindingReference, object]:
    authored = MechanismBindingReference.from_graph("ordinary-room", room_temperature_graph(), {})
    descriptor = ef_py.MechanismBindingDescriptor()
    for key, value in authored.as_dict().items():
        setattr(descriptor, key, value)
    return authored, descriptor


def _ordinary_room_setup(descriptor: object) -> object:
    request = _request_for_descriptor(0, descriptor, "ordinary-room")
    request.side = ef_py.Side.Neutral
    request.vx = 0.0
    request.z = 0.0
    setup = ef_py.BatchWorldSetupRequest()
    setup.seeds = [42]
    setup.time_steps = [0.25]
    setup.typed_platform_spawn_requests = [request]
    return setup


def test_room_compiled_definition_artifact_enters_existing_owner(tmp_path: Path) -> None:
    from tools.maintenance.room_temperature_artifact import (
        PRODUCT, publish_room_artifact, read_verified_room_artifact,
    )

    publish_room_artifact(tmp_path)
    verified = read_verified_room_artifact(tmp_path)
    # Handoff is from detached verified bytes, not a later file reopen.
    (tmp_path / PRODUCT).write_bytes(b"changed after verification")
    authored, descriptor = _ordinary_room_descriptor()
    assert descriptor.compiled_definition_artifact is None
    native_artifact = verified.to_native_artifact(ef_py)
    assert native_artifact.data == verified.data
    with pytest.raises(TypeError):
        native_artifact.data = verified.data.decode("utf-8")
    descriptor.compiled_definition_artifact = native_artifact
    assert descriptor.identity_digest == authored.identity_digest
    # The assigned DTO is detached from the previous Python object's mutation.
    native_artifact.data = b"changed after handoff"
    assert descriptor.compiled_definition_artifact.data == verified.data

    setup = _ordinary_room_setup(descriptor)
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    result, = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert result.admitted and result.materialized and not result.fail_closed
    runtime.step_batch()
    assert runtime.batch_failure_status().healthy

    baseline = ef_py.RuntimeFacade(1)
    rejected, = baseline.apply_world_setup(setup).typed_platform_spawn_results
    assert rejected.fail_closed and not rejected.materialized
    assert baseline.batch_failure_status().healthy


@pytest.mark.parametrize("field,value", [
    ("exact_version", "2"),
    ("kind", "other"),
    ("format_version", "2"),
    ("digest_profile", "other"),
    ("digest", "a" * 64),
    ("data", b""),
    ("data", b"\x00invalid UTF-8: \xff"),
])
def test_room_compiled_definition_artifact_owner_rejects_altered_input(
    tmp_path: Path, field: str, value: str | bytes,
) -> None:
    from tools.maintenance.room_temperature_artifact import (
        publish_room_artifact, read_verified_room_artifact,
    )

    publish_room_artifact(tmp_path)
    verified = read_verified_room_artifact(tmp_path)
    _, descriptor = _ordinary_room_descriptor()
    artifact = verified.to_native_artifact(ef_py)
    setattr(artifact, field, value)
    assert getattr(artifact, field) == value
    descriptor.compiled_definition_artifact = artifact
    setup = _ordinary_room_setup(descriptor)
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    rejected, = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert rejected.fail_closed and not rejected.materialized
    assert runtime.batch_failure_status().healthy


def test_ordinary_room_live_readout_preserves_source_identity_and_rejects_other_units() -> None:
    authored, descriptor = _ordinary_room_descriptor()
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    result, = runtime.apply_world_setup(_ordinary_room_setup(descriptor)).typed_platform_spawn_results
    assert result.admitted and result.materialized
    ref = ef_py.WorldEntityRef()
    ref.world_index = 0
    ref.entity_id = result.entity_id

    kelvin = runtime.read_room_temperature(ref)
    assert kelvin.unit == "kelvin"
    assert kelvin.publication_index == 0
    assert kelvin.source_publication_interval_seconds is None
    assert kelvin.binding_id == authored.binding_id
    assert kelvin.identity_digest == authored.identity_digest
    assert kelvin.source_temperature_kelvin == kelvin.value
    celsius = kelvin.reproject("celsius")
    assert celsius.unit == "celsius"
    assert celsius.value == pytest.approx(12.0)
    assert celsius.reproject("kelvin").value == kelvin.value
    assert runtime.read_room_temperature(ref, "celsius").value == celsius.value
    assert celsius.identity_digest == authored.identity_digest
    assert celsius.ref.entity_id == ref.entity_id
    copied_ref = celsius.ref
    copied_ref.entity_id = 0
    assert celsius.ref.entity_id == ref.entity_id
    with pytest.raises(AttributeError):
        celsius.value = 100.0
    with pytest.raises(ValueError, match="supports only"):
        celsius.reproject("mean")
    with pytest.raises(ValueError, match="supports only"):
        runtime.read_room_temperature(ref, "fahrenheit")
    assert runtime.room_temperature_readout_is_current(celsius)
    runtime.step_batch()
    runtime.step_batch()
    fresh = runtime.read_room_temperature(ref)
    assert fresh.publication_index == 2
    assert fresh.source_publication_interval_seconds == 0.25
    assert celsius.source_publication_interval_seconds is None
    assert fresh.identity_digest == kelvin.identity_digest
    assert runtime.room_temperature_readout_is_current(fresh)
    assert not runtime.room_temperature_readout_is_current(celsius)
    assert celsius.publication_index == 0 and celsius.value == pytest.approx(12.0)


def test_ordinary_room_live_readout_validity_rejects_independent_and_recreated_owner() -> None:
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    plan = PLAN_PATH.read_text(encoding="utf-8")
    first = ef_py.RuntimeFacade(1, plan)
    second = ef_py.RuntimeFacade(1, plan)
    result, = first.apply_world_setup(setup).typed_platform_spawn_results
    other, = second.apply_world_setup(setup).typed_platform_spawn_results
    assert result.materialized and other.materialized
    ref = ef_py.WorldEntityRef()
    ref.entity_id = result.entity_id
    other_ref = ef_py.WorldEntityRef()
    other_ref.entity_id = other.entity_id
    old = first.read_room_temperature(ref)
    assert old.value == second.read_room_temperature(other_ref).value
    assert not second.room_temperature_readout_is_current(old)
    recreated, = first.apply_world_setup(setup).typed_platform_spawn_results
    ref.entity_id = recreated.entity_id
    new = first.read_room_temperature(ref)
    assert new.publication_index == old.publication_index
    assert new.identity_digest == old.identity_digest
    assert new.value == old.value
    assert not first.room_temperature_readout_is_current(old)
    assert first.room_temperature_readout_is_current(new)
    with pytest.raises(ValueError, match="ordinary room"):
        ef_py.RuntimeFacade(1).read_room_temperature(ref)
    ref.entity_id = 0
    with pytest.raises(ValueError, match="ordinary room"):
        first.read_room_temperature(ref)
    first.resize(0)
    assert not first.room_temperature_readout_is_current(new)


def test_public_runtime_room_identity_checks_actual_admitted_source() -> None:
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    plan = PLAN_PATH.read_text(encoding="utf-8")
    first = ef_py.RuntimeFacade(1, plan)
    second = ef_py.RuntimeFacade(1, plan)
    outcome, = first.apply_world_setup(setup).typed_platform_spawn_results
    other_outcome, = second.apply_world_setup(setup).typed_platform_spawn_results
    assert outcome.materialized and other_outcome.materialized
    ref = ef_py.WorldEntityRef()
    ref.entity_id = outcome.entity_id
    foreign_ref = ef_py.WorldEntityRef()
    foreign_ref.entity_id = other_outcome.entity_id
    readout = first.read_room_temperature(ref)
    other_readout = second.read_room_temperature(foreign_ref)
    entity = first.runtime_entity_ref(readout)
    assert entity.well_formed()
    assert entity.entity_id == outcome.entity_id
    assert entity.entity_generation > 0
    assert entity.world == first.runtime_world_ref(0)
    assert entity.world.incarnation.host == second.runtime_world_ref().incarnation.host
    assert entity.world.incarnation != second.runtime_world_ref().incarnation
    assert first.runtime_entity_ref_is_current(entity)
    assert not second.runtime_entity_ref_is_current(entity)
    with pytest.raises(ValueError):
        first.runtime_entity_ref(other_readout)
    # Value projections are read-only copies, not caller-issued identities.
    with pytest.raises(AttributeError):
        entity.entity_generation = 0
    with pytest.raises(AttributeError):
        entity.world.world_generation = 0
    with pytest.raises(TypeError):
        ef_py.RuntimeEntityRef()
    first.step_batch()
    assert first.runtime_entity_ref_is_current(entity)
    assert not first.room_temperature_readout_is_current(readout)
    with pytest.raises(ValueError):
        first.runtime_entity_ref(readout)
    fresh = first.read_room_temperature(ref)
    assert first.runtime_entity_ref(fresh) == entity

    # Byte-identical materialized room is a new real world owner after reset.
    recreated, = first.apply_world_setup(setup).typed_platform_spawn_results
    assert recreated.materialized
    ref.entity_id = recreated.entity_id
    recreated_entity = first.runtime_entity_ref(first.read_room_temperature(ref))
    assert recreated_entity.world.incarnation == entity.world.incarnation
    assert recreated_entity.world.world_generation != entity.world.world_generation
    assert recreated_entity != entity
    assert not first.runtime_entity_ref_is_current(entity)
    assert first.runtime_entity_ref_is_current(recreated_entity)
    first.resize(0)
    assert not first.runtime_entity_ref_is_current(recreated_entity)


def _episode_room(runtime: object, setup: object) -> object:
    outcome, = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert outcome.materialized and outcome.admitted
    ref = ef_py.WorldEntityRef()
    ref.entity_id = outcome.entity_id
    return ref


def test_selected_native_room_episode_request_result_exact_publication() -> None:
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    plan = PLAN_PATH.read_text(encoding="utf-8")
    first = ef_py.RuntimeFacade(1, plan)
    second = ef_py.RuntimeFacade(1, plan)
    ref = _episode_room(first, setup)
    foreign_ref = _episode_room(second, setup)
    old = first.read_room_temperature(ref)
    # Neither initial publication nor previous legacy step is a tracked result.
    with pytest.raises(ValueError, match="no selected runtime episode"):
        first.runtime_result_ref(old)
    first.step_batch()
    second.step_batch()
    selected = first.read_room_temperature(ref)
    other = second.read_room_temperature(foreign_ref)
    assert selected.publication_index == other.publication_index == 1
    with pytest.raises(ValueError):
        first.runtime_episode_ref(other)
    episode = first.runtime_episode_ref(selected)
    foreign_episode = second.runtime_episode_ref(other)
    assert episode.well_formed() and foreign_episode.well_formed()
    assert episode.world == first.runtime_world_ref()
    assert episode != foreign_episode and episode.episode_id.well_formed()
    assert episode.episode_generation > 0
    assert first.runtime_episode_ref_is_current(episode)
    assert not second.runtime_episode_ref_is_current(episode)
    assert first.runtime_episode_ref(selected) == episode
    with pytest.raises(ValueError, match="no current completed runtime result"):
        first.runtime_request_ref(selected)
    first.step_batch()
    second.step_batch()
    current = first.read_room_temperature(ref)
    other = second.read_room_temperature(foreign_ref)
    result = first.runtime_result_ref(current)
    request = first.runtime_request_ref(current)
    assert result.well_formed() and request.well_formed()
    assert result.request == request and request.episode == episode
    # Admission sequence is not fabricated from the room publication index.
    assert request.request_sequence == 1 and current.publication_index == 2
    assert first.runtime_result_ref(current.reproject("celsius")) == result
    assert first.runtime_episode_ref(current) == episode
    assert first.runtime_request_ref_is_current(request)
    assert first.runtime_result_ref_is_current(result)
    assert not second.runtime_request_ref_is_current(request)
    assert not second.runtime_result_ref_is_current(result)
    assert second.runtime_result_ref(other) != result
    for readout in (selected, other):
        with pytest.raises(ValueError):
            first.runtime_result_ref(readout)
    with pytest.raises(AttributeError):
        request.request_sequence = 0
    with pytest.raises(AttributeError):
        result.request.episode.episode_generation = 0
    for shape in (ef_py.RuntimeEpisodeRef, ef_py.RuntimeRequestRef, ef_py.RuntimeResultRef):
        with pytest.raises(TypeError):
            shape()
    first.step_batch()
    next_readout = first.read_room_temperature(ref)
    next_result = first.runtime_result_ref(next_readout)
    assert next_result.request.episode == episode
    assert next_result.request.request_sequence == 2
    assert first.runtime_result_ref_is_current(next_result)
    assert not first.runtime_request_ref_is_current(request)
    assert not first.runtime_result_ref_is_current(result)
    assert first.runtime_episode_ref_is_current(episode)


def test_selected_native_room_episode_refuses_other_sources_and_retired_scope() -> None:
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    another = _request_for_descriptor(0, descriptor, "another-room")
    another.side = ef_py.Side.Neutral
    another.vx = another.z = 0.0
    setup.typed_platform_spawn_requests = [*setup.typed_platform_spawn_requests, another]
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    rooms = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert len(rooms) == 2 and all(value.materialized for value in rooms)
    refs = []
    for room in rooms:
        local = ef_py.WorldEntityRef()
        local.entity_id = room.entity_id
        refs.append(local)
    first, second = refs
    episode = runtime.runtime_episode_ref(runtime.read_room_temperature(first))
    with pytest.raises(ValueError, match="selection changed"):
        runtime.runtime_episode_ref(runtime.read_room_temperature(second))
    runtime.step_batch()
    result = runtime.runtime_result_ref(runtime.read_room_temperature(first))
    # Both rooms publish, but only the explicitly selected one has a tracked result.
    with pytest.raises(ValueError):
        runtime.runtime_result_ref(runtime.read_room_temperature(second))
    runtime.resize(2)
    assert runtime.runtime_world_ref_is_current(episode.world)
    assert not runtime.runtime_episode_ref_is_current(episode)
    assert not runtime.runtime_result_ref_is_current(result)
    with pytest.raises(ValueError, match="one selected"):
        runtime.runtime_episode_ref(runtime.read_room_temperature(first))
    runtime.resize(1)
    # The old world survives, but crossing unsupported batch scope cannot
    # resurrect a previous selected episode or result (composition epoch fence).
    assert runtime.runtime_world_ref_is_current(episode.world)
    assert not runtime.runtime_episode_ref_is_current(episode)
    with pytest.raises(ValueError, match="selection changed"):
        runtime.runtime_episode_ref(runtime.read_room_temperature(first))
    _, descriptor = _ordinary_room_descriptor()
    new_ref = _episode_room(runtime, _ordinary_room_setup(descriptor))
    new_readout = runtime.read_room_temperature(new_ref)
    new_episode = runtime.runtime_episode_ref(new_readout)
    assert new_episode != episode and new_episode.world != episode.world
    with pytest.raises(ValueError):
        runtime.runtime_result_ref(new_readout)
    runtime.step_batch()
    new_result = runtime.runtime_result_ref(runtime.read_room_temperature(new_ref))
    assert new_result.request.episode == new_episode
    assert new_result.request.request_sequence == 1
    runtime.resize(0)
    assert not runtime.runtime_episode_ref_is_current(new_episode)
    assert not runtime.runtime_result_ref_is_current(new_result)


def test_selected_native_room_episode_failed_step_cannot_publish_result() -> None:
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    # Existing finite neutral reference-physics stability refusal; no fake
    # step, injected callback, or replacement runtime owner.
    bad = _request(0, 100.0)
    bad.side = ef_py.Side.Neutral
    setup.typed_platform_spawn_requests = [*setup.typed_platform_spawn_requests, bad]
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    room, failed_model = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert room.materialized and failed_model.materialized
    ref = ef_py.WorldEntityRef()
    ref.entity_id = room.entity_id
    initial = runtime.read_room_temperature(ref)
    episode = runtime.runtime_episode_ref(initial)
    assert runtime.runtime_episode_ref_is_current(episode)
    with pytest.raises(RuntimeError, match="stability contract"):
        runtime.step_batch()
    assert not runtime.batch_failure_status().healthy
    assert not runtime.runtime_episode_ref_is_current(episode)
    with pytest.raises(ValueError):
        runtime.runtime_result_ref(initial)
    runtime.reset_batch()
    _, descriptor = _ordinary_room_descriptor()
    ref = _episode_room(runtime, _ordinary_room_setup(descriptor))
    fresh = runtime.read_room_temperature(ref)
    fresh_episode = runtime.runtime_episode_ref(fresh)
    assert fresh_episode != episode
    assert not runtime.runtime_episode_ref_is_current(episode)
    assert runtime.runtime_episode_ref_is_current(fresh_episode)
    runtime.step_batch()
    result = runtime.runtime_result_ref(runtime.read_room_temperature(ref))
    assert result.request.episode == fresh_episode and result.request.request_sequence == 1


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
    from python.simulation.composition import profile
    from python.simulation.composition import plan as closed
    from tools.maintenance.runtime_resolved_plan_contract import _default_inputs
    from python.simulation.composition import manifest as composition

    request, lock, _, backend, requested, _ = _default_inputs()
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


def test_reference_native_owner_snapshot_qualifies_actual_profile_pipeline() -> None:
    closed_bytes = PLAN_PATH.read_text(encoding="utf-8")
    # A zero-world native batch supplies detached owner catalog DTOs. A separate
    # facade executes the same pinned profile and exports its realized order;
    # this compares same-profile instances, not one shared-world scheduler.
    owner = ef_py.WorldBatchRuntime(0, closed_bytes)
    snapshots = {item.node_id: item for item in owner.maintained_stage_node_manifests()}
    assert len(snapshots) == 9
    assert sum(key.startswith("reference.") for key in snapshots) == 6
    defaults = {item.node_id: item for item in ef_py.WorldBatchRuntime(0).maintained_stage_node_manifests()}
    assert len(defaults) == 3 and not any(key.startswith("reference.") for key in defaults)
    runtime = ef_py.RuntimeFacade(2, closed_bytes)
    setup = _setup()
    requests = list(setup.typed_platform_spawn_requests)
    for graph in (room_temperature_graph(), heated_room_graph()):
        request = _request(0, 2.0)
        authored = MechanismBindingReference.from_graph("python." + graph.graph_id, graph)
        descriptor = ef_py.MechanismBindingDescriptor()
        for key, value in authored.as_dict().items():
            setattr(descriptor, key, value)
        request.request_id = authored.binding_id
        plan = request.resolved_spawn_plan
        plan.mechanism_bindings = [descriptor]
        request.resolved_spawn_plan = plan
        requests.append(request)
    setup.typed_platform_spawn_requests = requests
    result = runtime.apply_world_setup(setup)
    assert len(result.typed_platform_spawn_results) == 5
    assert all(item.materialized for item in result.typed_platform_spawn_results)
    runtime.step_batch()
    evidence = runtime.export_composition_evidence()
    assert evidence.available
    assert evidence.evidence.requested_profile_id == "builtin.mechanism_reference.v1"
    topology = json.loads(evidence.cpu_scheduler_topology_json[0])
    order = tuple(topology["active_pipeline_order"])
    expected_systems = set(ROOM_NATIVE_STAGE_BINDINGS.values()) | set(DRAG_NATIVE_STAGE_BINDINGS.values())
    assert {name.removeprefix("::") for name in order if name.startswith("::EFReference")} == expected_systems
    for graph in (room_temperature_graph(), linear_drag_graph(), heated_room_graph()):
        projection = project_reference_physics_qualification(graph, snapshots, pipeline_order=order)
        assert projection.qualification_only and not projection.executable
        assert len(projection.node_contracts) == 4
        assert all("native_system" not in node.owner_contract for node in projection.node_contracts)
        with pytest.raises(MechanismGraphError, match="native_stage_manifest_missing"):
            project_reference_physics_qualification(graph, defaults, pipeline_order=order)
        with pytest.raises(MechanismGraphError, match="realized_order_mismatch"):
            project_reference_physics_qualification(graph, snapshots, pipeline_order=tuple(reversed(order)))
    graph = room_temperature_graph()
    projected = project_reference_physics_qualification(graph, snapshots)
    snapshots["reference.sample_environment.v1"].read_snapshot_policy = "pre_window"
    with pytest.raises(MechanismGraphError, match="native_stage_manifest_stale"):
        project_reference_physics_qualification(
            graph, snapshots, expected_manifest_registry_digest=projected.manifest_registry_digest
        )
    fresh = {item.node_id: item for item in owner.maintained_stage_node_manifests()}
    assert fresh["reference.sample_environment.v1"].read_snapshot_policy == "committed"
    assert project_reference_physics_qualification(graph, fresh).identity_digest == projected.identity_digest
