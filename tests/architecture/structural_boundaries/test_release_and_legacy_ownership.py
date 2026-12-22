"""Small source-level ownership gates complement the native bridge spies.

These are bounded declaration/call-site checks, not a C++ compiler AST or a
general proof against arbitrary aliases/macros. The native suite supplies the
independent damage-dispatch and legacy-motion behavior coverage.
"""

from __future__ import annotations

import re

import pytest

from tests.architecture.structural_boundaries.helpers import (
    BINDINGS_DIR,
    REPO_ROOT,
    _extract_function_block,
)


pytestmark = pytest.mark.static_check


def _without_comments(source: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", source, flags=re.DOTALL)


def _kernel_smart_pointer_members(source: str) -> list[tuple[str, str, str]]:
    block = _extract_function_block(_without_comments(source), "class SimulationKernel {")
    # A declaration must end in a member initializer or semicolon: constructor
    # parameters (including vector<shared_ptr<IProviderFactory>>) do not qualify.
    return [
        (pointer_kind, re.sub(r"\s+", "", pointee), name)
        for pointer_kind, pointee, name in re.findall(
            r"std::(unique_ptr|shared_ptr)\s*<([^;{}]+?)>\s*(\w+)\s*(?=[;={])",
            block,
        )
    ]


def _assert_kernel_smart_pointer_inventory(source: str) -> None:
    # composition_ is the sole composition/service owner. The incarnation token
    # is an inert lifecycle identity anchor, not another world-resource owner.
    # This declaration inventory remains closed, including pointer kinds and the
    # exact token type; no smart-pointer member is skipped or exempted by name.
    assert _kernel_smart_pointer_members(source) == [
        ("unique_ptr", "runtime::providers::DefaultSimulationComposition", "composition_"),
        ("shared_ptr", "conststd::uint64_t", "native_snapshot_incarnation_"),
    ]


def test_kernel_retains_only_the_composition_owner_not_release_or_catalog_ownership() -> None:
    header = (REPO_ROOT / "src/core/engine/simulation_kernel.h").read_text(encoding="utf-8")
    _assert_kernel_smart_pointer_inventory(header)


@pytest.mark.parametrize(
    "replacement",
    [
        r"\g<0> std::unique_ptr<UnexpectedResource> additional_owner_;",
        r"\g<0> std::shared_ptr<const void> additional_anchor_;",
        "std::shared_ptr<UnexpectedResource> native_snapshot_incarnation_;",
        r"std::unique_ptr<\g<pointee>> native_snapshot_incarnation_;",
    ],
    ids=("additional-owner", "additional-anchor", "changed-pointee", "changed-pointer-kind"),
)
def test_kernel_smart_pointer_inventory_rejects_extra_members_or_identity_drift(
    replacement: str,
) -> None:
    header = (REPO_ROOT / "src/core/engine/simulation_kernel.h").read_text(encoding="utf-8")
    _assert_kernel_smart_pointer_inventory(header)
    changed, count = re.subn(
        r"std::shared_ptr\s*<(?P<pointee>[^;{}]+?)>\s*native_snapshot_incarnation_\s*;",
        replacement,
        header,
    )
    assert count == 1
    with pytest.raises(AssertionError):
        _assert_kernel_smart_pointer_inventory(changed)


def test_release_service_factory_is_called_only_by_the_composition_catalog() -> None:
    factory = "make_simulation_kernel_weapon_release_service"
    callers = {}
    concrete_owners = set()
    for path in (REPO_ROOT / "src").rglob("*"):
        if not path.is_file() or path.suffix not in {".cpp", ".cc", ".h", ".hpp", ".inc"}:
            continue
        if "tests" in path.relative_to(REPO_ROOT / "src").parts:
            continue
        text = _without_comments(path.read_text(encoding="utf-8"))
        count = len(re.findall(rf"\b{factory}\s*\(", text))
        if count:
            callers[path.relative_to(REPO_ROOT).as_posix()] = count
        if re.search(r"make_unique\s*<\s*SimulationKernelWeaponReleaseService\s*>", text):
            concrete_owners.add(path.relative_to(REPO_ROOT).as_posix())
    assert callers == {
        "src/core/engine/simulation_kernel_services.h": 1,  # The declaration.
        "src/core/engine/simulation_kernel_services.cpp": 1,  # The definition.
        "src/runtime/providers/default_simulation_provider_catalog.cpp": 1,
    }
    assert concrete_owners == {"src/core/engine/simulation_kernel_services.cpp"}
    catalog = (REPO_ROOT / "src/runtime/providers/default_simulation_provider_catalog.cpp").read_text(encoding="utf-8")
    bridge = re.search(
        r"auto\s+(\w+)\s*=\s*context\.service<IWeaponReleaseDamageBridge>\s*\(",
        _without_comments(catalog),
    )
    assert bridge is not None, "catalog must resolve the composition-owned bridge"
    call = re.search(rf"\b{factory}\s*\((.*?)\);", catalog, flags=re.DOTALL)
    assert call is not None
    assert re.search(rf"\*\s*{bridge[1]}\.try_get\s*\(\s*\)", call[1])


def test_legacy_debug_movement_setter_writes_only_through_the_typed_bridge() -> None:
    source = _without_comments(
        (BINDINGS_DIR / "bindings_core_kernel_legacy.cpp").read_text(encoding="utf-8")
    )
    setter = source.split('"debug_set_legacy_movement_command",', 1)[1].split("nb::arg(", 1)[0]
    assert "diagnostics_quarantined_legacy_movement_bridge_write(" in setter
    helper = _extract_function_block(
        source, "void diagnostics_quarantined_legacy_movement_bridge_write("
    )
    assert re.search(r"\bset_compatibility_autopilot_movement_command\s*\(", helper)
    assert re.search(r"\bdeactivate_compatibility_movement_command\s*\(", helper)
    # Even a same-output direct mirror write violates the single typed owner.
    for block in (setter, helper):
        assert not re.search(r"\bMovementCommand\b", block)
        assert not re.search(r"\.(?:set|get_mut|ensure|emplace|remove)\s*<", block)
