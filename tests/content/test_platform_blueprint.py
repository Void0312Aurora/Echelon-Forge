from __future__ import annotations

import math
import hashlib
import json
from dataclasses import replace

import pytest

from python.content.platform_blueprint import (
    HardpointContract,
    LegacyUnitProjection,
    LEGACY_UNIT_PROJECTION_VERSION,
    LoadoutSelection,
    ModuleRecord,
    ModuleSelection,
    PlatformAssemblyError,
    PlatformBlueprint,
    bind_native_platform_definition,
    resolve_platform_assembly,
    lower_to_legacy_unit_definition,
    revalidate_resolved_platform_plan,
    validate_legacy_unit_projection,
)
from python.mechanisms.ports import MechanismBindingReference, MechanismSpec, PortSpec, compile_mechanism_graph


@pytest.fixture
def blueprint() -> PlatformBlueprint:
    return PlatformBlueprint(
        "builtin.air.f16c",
        "1",
        "aircraft",
        slots=(("propulsion", "engine"), ("primary_sensor", "sensor"), ("station_1", "weapon")),
        required_capabilities=frozenset({"mobility", "sensing", "launching"}),
        override_types=(("fuel_fraction", "float"),),
        mass_limit_kg=1200.0,
        power_budget_kw=20.0,
        slot_mount_requirements=(("primary_sensor", "nose"),),
    )


@pytest.fixture
def modules() -> dict[str, ModuleRecord]:
    return {
        "builtin.engine.f110": ModuleRecord(
            "builtin.engine.f110", "engine", frozenset({"mobility"}), evidence_refs=("e:engine",),
            mass_kg=700.0, power_draw_kw=0.0, mount_classes=frozenset({"engine_bay"})
        ),
        "builtin.radar.apg": ModuleRecord(
            "builtin.radar.apg", "sensor", frozenset({"sensing"}), evidence_refs=("e:radar",),
            mass_kg=200.0, power_draw_kw=8.0, mount_classes=frozenset({"nose"})
        ),
        "builtin.aim120": ModuleRecord(
            "builtin.aim120", "weapon", frozenset({"launching"}), evidence_refs=("e:missile",),
            mass_kg=100.0, power_draw_kw=0.0, mount_classes=frozenset({"station"})
        ),
    }


def _selections() -> tuple[ModuleSelection, ...]:
    return (
        ModuleSelection("propulsion", "builtin.engine.f110"),
        ModuleSelection("primary_sensor", "builtin.radar.apg"),
        ModuleSelection("station_1", "builtin.aim120"),
    )


def test_air_assembly_resolves_to_deterministic_native_plan(blueprint, modules) -> None:
    plan = resolve_platform_assembly(
        assembly_id="community.f16c.training.v1",
        blueprint=blueprint,
        selections=_selections(),
        modules=modules,
        parameter_overrides={"fuel_fraction": 0.8},
    )
    assert plan.blueprint_ref == "builtin.air.f16c@1"
    assert plan.modules[0] == ("primary_sensor", "builtin.radar.apg@1")
    assert plan.capabilities == ("launching", "mobility", "sensing")
    assert len(plan.identity_digest) == 64


def test_entity_mechanism_bindings_are_part_of_plan_identity_and_revalidation(blueprint, modules) -> None:
    graph = compile_mechanism_graph(
        "shared.airframe.aero",
        {
            "aero": MechanismSpec(
                "community.aerodynamics", "2",
                outputs=(PortSpec("forces", "ForceMoment.v1", "newton", "body"),),
                parameters={"drag_coefficient": 0.021},
            )
        },
        (),
    )
    first_binding = MechanismBindingReference.from_graph(
        "entity.aero", graph, {"aero": {"drag_coefficient": 0.018}}
    )
    second_binding = MechanismBindingReference.from_graph(
        "entity.aero", graph, {"aero": {"drag_coefficient": 0.026}}
    )
    first = resolve_platform_assembly(
        assembly_id="same-entity.v1", blueprint=blueprint,
        selections=_selections(), modules=modules, mechanism_bindings=(first_binding,),
    )
    second = resolve_platform_assembly(
        assembly_id="same-entity.v1", blueprint=blueprint,
        selections=_selections(), modules=modules, mechanism_bindings=(second_binding,),
    )
    assert first.modules == second.modules
    assert first.mechanism_bindings == (first_binding,)
    assert first.identity_digest != second.identity_digest
    assert first.as_dict()["mechanism_bindings"] == [first_binding.as_dict()]
    indexed_modules = {f"{module.module_id}@{module.version}": module for module in modules.values()}
    assert revalidate_resolved_platform_plan(first, blueprint, indexed_modules) == first._resolution_digest

    forged = replace(first, mechanism_bindings=(second_binding,))
    with pytest.raises(PlatformAssemblyError, match="identity_mismatch"):
        revalidate_resolved_platform_plan(forged, blueprint, indexed_modules)


