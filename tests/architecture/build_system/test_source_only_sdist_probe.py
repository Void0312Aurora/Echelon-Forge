from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import venv
from pathlib import Path

import pytest

from tests.architecture.build_system.source_only_sdist_probe import PRODUCTION_RESOURCE_MEMBERS


ROOT = Path(__file__).resolve().parents[3]
PROBE = Path("tests/architecture/build_system/source_only_sdist_probe.py")


@pytest.fixture
def extracted_root(tmp_path: Path) -> Path:
    """A small stand-in for an extracted artifact; real sdist is checked in CI."""
    root = tmp_path / "extracted"
    (root / "python").mkdir(parents=True)
    shutil.copyfile(ROOT / "python/__init__.py", root / "python/__init__.py")
    shutil.copytree(
        ROOT / "python/composition",
        root / "python/composition",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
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
    assert not report["wheel_or_domain_runtime_qualified"]
    assert report["loaded_project_modules"]["python.composition.paths"] == "python/composition/paths.py"
    assert set(report["loaded_project_modules"]) == {
        "python", "python.composition",
        *(f"python.composition.{p.stem}" for p in (extracted_root / "python/composition").glob("*.py")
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
    with (extracted_root / "python/composition/__init__.py").open("a", encoding="utf-8") as stream:
        stream.write("\nimport foreign_fixture\n")
    result = _run(extracted_root, extracted_root.parent, "-I", "-S", "-B")
    assert result.returncode != 0
    assert "unexpected non-stdlib import: foreign_fixture" in result.stderr


def test_rejects_archive_shadowing_a_stdlib_module(extracted_root: Path) -> None:
    (extracted_root / "statistics.py").write_text("VALUE = 1\n", encoding="utf-8")
    with (extracted_root / "python/composition/__init__.py").open("a", encoding="utf-8") as stream:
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
    shutil.copytree(extracted_root / "python", root / "python")
    dist = root / "cmo-0.2.0.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text("Metadata-Version: 2.1\nName: cmo\nVersion: 0.2.0\n", encoding="utf-8")
    wheel = outside / "sample.whl"
    wheel.write_bytes(b"synthetic artifact")
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    (dist / "direct_url.json").write_text(
        json.dumps({"archive_info": {"hashes": {"sha256": digest}}}), encoding="utf-8",
    )
    files = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (root / "python").rglob("*.py")
    }
    receipt = outside / "wheel-receipt.json"
    receipt.write_text(json.dumps({
        "wheel_archive_integrity": "passed", "wheel_sha256": digest,
        "exact_common_source_members": files,
    }), encoding="utf-8")
    return executable, wheel, receipt, root


def _run_installed(extracted_root: Path, fixture: tuple[Path, Path, Path, Path]) -> subprocess.CompletedProcess[str]:
    executable, wheel, receipt, _ = fixture
    return subprocess.run(
        [str(executable), "-I", "-B", str(extracted_root / PROBE),
         "--installed-wheel", str(wheel), "--receipt", str(receipt)],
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
    assert receipt["loaded_project_modules"]["python.composition.identity"] == "python/composition/identity.py"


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
    with (site / "python/composition/paths.py").open("a", encoding="utf-8") as stream:
        stream.write("# modified\n")
    result = _run_installed(extracted_root, installed_fixture)
    assert result.returncode != 0
    assert "installed common source differs from wheel" in result.stderr


def _production_receipt(fixture: tuple[Path, Path, Path, Path]) -> tuple[Path, Path]:
    _, _, receipt, root = fixture
    data = root / "examples/config/database/sample.json"
    data.parent.mkdir(parents=True)
    data.write_bytes(b'{"units":[]}\n')
    for name in PRODUCTION_RESOURCE_MEMBERS:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    report = json.loads(receipt.read_text(encoding="utf-8"))
    report.update({
        "production_archive_scope": "passed",
        "exact_installed_source_members": {
            **{path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
               for path in (root / "python").rglob("*")
               if path.is_file() and "__pycache__" not in path.parts},
            data.relative_to(root).as_posix(): hashlib.sha256(data.read_bytes()).hexdigest(),
            **{name: hashlib.sha256((root / name).read_bytes()).hexdigest()
               for name in PRODUCTION_RESOURCE_MEMBERS},
        },
        "native_artifacts": {},
    })
    receipt.write_text(json.dumps(report), encoding="utf-8")
    return receipt, data


def test_installed_mode_verifies_complete_production_members_when_supplied(
    extracted_root: Path, installed_fixture: tuple[Path, Path, Path, Path],
) -> None:
    _production_receipt(installed_fixture)
    result = _run_installed(extracted_root, installed_fixture)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["verified_installed_production_source_members"] > 1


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
    assert "installed production source/resource" in result.stderr


@pytest.mark.parametrize("member", sorted(PRODUCTION_RESOURCE_MEMBERS))
@pytest.mark.parametrize("change", ["modify", "omit", "extra", "relocate", "receipt-omission"])
def test_installed_mode_checks_exact_selected_policy_resource_inventory(
    extracted_root: Path, installed_fixture: tuple[Path, Path, Path, Path],
    member: str, change: str,
) -> None:
    receipt, _ = _production_receipt(installed_fixture)
    root = installed_fixture[3]
    selected = root / member
    if change == "modify":
        selected.write_bytes(b"changed")
    elif change == "omit":
        selected.unlink()
    elif change == "extra":
        selected.with_name("unselected.json").write_bytes(b"extra")
    elif change == "relocate":
        selected.rename(selected.with_name("wrong-location.json"))
    else:
        report = json.loads(receipt.read_text(encoding="utf-8"))
        del report["exact_installed_source_members"][member]
        receipt.write_text(json.dumps(report), encoding="utf-8")
        selected.unlink()
    result = _run_installed(extracted_root, installed_fixture)
    assert result.returncode != 0
    assert "installed production source/resource" in result.stderr
