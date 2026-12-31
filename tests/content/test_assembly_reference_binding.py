"""Benign assembly declarations preserve owner selection and diagnostic phases."""

from dataclasses import replace
import hashlib
import json

import pytest

from python.content.platform_blueprint import (
    HardpointContract,
    LegacyUnitProjection,
    LoadoutSelection,
    ModuleRecord,
    ModuleSelection,
    PlatformAssemblyError,
    PlatformBlueprint,
    bind_native_platform_definition,
    lower_to_legacy_unit_definition,
    revalidate_resolved_platform_plan,
    resolve_platform_assembly,
    validate_native_platform_definition,
)
from python.content.capability_bundles.registry import SpawnPlacement
from python.content.capability_bundles.schema import (
    PlatformCapabilityKeyVocabulary,
    PlatformCapabilityKeyVocabularyEntry,
)
from python.content.platform_blueprint_adapter import to_expanded_typed_platform_request


def _blueprint():
    return PlatformBlueprint(
        "document", "1", "display",
        slots=(("secondary", "label"), ("primary", "label")),
        hardpoints=(HardpointContract("support", "stand", allowed_kinds=frozenset({"card"})),),
    )


def _records():
    return {
        "ref@opaque": ModuleRecord("label", "label", version="v@1", evidence_refs=("doc",)),
        "wrong": ModuleRecord("card", "card", evidence_refs=("doc",), mount_classes=frozenset({"stand"})),
        "absent": None,
    }


def _resolve(selections, *, modules=None, loadout=()):
    return resolve_platform_assembly(
        assembly_id="test", blueprint=_blueprint(),
        selections=selections, modules=_records() if modules is None else modules,
        loadout=loadout,
    )


def test_exact_input_alias_and_opaque_version_survive():
    plan = _resolve(
        (ModuleSelection("primary", "ref@opaque"), ModuleSelection("secondary", "ref@opaque")),
        loadout=(LoadoutSelection("support", "wrong"),),
    )
    assert plan.modules == (("primary", "label@v@1"), ("secondary", "label@v@1"))
    assert plan.loadout == (("support", "card@1", 1),)
    # Captured from the accepted K4 tree with the same neutral document.
    assert plan.identity_digest == "712820518172419269b2f3916f52fd8f0e3cb711a7b108b6fcee58b0b346fd02"
    assert plan._resolution_digest == "f1c1f4feb38599ef46a400d8cf5a42d276c896ad7c17d1918d20c9beff8fa4a1"
    assert plan.identity_digest == _resolve(
        (ModuleSelection("secondary", "ref@opaque"), ModuleSelection("primary", "ref@opaque")),
        loadout=(LoadoutSelection("support", "wrong"),),
    ).identity_digest


@pytest.mark.parametrize("evidence", [
    "source", {"source": "ignored"}, {"unordered"}, [None], [b"source"], [""], ["  "],
    [" source"], ["source\0record"], ["\ud800"],
], ids=["string", "mapping", "set", "null", "bytes", "empty", "blank", "padding", "nul", "surrogate"])
def test_module_requires_ordered_text_evidence(evidence):
    with pytest.raises(ValueError, match="evidence_refs"):
        ModuleRecord("label", "label", evidence_refs=evidence)


def test_module_evidence_is_detached_before_plan_sealing():
    source = ["draft:catalog", "manifest:one", "manifest:two"]
    module = ModuleRecord("label", "label", evidence_refs=source)
    records = {"lookup": module}
    plan = _resolve((ModuleSelection("primary", "lookup"), ModuleSelection("secondary", "lookup")),
                    modules=records)
    source[:] = ["different:source"]
    assert module.evidence_refs == ("draft:catalog", "manifest:one", "manifest:two")
    assert revalidate_resolved_platform_plan(plan, _blueprint(), {"label@1": module}) == plan._resolution_digest


@pytest.mark.parametrize("occurrence", ["slot", "loadout", "opaque-delimiter"])
def test_selected_module_cannot_shadow_another_source_at_its_wire_reference(occurrence):
    left = ModuleRecord("part@marked", "label", version="1", evidence_refs=("source:left",),
                        mount_classes=frozenset({"stand"}))
    right = replace(left, evidence_refs=("source:right",))
    if occurrence == "opaque-delimiter":
        right = replace(left, module_id="part", version="marked@1")
    blueprint = replace(_blueprint(), hardpoints=(HardpointContract("support", "stand"),))
    via_loadout = occurrence == "loadout"
    options = dict(
        assembly_id="labels", blueprint=blueprint,
        selections=(ModuleSelection("primary", "left"), ModuleSelection("secondary", "left" if via_loadout else "right")),
        loadout=(LoadoutSelection("support", "right"),) if via_loadout else (),
    )
    # Only selected occurrences participate. Equivalent aliases still coalesce,
    # and an unrelated mapping entry does not change this resolver's read scope.
    good = resolve_platform_assembly(**options, modules={"left": left, "right": replace(left), "unused": right})
    assert dict(good.modules)["primary"] == "part@marked@1"
    with pytest.raises(PlatformAssemblyError, match="native_module_reference_ambiguous:part@marked@1"):
        resolve_platform_assembly(**options, modules={"left": left, "right": right})