def test_mechanism_bindings_cannot_be_silently_lowered_to_legacy_unit_json(blueprint, modules) -> None:
    graph = compile_mechanism_graph(
        "legacy-boundary.aero",
        {"aero": MechanismSpec("community.aero", "1", parameters={"cd": 0.02})},
        (),
    )
    binding = MechanismBindingReference.from_graph("entity.aero", graph)
    plan = resolve_platform_assembly(
        assembly_id="legacy-boundary.v1", blueprint=blueprint,
        selections=_selections(), modules=modules, mechanism_bindings=(binding,),
    )
    projection = LegacyUnitProjection(
        plan.blueprint_ref,
        {"name": "LegacyAircraft", "propulsion": "F110", "primary_sensor": "APG"},
        slot_paths=(
            ("propulsion", "propulsion"),
            ("primary_sensor", "primary_sensor"),
            ("station_1", "weapon"),
        ),
    )
    with pytest.raises(PlatformAssemblyError, match="mechanism_binding_legacy_projection_unsupported"):
        lower_to_legacy_unit_definition(plan, projection, modules=modules)


def test_resolution_is_independent_of_selection_and_override_order(blueprint, modules) -> None:
    left = resolve_platform_assembly(
        assembly_id="a.v1",
        blueprint=blueprint,
        selections=_selections(),
        modules=modules,
        parameter_overrides={"fuel_fraction": 0.8},
    )
    right = resolve_platform_assembly(
        assembly_id="a.v1",
        blueprint=blueprint,
        selections=tuple(reversed(_selections())),
        modules=modules,
        parameter_overrides={"fuel_fraction": 0.8},
    )
    # Captured from the same fixture at the pre-P2 base (4321c4e9).
    assert left.identity_digest == right.identity_digest == (
        "c97a15c2e90945eb7ea696d58c4bcc3f2701ae4f2191227fa68bb9f61c48db63"
    )
    assert "mechanism_bindings" not in left.as_dict()


@pytest.mark.parametrize(
    "selection, expected",
    [
        (ModuleSelection("primary_sensor", "missing"), "module_unknown"),
        (ModuleSelection("primary_sensor", "builtin.engine.f110"), "module_kind_mismatch"),
        (ModuleSelection("unknown", "builtin.radar.apg"), "unknown_slot"),
    ],
)
def test_reference_and_slot_errors_fail_closed(blueprint, modules, selection, expected) -> None:
    selections = list(_selections())
    selections[1] = selection
    with pytest.raises(PlatformAssemblyError, match=expected):
        resolve_platform_assembly(
            assembly_id="bad.v1",
            blueprint=blueprint,
            selections=selections,
            modules=modules,
        )


def test_missing_capability_and_illegal_override_fail_before_publication(
    blueprint, modules
) -> None:
    limited = dict(modules)
    limited["builtin.radar.apg"] = ModuleRecord(
        "builtin.radar.apg", "sensor", frozenset(), evidence_refs=("e:radar",)
    )
    with pytest.raises(PlatformAssemblyError, match="required_capability_missing"):
        resolve_platform_assembly(
            assembly_id="bad.v1",
            blueprint=blueprint,
            selections=_selections(),
            modules=limited,
        )
    with pytest.raises(PlatformAssemblyError, match="override_not_allowlisted"):
        resolve_platform_assembly(
            assembly_id="bad.v1",
            blueprint=blueprint,
            selections=_selections(),
            modules=modules,
            parameter_overrides={"hidden_field": 1},
        )


def test_physical_compatibility_constraints_fail_closed_before_publication(blueprint, modules) -> None:
    too_heavy = dict(modules)
    too_heavy["builtin.aim120"] = replace(too_heavy["builtin.aim120"], mass_kg=400.0)
    with pytest.raises(PlatformAssemblyError, match="mass_limit_exceeded"):
        resolve_platform_assembly(
            assembly_id="heavy.v1", blueprint=blueprint, selections=_selections(), modules=too_heavy
        )

    too_powerful = dict(modules)
    too_powerful["builtin.radar.apg"] = replace(too_powerful["builtin.radar.apg"], power_draw_kw=30.0)
    with pytest.raises(PlatformAssemblyError, match="power_budget_exceeded"):
        resolve_platform_assembly(
            assembly_id="power.v1", blueprint=blueprint, selections=_selections(), modules=too_powerful
        )

    wrong_mount = dict(modules)
    wrong_mount["builtin.radar.apg"] = replace(wrong_mount["builtin.radar.apg"], mount_classes=frozenset({"wing"}))
    with pytest.raises(PlatformAssemblyError, match="mount_class_mismatch"):
        resolve_platform_assembly(
            assembly_id="mount.v1", blueprint=blueprint, selections=_selections(), modules=wrong_mount
        )


