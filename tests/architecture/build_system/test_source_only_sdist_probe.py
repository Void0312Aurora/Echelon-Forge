from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import venv
from pathlib import Path

import pytest

from tests.architecture.build_system.source_only_sdist_probe import (
    CONNECTED_CLIENT_MODULES,
    OFFLINE_CONSUMER_MODULES,
)


ROOT = Path(__file__).resolve().parents[3]
PROBE = Path("tests/architecture/build_system/source_only_sdist_probe.py")


@pytest.fixture
def extracted_root(tmp_path: Path) -> Path:
    """A small stand-in for an extracted artifact; real sdist is checked in CI."""
    root = tmp_path / "extracted"
    (root / "python").mkdir(parents=True)
    shutil.copytree(ROOT / "echelon_forge_sdk", root / "echelon_forge_sdk", ignore=shutil.ignore_patterns("__pycache__"))
    (root / PROBE).parent.mkdir(parents=True)
    shutil.copyfile(ROOT / PROBE, root / PROBE)
    (root / "PKG-INFO").write_text("Metadata-Version: 2.1\nName: sample\n", encoding="utf-8")
    return root


def _run(root: Path, cwd: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *flags, str(root / PROBE), str(root)],
        cwd=cwd, text=True, capture_output=True, check=False,
    )


def test_actual_common_module_origins_and_behavior(extracted_root: Path) -> None:
    result = _run(extracted_root, extracted_root.parent, "-I", "-S", "-B")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["source_only_composition"] == "passed"
    assert report["source_only_offline_consumer"] == "passed"
    assert report["source_only_connected_client_import"] == "passed"
    assert report["loaded_connected_client_modules"] == CONNECTED_CLIENT_MODULES
    assert "echelon_forge_sdk.contracts.consumer_operations" in report["loaded_full_sdk_modules"]
    assert report["loaded_consumer_modules"] == OFFLINE_CONSUMER_MODULES
    assert not report["wheel_or_domain_runtime_qualified"]
    assert report["loaded_project_modules"]["echelon_forge_sdk.composition.paths"] == "echelon_forge_sdk/composition/paths.py"
    assert set(report["loaded_project_modules"]) == {
        "echelon_forge_sdk", "echelon_forge_sdk.composition",
        *(f"echelon_forge_sdk.composition.{p.stem}" for p in (extracted_root / "echelon_forge_sdk/composition").glob("*.py")
          if p.name != "__init__.py"),
    }


@pytest.mark.parametrize(
    ("flags", "inside", "expected"),
    [
        (("-S", "-B"), False, "isolated interpreter"),
        (("-I", "-S", "-B"), True, "outside the source tree"),
    ],
)
def test_rejects_nonisolated_invocation(
    extracted_root: Path, flags: tuple[str, ...], inside: bool, expected: str,
) -> None:
    cwd = extracted_root if inside else extracted_root.parent
    result = _run(extracted_root, cwd, *flags)
    assert result.returncode != 0
    assert expected in result.stderr


def test_rejects_transitive_nonstdlib_import(extracted_root: Path) -> None:
    (extracted_root / "foreign_fixture.py").write_text("VALUE = 1\n", encoding="utf-8")
    with (extracted_root / "echelon_forge_sdk/composition/__init__.py").open("a", encoding="utf-8") as stream:
        stream.write("\nimport foreign_fixture\n")
    result = _run(extracted_root, extracted_root.parent, "-I", "-S", "-B")
    assert result.returncode != 0
    assert "unexpected non-stdlib import: foreign_fixture" in result.stderr


def test_rejects_archive_shadowing_a_stdlib_module(extracted_root: Path) -> None:
    (extracted_root / "statistics.py").write_text("VALUE = 1\n", encoding="utf-8")
    with (extracted_root / "echelon_forge_sdk/composition/__init__.py").open("a", encoding="utf-8") as stream:
        stream.write("\nimport statistics\n")
    result = _run(extracted_root, extracted_root.parent, "-I", "-S", "-B")
    assert result.returncode != 0
    assert "stdlib import was shadowed by source archive: statistics" in result.stderr


