from __future__ import annotations

import hashlib
import json
import gc
import os
import statistics
import tracemalloc
from dataclasses import fields, replace
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import pytest

from python.content.capability_bundles import SpawnPlacement
import python.content.platform_blueprint as blueprint_owner
from python.content.capability_bundles.schema import (
    PLATFORM_CAPABILITY_KEY_VOCABULARY,
    PlatformCapabilityKeyVocabulary,
    PlatformCapabilityKeyVocabularyEntry,
)
from python.content.platform_blueprint import (
    HardpointContract,
    LoadoutSelection,
    LegacyUnitProjection,
    NativePlatformDefinition,
    ModuleRecord,
    ModuleSelection,
    PlatformAssemblyError,
    PlatformBlueprint,
    bind_native_platform_definition,
    lower_to_legacy_unit_definition,
    resolve_platform_assembly,
)
from python.content.platform_blueprint_adapter import (
    to_expanded_typed_platform_request,
    validate_factory_resolved_capability_plan,
)
from echelon_forge_sdk.composition.values import thaw_json_value
from python.mechanisms.ports import MechanismBindingReference, MechanismSpec, PortSpec, compile_mechanism_graph


def _fixture():
    modules = {
        "engine": ModuleRecord(
            "fixture.engine",
            "engine",
            frozenset({"mobility"}),
            evidence_refs=("fixture:engine",),
            content_digest="engine-digest",
            native_ref="FixtureEngine",
        ),
        "sensor": ModuleRecord(
            "fixture.sensor",
            "sensor",
            frozenset({"sensing"}),
            evidence_refs=("fixture:sensor",),
            content_digest="sensor-digest",
            native_ref="FixtureSensor",
        ),
    }
    blueprint = PlatformBlueprint(
        "fixture.air",
        "1",
        "aircraft",
        slots=(("propulsion", "engine"), ("primary_sensor", "sensor")),
        required_capabilities=frozenset({"mobility", "sensing"}),
    )
    plan = resolve_platform_assembly(
        assembly_id="fixture.assembly.v1",
        blueprint=blueprint,
        selections=(
            ModuleSelection("propulsion", "engine"),
            ModuleSelection("primary_sensor", "sensor"),
        ),
        modules=modules,
    )
    return blueprint, modules, plan


def _projection(plan, **changes):
    definition = {
        "name": "FixturePlatform",
        "type": "aircraft",
        "propulsion": "FixtureEngine",
        "primary_sensor": "FixtureSensor",
        "max_speed_mps": 300.0,
    }
    definition.update(changes)
    return LegacyUnitProjection(
        plan.blueprint_ref,
        definition,
        slot_paths=(("propulsion", "propulsion"), ("primary_sensor", "primary_sensor")),
        override_paths=(("max_speed_mps", "max_speed_mps"),),
    )


def _expand(blueprint, modules, plan, *, projection=None, source_type_name="FixturePlatform"):
    return to_expanded_typed_platform_request(
        plan=plan,
        blueprint=blueprint,
        modules=modules,
        projection=projection or _projection(plan),
        source_type_name=source_type_name,
        request_id="fixture:request",
        placement=SpawnPlacement(entity_name="Fixture"),
    )


def test_entity_mechanism_bindings_reach_native_dto_but_fail_closed_without_execution_admission() -> None:
    from python.runtime_bootstrap import ensure_repo_imports

    ensure_repo_imports()
    import ef_py
    blueprint, modules, base_plan = _fixture()
    graph = compile_mechanism_graph(
        "fixture.shared.aero",
        {
            "aero": MechanismSpec(
                "fixture.aerodynamics", "1",
                outputs=(PortSpec("forces", "ForceMoment.v1", "newton", "body"),),
                parameters={"drag_coefficient": 0.02},
            )
        },
        (),
    )
    binding = MechanismBindingReference.from_graph(
        "fixture.entity.aero", graph, {"aero": {"drag_coefficient": 0.024}}
    )
    plan = resolve_platform_assembly(
        assembly_id=base_plan.assembly_id,
        blueprint=blueprint,
        selections=(ModuleSelection("propulsion", "engine"), ModuleSelection("primary_sensor", "sensor")),
        modules=modules,
        mechanism_bindings=(binding,),
    )
    expanded = to_expanded_typed_platform_request(
        plan=plan,
        blueprint=blueprint,
        modules=modules,
        projection=_projection(plan),
        source_type_name="FixturePlatform",
        request_id="fixture:mechanism-bound",
        placement=SpawnPlacement(entity_name="MechanismBound"),
    )
    assert expanded.resolved_spawn_plan.mechanism_bindings == (binding.as_dict(),)
    assert any(
        item == f"platform.mechanism_binding:{binding.binding_id}:{binding.identity_digest}"
        for item in expanded.resolved_spawn_plan.evidence_refs
    )

    from python.content.capability_bundles.bindings_adapter import to_typed_platform_spawn_request
    request = to_typed_platform_spawn_request(ef_py, expanded)
    descriptor = request.resolved_spawn_plan.mechanism_bindings[0]
    assert descriptor.binding_id == binding.binding_id
    assert descriptor.graph_identity_digest == graph.identity_digest
    result = ef_py.validate_typed_platform_spawn_request(request)
    assert not bool(result.valid)
    assert bool(result.fail_closed)
    assert result.rejection_reason == "typed_platform_spawn_resolved_plan_invalid"
    assert any("mechanism execution" in error for error in result.errors)


def test_native_typed_projection_is_deterministic_and_evidence_bound() -> None:
    blueprint, modules, plan = _fixture()
    expanded = _expand(blueprint, modules, plan)

    # Exact pre-P2 fixture identities, not just consistency within this version.
    assert plan.identity_digest == "723d8918700f648cf238a0f88b2ea622dd12a009731f8ec0aad6773f44c0f493"
    assert expanded.capability_bundle.bundle_id == (
        "platform.bundle.5e47457166198af18eee8abd365a25bb1b6f3d3675d95fd8f6ca86178eec651f"
    )
    assert expanded.resolved_spawn_plan.plan_id == (
        "platform.spawn.5e47457166198af18eee8abd365a25bb1b6f3d3675d95fd8f6ca86178eec651f"
    )
    assert expanded.capability_bundle.bundle_id != f"platform.bundle.{plan.identity_digest}"
    assert [cap.family for cap in expanded.capability_bundle.capabilities] == [
        "sensing",
        "mobility",
    ]
    assert all(
        f"platform.identity:{plan.identity_digest}" in cap.evidence_refs
        for cap in expanded.capability_bundle.capabilities
    )
    assert not expanded.type_name_projection_preserved
    assert not expanded.resolved_spawn_plan.type_name_projection_preserved
    assert expanded == _expand(blueprint, dict(reversed(list(modules.items()))), plan)
    changed = _expand(blueprint, modules, plan, projection=_projection(plan, max_speed_mps=350.0))
    assert changed.resolved_spawn_plan.plan_id != expanded.resolved_spawn_plan.plan_id


