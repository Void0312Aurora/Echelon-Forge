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


REQUIRED_SOURCE_CONTROLS = ("CMakeLists.txt", "pyproject.toml")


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


def verify_production_archive_scope(
    root: Path, archive: Path | bytes, revision: str, repository_only: tuple[str, ...],
    *, expected_archive_sha256: str | None = None,
) -> dict[str, object]:
    """Apply the one strict qualification contract; generic inventory stays neutral."""
    inventory = compare_source_distribution(root, archive, revision)
    if expected_archive_sha256 is not None and inventory["archive_sha256"] != expected_archive_sha256:
        raise ValueError("source archive SHA-256 differs from producer receipt")
    # Prove the positive controls belong to the exact Git tree, rather than
    # inferring existence from their absence in a list of discrepancies.
    for control in REQUIRED_SOURCE_CONTROLS:
        result = subprocess.run(
            ["git", "-C", str(root), "cat-file", "-t", f"{inventory['revision']}:{control}"],
            text=True, capture_output=True, check=False,
        )
        if result.returncode != 0 or result.stdout.strip() != "blob":
            raise ValueError(f"expected a tracked source file: {control}")
    verify_scope(inventory, repository_only, REQUIRED_SOURCE_CONTROLS)
    if set(inventory["additional_archive_files"]) != {"PKG-INFO"}:
        raise ValueError("archive additions must be exactly the backend-generated PKG-INFO")
    if inventory["changed_tracked_bytes"] or inventory["changed_executable_mode"]:
        raise ValueError("source archive must contain exact scoped Git bytes/modes plus PKG-INFO")
    return inventory


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--revision", default="HEAD")
    args = parser.parse_args()
    inventory = verify_production_archive_scope(
        args.root, args.archive, args.revision, REPOSITORY_ONLY_RESOURCES,
    )
    print(json.dumps({
        "repository_only_scope_check": "passed",
        "required_repository_only_paths": list(REPOSITORY_ONLY_RESOURCES),
        "required_source_controls": list(REQUIRED_SOURCE_CONTROLS),
        "full_source_distribution_accepted": False,
        "inventory": inventory,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
