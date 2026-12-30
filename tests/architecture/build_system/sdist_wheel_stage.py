"""Prepare one verified extracted source archive for a production wheel build.

This is a CI qualification driver, not a package/resource API. The later wheel
step must build the returned source_root, not the original Git checkout.
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

from tests.architecture.build_system.repository_only_sdist_probe import verify_production_archive_scope
from tests.architecture.composition.authoring_owner_consumer import REPOSITORY_ONLY_RESOURCES
from tools.architecture.source_distribution_inventory import _git, _relative_parts, _tracked_files


def extract_verified_source(
    root: Path, archive: Path, destination: Path, revision: str,
    excluded: tuple[str, ...],
    *, expected_archive_sha256: str | None = None,
) -> tuple[Path, dict[str, object]]:
    # Do not reopen the location after admission: it may now name another build.
    data = archive.read_bytes()
    inventory = verify_production_archive_scope(
        root, data, revision, excluded, expected_archive_sha256=expected_archive_sha256,
    )
    destination.mkdir(parents=True, exist_ok=False)
    # The inventory has already rejected links, unsafe/duplicate members and
    # multiple roots. Copy regular bytes only; preserve executable mode.
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as source:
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


def _materialize_revision(root: Path, revision: str, destination: Path) -> None:
    """Write the raw Git blobs of one revision; the archive inventory re-verifies them.

    Reading blobs avoids untracked files, checkout filters and export attributes.
    """
    tracked = _tracked_files(root, revision)
    batch = subprocess.run(
        ["git", "-C", str(root), "cat-file", "--batch"], check=True, stdout=subprocess.PIPE,
        input="".join(f"{oid}\n" for oid, _ in tracked.values()).encode("ascii"),
    ).stdout
    offset = 0
    for name, (oid, executable) in tracked.items():
        start = batch.index(b"\n", offset) + 1
        found, kind, size = batch[offset:start].split()
        if (found.decode("ascii"), kind) != (oid, b"blob"):
            raise ValueError(f"cannot read Git blob {oid} for {name!r}")
        path = destination.joinpath(*_relative_parts(name))
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(batch[start:start + int(size)])
        path.chmod(0o755 if executable else 0o644)
        offset = start + int(size) + 1


def _build_from_revision(root: Path, revision: str, stage: Path) -> Path:
    archives = stage / "archive"
    archives.mkdir()
    with tempfile.TemporaryDirectory(prefix="source-input-", dir=stage) as temp:
        source = Path(temp) / "source"
        _materialize_revision(root, revision, source)
        subprocess.run(
            [sys.executable, "-I", "-B", "-c",
             "from scikit_build_core.build import build_sdist; import sys; print(build_sdist(sys.argv[1]))",
             str(archives)], cwd=source, check=True,
        )
    candidates = list(archives.glob("*.tar.gz"))
    if len(candidates) != 1:
        raise ValueError("backend must build exactly one source distribution")
    return candidates[0]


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
    if _git(root, "status", "--porcelain=v1", "--untracked-files=no"):
        raise ValueError("source staging requires the selected clean tracked Git tree")
    expected_archive_sha256 = None
    if args.source_archive is not None:
        archive = args.source_archive.resolve(strict=True)
        producer = json.loads(args.source_receipt.read_text(encoding="utf-8"))
        if producer["revision"] != revision or producer["tree"] != tree:
            raise ValueError("source archive producer must use the same Git revision/tree")
        producer_inventory = producer.get("inventory")
        expected_archive_sha256 = (
            producer_inventory.get("archive_sha256") if isinstance(producer_inventory, dict) else None
        )
        if (not isinstance(expected_archive_sha256, str)
                or re.fullmatch(r"[0-9a-f]{64}", expected_archive_sha256) is None):
            raise ValueError("producer receipt requires a canonical 64-hex SHA-256")
    stage = args.stage.resolve()
    if stage.is_relative_to(root) or root.is_relative_to(stage):
        raise ValueError("source staging must be outside the checkout")
    stage.mkdir(parents=True, exist_ok=False)
    outside = stage / "outside"
    outside.mkdir()
    if args.source_archive is None:
        archive = _build_from_revision(root, revision, stage)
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
                "CMO_SDIST_PATH": archive, "CMO_SDIST_SHA256": inventory["archive_sha256"],
                "CMO_SDIST_ROOT": source, "CMO_SDIST_OUTSIDE": outside,
            }.items():
                stream.write(f"{name}={value}\n")
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