def test_native_typed_projection_rejects_slot_cardinality_before_publication() -> None:
    blueprint, modules, plan = _fixture()
    broken = replace(plan, modules=plan.modules[:1])

    with pytest.raises(PlatformAssemblyError, match="native_slot_cardinality_mismatch"):
        _expand(blueprint, modules, broken)


def test_native_typed_projection_rejects_changed_module_digest_before_publication() -> None:
    blueprint, modules, plan = _fixture()
    changed = dict(modules)
    changed["engine"] = replace(changed["engine"], content_digest="changed-digest")

    with pytest.raises(PlatformAssemblyError, match="native_plan_identity_mismatch"):
        _expand(blueprint, changed, plan)


def test_native_typed_projection_rejects_unmaintained_capability_family() -> None:
    modules = {
        "engine": ModuleRecord(
            "fixture.engine",
            "engine",
            frozenset({"unmaintained"}),
            evidence_refs=("fixture:engine",),
            content_digest="engine-digest",
            native_ref="FixtureEngine",
        )
    }
    blueprint = PlatformBlueprint(
        "fixture.air",
        "1",
        "aircraft",
        slots=(("propulsion", "engine"),),
        required_capabilities=frozenset({"unmaintained"}),
    )
    plan = resolve_platform_assembly(
        assembly_id="fixture.assembly.v1",
        blueprint=blueprint,
        selections=(ModuleSelection("propulsion", "engine"),),
        modules=modules,
    )

    with pytest.raises(PlatformAssemblyError, match="native_capability_key_unknown"):
        _expand(blueprint, modules, plan)


def test_native_typed_projection_binds_capability_key_vocabulary_identity() -> None:
    blueprint, modules, plan = _fixture()
    expanded = _expand(blueprint, modules, plan)
    vocabulary_ref = (
        f"platform.capability_vocabulary:{PLATFORM_CAPABILITY_KEY_VOCABULARY.vocabulary_id}@"
        f"{PLATFORM_CAPABILITY_KEY_VOCABULARY.version}:"
        f"{PLATFORM_CAPABILITY_KEY_VOCABULARY.identity_digest}"
    )
    assert vocabulary_ref in expanded.resolved_spawn_plan.evidence_refs

    changed_vocabulary = PlatformCapabilityKeyVocabulary(
        vocabulary_id=PLATFORM_CAPABILITY_KEY_VOCABULARY.vocabulary_id,
        version=PLATFORM_CAPABILITY_KEY_VOCABULARY.version,
        entries=tuple(
            PlatformCapabilityKeyVocabularyEntry(
                entry.key,
                entry.native_family,
                "reviewed.runtime.capability_family_vocabulary",
            )
            for entry in PLATFORM_CAPABILITY_KEY_VOCABULARY.entries
        ),
    )
    changed = _expand(
        blueprint,
        modules,
        plan,
    )
    changed_with_vocabulary = to_expanded_typed_platform_request(
        plan=plan,
        blueprint=blueprint,
        modules=modules,
        projection=_projection(plan),
        source_type_name="FixturePlatform",
        request_id="fixture:request",
        placement=SpawnPlacement(entity_name="Fixture"),
        capability_vocabulary=changed_vocabulary,
    )
    assert changed_with_vocabulary != changed
    assert changed_with_vocabulary.resolved_spawn_plan.plan_id != expanded.resolved_spawn_plan.plan_id


def test_native_typed_projection_rejects_capability_key_mapping_drift_against_factory() -> None:
    blueprint, modules, plan = _fixture()
    changed_entries = tuple(
        PlatformCapabilityKeyVocabularyEntry(
            entry.key,
            "sensing" if entry.key == "mobility" else entry.native_family,
            entry.owner_ref,
        )
        for entry in PLATFORM_CAPABILITY_KEY_VOCABULARY.entries
    )
    changed_vocabulary = PlatformCapabilityKeyVocabulary(
        vocabulary_id="fixture.capability.keys",
        version="2",
        entries=changed_entries,
    )
    expanded = to_expanded_typed_platform_request(
        plan=plan,
        blueprint=blueprint,
        modules=modules,
        projection=_projection(plan),
        source_type_name="FixturePlatform",
        request_id="fixture:request",
        placement=SpawnPlacement(entity_name="Fixture"),
        capability_vocabulary=changed_vocabulary,
    )
    factory_plan = {
        "source_type_name": expanded.source_type_name,
        "admitted": True,
        "resolved_capabilities": [
            {
                "family": "mobility",
                "capability_type": cap.capability_type,
                "implementation_ref": cap.implementation_ref,
                "required": cap.required,
                "supported": cap.supported,
            }
            if cap.capability_id.endswith(":propulsion:mobility")
            else {
                "family": cap.family,
                "capability_type": cap.capability_type,
                "implementation_ref": cap.implementation_ref,
                "required": cap.required,
                "supported": cap.supported,
            }
            for cap in expanded.resolved_spawn_plan.resolved_capabilities
        ],
    }
    with pytest.raises(PlatformAssemblyError, match="capability_semantics_mismatch"):
        validate_factory_resolved_capability_plan(expanded.resolved_spawn_plan, factory_plan)


