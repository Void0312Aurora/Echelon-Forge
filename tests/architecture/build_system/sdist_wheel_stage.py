"""Prepare one verified extracted source archive for a production wheel build.

This is a CI qualification driver, not a package/resource API. The later wheel
step must build the returned source_root, not the original Git checkout.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

from tests.architecture.build_system.repository_only_sdist_probe import verify_scope
from tests.architecture.composition.authoring_owner_consumer import REPOSITORY_ONLY_RESOURCES
from tools.architecture.source_distribution_inventory import (
    _git, _relative_parts, compare_source_distribution,
)


def extract_verified_source(
    root: Path, archive: Path, destination: Path, revision: str,
    excluded: tuple[str, ...],
    *, expected_archive_sha256: str | None = None,
) -> tuple[Path, dict[str, object]]:
    inventory = compare_source_distribution(root, archive, revision)
    verify_scope(inventory, excluded, ("CMakeLists.txt", "pyproject.toml"))
    if (inventory["additional_archive_files"] != ["PKG-INFO"]
            or inventory["changed_tracked_bytes"] or inventory["changed_executable_mode"]):
        raise ValueError("source archive must contain exact scoped Git bytes/modes plus PKG-INFO")
    if (expected_archive_sha256 is not None
            and inventory["archive_sha256"] != expected_archive_sha256):
        raise ValueError("source archive SHA-256 differs from producer receipt")
    destination.mkdir(parents=True, exist_ok=False)
    # The inventory has already rejected links, unsafe/duplicate members and
    # multiple roots. Copy regular bytes only; preserve executable mode.
    with tarfile.open(archive, "r:*") as source:
        for member in source:
            parts = _relative_parts(member.name)
            path = destination.joinpath(*parts)
            if member.isdir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                raise ValueError(f"unsupported source member: {member.name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as incoming, path.open("xb") as outgoing:
                shutil.copyfileobj(incoming, outgoing)
            path.chmod(member.mode & 0o777)
    roots = list(destination.iterdir())
    if len(roots) != 1 or not roots[0].is_dir() or (roots[0] / ".git").exists():
        raise ValueError("source archive must extract to one non-Git source root")
    return roots[0], inventory


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--github-env", type=Path)
    parser.add_argument("--source-archive", type=Path)
    parser.add_argument("--source-receipt", type=Path)
    args = parser.parse_args()
    if (args.source_archive is None) != (args.source_receipt is None):
        parser.error("--source-archive and --source-receipt must be supplied together")
    root = args.root.resolve(strict=True)
    revision = _git(root, "rev-parse", "HEAD").decode("ascii").strip()
    tree = _git(root, "rev-parse", "HEAD^{tree}").decode("ascii").strip()
    if _git(root, "diff", "--name-only", "HEAD"):
        raise ValueError("source staging requires the selected clean tracked Git tree")
    expected_archive_sha256 = None
    if args.source_archive is not None:
        archive = args.source_archive.resolve(strict=True)
        producer = json.loads(args.source_receipt.read_text(encoding="utf-8"))
        if producer["revision"] != revision or producer["tree"] != tree:
            raise ValueError("source archive producer must use the same Git revision/tree")
        expected_archive_sha256 = producer["inventory"]["archive_sha256"]
    stage = args.stage.resolve()
    if stage.is_relative_to(root) or root.is_relative_to(stage):
        raise ValueError("source staging must be outside the checkout")
    stage.mkdir(parents=True, exist_ok=False)
    outside = stage / "outside"
    outside.mkdir()
    if args.source_archive is None:
        archives = stage / "archive"
        archives.mkdir()
        subprocess.run(
            [sys.executable, "-I", "-B", "-c",
             "from scikit_build_core.build import build_sdist; import sys; print(build_sdist(sys.argv[1]))",
             str(archives)], cwd=root, check=True,
        )
        candidates = list(archives.glob("*.tar.gz"))
        if len(candidates) != 1:
            raise ValueError("backend must build exactly one source distribution")
        archive = candidates[0]
    source, inventory = extract_verified_source(
        root, archive, stage / "extracted", revision, REPOSITORY_ONLY_RESOURCES,
        expected_archive_sha256=expected_archive_sha256,
    )
    receipt = {
        "revision": revision,
        "tree": tree,
        "source_archive": str(archive), "source_root": str(source), "outside": str(outside),
        "source_archive_origin": "backend" if args.source_archive is None else "verified-handoff",
        "repository_only_scope_check": "passed",
        "required_repository_only_paths": list(REPOSITORY_ONLY_RESOURCES),
        "inventory": inventory, "production_wheel_built": False,
    }
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    if args.github_env:
        with args.github_env.open("a", encoding="utf-8") as stream:
            for name, value in {
                "CMO_SDIST_PATH": archive, "CMO_SDIST_ROOT": source, "CMO_SDIST_OUTSIDE": outside,
            }.items():
                stream.write(f"{name}={value}\n")
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
