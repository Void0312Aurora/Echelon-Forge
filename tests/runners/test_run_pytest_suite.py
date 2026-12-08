from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
import pytest

from tools.runners import run_pytest_suite


def test_main_reports_stale_manifest_entries_with_exit_code_2(
  tmp_path: Path,
  monkeypatch,
  capsys,
) -> None:
  suite_path = tmp_path / "suite.json"
  suite_path.write_text(
    json.dumps({"name": "stale", "paths": ["tests/runners/missing.py"]}),
    encoding="utf-8",
  )
  monkeypatch.setattr(
    sys,
    "argv",
    ["run_pytest_suite.py", "--suite", str(suite_path)],
  )

  assert run_pytest_suite.main() == 2
  stderr = capsys.readouterr().err
  assert "[pytest-suite] stale: stale path entries detected:" in stderr
  assert "tests/runners/missing.py" in stderr


def test_help_is_available_without_native_bootstrap(tmp_path: Path) -> None:
  script = Path(run_pytest_suite.__file__)
  env = dict(os.environ, CMO_BUILD_DIR=str(tmp_path / "missing-build"))
  result = subprocess.run(
    [sys.executable, str(script), "--help"],
    env=env,
    capture_output=True,
    text=True,
  )
  assert result.returncode == 0, result.stderr
  assert "--suite" in result.stdout


@pytest.mark.parametrize("status", [0, 5])
def test_main_forwards_pytest_arguments_and_exit_status(tmp_path: Path, monkeypatch, status: int) -> None:
  selected = tmp_path / "test_selected.py"
  selected.touch()
  manifest = tmp_path / "suite.json"
  manifest.write_text(json.dumps({"paths": [str(selected) + "::test_case"]}), encoding="utf-8")
  calls = []

  def execute(command, **kwargs):
    calls.append((command, kwargs))
    return subprocess.CompletedProcess(command, status)

  monkeypatch.setattr(run_pytest_suite.subprocess, "run", execute)
  monkeypatch.setattr(sys, "argv", ["run_pytest_suite.py", "--suite", str(manifest), "--pytest-args", "-m", "not static_check", "-x"])
  assert run_pytest_suite.main() == status
  assert calls == [([
    sys.executable, "-m", "pytest", "-q", str(selected) + "::test_case",
    "-m", "not static_check", "-x",
  ], {"cwd": run_pytest_suite.REPO_ROOT, "check": False})]
