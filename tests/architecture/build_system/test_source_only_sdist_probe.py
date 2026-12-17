from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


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
