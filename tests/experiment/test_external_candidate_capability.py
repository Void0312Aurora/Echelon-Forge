"""Required import, entry-point, and discovery contracts for the absent candidate."""

from __future__ import annotations

from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys

import pytest

from python.experiment.runtime_candidate import (
    RuntimeCandidateUnavailableError,
    load_external_native_candidate,
    require_external_native_candidate,
)


MODULE = "ef_runtime_candidate_py"
REPO_ROOT = Path(__file__).resolve().parents[2]
SPECS = (
    "tests/experiment/native_pilot_spec.py",
    "tests/experiment/runtime_candidate_native_spec.py",
)


def test_maintained_environment_has_no_external_candidate_and_no_fallback() -> None:
    # A discoverable foreign module is not an accepted maintained artifact;
    # fail a contaminated required lane rather than treating it as supported.
    assert find_spec(MODULE) is None
    with pytest.raises(RuntimeCandidateUnavailableError, match="maintained build and wheel do not provide"):
        require_external_native_candidate()
    with pytest.raises(RuntimeCandidateUnavailableError, match=MODULE):
        load_external_native_candidate()


@pytest.mark.parametrize(
    ("source", "error_type", "missing_name"),
    [
        ("raise ImportError('loader failure')", ImportError, None),
        (
            "raise ModuleNotFoundError('missing transitive dependency', name='fixture_dependency')",
            ModuleNotFoundError,
            "fixture_dependency",
        ),
        (
            f"raise ModuleNotFoundError('initializer failure', name={MODULE!r})",
            ModuleNotFoundError,
            MODULE,
        ),
    ],
    ids=("loader-error", "nested-missing-dependency", "same-name-initializer-error"),
)
def test_discoverable_but_broken_import_is_not_absence(
    tmp_path, monkeypatch, source, error_type, missing_name,
) -> None:
    # A deliberately broken Python import fixture tests error propagation only;
    # no synthetic native artifact or simulated execution is supplied.
    (tmp_path / f"{MODULE}.py").write_text(source, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    assert find_spec(MODULE) is not None
    require_external_native_candidate()  # discovery is not support or import success
    with pytest.raises(error_type) as error:
        load_external_native_candidate()
    assert type(error.value) is error_type
    assert error.value.name == missing_name
    assert MODULE not in sys.modules


def _assert_absent_cli(tmp_path, *interpreter_flags: str) -> None:
    output = tmp_path / "not-created" / "report.json"
    result = subprocess.run(
        [
            sys.executable, "-E", "-s", *interpreter_flags,
            "-m", "python.experiment.native_pilot_comparison",
            "--output", str(output),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2, result.stderr
    assert MODULE in result.stderr
    assert "maintained build and wheel do not provide" in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout == ""
    assert not output.parent.exists()


def test_absent_cli_exits_without_binding_or_output(tmp_path) -> None:
    _assert_absent_cli(tmp_path)


def test_absent_cli_reports_capability_before_optional_numeric_dependencies(tmp_path) -> None:
    # Match the dependency-free wheel consumer: -S disables site packages,
    # and -E/-s prevent caller environment/user-site leakage. The real source
    # package remains importable via cwd; no candidate or numeric stub is used.
    environment_check = subprocess.run(
        [
            sys.executable, "-E", "-s", "-S", "-c",
            "from importlib.util import find_spec; "
            "assert find_spec('numpy') is None; "
            f"assert find_spec({MODULE!r}) is None",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert environment_check.returncode == 0, environment_check.stderr
    _assert_absent_cli(tmp_path, "-S")


def test_external_specs_are_collected_only_by_explicit_file_selection() -> None:
    # Source-only discovery of the Experiment owner: the separately maintained
    # InputLock file needs ef_py during collection. It does not own these specs.
    def collect(*paths: str) -> set[str]:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", *paths],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, (result.stdout, result.stderr)
        return {line.split("::", 1)[0] for line in result.stdout.splitlines() if "::test_" in line}

    discovered = collect("tests/experiment", "--ignore=tests/experiment/test_resolved_input_lock.py")
    assert {"tests/experiment/test_native_pilot.py", "tests/experiment/test_runtime_candidate.py"} <= discovered
    assert discovered.isdisjoint(SPECS)
    assert collect(*SPECS) == set(SPECS)