@pytest.fixture
def installed_fixture(extracted_root: Path) -> tuple[Path, Path, Path, Path]:
    """Simulate installer metadata in a fresh venv; CI additionally installs the real wheel."""
    outside = extracted_root.parent
    venv_path = outside / "venv"
    venv.EnvBuilder(with_pip=False).create(venv_path)
    executable = venv_path / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    root = Path(subprocess.check_output(
        [str(executable), "-I", "-c", 'import sysconfig; print(sysconfig.get_path("purelib"))'],
        text=True,
    ).strip())
    shutil.copytree(extracted_root / "echelon_forge_sdk", root / "echelon_forge_sdk")
    dist = root / "echelon_forge_consumer_sdk-0.2.0.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text("Metadata-Version: 2.1\nName: echelon-forge-consumer-sdk\nVersion: 0.2.0\n", encoding="utf-8")
    wheel = outside / "sample.whl"
    wheel.write_bytes(b"synthetic artifact")
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    (dist / "direct_url.json").write_text(
        json.dumps({"archive_info": {"hashes": {"sha256": digest}}}), encoding="utf-8",
    )
    files = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (root / "echelon_forge_sdk").rglob("*.py")
        if path == root / "echelon_forge_sdk/__init__.py" or path.is_relative_to(root / "echelon_forge_sdk/composition")
    }
    license_file = dist / "licenses/LICENSE"
    license_file.parent.mkdir()
    license_file.write_text("license", encoding="utf-8")
    all_files = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (root / "echelon_forge_sdk").rglob("*") if path.is_file()
    }
    all_files[license_file.relative_to(root).as_posix()] = hashlib.sha256(license_file.read_bytes()).hexdigest()
    (dist / "RECORD").write_text("".join(f"{name},,\n" for name in all_files), encoding="utf-8")
    receipt = outside / "wheel-receipt.json"
    receipt.write_text(json.dumps({
        "wheel_archive_integrity": "passed", "sdk_archive_scope": "passed", "wheel_sha256": digest,
        "distribution": "echelon-forge-consumer-sdk", "version": "0.2.0", "requires_dist": [],
        "revision": "test", "source_archive_sha256": "test",
        "exact_common_source_members": files, "exact_sdk_source_members": all_files,
    }), encoding="utf-8")
    return executable, wheel, receipt, root


def _run_installed(extracted_root: Path, fixture: tuple[Path, Path, Path, Path]) -> subprocess.CompletedProcess[str]:
    executable, wheel, receipt, _ = fixture
    pair_receipt = extracted_root.parent / "cmo-receipt.json"
    args = ["--installed-wheel", str(extracted_root.parent / "cmo.whl"), "--receipt", str(pair_receipt)] if pair_receipt.exists() else []
    return subprocess.run(
        [str(executable), "-I", "-B", str(extracted_root / PROBE),
         "--sdk-wheel", str(wheel), "--sdk-receipt", str(receipt), *args],
        cwd=extracted_root.parent, text=True, capture_output=True, check=False,
    )


def test_installed_mode_verifies_common_module_origins(
    extracted_root: Path, installed_fixture: tuple[Path, Path, Path, Path],
) -> None:
    result = _run_installed(extracted_root, installed_fixture)
    assert result.returncode == 0, result.stderr
    receipt = json.loads(result.stdout)
    assert receipt["installed_common_composition"] == "passed"
    assert not receipt["native_or_domain_runtime_qualified"]
    assert receipt["installed_offline_consumer"] == "passed"
    assert receipt["installed_connected_client_import"] == "passed"
    assert receipt["standalone_sdk_installed"]
    assert receipt["loaded_project_modules"]["echelon_forge_sdk.composition.identity"] == "echelon_forge_sdk/composition/identity.py"


@pytest.mark.parametrize("startup_module", ["sitecustomize", "foreign_startup"])
def test_installed_mode_rejects_nonstdlib_startup_hooks(
    extracted_root: Path,
    installed_fixture: tuple[Path, Path, Path, Path],
    startup_module: str,
) -> None:
    _, _, _, site = installed_fixture
    (site / f"{startup_module}.py").write_text("STARTUP_MARKER = True\n", encoding="utf-8")
    if startup_module != "sitecustomize":
        (site / "foreign_startup.pth").write_text(f"import {startup_module}\n", encoding="utf-8")

    result = _run_installed(extracted_root, installed_fixture)

    assert result.returncode != 0
    assert "installed interpreter was not fresh" in result.stderr
    assert startup_module in result.stderr


def test_installed_mode_rejects_modified_source(
    extracted_root: Path, installed_fixture: tuple[Path, Path, Path, Path],
) -> None:
    _, _, _, site = installed_fixture
    with (site / "echelon_forge_sdk/composition/paths.py").open("a", encoding="utf-8") as stream:
        stream.write("# modified\n")
    result = _run_installed(extracted_root, installed_fixture)
    assert result.returncode != 0
    assert "installed product source/resource differs from wheel" in result.stderr


def _production_receipt(fixture: tuple[Path, Path, Path, Path]) -> tuple[Path, Path]:
    _, _, _, root = fixture
    data = root / "examples/config/database/sample.json"
    data.parent.mkdir(parents=True)
    data.write_bytes(b'{"units":[]}\n')
    dist = root / "cmo-0.2.0.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text("Metadata-Version: 2.1\nName: cmo\nVersion: 0.2.0\n"
                                  "Requires-Dist: echelon-forge-consumer-sdk==0.2.0\n", encoding="utf-8")
    license_file = dist / "licenses/LICENSE"
    license_file.parent.mkdir()
    license_file.write_text("license", encoding="utf-8")
    # The test receipt stays synthetic; qualification uses real installed wheels.
    wheel = fixture[1].parent / "cmo.whl"
    wheel.write_bytes(b"synthetic cmo wheel")
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    (dist / "direct_url.json").write_text(json.dumps({"archive_info": {"hashes": {"sha256": digest}}}), encoding="utf-8")
    files = {item.relative_to(root).as_posix(): hashlib.sha256(item.read_bytes()).hexdigest()
             for item in (data, license_file)}
    (dist / "RECORD").write_text("".join(f"{name},,\n" for name in files), encoding="utf-8")
    report = {
        "wheel_archive_integrity": "passed", "production_archive_scope": "passed",
        "distribution": "cmo", "version": "0.2.0", "requires_dist": ["echelon-forge-consumer-sdk==0.2.0"],
        "revision": "test", "source_archive_sha256": "test", "wheel_sha256": digest,
        "exact_installed_source_members": files, "native_artifacts": {},
    }
    receipt = wheel.parent / "cmo-receipt.json"
    receipt.write_text(json.dumps(report), encoding="utf-8")
    return receipt, data


