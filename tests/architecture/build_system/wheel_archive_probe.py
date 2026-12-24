"""Static wheel integrity and exact installed source/resource qualification.

The production check covers all four installed source/resource roots, two native
artifacts and backend metadata. Import/runtime behavior remains a separate probe.
"""
from __future__ import annotations

import argparse
import base64
import csv
from email.parser import BytesParser
from email import policy
import hashlib
import io
import json
import stat
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

from tests.architecture.composition.authoring_owner_consumer import REPOSITORY_ONLY_RESOURCES
from tests.architecture.build_system.repository_only_sdist_probe import verify_production_archive_scope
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
            root, "ls-tree", "-r", "-z", "--name-only", commit, "--", "echelon_forge_sdk/__init__.py", "echelon_forge_sdk/composition"
        ).decode("utf-8").split("\0")
        if name.endswith(".py")
    ]
    if not {"echelon_forge_sdk/__init__.py", "echelon_forge_sdk/composition/__init__.py"}.issubset(expected):
        raise ValueError("common source controls missing in selected revision")
    with zipfile.ZipFile(wheel) as archive:
        inventory = inspect_record(archive)
    actual = {
        name for name in inventory if name.endswith(".py") and (
            name == "echelon_forge_sdk/__init__.py" or name.startswith("echelon_forge_sdk/composition/")
        )
    }
    if actual != set(expected):
        raise ValueError(f"wheel common source member inventory mismatch: {sorted(actual ^ set(expected))}")
    for name in expected:
        source = _git(root, "show", f"{commit}:{name}")
        if inventory[name] != (hashlib.sha256(source).hexdigest(), len(source)):
            raise ValueError(f"wheel common source differs from Git: {name}")
    return {
        **_base_receipt(root, wheel, commit, excluded, inventory),
        "exact_common_source_members": {name: inventory[name][0] for name in sorted(expected)},
    }


def _base_receipt(root, wheel, commit, excluded, inventory):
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
        "repository_only_resources_absent": len(excluded),
        "full_wheel_qualification": False,
    }


SDK_DISTRIBUTION = "echelon-forge-consumer-sdk"
SDK_VERSION = "0.2.0"


def verify_product_metadata(archive, metadata_root, *, sdk):
    metadata = BytesParser(policy=policy.default).parsebytes(archive.read(f"{metadata_root}/METADATA"))
    name = SDK_DISTRIBUTION if sdk else "cmo"
    if (metadata.get_all("Name") != [name] or metadata.get_all("Version") != [SDK_VERSION]):
        raise ValueError(f"{name} distribution name/version mismatch")
    requirements = metadata.get_all("Requires-Dist", [])
    if sdk:
        wheel = BytesParser(policy=policy.default).parsebytes(archive.read(f"{metadata_root}/WHEEL"))
        if requirements or wheel.get_all("Root-Is-Purelib") != ["true"] or wheel.get_all("Tag") != ["py3-none-any"]:
            raise ValueError("SDK must be pure Python with no runtime dependencies")
        if metadata.get_all("Requires-Python") != [">=3.10"]:
            raise ValueError("SDK Python compatibility metadata mismatch")
    else:
        sdk_requirements = [requirement for requirement in requirements
                            if requirement.casefold().startswith(SDK_DISTRIBUTION)]
        if sdk_requirements != [f"{SDK_DISTRIBUTION}=={SDK_VERSION}"]:
            raise ValueError("CMO requires exactly the matching SDK distribution")
    return {"distribution": name, "version": SDK_VERSION, "requires_dist": requirements}


def verify_production_wheel(
    root: Path, wheel: Path, revision: str, excluded: tuple[str, ...],
    source_archive: Path | None = None,
) -> dict[str, object]:
    """Bind every installed source/resource byte to Git, not just common code."""
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    source_roots = ("python/", "gym_envs/", "examples/config/", "scenarios/")
    entries = _git(root, "ls-tree", "-r", "-z", commit).split(b"\0")
    expected = {}
    for entry in entries:
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, kind, oid = metadata.decode("ascii").split()
        path = raw_path.decode("utf-8")
        if (path.startswith(source_roots) and path not in excluded) or path == "LICENSE":
            if kind != "blob" or mode not in {"100644", "100755"}:
                raise ValueError(f"unsupported installed source entry: {path}")
            expected[path] = oid
    if "LICENSE" not in expected:
        raise ValueError("production source license is missing")
    with zipfile.ZipFile(wheel) as archive:
        inventory = inspect_record(archive)
        records = [name for name in archive.namelist() if name.endswith(".dist-info/RECORD")]
        metadata_root = records[0].rsplit("/", 1)[0]
        product = verify_product_metadata(archive, metadata_root, sdk=False)
    report = _base_receipt(root, wheel, commit, excluded, inventory)
    actual_source = {name for name in inventory if name.startswith(source_roots)}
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
        source_inventory = verify_production_archive_scope(root, source_archive, commit, excluded)
        report["source_archive_sha256"] = source_inventory["archive_sha256"]
    report.update({
        **product,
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
    args = parser.parse_args()
    print(json.dumps(verify_production_wheel(
        args.root, args.wheel, args.revision, REPOSITORY_ONLY_RESOURCES, args.source_archive,
    ), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
