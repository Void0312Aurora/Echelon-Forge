"""Check observation-view public exports against their implementation.

This source-only check protects the exported functions and declaration constants;
prose inventories are documentation rather than an executable test authority.
"""

from __future__ import annotations

import pytest

import ast
from pathlib import Path

from python.architecture.information_layer import (
    MAINTAINED_INFORMATION_LAYER_VIEW_OWNERS,
    REQUIRED_DECLARATION_ATTRS,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
_VIEW_OWNER_DOTTED = MAINTAINED_INFORMATION_LAYER_VIEW_OWNERS[0]


def _module_path(dotted: str) -> Path:
    return REPO_ROOT.joinpath(*dotted.split(".")).with_suffix(".py")


def _module_all(source: str) -> list[str]:
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in node.targets
        ):
            return [
                elt.value
                for elt in node.value.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            ]
    raise AssertionError(f"{_VIEW_OWNER_DOTTED}.__all__ not found")


def _public_defs(source: str) -> set[str]:
    tree = ast.parse(source)
    return {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
    }


def _declaration_constants_present(source: str) -> set[str]:
    tree = ast.parse(source)
    present: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in REQUIRED_DECLARATION_ATTRS:
                    present.add(target.id)
    return present


@pytest.mark.static_check
def test_observation_view_all_matches_its_implementation() -> None:
    source = _module_path(_VIEW_OWNER_DOTTED).read_text(encoding="utf-8")
    exported = set(_module_all(source))
    faces = _public_defs(source)
    constants = _declaration_constants_present(source)

    assert constants == set(REQUIRED_DECLARATION_ATTRS), (
        "the declared view owner must carry all three G4 declaration constants; "
        f"missing {sorted(set(REQUIRED_DECLARATION_ATTRS) - constants)}"
    )
    assert exported == faces | constants, (
        "observation_view.__all__ drifted from its implementation "
        f"(only in __all__: {sorted(exported - (faces | constants))}; "
        f"only in module: {sorted((faces | constants) - exported)})"
    )


def test_observation_view_export_check_is_load_bearing() -> None:
    # An added public function must not disappear from the export check.
    source = _module_path(_VIEW_OWNER_DOTTED).read_text(encoding="utf-8")
    assert set(_module_all(source)) == (
        _public_defs(source) | _declaration_constants_present(source)
    )

    injected = source + "\n\ndef leaked_undocumented_face(truth):\n    return truth\n"
    assert set(_module_all(injected)) != (
        _public_defs(injected) | _declaration_constants_present(injected)
    ), "__all__ vs implementation drift gate is not load-bearing"
