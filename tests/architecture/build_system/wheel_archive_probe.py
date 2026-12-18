"""Static wheel integrity and common source/resource scope qualification.

This checks archive membership, RECORD, and exact tracked common source bytes.
It deliberately does not import the native extension or qualify runtime support.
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
import zipfile

from tests.architecture.composition.authoring_owner_consumer import REPOSITORY_ONLY_RESOURCES
from tools.architecture.source_distribution_inventory import _digest, _git, _relative_parts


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
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    expected = [
        name for name in _git(
            root, "ls-tree", "-r", "-z", "--name-only", commit, "--", "python/__init__.py", "python/composition"
        ).decode("utf-8").split("\0")
        if name.endswith(".py")
    ]
    if not {"python/__init__.py", "python/composition/__init__.py"}.issubset(expected):
        raise ValueError("common source controls missing in selected revision")
    with zipfile.ZipFile(wheel) as archive:
        inventory = inspect_record(archive)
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
    with wheel.open("rb") as stream:
        wheel_sha256 = _digest(stream, "sha256")
    return {
        "wheel_archive_integrity": "passed",
        "revision": commit,
        "wheel_sha256": wheel_sha256,
        "record_hashed_members": len(inventory),
        "exact_common_source_members": {name: inventory[name][0] for name in sorted(expected)},
        "repository_only_resources_absent": len(excluded),
        "full_wheel_qualification": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--revision", default="HEAD")
    args = parser.parse_args()
    print(json.dumps(verify_common_source(args.root, args.wheel, args.revision, REPOSITORY_ONLY_RESOURCES), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