def test_native_typed_projection_rejects_parameter_overrides_until_definition_is_lowered() -> None:
    blueprint, modules, _ = _fixture()
    blueprint = replace(blueprint, override_types=(("max_speed_mps", "float"),))
    plan = resolve_platform_assembly(
        assembly_id="fixture.assembly.override",
        blueprint=blueprint,
        selections=(
            ModuleSelection("propulsion", "engine"),
            ModuleSelection("primary_sensor", "sensor"),
        ),
        modules=modules,
        parameter_overrides={"max_speed_mps": 321.0},
    )

    with pytest.raises(PlatformAssemblyError, match="native_definition_projection_mismatch"):
        _expand(blueprint, modules, plan)
    # Typed setup can reference the override only once that exact definition is
    # represented by the snapshot loaded through the existing native loader.
    expanded = _expand(blueprint, modules, plan, projection=_projection(plan, max_speed_mps=321.0))
    assert "FixturePlatform#" in expanded.resolved_spawn_plan.resolved_platform_definition_ref


def test_native_typed_projection_revalidates_plan_identity_and_source_binding() -> None:
    blueprint, modules, plan = _fixture()

    with pytest.raises(PlatformAssemblyError, match="native_plan_identity_mismatch"):
        _expand(blueprint, modules, replace(plan, identity_digest="0" * 64))

    projection = LegacyUnitProjection(
        plan.blueprint_ref,
        {"name": "OtherFixturePlatform", "type": "aircraft", "propulsion": "FixtureEngine", "primary_sensor": "FixtureSensor"},
        slot_paths=(("propulsion", "propulsion"), ("primary_sensor", "primary_sensor")),
    )
    with pytest.raises(PlatformAssemblyError, match="native_source_definition_name_mismatch"):
        to_expanded_typed_platform_request(
            plan=plan,
            blueprint=blueprint,
            modules=modules,
            projection=projection,
            source_type_name="FixturePlatform",
            request_id="fixture:request",
            placement=SpawnPlacement(entity_name="Fixture"),
        )


def test_typed_plan_can_be_compared_with_factory_resolved_capability_identity() -> None:
    blueprint, modules, plan = _fixture()
    expanded = _expand(blueprint, modules, plan)
    factory_plan = {
        "source_type_name": expanded.source_type_name,
        "admitted": True,
        "resolved_platform_definition_ref": expanded.resolved_spawn_plan.resolved_platform_definition_ref,
        "resolved_capabilities": [
            {
                "capability_id": cap.capability_id,
                "family": cap.family,
                "capability_type": cap.capability_type,
                "implementation_ref": cap.implementation_ref,
                "required": cap.required,
                "supported": cap.supported,
            }
            for cap in expanded.resolved_spawn_plan.resolved_capabilities
        ],
    }
    validate_factory_resolved_capability_plan(expanded.resolved_spawn_plan, factory_plan)
    factory_plan["resolved_capabilities"][0]["family"] = "survivability"
    with pytest.raises(PlatformAssemblyError, match="capability_semantics_mismatch"):
        validate_factory_resolved_capability_plan(expanded.resolved_spawn_plan, factory_plan)

    factory_plan["resolved_capabilities"][0]["family"] = expanded.resolved_spawn_plan.resolved_capabilities[0].family
    factory_plan["resolved_capabilities"][0]["implementation_ref"] = "other.native.owner"
    with pytest.raises(PlatformAssemblyError, match="capability_semantics_mismatch"):
        validate_factory_resolved_capability_plan(expanded.resolved_spawn_plan, factory_plan)

    factory_plan["resolved_capabilities"][0]["implementation_ref"] = expanded.resolved_spawn_plan.resolved_capabilities[0].implementation_ref
    factory_plan["admitted"] = False
    with pytest.raises(PlatformAssemblyError, match="factory_plan_not_admitted"):
        validate_factory_resolved_capability_plan(expanded.resolved_spawn_plan, factory_plan)


@pytest.mark.parametrize("changes,reason", [
    ({"schema_version": "unsupported"}, "schema_version_mismatch"),
    ({"platform_family": "ship"}, "platform_family_mismatch"),
    ({"parameter_overrides": (("max_speed_mps", 321.0),)}, "override_not_allowlisted"),
])
def test_native_typed_projection_revalidates_plan_contract(changes, reason) -> None:
    blueprint, modules, plan = _fixture()
    with pytest.raises(PlatformAssemblyError, match=reason):
        _expand(blueprint, modules, replace(plan, **changes))


def test_native_typed_projection_rejects_duplicate_slot_even_without_capabilities() -> None:
    blueprint, modules, plan = _fixture()
    # A module with no capability cannot evade the canonical slot check.
    modules["engine"] = replace(modules["engine"], capabilities=frozenset())
    blueprint = replace(blueprint, required_capabilities=frozenset({"sensing"}))
    plan = resolve_platform_assembly(
        assembly_id=plan.assembly_id,
        blueprint=blueprint,
        modules=modules,
        selections=(ModuleSelection("propulsion", "engine"), ModuleSelection("primary_sensor", "sensor")),
    )
    with pytest.raises(PlatformAssemblyError, match="duplicate_slot"):
        _expand(blueprint, modules, replace(plan, modules=plan.modules + (("propulsion", "fixture.engine@1"),)))


def test_native_typed_projection_rejects_module_selection_not_loaded_in_snapshot() -> None:
    blueprint, modules, _ = _fixture()
    modules["engine"] = replace(modules["engine"], native_ref="OtherFixtureEngine")
    plan = resolve_platform_assembly(
        assembly_id="changed.engine",
        blueprint=blueprint,
        modules=modules,
        selections=(ModuleSelection("propulsion", "engine"), ModuleSelection("primary_sensor", "sensor")),
    )
    with pytest.raises(PlatformAssemblyError, match="native_definition_projection_mismatch"):
        _expand(blueprint, modules, plan)


