"""Audit SDK source closure and distinct production wheel ownership.

Static ownership is not installed runtime qualification: the separate pip
matrix exercises actual standalone and paired import/installation semantics.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.architecture.dependency_inventory import DependencyEdge, python_inventory


_OFFLINE = ("echelon_forge_sdk.client.offline",)
# These additional roots cover connected client and domain contracts.
# Account for source placement, never infer Host/transport qualification
# or operational service availability from static import inclusion.
_CLIENT_AND_DOMAIN = (*_OFFLINE, "echelon_forge_sdk.client.transport",
                            "echelon_forge_sdk.contracts.consumer_services")


def _closure(
    modules: dict[str, str], edges: tuple[DependencyEdge, ...], roots: tuple[str, ...],
) -> set[str]:
    """Follow the existing syntactic graph, including imported package inits."""
    if not set(roots).issubset(modules):
        raise ValueError(f"selected Consumer source modules missing: {sorted(set(roots) - modules.keys())}")
    outgoing: dict[str, set[str]] = {}
    for edge in edges:
        outgoing.setdefault(edge.source, set()).add(edge.target)
    result: set[str] = set()
    pending = list(roots)
    while pending:
        name = pending.pop()
        if name in result:
            continue
        result.add(name)
        pending.extend(outgoing.get(name, ()))
        # The AST graph records `from pkg.module import ...`, not Python's
        # implicit execution of existing ancestor package initializers.
        parts = name.split(".")
        for size in range(1, len(parts)):
            parent = ".".join(parts[:size])
            if parent in modules and modules[parent].endswith("/__init__.py"):
                pending.append(parent)
    return result


def inspect_consumer_source_ownership(source_root: Path) -> dict[str, object]:
    """Inspect the two disjoint installed Python trees without executing code."""
    modules, edges, unresolved, unresolved_dynamic = python_inventory(source_root)
    offline = _closure(modules, edges, _OFFLINE)
    combined = _closure(modules, edges, _CLIENT_AND_DOMAIN)
    sdk_modules = {name for name in modules if name == "echelon_forge_sdk" or name.startswith("echelon_forge_sdk.")}
    # Check the whole maintained SDK, not only modules reached by today's
    # offline and connected import roots.
    sdk_closure = _closure(modules, edges, tuple(sorted(sdk_modules)))
    if sdk_closure != sdk_modules:
        raise ValueError(f"SDK source closure depends on CMO or other project owner: {sorted(sdk_closure - sdk_modules)}")
    required_paths = {modules[name] for name in sdk_modules}
    unresolved_required = [
        row for row in (*unresolved, *unresolved_dynamic) if row["path"] in required_paths
    ]
    if unresolved_required:
        raise ValueError(f"unresolved Consumer source import closure: {unresolved_required}")

    incoming: dict[str, set[str]] = {}
    for edge in edges:
        if edge.source not in sdk_modules and edge.target in sdk_modules:
            incoming.setdefault(edge.source, set()).add(edge.target)
    return {
        "offline_module_paths": {name: modules[name] for name in sorted(offline)},
        "additional_connected_client_and_domain_module_paths": {
            name: modules[name] for name in sorted(combined - offline)
        },
        "all_sdk_source_module_paths": sorted(required_paths),
        "retained_incumbent_importers": {
            name: sorted(targets) for name, targets in sorted(incoming.items())
        },
        "sdk_internal_source_closure": "passed",
        "standalone_distribution_qualified": False,
        "analysis_scope": (
            "Syntactically resolved internal imports in verified installed source, including "
            "deferred/type-checking references and package initializers; not computed dynamic "
            "imports, source-only tooling, runtime behavior or candidate wheel qualification."
        ),
    }


def main() -> int:
    from tests.architecture.build_system.consumer_sdk_distribution_probe import verify_pair

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cmo-wheel", type=Path, required=True)
    parser.add_argument("--sdk-wheel", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--source-archive", type=Path, required=True)
    args = parser.parse_args()
    report = verify_pair(args.root, args.cmo_wheel, args.sdk_wheel, args.source_archive, args.revision)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