@pytest.mark.parametrize("field", ["mass_kg", "power_draw_kw"])
def test_constrained_blueprint_requires_physical_metadata(blueprint, modules, field) -> None:
    incomplete = dict(modules)
    incomplete["builtin.aim120"] = replace(incomplete["builtin.aim120"], **{field: None})
    with pytest.raises(PlatformAssemblyError, match=f"physical_metadata_missing:modules.station_1:physical.{field}"):
        resolve_platform_assembly(
            assembly_id="incomplete.v1",
            blueprint=blueprint,
            selections=_selections(),
            modules=incomplete,
        )
    unconstrained = replace(blueprint, mass_limit_kg=None, power_budget_kw=None)
    assert resolve_platform_assembly(
        assembly_id="legacy.v1", blueprint=unconstrained, selections=_selections(), modules=incomplete
    )


@pytest.mark.parametrize("value", [True, "1", -1.0, math.nan, math.inf, 10 ** 400])
def test_physical_metadata_and_budget_reject_invalid_values(blueprint, modules, value) -> None:
    with pytest.raises(ValueError, match="finite and non-negative"):
        replace(modules["builtin.aim120"], mass_kg=value)
    with pytest.raises(ValueError, match="finite and non-negative"):
        replace(blueprint, power_budget_kw=value)


def test_physical_sum_overflow_rejects_before_publication(blueprint, modules) -> None:
    large = {ref: replace(module, mass_kg=1.0e308) for ref, module in modules.items()}
    with pytest.raises(PlatformAssemblyError, match="mass_limit_exceeded"):
        resolve_platform_assembly(
            assembly_id="overflow.v1", blueprint=blueprint, selections=_selections(), modules=large
        )


def test_duplicate_slot_and_bad_override_type_fail_closed(blueprint, modules) -> None:
    with pytest.raises(PlatformAssemblyError, match="duplicate_slot"):
        resolve_platform_assembly(
            assembly_id="bad.v1",
            blueprint=blueprint,
            selections=_selections() + (ModuleSelection("station_1", "builtin.aim120"),),
            modules=modules,
        )
    with pytest.raises(PlatformAssemblyError, match="override_type_mismatch"):
        resolve_platform_assembly(
            assembly_id="bad.v1",
            blueprint=blueprint,
            selections=_selections(),
            modules=modules,
            parameter_overrides={"fuel_fraction": "0.8"},
        )


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_non_finite_numeric_override_fails_closed(blueprint, modules, value) -> None:
    with pytest.raises(PlatformAssemblyError, match="override_type_mismatch"):
        resolve_platform_assembly(
            assembly_id="bad.v1",
            blueprint=blueprint,
            selections=_selections(),
            modules=modules,
            parameter_overrides={"fuel_fraction": value},
        )


def test_physical_override_bounds_and_module_content_are_bound_to_plan_identity(
    blueprint, modules
) -> None:
    bounded = replace(blueprint, override_ranges=(("fuel_fraction", 0.0, 1.0),))
    with pytest.raises(PlatformAssemblyError, match="override_out_of_bounds"):
        resolve_platform_assembly(
            assembly_id="a",
            blueprint=bounded,
            selections=_selections(),
            modules=modules,
            parameter_overrides={"fuel_fraction": 1.1},
        )
    left = resolve_platform_assembly(
        assembly_id="a", blueprint=bounded, selections=_selections(), modules=modules
    )
    changed = dict(modules)
    changed["builtin.engine.f110"] = replace(
        changed["builtin.engine.f110"], content_digest="0" * 64
    )
    right = resolve_platform_assembly(
        assembly_id="a", blueprint=bounded, selections=_selections(), modules=changed
    )
    assert left.identity_digest != right.identity_digest
    changed_physical = dict(modules)
    changed_physical["builtin.engine.f110"] = replace(
        changed_physical["builtin.engine.f110"], mass_kg=701.0
    )
    physical = resolve_platform_assembly(
        assembly_id="a", blueprint=bounded, selections=_selections(), modules=changed_physical
    )
    assert left.identity_digest != physical.identity_digest