def test_native_typed_projection_rejects_multi_store_but_keeps_legacy_import() -> None:
    blueprint, modules, _ = _fixture()
    weapon = ModuleRecord(
        "fixture.weapon",
        "weapon",
        frozenset({"launching"}),
        mount_classes=frozenset({"station"}),
        mass_kg=80.0,
        power_draw_kw=0.0,
        evidence_refs=("fixture:weapon",),
        content_digest="weapon-digest",
        native_ref="FixtureWeapon",
    )
    modules = {**modules, "weapon": weapon}
    blueprint = replace(
        blueprint,
        hardpoints=(
            HardpointContract(
                "station_1", "station", capacity_kg=200.0, allowed_kinds=frozenset({"weapon"})
            ),
        ),
    )
    plan = resolve_platform_assembly(
        assembly_id="fixture.loadout.v1",
        blueprint=blueprint,
        selections=(ModuleSelection("propulsion", "engine"), ModuleSelection("primary_sensor", "sensor")),
        modules=modules,
        loadout=(LoadoutSelection("station_1", "weapon", 2),),
    )
    projection = _projection(plan, default_loadout={"1": ["FixtureWeapon", "FixtureWeapon"]})
    projection = replace(
        projection,
        loadout_paths=(("station_1", "default_loadout.1"),),
    )
    with pytest.raises(PlatformAssemblyError, match="native_loadout_quantity_unsupported"):
        _expand(blueprint, modules, plan, projection=projection)
    lowered_multi = lower_to_legacy_unit_definition(plan, projection, modules=modules)
    assert lowered_multi["default_loadout"]["1"] == ["FixtureWeapon", "FixtureWeapon"]

    single_plan = resolve_platform_assembly(
        assembly_id="fixture.loadout.single-store.v1",
        blueprint=blueprint,
        selections=(ModuleSelection("propulsion", "engine"), ModuleSelection("primary_sensor", "sensor")),
        modules=modules,
        loadout=(LoadoutSelection("station_1", "weapon", 1),),
    )
    single_projection = _projection(single_plan, default_loadout={"1": "FixtureWeapon"})
    single_projection = replace(
        single_projection,
        loadout_paths=(("station_1", "default_loadout.1"),),
    )
    expanded = _expand(blueprint, modules, single_plan, projection=single_projection)
    lowered_single = lower_to_legacy_unit_definition(
        single_plan, single_projection, modules=modules
    )
    assert lowered_single["default_loadout"]["1"] == "FixtureWeapon"
    launching = [
        capability
        for capability in expanded.capability_bundle.capabilities
        if capability.family == "launching"
    ]
    assert len(launching) == 1
    assert "platform.hardpoint:station_1" in launching[0].evidence_refs
    assert "platform.loadout_quantity:station_1:1" in launching[0].evidence_refs


@pytest.mark.parametrize("owner_change", [
    "plan", "physical", "evidence", "capabilities", "blueprint", "hardpoint", "duplicate_override",
])
def test_canonical_plan_rejects_stale_owner_records(owner_change) -> None:
    blueprint, modules, plan = _fixture()
    if owner_change == "plan":
        object.__setattr__(plan, "assembly_id", "mutated-in-place")
    elif owner_change == "duplicate_override":
        blueprint = replace(blueprint, override_types=(("max_speed_mps", "float"),))
        plan = resolve_platform_assembly(
            assembly_id=plan.assembly_id, blueprint=blueprint, modules=modules,
            selections=(ModuleSelection("propulsion", "engine"), ModuleSelection("primary_sensor", "sensor")),
            parameter_overrides={"max_speed_mps": 300.0},
        )
        _expand(blueprint, modules, plan)
        original_document = plan.as_dict()
        object.__setattr__(plan, "parameter_overrides", (("max_speed_mps", 100.0), ("max_speed_mps", 300.0)))
        assert plan.as_dict() == original_document
    elif owner_change == "blueprint":
        blueprint = replace(blueprint, mass_limit_kg=1.0)
    elif owner_change == "hardpoint":
        blueprint = replace(blueprint, hardpoints=(HardpointContract("new", "rail"),))
    else:
        changes = {
            "physical": {"mass_kg": 1.0},
            "evidence": {"evidence_refs": ("changed:owner",)},
            # The aggregate capabilities are unchanged: sensing already exists.
            "capabilities": {"capabilities": frozenset({"mobility", "sensing"})},
        }
        modules["engine"] = replace(modules["engine"], **changes[owner_change])
    with pytest.raises(PlatformAssemblyError, match="native_plan_identity_mismatch"):
        _expand(blueprint, modules, plan)


def test_external_plan_keeps_full_validation_and_versioned_public_identity() -> None:
    blueprint, modules, plan = _fixture()
    document = json.loads(json.dumps(plan.as_dict()))
    assert document["schema_version"] == blueprint_owner.SCHEMA_VERSION
    assert not any(key.startswith("_") for key in document)
    # Reconstruct only public constructor fields, as an external adapter would.
    imported = type(plan)(**{item.name: getattr(plan, item.name) for item in fields(plan) if item.init})
    with patch.object(blueprint_owner, "resolve_platform_assembly", wraps=resolve_platform_assembly) as resolve:
        assert _expand(blueprint, modules, imported) == _expand(blueprint, modules, plan)
        assert resolve.call_count == 1
    with pytest.raises(PlatformAssemblyError, match="required_capability_missing"):
        _expand(replace(blueprint, required_capabilities=frozenset({"launching"})), modules, imported)


@pytest.mark.parametrize("field,value", [
    ("identity_digest", "0" * 64),
    ("capabilities", ("mobility",)),
    ("module_physical_parameters", ()),
    ("module_digests", ()),
    ("native_module_refs", ()),
    ("loadout_physical_parameters", (("ghost", 1.0, 0.0, (), 1),)),
])
def test_canonical_plan_detects_in_place_mutation(field, value) -> None:
    blueprint, modules, plan = _fixture()
    object.__setattr__(plan, field, value)
    with pytest.raises(PlatformAssemblyError):
        _expand(blueprint, modules, plan)


_DATABASE = Path(__file__).resolve().parents[2] / "examples/config/database"
_PARITY_UNITS = [
    "aircraft/units/f16c_block50.json",
    "ground/units/ground_infantry_soldier_mvp.json",
    "ships/units/ddg51_flight_i_uss_arleigh_burke.json",
]


