"""Static wheel integrity and exact installed source/resource qualification.

The production check covers installed source roots, exact selected resources,
two native artifacts and backend metadata. Runtime remains a separate probe.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import stat
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

from python.composition.byte_facts import read_raw_file_snapshot
from tests.architecture.composition.authoring_owner_consumer import REPOSITORY_ONLY_RESOURCES
from tests.architecture.build_system.repository_only_sdist_probe import verify_production_archive_scope
from tests.architecture.build_system.source_only_sdist_probe import (
    PRODUCTION_RESOURCE_MEMBERS, PRODUCTION_SOURCE_ROOTS,
)
from tools.architecture.source_distribution_inventory import _git, _relative_parts


def inspect_record(archive: zipfile.ZipFile) -> dict[str, tuple[str, int]]:
    """Verify a backend-produced, SHA-256 RECORD against every regular member."""
    files: dict[str, zipfile.ZipInfo] = {}
    seen: set[str] = set()
    for member in archive.infolist():
        name = member.filename.removesuffix("/") if member.is_dir() else member.filename
        _relative_parts(name)
        if name in seen:
            raise ValueError(f"duplicate wheel member: {name}")
        seen.add(name)
        mode = member.external_attr >> 16
        allowed_type = stat.S_IFDIR if member.is_dir() else stat.S_IFREG
        if stat.S_IFMT(mode) not in (0, allowed_type):
            raise ValueError(f"unsupported wheel member: {name}")
        if not member.is_dir():
            files[name] = member
    for name in seen:
        if any(parent.as_posix() in files for parent in PurePosixPath(name).parents):
            raise ValueError(f"wheel file used as directory: {name}")
    records = [name for name in files if name.count("/") == 1 and name.endswith(".dist-info/RECORD")]
    if len(records) != 1:
        raise ValueError("expected exactly one wheel RECORD")
    record = records[0]
    entries: dict[str, tuple[str, str]] = {}
    with archive.open(record) as binary, io.TextIOWrapper(binary, encoding="utf-8", newline="") as text:
        for row in csv.reader(text):
            if len(row) != 3:
                raise ValueError("malformed wheel RECORD row")
            name, digest, size = row
            if name in entries:
                raise ValueError(f"duplicate wheel RECORD row: {name}")
            entries[name] = (digest, size)
    if set(entries) != set(files):
        raise ValueError("wheel RECORD inventory differs from regular members")
    if entries[record] != ("", ""):
        raise ValueError("wheel RECORD must not hash itself")

    result: dict[str, tuple[str, int]] = {}
    for name, member in files.items():
        if name == record:
            continue
        digest = hashlib.sha256()
        size = 0
        with archive.open(member) as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(chunk)
                digest.update(chunk)
        encoded = base64.urlsafe_b64encode(digest.digest()).decode("ascii").rstrip("=")
        if entries[name] != (f"sha256={encoded}", str(size)):
            raise ValueError(f"wheel RECORD digest/size mismatch: {name}")
        result[name] = (digest.hexdigest(), size)
    return result


def verify_common_source(
    root: Path, wheel: Path, revision: str, excluded: tuple[str, ...],
) -> dict[str, object]:
    report, _, _ = _verify_wheel_snapshot(root, wheel, revision, excluded)
    return report


def _verify_wheel_snapshot(
    root: Path, wheel: Path, revision: str, excluded: tuple[str, ...],
) -> tuple[dict[str, object], dict[str, tuple[str, int]], str]:
    """One source of the archive digest, common checks and complete member facts."""
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    expected = [
        name for name in _git(
            root, "ls-tree", "-r", "-z", "--name-only", commit, "--", "python/__init__.py", "python/composition"
        ).decode("utf-8").split("\0")
        if name.endswith(".py")
    ]
    if not {"python/__init__.py", "python/composition/__init__.py"}.issubset(expected):
        raise ValueError("common source controls missing in selected revision")
    snapshot = read_raw_file_snapshot(wheel)
    with zipfile.ZipFile(io.BytesIO(snapshot.data)) as archive:
        inventory = inspect_record(archive)
        record, = (name for name in archive.namelist() if name.count("/") == 1 and name.endswith(".dist-info/RECORD"))
    actual = {
        name for name in inventory if name.endswith(".py") and (
            name == "python/__init__.py" or name.startswith("python/composition/")
        )
    }
    if actual != set(expected):
        raise ValueError(f"wheel common source member inventory mismatch: {sorted(actual ^ set(expected))}")
    for name in expected:
        source = _git(root, "show", f"{commit}:{name}")
        if inventory[name] != (hashlib.sha256(source).hexdigest(), len(source)):
            raise ValueError(f"wheel common source differs from Git: {name}")
    if len(excluded) != len(set(excluded)):
        raise ValueError("repository-only resource expectation contains duplicates")
    if set(excluded) & inventory.keys():
        raise ValueError("repository-only resource present in wheel")
    tracked = set(_git(root, "ls-tree", "-r", "-z", "--name-only", commit).decode("utf-8").split("\0"))
    if not set(excluded).issubset(tracked):
        raise ValueError("repository-only resource is not tracked at selected revision")
    return {
        "wheel_archive_integrity": "passed",
        "revision": commit,
        "wheel_sha256": snapshot.sha256,
        "record_hashed_members": len(inventory),
        "exact_common_source_members": {name: inventory[name][0] for name in sorted(expected)},
        "repository_only_resources_absent": len(excluded),
        "full_wheel_qualification": False,
    }, inventory, record.rsplit("/", 1)[0]


def verify_production_wheel(
    root: Path, wheel: Path, revision: str, excluded: tuple[str, ...],
    source_archive: Path | None = None, *, expected_archive_sha256: str | None = None,
) -> dict[str, object]:
    """Bind every installed source/resource byte to Git, not just common code."""
    if source_archive is None and expected_archive_sha256 is not None:
        raise ValueError("source archive required for a producer digest")
    report, inventory, metadata_root = _verify_wheel_snapshot(root, wheel, revision, excluded)
    commit = report["revision"]
    entries = _git(root, "ls-tree", "-r", "-z", commit).split(b"\0")
    expected = {}
    for entry in entries:
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, kind, oid = metadata.decode("ascii").split()
        path = raw_path.decode("utf-8")
        if ((path.startswith(PRODUCTION_SOURCE_ROOTS) or path in PRODUCTION_RESOURCE_MEMBERS)
                and path not in excluded) or path == "LICENSE":
            if kind != "blob" or mode not in {"100644", "100755"}:
                raise ValueError(f"unsupported installed source entry: {path}")
            expected[path] = oid
    if "LICENSE" not in expected:
        raise ValueError("production source license is missing")
    if not PRODUCTION_RESOURCE_MEMBERS.issubset(expected):
        raise ValueError("production selected Policy resources missing in selected revision")
    actual_source = {
        name for name in inventory
        if name.startswith(PRODUCTION_SOURCE_ROOTS) or name in PRODUCTION_RESOURCE_MEMBERS
    }
    expected_source = set(expected) - {"LICENSE"}
    if actual_source != expected_source:
        raise ValueError(f"wheel installed source/resource inventory mismatch: {sorted(actual_source ^ expected_source)}")

    # Batch reads preserve exact Git object bytes without one process per member.
    process = subprocess.run(
        ["git", "-C", str(root), "cat-file", "--batch"],
        input="".join(oid + "\n" for oid in expected.values()).encode("ascii"),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    )
    stream = io.BytesIO(process.stdout)
    source_hashes = {}
    for path, oid in expected.items():
        header = stream.readline().decode("ascii").strip().split()
        if len(header) != 3 or header[:2] != [oid, "blob"]:
            raise ValueError(f"Git source object could not be read: {path}")
        raw = stream.read(int(header[2]))
        if len(raw) != int(header[2]) or stream.read(1) != b"\n":
            raise ValueError(f"truncated Git source object: {path}")
        member = f"{metadata_root}/licenses/LICENSE" if path == "LICENSE" else path
        facts = hashlib.sha256(raw).hexdigest(), len(raw)
        if inventory.get(member) != facts:
            raise ValueError(f"wheel installed source/resource differs from Git: {path}")
        source_hashes[member] = facts[0]

    extensions = [name for name in inventory if "/" not in name and name.startswith("ef_py.")
                  and name.endswith((".so", ".pyd"))]
    if len(extensions) != 1:
        raise ValueError("production wheel requires exactly one ef_py extension")
    backends = set(inventory) & {
        "ef_facade_backend.dll", "lib/libef_facade_backend.so", "lib/libef_facade_backend.dylib",
    }
    if len(backends) != 1 or extensions[0].endswith(".pyd") != ("ef_facade_backend.dll" in backends):
        raise ValueError("production wheel requires one platform-matched facade backend")
    generated = {f"{metadata_root}/METADATA", f"{metadata_root}/WHEEL"}
    permitted = set(source_hashes) | set(extensions) | backends | generated
    if set(inventory) != permitted:
        raise ValueError(f"unexpected or missing production wheel members: {sorted(set(inventory) ^ permitted)}")
    if not all(inventory[name][1] > 0 for name in set(extensions) | backends | generated):
        raise ValueError("production native artifacts and metadata must be nonempty")

    if source_archive is not None:
        source_inventory = verify_production_archive_scope(
            root, source_archive, commit, excluded, expected_archive_sha256=expected_archive_sha256,
        )
        report["source_archive_sha256"] = source_inventory["archive_sha256"]
        report["source_archive_producer_pin_verified"] = expected_archive_sha256 is not None
    report.update({
        "exact_installed_source_members": dict(sorted(source_hashes.items())),
        "native_artifacts": {name: {"sha256": inventory[name][0], "bytes": inventory[name][1]}
                             for name in sorted(set(extensions) | backends)},
        "production_archive_scope": "passed",
        "installed_runtime_qualified": False,
    })
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--source-archive", type=Path)
    parser.add_argument("--source-archive-sha256", help="Exact producer digest from the selected source stage")
    args = parser.parse_args()
    print(json.dumps(verify_production_wheel(
        args.root, args.wheel, args.revision, REPOSITORY_ONLY_RESOURCES, args.source_archive,
        expected_archive_sha256=args.source_archive_sha256,
    ), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
