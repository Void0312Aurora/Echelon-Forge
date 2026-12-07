from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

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