def test_failed_slot_attempt_does_not_claim_slot():
    with pytest.raises(PlatformAssemblyError) as info:
        _resolve((
            ModuleSelection("primary", "absent"),
            ModuleSelection("primary", "wrong"),
            ModuleSelection("primary", "ref@opaque"),
            ModuleSelection("primary", "absent"),
        ))
    assert str(info.value).split("; ") == [
        "platform.module_unknown:modules[0].module_ref:absent",
        "platform.module_kind_mismatch:modules[1].module_ref:wrong:card!=label",
        "platform.duplicate_slot:modules[3].slot:primary",
        "platform.required_slot_missing:modules.secondary",
    ]


def test_unknown_slot_precedes_module_lookup_and_missing_slot_sorting():
    class Observed(dict):
        def get(self, key, default=None):
            assert key != "not-looked-up"
            return super().get(key, default)

    with pytest.raises(PlatformAssemblyError) as info:
        _resolve(
            (ModuleSelection("not-declared", "not-looked-up"),),
            modules=Observed(_records()),
        )
    assert str(info.value).split("; ") == [
        "platform.unknown_slot:modules[0].slot:not-declared",
        "platform.required_slot_missing:modules.primary",
        "platform.required_slot_missing:modules.secondary",
    ]


def test_hardpoint_phase_retains_owner_constraint_and_duplicate():
    modules = _records()
    modules["wrong"] = replace(modules["wrong"], mount_classes=frozenset({"other"}))
    with pytest.raises(PlatformAssemblyError) as info:
        _resolve(
            (ModuleSelection("primary", "ref@opaque"), ModuleSelection("secondary", "ref@opaque")),
            modules=modules,
            loadout=(
                LoadoutSelection("support", "absent"),
                LoadoutSelection("support", "wrong"),
                LoadoutSelection("support", "absent"),
            ),
        )
    assert str(info.value).split("; ") == [
        "platform.loadout_module_unknown:loadout[0].module_ref:absent",
        "platform.loadout_mount_class_mismatch:loadout[1]:stand",
        "platform.duplicate_hardpoint:loadout[2].hardpoint_id:support",
    ]


def _bounded_display():
    blueprint = replace(
        _blueprint(),
        mass_limit_kg=2.0,
        power_budget_kw=1.0,
        hardpoints=(replace(_blueprint().hardpoints[0], capacity_kg=1.0),),
        override_types=(("scale", "float"),),
        override_ranges=(("scale", 0.5, 2.0),),
    )
    records = _records()
    records.pop("absent")
    records["ref@opaque"] = replace(
        records["ref@opaque"], mass_kg=0.5, power_draw_kw=0.25,
        content_digest="a" * 64, native_ref="label-source",
    )
    records["wrong"] = replace(
        records["wrong"], mass_kg=0.5, power_draw_kw=0.25,
        content_digest="b" * 64, native_ref="card-source",
    )
    selections = (ModuleSelection("primary", "ref@opaque"), ModuleSelection("secondary", "ref@opaque"))
    return blueprint, records, selections


def test_display_budget_and_quantity_remain_owner_constraints():
    blueprint, records, selections = _bounded_display()
    valid = resolve_platform_assembly(
        assembly_id="display", blueprint=blueprint, selections=selections, modules=records,
        loadout=(LoadoutSelection("support", "wrong", 2),), parameter_overrides={"scale": 1},
    )
    assert valid.loadout == (("support", "card@1", 2),)
    with pytest.raises(PlatformAssemblyError) as info:
        resolve_platform_assembly(
            assembly_id="display", blueprint=blueprint, selections=selections, modules=records,
            loadout=(LoadoutSelection("support", "wrong", 3),), parameter_overrides={"scale": 3},
        )
    assert [error.split(":", 1)[0] for error in str(info.value).split("; ")] == [
        "platform.loadout_capacity_exceeded",
        "platform.mass_limit_exceeded",
        "platform.power_budget_exceeded",
        "platform.override_out_of_bounds",
    ]
    with pytest.raises(ValueError, match="positive integer"):
        LoadoutSelection("support", "wrong", True)


def test_display_identity_and_private_seal_keep_numeric_spelling_and_owner_evidence():
    blueprint, records, selections = _bounded_display()
    indexed = {f"{module.module_id}@{module.version}": module for module in records.values()}
    options = dict(assembly_id="display", blueprint=blueprint, selections=selections, modules=records)
    integer = resolve_platform_assembly(**options, parameter_overrides={"scale": 1})
    floating = resolve_platform_assembly(**options, parameter_overrides={"scale": 1.0})
    assert integer.identity_digest != floating.identity_digest
    assert "mechanism_bindings" not in integer.as_dict()
    seal = revalidate_resolved_platform_plan(integer, blueprint, indexed)
    assert seal == integer._resolution_digest
    copied = replace(integer)
    assert not copied._resolution_digest
    assert revalidate_resolved_platform_plan(copied, blueprint, indexed) == seal
    with pytest.raises(PlatformAssemblyError, match="native_plan_identity_mismatch"):
        revalidate_resolved_platform_plan(
            replace(integer, parameter_overrides=(("scale", 1.0),)), blueprint, indexed,
        )
    changed_owner = dict(indexed)
    changed_owner["label@v@1"] = replace(indexed["label@v@1"], evidence_refs=("changed-document",))
    with pytest.raises(PlatformAssemblyError, match="native_plan_identity_mismatch"):
        revalidate_resolved_platform_plan(integer, blueprint, changed_owner)


