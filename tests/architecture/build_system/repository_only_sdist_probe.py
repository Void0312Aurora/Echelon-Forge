"""Verify the specific repository-only resource scope of a real source archive.

This is a narrow absence check, not source-distribution or release acceptance.
Use the existing inventory to report every other omission, modification and
addition without granting a waiver.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from tests.architecture.composition.authoring_owner_consumer import REPOSITORY_ONLY_RESOURCES
from tools.architecture.source_distribution_inventory import compare_source_distribution


def verify_scope(
    inventory: dict[str, object],
    repository_only: tuple[str, ...],
    required_present: tuple[str, ...] = (),
) -> None:
    absent_tracked = set(inventory["missing_tracked"])
    unresolved = set(repository_only) - absent_tracked
    if unresolved:
        raise ValueError(
            "repository-only paths must be tracked and absent: "
            + ", ".join(sorted(unresolved))
        )
    differences = absent_tracked.union(
        inventory["changed_tracked_bytes"],
        inventory["changed_executable_mode"],
        inventory["additional_archive_files"],
    )
    changed_controls = set(required_present) & differences
    if changed_controls:
        raise ValueError(
            "required source controls are absent or altered: "
            + ", ".join(sorted(changed_controls))
        )
    unexpected = absent_tracked - set(repository_only)
    if unexpected:
        raise ValueError(
            "unadjudicated tracked archive omissions: "
            + ", ".join(sorted(unexpected))
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--revision", default="HEAD")
    args = parser.parse_args()
    controls = ("CMakeLists.txt", "pyproject.toml")
    inventory = compare_source_distribution(args.root, args.archive, args.revision)
    # Prove the positive controls belong to the exact Git tree, rather than
    # inferring existence from their absence in a list of discrepancies.
    for control in controls:
        kind = subprocess.check_output(
            ["git", "-C", str(args.root), "cat-file", "-t", f"{inventory['revision']}:{control}"],
            text=True,
        ).strip()
        if kind != "blob":
            raise ValueError(f"expected a tracked source file: {control}")
    verify_scope(inventory, REPOSITORY_ONLY_RESOURCES, controls)
    if set(inventory["additional_archive_files"]) != {"PKG-INFO"}:
        raise ValueError("archive additions must be exactly the backend-generated PKG-INFO")
    if inventory["changed_tracked_bytes"] or inventory["changed_executable_mode"]:
        raise ValueError("included tracked source bytes or executable modes differ from the Git tree")
    print(json.dumps({
        "repository_only_scope_check": "passed",
        "required_repository_only_paths": list(REPOSITORY_ONLY_RESOURCES),
        "required_source_controls": list(controls),
        "full_source_distribution_accepted": False,
        "inventory": inventory,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