def _database_assembly(relative_path):
    """Explicit qualification mapping reviewed against DefaultUnitFactory.

    Owner references live in ignored metadata: native fields, physical values
    and station loadouts remain the exact authored content. They are not a
    second capability resolver; the integration test compares the actual owner.
    """
    original = json.loads((_DATABASE / relative_path).read_text(encoding="utf-8"))
    if original["type"] == "Aircraft":
        capabilities = {
            "sensor_ref": "sensing",
            "airframe": "mobility", "landing_gear": "mobility",
            "default_loadout": "launching", "data_link": "communication",
            "health_and_damage_model": "survivability",
            "aircraft_vulnerability_synthetic_profile": "survivability",
        }
    elif original["type"] == "Ship":
        capabilities = {
            "ship_platform_mobility": "mobility",
            "ship_platform_survivability": "survivability",
            "sensor_ref": "sensing", "sensor_refs": "sensing",
            "naval_stores": "survivability", "naval_weapon_system": "launching",
            "command_link": "command", "data_link": "communication",
            "naval_platform_doctrine": "doctrine",
            "health_and_damage_model": "survivability",
        }
    else:
        capabilities = {
            "ground_mobility_flat_deferred": "mobility", "land_tactics": "doctrine",
            "command_link": "command", "health_and_damage_model": "survivability",
        }
    token = original["name"].lower().replace("-", "_")
    native_owner = f"platform.definition.{token}"
    content_digest = hashlib.sha256(json.dumps(original, sort_keys=True).encode()).hexdigest()
    modules = {
        key: ModuleRecord(
            f"qualification.{token}.{key}", key, frozenset({family}),
            evidence_refs=(f"legacy-content:{relative_path}:{key}",),
            content_digest=content_digest, native_ref=native_owner,
        )
        for key, family in capabilities.items()
    }
    definition = {**original, "_qualification_native_owners": dict.fromkeys(capabilities, native_owner)}
    hardpoints, loadout, loadout_paths = [], [], []
    for station, weapon in original.get("default_loadout", {}).items():
        assert isinstance(weapon, str), "this bounded fixture requires single-store stations"
        # Physical validation remains owned by the native database/factory here;
        # the blueprint carries no invented store mass or power measurement.
        hardpoints.append(HardpointContract(station, "qualified_station"))
        key = f"station_{station}"
        modules[key] = ModuleRecord(
            f"qualification.{token}.{key}", "store", evidence_refs=(f"legacy-content:{weapon}",),
            content_digest=content_digest, native_ref=weapon,
            mount_classes=frozenset({"qualified_station"}),
        )
        loadout.append(LoadoutSelection(station, key))
        loadout_paths.append((station, f"default_loadout.{station}"))
    blueprint = PlatformBlueprint(
        f"qualification.{token}", "1", original["type"],
        slots=tuple((key, key) for key in capabilities),
        required_capabilities=frozenset(capabilities.values()), hardpoints=tuple(hardpoints),
    )
    plan = resolve_platform_assembly(
        assembly_id=f"qualification.{token}.assembly.v1", blueprint=blueprint, modules=modules,
        selections=tuple(ModuleSelection(key, key) for key in capabilities), loadout=tuple(loadout),
    )
    projection = LegacyUnitProjection(
        plan.blueprint_ref, definition,
        slot_paths=tuple((key, f"_qualification_native_owners.{key}") for key in capabilities),
        loadout_paths=tuple(loadout_paths),
    )
    return original, blueprint, modules, plan, projection


def _database_expand(blueprint, modules, plan, source, *, factory_plan=None):
    source_argument = {"native_definition": source} if isinstance(source, NativePlatformDefinition) else {"projection": source}
    return to_expanded_typed_platform_request(
        plan=plan, blueprint=blueprint, modules=modules, **source_argument,
        source_type_name=source.definition["name"], request_id="qualification:parity",
        placement=SpawnPlacement(
            entity_name="ParityUnit", x=100000.0, y=100000.0,
            z=1200.0 if blueprint.platform_family == "Aircraft" else 0.0,
            vy=180.0 if blueprint.platform_family == "Aircraft" else 0.0,
        ), factory_plan=factory_plan,
    )


@pytest.mark.parametrize("relative_path", _PARITY_UNITS)
def test_database_canonical_bridge_retires_repeated_resolution_and_projection(relative_path) -> None:
    original, blueprint, modules, plan, projection = _database_assembly(relative_path)
    lowered = lower_to_legacy_unit_definition(plan, projection, modules=modules)
    assert {key: value for key, value in lowered.items() if key != "_qualification_native_owners"} == original
    # Full validation of an unsealed copy is the compatibility reference.
    reference = _database_expand(blueprint, modules, replace(plan), projection)
    binding = bind_native_platform_definition(plan=plan, blueprint=blueprint, modules=modules, projection=projection)
    with (
        patch.object(blueprint_owner, "resolve_platform_assembly", side_effect=AssertionError("second resolution")),
        patch.object(blueprint_owner, "lower_to_legacy_unit_definition", side_effect=AssertionError("second projection")),
        patch.object(blueprint_owner, "thaw_json_value", side_effect=AssertionError("snapshot roundtrip")),
        patch.object(blueprint_owner, "_project_legacy_unit_definition", side_effect=AssertionError("legacy field coupling")),
    ):
        assert _database_expand(blueprint, modules, plan, binding) == reference
        assert _database_expand(blueprint, modules, plan, binding) == reference
    definition_digest = hashlib.sha256(json.dumps(
        lowered, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
    ).encode()).hexdigest()
    assert reference.resolved_spawn_plan.resolved_platform_definition_ref.endswith(f"#{definition_digest}")