def test_hardpoint_loadout_is_validated_and_bound_to_plan_identity(blueprint, modules) -> None:
    loadout_blueprint = replace(
        blueprint,
        slots=(("propulsion", "engine"), ("primary_sensor", "sensor")),
        hardpoints=(
            HardpointContract(
                "station_1", "station", capacity_kg=250.0, allowed_kinds=frozenset({"weapon"})
            ),
        ),
    )
    selections = (
        ModuleSelection("propulsion", "builtin.engine.f110"),
        ModuleSelection("primary_sensor", "builtin.radar.apg"),
    )
    plan = resolve_platform_assembly(
        assembly_id="loadout.v1",
        blueprint=loadout_blueprint,
        selections=selections,
        modules=modules,
        loadout=(LoadoutSelection("station_1", "builtin.aim120"),),
    )
    assert plan.loadout == (("station_1", "builtin.aim120@1", 1),)
    changed = resolve_platform_assembly(
        assembly_id="loadout.v1",
        blueprint=loadout_blueprint,
        selections=selections,
        modules=modules,
        loadout=(LoadoutSelection("station_1", "builtin.aim120", 2),),
    )
    assert changed.identity_digest != plan.identity_digest

    with pytest.raises(PlatformAssemblyError, match="loadout_mount_class_mismatch"):
        resolve_platform_assembly(
            assembly_id="loadout.bad.mount",
            blueprint=loadout_blueprint,
            selections=selections,
            modules={
                **modules,
                "builtin.aim120": replace(
                    modules["builtin.aim120"], mount_classes=frozenset({"wing"})
                ),
            },
            loadout=(LoadoutSelection("station_1", "builtin.aim120"),),
        )
    with pytest.raises(PlatformAssemblyError, match="loadout_capacity_exceeded"):
        capacity_limited = replace(
            loadout_blueprint,
            hardpoints=(
                HardpointContract(
                    "station_1",
                    "station",
                    capacity_kg=120.0,
                    allowed_kinds=frozenset({"weapon"}),
                ),
            ),
        )
        resolve_platform_assembly(
            assembly_id="loadout.bad.capacity",
            blueprint=capacity_limited,
            selections=selections,
            modules=modules,
            loadout=(LoadoutSelection("station_1", "builtin.aim120", 2),),
        )


def test_legacy_projection_requires_explicit_loadout_path(blueprint, modules) -> None:
    loadout_blueprint = replace(
        blueprint,
        slots=(("propulsion", "engine"), ("primary_sensor", "sensor")),
        hardpoints=(HardpointContract("station_1", "station", 120.0, frozenset({"weapon"})),),
    )
    loadout_modules = {
        "builtin.engine.f110": replace(
            modules["builtin.engine.f110"],
            content_digest="engine-digest",
            native_ref="Engine",
        ),
        "builtin.radar.apg": replace(
            modules["builtin.radar.apg"],
            content_digest="radar-digest",
            native_ref="Radar",
        ),
        "builtin.aim120": replace(
            modules["builtin.aim120"], content_digest="weapon-digest", native_ref="Aim120"
        ),
    }
    plan = resolve_platform_assembly(
        assembly_id="loadout.projection",
        blueprint=loadout_blueprint,
        selections=(
            ModuleSelection("propulsion", "builtin.engine.f110"),
            ModuleSelection("primary_sensor", "builtin.radar.apg"),
        ),
        modules=loadout_modules,
        loadout=(LoadoutSelection("station_1", "builtin.aim120"),),
    )
    base = {
        "name": "F16Loadout",
        "type": "aircraft",
        "propulsion": "Engine",
        "sensor": "Radar",
        "default_loadout": {"1": "Unresolved"},
    }
    projection = LegacyUnitProjection(
        plan.blueprint_ref,
        base,
        slot_paths=(("propulsion", "propulsion"), ("primary_sensor", "sensor")),
    )
    with pytest.raises(PlatformAssemblyError, match="native_loadout_projection_missing"):
        lower_to_legacy_unit_definition(plan, projection, modules=loadout_modules)
    projected = LegacyUnitProjection(
        plan.blueprint_ref,
        base,
        slot_paths=(("propulsion", "propulsion"), ("primary_sensor", "sensor")),
        loadout_paths=(("station_1", "default_loadout.1"),),
    )
    lowered = lower_to_legacy_unit_definition(plan, projected, modules=loadout_modules)
    assert lowered["default_loadout"]["1"] == "Aim120"


