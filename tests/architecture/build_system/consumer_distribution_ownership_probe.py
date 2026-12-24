"""Audit a same-path Python Consumer SDK split against an exact cmo wheel.

This is an ownership/dependency diagnostic, not a wheel builder. The existing
production wheel probe verifies the selected archive first. The source-only
import graph then inventories the actual installed owner modules without
importing them. A same-path split is refused even if both wheels would contain
identical bytes: installation/uninstallation ownership and Python module
identity do not follow from byte equivalence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile

from tests.architecture.build_system.wheel_archive_probe import verify_production_wheel
from tests.architecture.composition.authoring_owner_consumer import REPOSITORY_ONLY_RESOURCES
from tools.architecture.dependency_inventory import DependencyEdge, python_inventory


_OFFLINE = ("python.consumer_sdk.offline",)
# These additional roots cover connected client and domain contracts.
# Account for source placement, never infer Host/transport qualification
# or operational service availability from static import inclusion.
_CLIENT_AND_DOMAIN = (*_OFFLINE, "python.consumer_sdk.transport",
                            "python.runtime_contracts.consumer_services")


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
    """Inspect the extracted production source members, not live imports.

    These paths are already owned by the verified incumbent wheel. The
    hypothetical split considered here retains those exact import paths;
    a real new namespace/owner migration must be adjudicated separately.
    """
    modules, edges, unresolved, unresolved_dynamic = python_inventory(source_root)
    offline = _closure(modules, edges, _OFFLINE)
    combined = _closure(modules, edges, _CLIENT_AND_DOMAIN)
    required_paths = {modules[name] for name in combined}
    unresolved_required = [
        row for row in (*unresolved, *unresolved_dynamic) if row["path"] in required_paths
    ]
    if unresolved_required:
        raise ValueError(f"unresolved Consumer source import closure: {unresolved_required}")

    incoming: dict[str, set[str]] = {}
    for edge in edges:
        if edge.source not in combined and edge.target in combined:
            incoming.setdefault(edge.source, set()).add(edge.target)
    return {
        "offline_module_paths": {name: modules[name] for name in sorted(offline)},
        "additional_connected_client_and_domain_module_paths": {
            name: modules[name] for name in sorted(combined - offline)
        },
        "overlapping_required_install_paths": sorted(required_paths),
        "retained_incumbent_importers": {
            name: sorted(targets) for name, targets in sorted(incoming.items())
        },
        "same_path_split": "refused",
        "standalone_distribution_qualified": False,
        "analysis_scope": (
            "Syntactically resolved internal imports in verified installed source, including "
            "deferred/type-checking references and package initializers; not computed dynamic "
            "imports, source-only tooling, runtime behavior or candidate wheel qualification."
        ),
    }


def qualify(
    root: Path, wheel: Path, revision: str, source_archive: Path | None = None,
) -> dict[str, object]:
    """Bind the ownership report to the actual verified production artifact."""
    report = verify_production_wheel(
        root, wheel, revision, REPOSITORY_ONLY_RESOURCES, source_archive,
    )
    with tempfile.TemporaryDirectory(prefix="ef-consumer-ownership-") as directory:
        source_root = Path(directory)
        # Read only the verified Python source members, never extract a wheel
        # wholesale or import its native code. Verify bytes again against the
        # selected receipt for the source observations used in this report.
        with zipfile.ZipFile(wheel) as archive:
            for path, expected in report["exact_installed_source_members"].items():
                if path.startswith(("python/", "gym_envs/")) and path.endswith(".py"):
                    raw = archive.read(path)
                    if hashlib.sha256(raw).hexdigest() != expected:
                        raise ValueError(f"selected wheel source member changed: {path}")
                    target = source_root / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(raw)
        ownership = inspect_consumer_source_ownership(source_root)
    return {
        "revision": report["revision"],
        "wheel_sha256": report["wheel_sha256"],
        "production_archive_scope": report["production_archive_scope"],
        **ownership,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--source-archive", type=Path)
    parser.add_argument("--require-disjoint", action="store_true",
                        help="fail if the same-path split has any incumbent-owned required path")
    args = parser.parse_args()
    report = qualify(args.root, args.wheel, args.revision, args.source_archive)
    print(json.dumps(report, indent=2))
    return int(args.require_disjoint and bool(report["overlapping_required_install_paths"]))


if __name__ == "__main__":
    raise SystemExit(main())