@pytest.mark.parametrize("relative_path", _PARITY_UNITS)
def test_database_blueprint_native_factory_state_and_loadout_parity(relative_path, tmp_path, monkeypatch) -> None:
    from python.runtime_bootstrap import ensure_repo_imports

    ensure_repo_imports()
    import ef_py
    from python.content.capability_bundles.bindings_adapter import to_typed_platform_spawn_request

    original, blueprint, modules, plan, projection = _database_assembly(relative_path)
    lowered = lower_to_legacy_unit_definition(plan, projection, modules=modules)
    binding = bind_native_platform_definition(plan=plan, blueprint=blueprint, modules=modules, projection=projection)
    path = tmp_path / "resolved-unit.json"
    assert thaw_json_value(binding.definition) == lowered
    assert lowered.get("default_loadout", {}) == original.get("default_loadout", {})
    path.write_text(json.dumps({"units": [lowered]}), encoding="utf-8")
    canonical_path = tmp_path / "bound-unit.json"
    canonical_path.write_text(json.dumps({"units": [thaw_json_value(binding.definition)]}), encoding="utf-8")
    runtime = ef_py.WorldBatchRuntime(1)
    assert runtime.load_database(str(_DATABASE))
    factory_plan = runtime.resolve_factory_platform_spawn_plan(0, original["name"])
    assert factory_plan.admitted
    reference = _database_expand(blueprint, modules, replace(plan), projection, factory_plan=factory_plan)
    facades = [ef_py.RuntimeFacade(1) for _ in range(3)]
    assert all(facade.load_database(str(_DATABASE)) for facade in facades)
    assert facades[1].load_unit_definitions(str(path))
    assert facades[2].load_unit_definitions(str(canonical_path))
    def redundant(*args, **kwargs):
        pytest.fail("canonical bridge repeated resolution or legacy projection")
    monkeypatch.setattr(blueprint_owner, "resolve_platform_assembly", redundant)
    monkeypatch.setattr(blueprint_owner, "lower_to_legacy_unit_definition", redundant)
    monkeypatch.setattr(blueprint_owner, "_project_legacy_unit_definition", redundant)
    expanded = _database_expand(blueprint, modules, plan, binding, factory_plan=factory_plan)
    assert expanded == reference
    refs = []
    for index, facade in enumerate(facades):
        setup = ef_py.BatchWorldSetupRequest()
        setup.seeds, setup.time_steps = [123], [0.05]
        if index == 0:
            spawn = ef_py.WorldSpawnRequest()
            spawn.type_name, spawn.side = original["name"], ef_py.Side.Blue
            for key in ("entity_name", "x", "y", "z", "vy"):
                setattr(spawn, key, getattr(expanded.placement, key))
            setup.spawn_requests = [spawn]
            result = facade.apply_world_setup(setup)
            assert len(result.entity_ids) == 1
            entity_id = result.entity_ids[0]
        else:
            setup.typed_platform_spawn_requests = [to_typed_platform_spawn_request(ef_py, reference if index == 1 else expanded)]
            result = facade.apply_world_setup(setup).typed_platform_spawn_results[0]
            assert result.admitted and result.materialized and not result.fail_closed
            assert result.setup_surface == "maintained_typed_setup"
            entity_id = result.entity_id
        assert entity_id > 0
        ref = ef_py.WorldEntityRef()
        ref.entity_id = entity_id
        refs.append(ref)
    def snapshot(observation):
        return {name: repr(getattr(observation, name)) for name in dir(observation)
                if not name.startswith("_") and not callable(getattr(observation, name))}
    for step in range(5):
        # The native owner hashes the serialized ECS world and RNG, including
        # stores and component state beyond the public observation projection.
        facts = [snapshot(facade.native_snapshot_facts()) for facade in facades]
        assert facts[0] == facts[1] == facts[2]
        observations = [facade.get_agent_observations_batch([ref])[0] for facade, ref in zip(facades, refs)]
        instruments = [facade.get_instrument_states_batch([ref])[0] for facade, ref in zip(facades, refs)]
        assert snapshot(observations[0]) == snapshot(observations[1]) == snapshot(observations[2])
        assert snapshot(instruments[0]) == snapshot(instruments[1]) == snapshot(instruments[2])
        if original["type"] == "Ship":
            for field in ("ship_platform", "sensor_ref", "sensor_refs", "naval_stores", "naval_weapon_system"):
                assert lowered[field] == original[field]
            assert plan.loadout == ()  # Burke uses native naval mounts, not aircraft stations.
            assert len(lowered["naval_weapon_system"]["mounts"]) == 4
        if original["type"] == "Aircraft":
            assert lowered["default_loadout"] == original["default_loadout"]
            assert len(plan.loadout) == len(original["default_loadout"])
            assert observations[1].missiles_remaining == observations[0].missiles_remaining
        if step < 4:
            for facade in facades:
                facade.step_batch()