def test_installed_mode_verifies_complete_production_members_when_supplied(
    extracted_root: Path, installed_fixture: tuple[Path, Path, Path, Path],
) -> None:
    _production_receipt(installed_fixture)
    result = _run_installed(extracted_root, installed_fixture)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["verified_installed_production_source_members"] > 1
    assert report["installed_offline_consumer"] == "passed"
    assert report["installed_connected_client_import"] == "passed"
    assert report["loaded_connected_client_modules"] == CONNECTED_CLIENT_MODULES
    assert "echelon_forge_sdk.contracts.consumer_operations" in report["loaded_full_sdk_modules"]
    assert report["loaded_consumer_modules"] == OFFLINE_CONSUMER_MODULES


@pytest.mark.parametrize("change", ["modify", "omit", "extra"])
def test_installed_mode_rejects_production_resource_drift(
    extracted_root: Path, installed_fixture: tuple[Path, Path, Path, Path], change: str,
) -> None:
    _, data = _production_receipt(installed_fixture)
    if change == "modify":
        data.write_bytes(b"changed")
    elif change == "omit":
        data.unlink()
    else:
        (data.parent / "extra.json").write_bytes(b"extra")
    result = _run_installed(extracted_root, installed_fixture)
    assert result.returncode != 0
    assert "installed product source/resource" in result.stderr


def test_consumer_probe_rejects_new_owner_dependency(extracted_root: Path) -> None:
    (extracted_root / "python/owner_fixture.py").write_text("VALUE = 1\n", encoding="utf-8")
    with (extracted_root / "echelon_forge_sdk/client/offline.py").open("a", encoding="utf-8") as stream:
        stream.write("\nimport python.owner_fixture\n")
    result = _run(extracted_root, extracted_root.parent, "-I", "-S", "-B")
    assert result.returncode != 0
    assert "unexpected consumer dependency: python" in result.stderr


def test_connected_import_probe_rejects_implicit_provider(extracted_root: Path) -> None:
    (extracted_root / "foreign_provider.py").write_text("VALUE = 1\n", encoding="utf-8")
    with (extracted_root / CONNECTED_CLIENT_MODULES["echelon_forge_sdk.client.transport"]).open(
        "a", encoding="utf-8",
    ) as stream:
        stream.write("\nimport foreign_provider\n")
    result = _run(extracted_root, extracted_root.parent, "-I", "-S", "-B")
    assert result.returncode != 0
    assert "unexpected consumer dependency: foreign_provider" in result.stderr


@pytest.mark.parametrize("change", ["none", "direct", "requested", "hash", "version", "missing", "duplicate"])
def test_pip_resolver_report_requires_exact_non_direct_sdk_dependency(tmp_path, change):
    from tests.architecture.build_system.source_only_sdist_probe import _verify_sdk_resolver_report

    digest = "a" * 64
    entry = {
        "metadata": {"name": "echelon-forge-consumer-sdk", "version": "0.2.0"},
        "download_info": {"url": "file:///local/wheel.whl", "archive_info": {"hashes": {"sha256": digest}}},
        "requested": False, "is_direct": False,
    }
    report = {"version": "1", "install": [entry]}
    if change == "direct":
        entry["is_direct"] = True
    elif change == "requested":
        entry["requested"] = True
    elif change == "hash":
        entry["download_info"]["archive_info"]["hashes"]["sha256"] = "b" * 64
    elif change == "version":
        entry["metadata"]["version"] = "0.1.0"
    elif change == "missing":
        report["install"] = []
    elif change == "duplicate":
        report["install"].append(entry)
    path = tmp_path / "resolver-report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    if change == "none":
        _verify_sdk_resolver_report(path, digest)
    else:
        with pytest.raises(ValueError, match="resolver report"):
            _verify_sdk_resolver_report(path, digest)


def test_full_sdk_probe_rejects_dependency_outside_existing_client_closure(extracted_root):
    (extracted_root / "foreign_fixture.py").write_text("VALUE = 1\n", encoding="utf-8")
    with (extracted_root / "echelon_forge_sdk/contracts/consumer_authoring.py").open("a", encoding="utf-8") as stream:
        stream.write("\nimport foreign_fixture\n")
    result = _run(extracted_root, extracted_root.parent, "-I", "-S", "-B")
    assert result.returncode != 0
    assert "unexpected SDK dependency: foreign_fixture" in result.stderr