def test_legacy_projection_preserves_multi_store_quantity(
    blueprint, modules
) -> None:
    loadout_blueprint = replace(
        blueprint,
        slots=(("propulsion", "engine"), ("primary_sensor", "sensor")),
        hardpoints=(HardpointContract("station_1", "station", 200.0, frozenset({"weapon"})),),
    )
    loadout_modules = {
        "builtin.engine.f110": replace(
            modules["builtin.engine.f110"], content_digest="engine-digest", native_ref="Engine"
        ),
        "builtin.radar.apg": replace(
            modules["builtin.radar.apg"], content_digest="radar-digest", native_ref="Radar"
        ),
        "builtin.aim120": replace(
            modules["builtin.aim120"],
            content_digest="weapon-digest",
            native_ref="Aim120",
            mass_kg=80.0,
            mount_classes=frozenset({"station"}),
        ),
    }
    plan = resolve_platform_assembly(
        assembly_id="loadout.projection.multi-store",
        blueprint=loadout_blueprint,
        selections=(
            ModuleSelection("propulsion", "builtin.engine.f110"),
            ModuleSelection("primary_sensor", "builtin.radar.apg"),
        ),
        modules=loadout_modules,
        loadout=(LoadoutSelection("station_1", "builtin.aim120", 2),),
    )
    projection = LegacyUnitProjection(
        plan.blueprint_ref,
        {
            "name": "F16Loadout",
            "type": "aircraft",
            "propulsion": "Engine",
            "sensor": "Radar",
            "default_loadout": {"1": "Unresolved"},
        },
        slot_paths=(("propulsion", "propulsion"), ("primary_sensor", "sensor")),
        loadout_paths=(("station_1", "default_loadout.1"),),
    )
    lowered = lower_to_legacy_unit_definition(plan, projection, modules=loadout_modules)
    assert lowered["default_loadout"]["1"] == ["Aim120", "Aim120"]


def test_projection_snapshot_is_frozen_and_digest_matches_legacy_json(blueprint, modules) -> None:
    native_modules = {
        key: replace(module, native_ref=key, content_digest=f"digest:{key}")
        for key, module in modules.items()
    }
    plan = resolve_platform_assembly(
        assembly_id="snapshot.v1", blueprint=blueprint, selections=_selections(), modules=native_modules,
    )
    definition = {"name": "Snapshot", "type": "Aircraft", "bindings": {
        selection.slot: selection.module_ref for selection in _selections()
    }, "nested": {"array": [1, {"value": 2}]}}
    paths = [[selection.slot, f"bindings.{selection.slot}"] for selection in _selections()]
    projection = LegacyUnitProjection(plan.blueprint_ref, definition, slot_paths=paths)
    lowered = lower_to_legacy_unit_definition(plan, projection, modules=native_modules)
    assert lowered == definition
    expected = hashlib.sha256(json.dumps(
        lowered, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
    ).encode()).hexdigest()
    definition["nested"]["array"][1]["value"] = 99
    paths[0][1] = "unknown"
    assert validate_legacy_unit_projection(plan, projection, modules=native_modules) == expected
    with pytest.raises(TypeError):
        projection.definition["nested"]["array"][1]["value"] = 99
    # Replacing even an unmapped field must not reuse the previous digest.
    object.__setattr__(projection, "definition", {**lowered, "type": "Ground"})
    with pytest.raises(PlatformAssemblyError, match="native_definition_projection_mismatch"):
        validate_legacy_unit_projection(plan, projection, modules=native_modules)


def test_legacy_json_converter_explicit_version_is_enforced_on_import_and_export() -> None:
    blueprint = PlatformBlueprint("legacy.ground", "1", "Ground", slots=())
    plan = resolve_platform_assembly(assembly_id="legacy.import.v1", blueprint=blueprint, modules={}, selections=())
    definition = {"name": "LegacyGround", "type": "Ground", "default_loadout": {"1": ["A", "B"]}}
    projection = LegacyUnitProjection(plan.blueprint_ref, definition, schema_version=LEGACY_UNIT_PROJECTION_VERSION)
    assert lower_to_legacy_unit_definition(plan, projection, modules={}) == definition
    bound = bind_native_platform_definition(plan=plan, blueprint=blueprint, modules={}, projection=projection)
    assert bound.definition["default_loadout"]["1"] == ("A", "B")
    with pytest.raises(PlatformAssemblyError, match="legacy_projection_version_unsupported"):
        replace(projection, schema_version="echelon_forge.legacy_unit_projection.v2")
    object.__setattr__(projection, "schema_version", "unsupported")
    with pytest.raises(PlatformAssemblyError, match="legacy_projection_version_unsupported"):
        lower_to_legacy_unit_definition(plan, projection, modules={})
    with pytest.raises(PlatformAssemblyError, match="legacy_projection_version_unsupported"):
        bind_native_platform_definition(plan=plan, blueprint=blueprint, modules={}, projection=projection)
