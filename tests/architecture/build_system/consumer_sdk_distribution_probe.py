"""Build and qualify the separately owned pure SDK from a verified EF sdist.

The existing Git-bound CMO archive and wheel verifiers remain authoritative.
The setuptools backend builds a distinct source distribution, then its wheel.
This driver does not install, generate, or duplicate a second canonical source tree.
"""
from __future__ import annotations

import argparse
from email import policy
from email.parser import BytesParser
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import venv
import zipfile

from tests.architecture.build_system.consumer_distribution_ownership_probe import inspect_consumer_source_ownership
from tests.architecture.build_system.repository_only_sdist_probe import verify_production_archive_scope
from tests.architecture.build_system.sdist_wheel_stage import extract_verified_source
from tests.architecture.build_system.wheel_archive_probe import (
    SDK_DISTRIBUTION, SDK_VERSION, inspect_record,
    verify_common_source, verify_product_metadata, verify_production_wheel,
)
from tests.architecture.composition.authoring_owner_consumer import REPOSITORY_ONLY_RESOURCES
from tools.architecture.source_distribution_inventory import _digest, _git, _relative_parts

PACKAGE = "echelon_forge_sdk"
STEM = SDK_DISTRIBUTION.replace("-", "_")
SDIST_NAME = f"{STEM}-{SDK_VERSION}"
METADATA_ROOT = f"{SDIST_NAME}.dist-info"
EGG_INFO = f"{STEM}.egg-info"


def _sha(path: Path) -> str:
    with path.open("rb") as stream:
        return _digest(stream, "sha256")


def _source_files(root: Path, commit: str) -> dict[str, str]:
    """Exact versioned product scope, including maintained package documentation."""
    files = {}
    for entry in _git(root, "ls-tree", "-r", "-z", commit, "--", PACKAGE, "sdk/python/pyproject.toml", "LICENSE").split(b"\0"):
        if not entry:
            continue
        props, raw_path = entry.split(b"\t", 1)
        mode, kind, _ = props.decode("ascii").split()
        path = raw_path.decode("utf-8")
        if mode != "100644" or kind != "blob":
            raise ValueError(f"unexpected non-regular SDK source: {path}")
        if path.startswith(PACKAGE + "/") and not path.endswith((".py", ".md")):
            raise ValueError(f"unqualified SDK package member: {path}")
        files[path] = hashlib.sha256(_git(root, "show", f"{commit}:{path}")).hexdigest()
    required = {"LICENSE", "sdk/python/pyproject.toml", f"{PACKAGE}/__init__.py"}
    required.update(f"{PACKAGE}/{name}/__init__.py" for name in ("composition", "contracts", "client"))
    if not required <= files.keys():
        raise ValueError("canonical SDK source controls missing")
    return files


def _stage_sources(source: Path, destination: Path, files: dict[str, str]) -> dict[str, str]:
    destination.mkdir(parents=True, exist_ok=False)
    staged = {}
    for relative, expected in files.items():
        incoming = source / relative
        name = "pyproject.toml" if relative == "sdk/python/pyproject.toml" else relative
        outgoing = destination / name
        if _sha(incoming) != expected:
            raise ValueError(f"SDK stage source differs from Git: {relative}")
        outgoing.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(incoming, outgoing)
        staged[name] = expected
    return staged