def test_display_legacy_projection_binds_exact_detached_snapshot_without_activation():
    blueprint, records, selections = _bounded_display()
    plan = resolve_platform_assembly(
        assembly_id="display", blueprint=blueprint, selections=selections, modules=records,
        loadout=(LoadoutSelection("support", "wrong", 2),), parameter_overrides={"scale": 1.0},
    )
    original = {
        "name": "Display", "type": "display", "parts": {"primary": "label-source", "secondary": "label-source"},
        "support": ["card-source", "card-source"], "scale": 1,
    }
    projection = LegacyUnitProjection(
        plan.blueprint_ref, original, slot_paths=(("primary", "parts.primary"), ("secondary", "parts.secondary")),
        override_paths=(("scale", "scale"),), loadout_paths=(("support", "support"),),
    )
    original["parts"]["primary"] = "tampered-after-ingestion"
    lowered = lower_to_legacy_unit_definition(plan, projection, modules=records)
    assert lowered["parts"]["primary"] == "label-source"
    assert type(lowered["scale"]) is float
    assert lowered["support"] == ["card-source", "card-source"]
    expected = hashlib.sha256(json.dumps(
        lowered, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()
    binding = bind_native_platform_definition(plan=plan, blueprint=blueprint, projection=projection, modules=records)
    assert validate_native_platform_definition(binding, plan._resolution_digest) == expected
    with pytest.raises(PlatformAssemblyError, match="native_definition_unsealed"):
        validate_native_platform_definition(replace(binding), plan._resolution_digest)


@pytest.mark.parametrize("slot", ["label", "loadout:support"])
def test_display_typed_metadata_checks_exact_ids_across_owner_occurrences(slot):
    blueprint = PlatformBlueprint(
        "display", "1", "display", slots=((slot, "label"),),
        hardpoints=(HardpointContract("support", "stand", allowed_kinds=frozenset({"card"})),),
    )
    label_sources = ["label-doc", "manifest:one"]
    records = {
        "label@1": ModuleRecord(
            "label", "label", capabilities=frozenset({"note"}), evidence_refs=label_sources,
            content_digest="a" * 64, native_ref="label-source",
        ),
        "card@1": ModuleRecord(
            "card", "card", capabilities=frozenset({"note"}), evidence_refs=("card-doc",),
            content_digest="b" * 64, native_ref="card-source", mount_classes=frozenset({"stand"}),
        ),
    }
    plan = resolve_platform_assembly(
        assembly_id="display", blueprint=blueprint, selections=(ModuleSelection(slot, "label@1"),),
        modules=records, loadout=(LoadoutSelection("support", "card@1"),),
    )
    vocabulary = PlatformCapabilityKeyVocabulary(
        "display-vocabulary", "1", (PlatformCapabilityKeyVocabularyEntry("note", "communication", "doc"),),
    )
    projection = LegacyUnitProjection(
        plan.blueprint_ref,
        {"name": "Display", "type": "display", "label": "label-source", "support": "card-source"},
        slot_paths=((slot, "label"),), loadout_paths=(("support", "support"),),
    )
    options = dict(
        plan=plan, blueprint=blueprint, modules=records, source_type_name="Display", request_id="metadata",
        placement=SpawnPlacement(), capability_vocabulary=vocabulary,
    )
    label_sources.clear()
    if slot == "loadout:support":
        # The old wire format deliberately uses literal delimiters. Reject its
        # exact cross-occurrence collision before validating projected fields.
        invalid_projection = replace(projection, slot_paths=((slot, "unknown-path"),))
        with pytest.raises(PlatformAssemblyError) as error:
            to_expanded_typed_platform_request(projection=invalid_projection, **options)
        assert str(error.value) == "platform.native_capability_id_duplicate:display:loadout:support:note"
    else:
        expanded = to_expanded_typed_platform_request(projection=projection, **options)
        assert tuple(item.capability_id for item in expanded.capability_bundle.capabilities) == (
            "display:label:note", "display:loadout:support:note",
        )
        assert expanded.resolved_spawn_plan.resolved_capabilities == expanded.capability_bundle.capabilities
        label, card = expanded.capability_bundle.capabilities
        assert label.evidence_refs[:2] == ("label-doc", "manifest:one")
        assert card.evidence_refs[0] == "card-doc"
        assert "card-doc" not in label.evidence_refs and "label-doc" not in card.evidence_refs