def test_canonical_bridge_preserves_lowered_digest_for_equal_value_int_float_override() -> None:
    original, blueprint, modules, _, _ = _database_assembly("aircraft/units/f16c_block50.json")
    assert original["flight_model"]["max_speed"] == 600.0
    definition = {
        **original,
        "_qualification_native_owners": {
            key: value[1].native_ref
            for key, value in zip(
                (slot for slot, _ in blueprint.slots),
                sorted((slot, modules[slot]) for slot, _ in blueprint.slots),
            )
        },
    }
    blueprint_with_override = replace(blueprint, override_types=(("max_speed", "int"),))
    plan = resolve_platform_assembly(
        assembly_id=f"qualification.{original['name']}.int_override.v1",
        blueprint=blueprint_with_override,
        selections=tuple(ModuleSelection(slot, slot) for slot, _ in blueprint_with_override.slots),
        modules=modules,
        parameter_overrides={"max_speed": 600},
        loadout=tuple(LoadoutSelection(hp.hardpoint_id, f"station_{hp.hardpoint_id}") for hp in blueprint_with_override.hardpoints),
    )
    projection = LegacyUnitProjection(
        plan.blueprint_ref,
        definition,
        slot_paths=tuple((slot, f"_qualification_native_owners.{slot}") for slot, _ in blueprint_with_override.slots),
        override_paths=(("max_speed", "flight_model.max_speed"),),
        loadout_paths=tuple((hp.hardpoint_id, f"default_loadout.{hp.hardpoint_id}") for hp in blueprint_with_override.hardpoints),
    )
    canonical = _database_expand(blueprint_with_override, modules, plan, projection)
    binding = bind_native_platform_definition(plan=plan, blueprint=blueprint_with_override, modules=modules, projection=projection)
    assert isinstance(binding.definition["flight_model"]["max_speed"], int)
    assert _database_expand(blueprint_with_override, modules, plan, binding) == canonical
    unsealed = _database_expand(blueprint_with_override, modules, replace(plan), projection)
    assert canonical == unsealed
    lowered = lower_to_legacy_unit_definition(plan, projection, modules=modules)
    expected_digest = hashlib.sha256(
        json.dumps(lowered, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()
    assert canonical.resolved_spawn_plan.resolved_platform_definition_ref.endswith(f"#{expected_digest}")


def test_canonical_bridge_accepts_reordered_blueprint_slots_and_hardpoints() -> None:
    _, blueprint, modules, plan, projection = _database_assembly("aircraft/units/f16c_block50.json")
    reordered = replace(
        blueprint,
        slots=tuple(reversed(blueprint.slots)),
        hardpoints=tuple(reversed(blueprint.hardpoints)),
    )
    canonical = _database_expand(reordered, modules, plan, projection)
    unsealed = _database_expand(reordered, modules, replace(plan), projection)
    assert canonical == unsealed


@pytest.mark.parametrize("change", [
    "unsealed_binding", "copied_binding", "snapshot", "new_plan", "mutated_plan",
    "blueprint", "module", "unsealed_plan", "unknown_module", "boolean_quantity",
])
def test_native_definition_binding_rejects_stale_or_unsealed_inputs(change) -> None:
    _, blueprint, modules, plan, projection = _database_assembly(_PARITY_UNITS[0])
    binding = bind_native_platform_definition(plan=plan, blueprint=blueprint, modules=modules, projection=projection)
    if change == "unsealed_binding":
        binding = NativePlatformDefinition(projection.definition)
    elif change == "copied_binding":
        binding = replace(binding)
    elif change == "snapshot":
        object.__setattr__(binding, "definition", {**binding.definition, "type": "Ground"})
    elif change == "new_plan":
        plan = resolve_platform_assembly(
            assembly_id="different.assembly", blueprint=blueprint, modules=modules,
            selections=tuple(ModuleSelection(slot, slot) for slot, _ in blueprint.slots),
            loadout=tuple(LoadoutSelection(hp, f"station_{hp}") for hp, _, _ in plan.loadout),
        )
    elif change == "mutated_plan":
        object.__setattr__(plan, "identity_digest", "0" * 64)
    elif change == "blueprint":
        blueprint = replace(blueprint, mass_limit_kg=1.0)
    elif change == "module":
        key = next(iter(modules))
        modules[key] = replace(modules[key], evidence_refs=("stale:owner",))
    elif change == "unsealed_plan":
        plan = replace(plan, module_physical_parameters=())
    elif change == "unknown_module":
        object.__setattr__(plan, "modules", ((plan.modules[0][0], "missing@1"),) + plan.modules[1:])
    else:
        hp, ref, _ = plan.loadout[0]
        object.__setattr__(plan, "loadout", ((hp, ref, True),) + plan.loadout[1:])
    with pytest.raises(PlatformAssemblyError):
        _database_expand(blueprint, modules, plan, binding)


def test_bound_definition_freezes_source_and_fully_checks_valid_unsealed_plan() -> None:
    blueprint, modules, plan = _fixture()
    projection = _projection(plan)
    binding = bind_native_platform_definition(plan=plan, blueprint=blueprint, modules=modules, projection=projection)
    # Retired converter paths cannot affect an already imported binding.
    object.__setattr__(projection, "slot_paths", ())
    with pytest.raises(TypeError):
        binding.definition["max_speed_mps"] = 400
    kwargs = dict(plan=plan, blueprint=blueprint, modules=modules, native_definition=binding,
                  source_type_name="FixturePlatform", request_id="bound", placement=SpawnPlacement())
    reference = to_expanded_typed_platform_request(**kwargs)
    with patch.object(blueprint_owner, "resolve_platform_assembly", wraps=resolve_platform_assembly) as resolve:
        assert to_expanded_typed_platform_request(**{**kwargs, "plan": replace(plan)}) == reference
        assert resolve.call_count == 1


def test_unsealed_plan_rejects_equal_value_different_json_physical_metadata() -> None:
    blueprint, modules, _ = _fixture()
    modules["engine"] = replace(modules["engine"], mass_kg=1.0)
    plan = resolve_platform_assembly(
        assembly_id="typed.physical", blueprint=blueprint, modules=modules,
        selections=(ModuleSelection("propulsion", "engine"), ModuleSelection("primary_sensor", "sensor")),
    )
    broken = replace(plan, module_physical_parameters=tuple(
        (slot, True if slot == "propulsion" else mass, power, mounts)
        for slot, mass, power, mounts in plan.module_physical_parameters
    ))
    with pytest.raises(PlatformAssemblyError, match="native_plan_identity_mismatch"):
        _expand(blueprint, modules, broken)


def _measure_blueprint_operation(operation, samples):
    """Latency without tracing; separate median single-operation Python memory.

    Keep the returned object alive when reading current/peak traced bytes.
    Native C++ heap, RSS, imports and process launch are outside tracemalloc.
    """
    for _ in range(3):
        operation()
    elapsed = []
    for _ in range(samples):
        start = perf_counter()
        result = operation()
        elapsed.append((perf_counter() - start) * 1000)
        del result
    memory = []
    for _ in range(5):
        gc.collect()
        tracemalloc.start()
        try:
            result = operation()
            memory.append(tracemalloc.get_traced_memory())
        finally:
            tracemalloc.stop()
        del result
    return {
        "median_ms": round(statistics.median(elapsed), 4),
        "retained_kib": round(statistics.median(current for current, _ in memory) / 1024, 2),
        "peak_kib": round(statistics.median(peak for _, peak in memory) / 1024, 2),
        "latency_samples": samples, "memory_samples": 5,
    }


@pytest.mark.skipif(os.environ.get("BLUEPRINT_BRIDGE_BENCHMARK") != "1", reason="opt-in real native benchmark")
@pytest.mark.parametrize("relative_path", _PARITY_UNITS)
def test_blueprint_bridge_latency_and_memory_benchmark(relative_path, tmp_path) -> None:
    """Reproduce the ADR measurements with -s and BLUEPRINT_BRIDGE_BENCHMARK=1."""
    from python.runtime_bootstrap import ensure_repo_imports

    ensure_repo_imports()
    import ef_py
    from python.content.capability_bundles.bindings_adapter import to_typed_platform_spawn_request

    def author(route):
        _, blueprint, modules, plan, projection = _database_assembly(relative_path)
        if route == "sealed":
            source = bind_native_platform_definition(plan=plan, blueprint=blueprint, modules=modules, projection=projection)
        else:
            plan, source = replace(plan), projection
        return blueprint, modules, plan, source

    def bridge(authored, route):
        blueprint, modules, plan, source = authored
        if route == "unsealed_full_legacy":
            # Executable pre-retirement reference: full lowering, thaw/equality,
            # full JSON digest and full unsealed resolver validation every spawn.
            lowered = lower_to_legacy_unit_definition(plan, source, modules=modules)
            assert lowered == thaw_json_value(source.definition)
            digest = blueprint_owner._json_digest(lowered)
        expanded = _database_expand(blueprint, modules, plan, source)
        if route == "unsealed_full_legacy":
            assert expanded.resolved_spawn_plan.resolved_platform_definition_ref.endswith(f"#{digest}")
        return to_typed_platform_spawn_request(ef_py, expanded)

    rows = []
    for route in ("unsealed_full_legacy", "sealed"):
        rows.append(dict(unit=relative_path, route=route, stage="startup_author_resolve_bind",
                         **_measure_blueprint_operation(lambda: author(route), 25)))
        authored = author(route)
        rows.append(dict(unit=relative_path, route=route, stage="bridge_to_native_DTO",
                         **_measure_blueprint_operation(lambda: bridge(authored, route), 100)))
        path = tmp_path / f"{route}.json"
        path.write_text(json.dumps({"units": [thaw_json_value(authored[3].definition)]}), encoding="utf-8")

        def world():
            facade = ef_py.RuntimeFacade(1)
            assert facade.load_database(str(_DATABASE))
            assert facade.load_unit_definitions(str(path))
            return facade

        rows.append(dict(unit=relative_path, route=route, stage="per_world_factory_load",
                         **_measure_blueprint_operation(world, 15)))
        facade = world()

        def spawn():
            native = bridge(authored, route)
            setup = ef_py.BatchWorldSetupRequest()
            setup.seeds, setup.time_steps = [123], [0.05]
            setup.typed_platform_spawn_requests = [native]
            result = facade.apply_world_setup(setup)
            outcome = result.typed_platform_spawn_results[0]
            assert outcome.admitted and outcome.materialized and not outcome.fail_closed
            return native, result

        rows.append(dict(unit=relative_path, route=route, stage="per_spawn_bridge_and_native_factory",
                         **_measure_blueprint_operation(spawn, 50)))
    print("BLUEPRINT_BRIDGE_BENCHMARK=" + json.dumps(rows, sort_keys=True))


_NAVAL_UNIT = "ships/units/ddg51_flight_i_uss_arleigh_burke.json"


def test_naval_blueprint_identity_and_authoring_measurement() -> None:
    original, blueprint, modules, plan, projection = _database_assembly(_NAVAL_UNIT)
    reordered_blueprint = replace(blueprint, slots=tuple(reversed(blueprint.slots)))
    reordered_modules = dict(reversed(tuple(modules.items())))
    reordered = resolve_platform_assembly(
        assembly_id=plan.assembly_id, blueprint=reordered_blueprint, modules=reordered_modules,
        selections=tuple(ModuleSelection(slot, slot) for slot, _ in reordered_blueprint.slots),
    )
    assert reordered.as_dict() == plan.as_dict()
    binding = bind_native_platform_definition(
        plan=plan, blueprint=blueprint, modules=modules, projection=projection,
    )
    reordered_binding = bind_native_platform_definition(
        plan=reordered, blueprint=reordered_blueprint, modules=reordered_modules, projection=projection,
    )
    assert _database_expand(blueprint, modules, plan, binding) == _database_expand(
        reordered_blueprint, reordered_modules, reordered, reordered_binding,
    )
    assembly = {
        "assembly_id": plan.assembly_id, "blueprint_ref": plan.blueprint_ref,
        "modules": [{"slot": slot, "module_ref": slot} for slot, _ in blueprint.slots],
    }
    compact = lambda value: len(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
    measurement = {
        "unit": original["name"], "legacy_definition_bytes": compact(original),
        "assembly_selection_bytes": compact(assembly), "module_selections": len(blueprint.slots),
        "overrides": len(plan.parameter_overrides),
        "naval_mounts_preserved": len(original["naval_weapon_system"]["mounts"]),
    }
    assert measurement["module_selections"] == 10
    assert measurement["overrides"] == 0
    print("NAVAL_AUTHORING_MEASUREMENT=" + json.dumps(measurement, sort_keys=True))


@pytest.mark.parametrize("case,reason", [
    ("unknown_ref", "module_unknown"),
    ("kind_mismatch", "module_kind_mismatch"),
    ("hardpoint_mass", "loadout_capacity_exceeded"),
    ("multi_store_mass", "loadout_capacity_exceeded"),
    ("multi_store_bridge", "native_loadout_quantity_unsupported"),
    ("missing_required", "required_capability_missing"),
    ("unsupported_required", "native_capability_key_unknown"),
])
def test_naval_blueprint_rejects_before_typed_publication(case, reason) -> None:
    _, blueprint, modules, plan, projection = _database_assembly(_NAVAL_UNIT)
    selections = [ModuleSelection(slot, slot) for slot, _ in blueprint.slots]
    loadout = ()
    first = selections[0].slot
    if case == "unknown_ref":
        selections[0] = ModuleSelection(first, "missing@1")
    elif case == "kind_mismatch":
        modules[first] = replace(modules[first], kind="wrong_kind")
    elif case == "missing_required":
        blueprint = replace(blueprint, required_capabilities=blueprint.required_capabilities | {"unsupported"})
    elif case == "unsupported_required":
        modules[first] = replace(modules[first], capabilities=modules[first].capabilities | {"unsupported"})
        blueprint = replace(blueprint, required_capabilities=blueprint.required_capabilities | {"unsupported"})
    else:
        # Boundary probe only: do not add fictional aircraft rails to authored Burke content.
        mass = 190.0 if case == "hardpoint_mass" else 105.0
        modules["probe"] = ModuleRecord(
            "qualification.naval.capacity_probe", "store",
            native_ref="R-77-1" if case == "hardpoint_mass" else "R-73",
            mass_kg=mass, mount_classes=frozenset({"probe_rail"}),
            content_digest="engineering-proxy-boundary-probe",
            evidence_refs=("qualification:synthetic-hardpoint-boundary",),
        )
        blueprint = replace(blueprint, hardpoints=(HardpointContract(
            "probe", "probe_rail", capacity_kg=300.0 if case == "multi_store_bridge" else 150.0,
            allowed_kinds=frozenset({"store"}),
        ),))
        loadout = (LoadoutSelection("probe", "probe", 1 if case == "hardpoint_mass" else 2),)
    with pytest.raises(PlatformAssemblyError, match=reason):
        rejected = resolve_platform_assembly(
            assembly_id=plan.assembly_id, blueprint=blueprint, modules=modules,
            selections=selections, loadout=loadout,
        )
        _database_expand(blueprint, modules, rejected, projection)