def _verify_sdk_sdist(archive: Path, staged: dict[str, str], destination: Path) -> Path:
    """Reject extra source, unsafe members and a backend-produced closure drift."""
    generated = {
        "PKG-INFO", "setup.cfg", f"{EGG_INFO}/PKG-INFO", f"{EGG_INFO}/SOURCES.txt",
        f"{EGG_INFO}/dependency_links.txt", f"{EGG_INFO}/top_level.txt",
    }
    seen = set()
    extracted = set()
    destination.mkdir(parents=True, exist_ok=False)
    with tarfile.open(archive, "r:*") as source:
        for member in source:
            parts = _relative_parts(member.name)
            if parts[0] != SDIST_NAME or member.name in seen:
                raise ValueError("invalid or duplicate SDK source archive member")
            seen.add(member.name)
            path = destination.joinpath(*parts)
            relative = "/".join(parts[1:])
            if member.isdir():
                # Directory entries do not expand the admitted file scope.
                if relative and not any(name.startswith(relative + "/") for name in (*staged, *generated)):
                    raise ValueError(f"unexpected SDK source directory: {relative}")
                path.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile() or relative not in {*staged, *generated}:
                raise ValueError(f"unexpected SDK source member: {relative}")
            data = source.extractfile(member).read()
            if relative in staged and hashlib.sha256(data).hexdigest() != staged[relative]:
                raise ValueError(f"SDK source archive differs from Git: {relative}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            extracted.add(relative)
    if extracted != set(staged) | generated:
        raise ValueError(f"SDK source archive inventory mismatch: {sorted(extracted ^ (set(staged) | generated))}")
    root = destination / SDIST_NAME
    for name in ("PKG-INFO", f"{EGG_INFO}/PKG-INFO"):
        metadata = BytesParser(policy=policy.default).parsebytes((root / name).read_bytes())
        if (metadata.get_all("Name") != [SDK_DISTRIBUTION] or metadata.get_all("Version") != [SDK_VERSION]
                or metadata.get_all("Requires-Dist", []) or metadata.get_all("Requires-Python") != [">=3.10"]):
            raise ValueError("SDK source metadata mismatch")
    return root


def verify_sdk_wheel(root: Path, wheel: Path, revision: str, source_archive: Path) -> dict[str, object]:
    """Verify exact pure wheel membership, bytes, metadata and RECORD."""
    report = verify_common_source(root, wheel, revision, REPOSITORY_ONLY_RESOURCES)
    commit = report["revision"]
    source_inventory = verify_production_archive_scope(root, source_archive, commit, REPOSITORY_ONLY_RESOURCES)
    files = _source_files(root, commit)
    expected = {name: digest for name, digest in files.items() if name.startswith(PACKAGE + "/")}
    expected[f"{METADATA_ROOT}/licenses/LICENSE"] = files["LICENSE"]
    generated = {f"{METADATA_ROOT}/{name}" for name in ("METADATA", "WHEEL", "top_level.txt")}
    with zipfile.ZipFile(wheel) as archive:
        inventory = inspect_record(archive)
        product = verify_product_metadata(archive, METADATA_ROOT, sdk=True)
        if archive.read(f"{METADATA_ROOT}/top_level.txt").decode().splitlines() != [PACKAGE]:
            raise ValueError("SDK top-level package metadata mismatch")
    if set(inventory) != set(expected) | generated:
        raise ValueError(f"unexpected or missing SDK wheel members: {sorted(set(inventory) ^ (set(expected) | generated))}")
    for name, digest in expected.items():
        if inventory[name][0] != digest:
            raise ValueError(f"SDK wheel source differs from Git: {name}")
    return {
        **report, **product,
        "sdk_archive_scope": "passed",
        "sdk_wheel_sha256": report["wheel_sha256"],
        "source_archive_sha256": source_inventory["archive_sha256"],
        "exact_sdk_source_members": dict(sorted(expected.items())),
        "full_wheel_qualification": True,
        "standalone_distribution_qualified": False,
    }


def _backend(source: Path, target: Path, operation: str) -> Path:
    target.mkdir(parents=True, exist_ok=False)
    subprocess.run([
        sys.executable, "-I", "-B", "-c",
        "import sys; from setuptools import build_meta; print(getattr(build_meta, sys.argv[1])(sys.argv[2]))",
        operation, str(target),
    ], cwd=source, check=True, stdout=sys.stderr)
    outputs = list(target.iterdir())
    if len(outputs) != 1 or not outputs[0].is_file():
        raise ValueError("setuptools must produce exactly one selected SDK archive")
    return outputs[0]


def build(root: Path, source_archive: Path, stage: Path, revision: str) -> dict[str, object]:
    root = root.resolve(strict=True)
    stage = stage.resolve()
    if stage.is_relative_to(root) or root.is_relative_to(stage):
        raise ValueError("SDK staging must be outside the checkout")
    stage.mkdir(parents=True, exist_ok=False)
    source, inventory = extract_verified_source(root, source_archive, stage / "ef-source", revision,
                                                REPOSITORY_ONLY_RESOURCES)
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    staged = _stage_sources(source, stage / "sdk-source", _source_files(root, commit))
    sdk_sdist = _backend(stage / "sdk-source", stage / "sdist", "build_sdist")
    sdk_source = _verify_sdk_sdist(sdk_sdist, staged, stage / "sdk-extracted")
    wheel = _backend(sdk_source, stage / "wheel", "build_wheel")
    receipt = verify_sdk_wheel(root, wheel, commit, source_archive)
    if receipt["source_archive_sha256"] != inventory["archive_sha256"]:
        raise ValueError("verified EF source archive changed during SDK build")
    return {
        **receipt, "sdk_wheel": str(wheel), "sdk_source_archive": str(sdk_sdist),
        "sdk_source_archive_sha256": _sha(sdk_sdist), "exact_sdk_sdist_inputs": staged,
    }


def verify_pair(root: Path, cmo_wheel: Path, sdk_wheel: Path, source_archive: Path, revision: str) -> dict[str, object]:
    cmo = verify_production_wheel(root, cmo_wheel, revision, REPOSITORY_ONLY_RESOURCES, source_archive)
    sdk = verify_sdk_wheel(root, sdk_wheel, revision, source_archive)
    if cmo["source_archive_sha256"] != sdk["source_archive_sha256"] or cmo["revision"] != sdk["revision"]:
        raise ValueError("paired wheel source provenance mismatch")
    with zipfile.ZipFile(cmo_wheel) as cmo_archive, zipfile.ZipFile(sdk_wheel) as sdk_archive:
        overlap = set(inspect_record(cmo_archive)) & set(inspect_record(sdk_archive))
        if overlap:
            raise ValueError(f"paired wheels have overlapping install paths: {sorted(overlap)}")
    import tempfile
    with tempfile.TemporaryDirectory(prefix="ef-sdk-ownership-") as directory:
        source_root = Path(directory)
        for wheel, receipt, key in (
            (cmo_wheel, cmo, "exact_installed_source_members"),
            (sdk_wheel, sdk, "exact_sdk_source_members"),
        ):
            with zipfile.ZipFile(wheel) as archive:
                for name, digest in receipt[key].items():
                    if name.endswith(".py"):
                        raw = archive.read(name)
                        if hashlib.sha256(raw).hexdigest() != digest:
                            raise ValueError(f"selected wheel source member changed: {name}")
                        target = source_root / name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(raw)
        ownership = inspect_consumer_source_ownership(source_root)
    return {**ownership, "revision": sdk["revision"],
            "source_archive_sha256": sdk["source_archive_sha256"],
            "cmo_wheel_sha256": cmo["wheel_sha256"], "sdk_wheel_sha256": sdk["wheel_sha256"],
            "disjoint_wheel_ownership": "passed", "installed_runtime_qualified": False}


def qualify_install(cmo_wheel: Path, cmo_receipt: Path, sdk_wheel: Path,
                    sdk_receipt: Path, stage: Path) -> dict[str, object]:
    """Actual pip lifecycle matrix, using the existing isolated receipt probe."""
    stage = stage.resolve()
    checkout = Path(__file__).resolve().parents[3]
    if stage.is_relative_to(checkout) or checkout.is_relative_to(stage):
        raise ValueError("install qualification must be outside the checkout")
    stage.mkdir(parents=True, exist_ok=False)
    probe = Path(__file__).with_name("source_only_sdist_probe.py").resolve()
    sdk_args = ["--sdk-wheel", str(sdk_wheel.resolve(strict=True)), "--sdk-receipt", str(sdk_receipt.resolve(strict=True))]
    pair_args = ["--installed-wheel", str(cmo_wheel.resolve(strict=True)), "--receipt", str(cmo_receipt.resolve(strict=True))]
    results = {}
    for order in ("sdk-first", "cmo-first", "resolver"):
        environment = stage / order
        venv.EnvBuilder(with_pip=True).create(environment)
        executable = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")

        def run(*args, expected=0):
            result = subprocess.run([str(executable), "-I", "-B", *args], cwd=stage,
                                    text=True, capture_output=True, check=False)
            if (result.returncode == 0) != (expected == 0):
                raise RuntimeError(f"unexpected install qualification result: {args}\n{result.stdout}\n{result.stderr}")
            return result.stdout + result.stderr

        def pip(*args, expected=0):
            return run("-m", "pip", "--disable-pip-version-check", *args, expected=expected)

        def install(wheel):
            pip("install", "--no-deps", "--no-index", str(wheel.resolve(strict=True)))

        def sdk_probe(paired=False, resolver_report=None):
            report_args = ["--sdk-install-report", str(resolver_report)] if resolver_report is not None else []
            return json.loads(run(str(probe), *sdk_args, *(pair_args if paired else []), *report_args))

        resolver_report = None

        if order == "resolver":
            empty = stage / "empty-wheelhouse"
            empty.mkdir()
            wheelhouse = stage / "wheelhouse"
            wheelhouse.mkdir()
            shutil.copyfile(sdk_wheel, wheelhouse / sdk_wheel.name)
            missing = pip("install", "--no-index", "--find-links", str(empty),
                          str(cmo_wheel.resolve(strict=True)), expected=1)
            if SDK_DISTRIBUTION not in missing.casefold():
                raise RuntimeError("resolver without SDK did not identify missing dependency")
            resolver_report = stage / "resolver-install-report.json"
            pip("install", "--no-index", "--find-links", str(wheelhouse),
                "--report", str(resolver_report), str(cmo_wheel.resolve(strict=True)))
        elif order == "sdk-first":
            install(sdk_wheel)
            pip("check")
            standalone = sdk_probe()
            install(cmo_wheel)
        else:
            install(cmo_wheel)
            missing = pip("check", expected=1)
            if SDK_DISTRIBUTION not in missing.casefold():
                raise RuntimeError("CMO alone did not report its required SDK")
            install(sdk_wheel)
        pip("check")
        paired = sdk_probe(paired=True, resolver_report=resolver_report)
        pip("uninstall", "-y", SDK_DISTRIBUTION)
        missing = pip("check", expected=1)
        if SDK_DISTRIBUTION not in missing.casefold():
            raise RuntimeError("forced SDK removal did not report missing dependency")
        failure = run("-c", "import echelon_forge_sdk", expected=1)
        if "ModuleNotFoundError" not in failure:
            raise RuntimeError("removed SDK remained importable or failed unexpectedly")
        install(sdk_wheel)
        pip("check")
        recovered = sdk_probe(paired=True)
        pip("uninstall", "-y", "cmo")
        pip("check")
        remaining = sdk_probe()
        results[order] = {"paired": paired, "sdk_uninstall_detected": True,
                          "paired_recovered": recovered, "sdk_after_cmo_uninstall": remaining}
        if order == "sdk-first":
            results[order]["standalone"] = standalone
        if order == "resolver":
            results[order]["missing_wheel_refused"] = True
    return {"install_lifecycle_matrix": "passed", "results": results, "native_or_domain_runtime_qualified": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    operations = parser.add_subparsers(dest="operation", required=True)
    builder = operations.add_parser("build")
    pair = operations.add_parser("verify-pair")
    matrix = operations.add_parser("qualify-install")
    for command in (builder, pair):
        command.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
        command.add_argument("--revision", default="HEAD")
        command.add_argument("--source-archive", type=Path, required=True)
    builder.add_argument("--stage", type=Path, required=True)
    builder.add_argument("--receipt", type=Path, required=True)
    for command in (pair, matrix):
        command.add_argument("--cmo-wheel", type=Path, required=True)
        command.add_argument("--sdk-wheel", type=Path, required=True)
    matrix.add_argument("--cmo-receipt", type=Path, required=True)
    matrix.add_argument("--sdk-receipt", type=Path, required=True)
    matrix.add_argument("--stage", type=Path, required=True)
    args = parser.parse_args()
    if args.operation == "build":
        result = build(args.root, args.source_archive, args.stage, args.revision)
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        args.receipt.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    elif args.operation == "verify-pair":
        result = verify_pair(args.root, args.cmo_wheel, args.sdk_wheel, args.source_archive, args.revision)
    else:
        result = qualify_install(args.cmo_wheel, args.cmo_receipt, args.sdk_wheel, args.sdk_receipt, args.stage)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
