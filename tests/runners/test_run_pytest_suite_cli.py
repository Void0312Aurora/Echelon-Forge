"""Observable CLI contracts for the pytest suite runner."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools.runners import run_pytest_suite


@pytest.fixture
def suite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
  monkeypatch.setattr(run_pytest_suite, "REPO_ROOT", str(tmp_path))
  for name in ("alpha.py", "beta.py"):
    (tmp_path / name).touch()
  suite_path = tmp_path / "suite.json"
  suite_path.write_text(
    json.dumps({"name": "cli_fixture", "paths": ["alpha.py", "beta.py::test_case"]}),
    encoding="utf-8",
  )
  return suite_path


@pytest.mark.parametrize(
  "flags, marker_args, pytest_args, returncode",
  [
    pytest.param([], [], [], 0, id="historical-command"),
    pytest.param(
      ["--deselect-marker", "governance_audit"],
      ["-m", "not (governance_audit)"],
      [],
      0,
      id="single-marker",
    ),
    pytest.param(
      ["--deselect-marker", "governance_audit", "--deselect-marker", " slow or flaky "],
      ["-m", "not (governance_audit) and not (slow or flaky)"],
      [],
      0,
      id="repeated-markers",
    ),
    pytest.param(
      ["--deselect-marker", "slow or flaky"],
      ["-m", "not (slow or flaky)"],
      [],
      0,
      id="compound-marker",
    ),
    pytest.param(
      ["--deselect-marker", "governance_audit"],
      ["-m", "not (governance_audit)"],
      ["-x", "-m", "governance_audit"],
      5,
      id="explicit-override-and-exit-code",
    ),
  ],
)
def test_cli_invokes_pytest(
  suite: Path,
  monkeypatch: pytest.MonkeyPatch,
  flags: list[str],
  marker_args: list[str],
  pytest_args: list[str],
  returncode: int,
) -> None:
  calls = []

  def fake_run(cmd, **kwargs):
    calls.append((cmd, kwargs))
    return subprocess.CompletedProcess(args=cmd, returncode=returncode)

  monkeypatch.setattr(run_pytest_suite.subprocess, "run", fake_run)
  extra = ["--pytest-args", *pytest_args] if pytest_args else []
  monkeypatch.setattr(
    sys, "argv", ["run_pytest_suite.py", "--suite", str(suite), *flags, *extra]
  )

  assert run_pytest_suite.main() == returncode
  assert calls == [
    (
      [
        sys.executable, "-m", "pytest", "-q", *marker_args,
        str(suite.parent / "alpha.py"), f"{suite.parent / 'beta.py'}::test_case",
        *pytest_args,
      ],
      {"cwd": str(suite.parent), "check": False},
    )
  ]


def test_cli_rejects_blank_marker_before_invoking_pytest(
  suite: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
  def unexpected_run(*args, **kwargs):
    pytest.fail("invalid CLI arguments must not launch pytest")

  monkeypatch.setattr(run_pytest_suite.subprocess, "run", unexpected_run)
  monkeypatch.setattr(
    sys, "argv", ["run_pytest_suite.py", "--suite", str(suite), "--deselect-marker", "   "]
  )

  with pytest.raises(SystemExit) as excinfo:
    run_pytest_suite.main()
  assert excinfo.value.code == 2
