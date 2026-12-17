"""Benign assembly declarations preserve owner selection and diagnostic phases."""

from dataclasses import replace

import pytest

from python.content.platform_blueprint import (
    HardpointContract,
    LoadoutSelection,
    ModuleRecord,
    ModuleSelection,
    PlatformAssemblyError,
    PlatformBlueprint,
    resolve_platform_assembly,
)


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
