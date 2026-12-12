from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
import pytest

from tools.runners import run_scenario_contract


@pytest.mark.parametrize("suite_key", ["specs", "paths"])
def test_main_runs_suite_and_explicit_specs(monkeypatch, tmp_path: Path, suite_key: str) -> None:
  contracts_dir = tmp_path / "contracts"
  contracts_dir.mkdir()
  suite_spec = contracts_dir / "suite_contract.json"
  explicit_spec = contracts_dir / "explicit_contract.json"
  suite_path = tmp_path / "contract_suite.json"
  for path in (suite_spec, explicit_spec):
    path.write_text(json.dumps({"type": "loader_command_chain"}), encoding="utf-8")
  suite_path.write_text(json.dumps({suite_key: [str(suite_spec)]}), encoding="utf-8")

  calls: list[str] = []
  contract_handler = importlib.import_module("python.testing.contracts.loader_command_chain")

  def fake_run_contract(path: str) -> tuple[bool, str]:
    calls.append(path)
    return True, "suite contract passed"

  monkeypatch.setattr(contract_handler, "run_loader_command_chain_contract", fake_run_contract)
  monkeypatch.setattr(
    sys,
    "argv",
    [
      "run_scenario_contract.py",
      "--suite",
      str(suite_path),
      "--spec",
      str(explicit_spec),
      str(contracts_dir),
      str(suite_spec.parent / "." / suite_spec.name),
    ],
  )

  assert run_scenario_contract.main() == 0
  assert calls == [str(suite_spec), str(explicit_spec)]


@pytest.mark.parametrize("kind", ["no-selector", "empty-directory"])
def test_empty_contract_selection_fails(monkeypatch, tmp_path: Path, kind: str) -> None:
  argv = ["run_scenario_contract.py"]
  if kind == "empty-directory":
    argv += ["--spec", str(tmp_path)]
  monkeypatch.setattr(sys, "argv", argv)
  with pytest.raises(SystemExit) as exc:
    run_scenario_contract.main()
  assert exc.value.code == 2


def test_subprocess_mode_deduplicates_and_propagates_failure(monkeypatch, tmp_path: Path) -> None:
  import subprocess

  specs = [tmp_path / name for name in ("a.json", "b.json", "c.json")]
  for spec in specs:
    spec.write_text("{}", encoding="utf-8")
  monkeypatch.setattr(sys, "argv", ["run_scenario_contract.py", "--isolation", "subprocess", "--allow-skips",
                                   "--spec", str(specs[0]), str(tmp_path)])
  calls = []

  def execute(command, **kwargs):
    calls.append(command)
    return subprocess.CompletedProcess(command, 7 if len(calls) == 2 else 0)

  monkeypatch.setattr(run_scenario_contract.subprocess, "run", execute)
  assert run_scenario_contract.main() == 7
  assert calls == [[sys.executable, run_scenario_contract.__file__, "--spec", str(spec), "--allow-skips"] for spec in specs[:2]]


def test_main_reports_missing_suite_specs(monkeypatch, tmp_path: Path, capsys) -> None:
  missing_spec = tmp_path / "missing_contract.json"
  suite_path = tmp_path / "contract_suite.json"
  suite_path.write_text(json.dumps({"specs": [str(missing_spec)]}), encoding="utf-8")
  monkeypatch.setattr(
    sys,
    "argv",
    ["run_scenario_contract.py", "--suite", str(suite_path)],
  )

  assert run_scenario_contract.main() == 2
  assert str(missing_spec) in capsys.readouterr().err


@pytest.mark.parametrize('outcomes,allow_skips,status', [
  (['skip', 'skip'], False, 1), (['pass', 'skip'], False, 1),
  (['skip', 'skip'], True, 0), (['pass', 'skip'], True, 0),
  (['fail', 'skip'], True, 1), (['pass', 'pass'], False, 0),
])
def test_selected_completion_policy(monkeypatch, capsys, outcomes, allow_skips, status):
  contracts = importlib.import_module('python.testing.contracts')
  def run(path):
    if path == 'skip':
      raise contracts.ContractSkipped('optional artifact absent')
    return path == 'pass', 'checked assertion'
  monkeypatch.setattr(contracts, 'run_contract', run)
  assert run_scenario_contract.run_selected_contracts(outcomes, allow_skips=allow_skips) == status
  report = capsys.readouterr().out
  assert f'PASS={outcomes.count("pass")}' in report
  assert f'FAIL={outcomes.count("fail")}' in report
  assert f'SKIP={outcomes.count("skip")}' in report


def _write_minimal_csg_replay_artifact(tmp_path: Path) -> tuple[Path, dict]:
  csg_replay = importlib.import_module("python.scenario.runtime.csg_replay")
  artifact = {
    "schema": csg_replay.CSG_REPLAY_SCHEMA,
    "scenario": "scenarios/test/minimal_csg.json",
    "scenario_sha256": "abc123",
    "seed": 20260930,
    "max_steps": 4,
    "frames": [
      {
        "tick": 0,
        "sim_time_s": 0.0,
        "units": [{"id": 1, "x": 10.0, "y": 20.0, "z": 0.0, "heading": 90.0}],
      }
    ],
  }
  replay_path = tmp_path / "csg_replay.json"
  replay_path.write_text(json.dumps(artifact), encoding="utf-8")
  return replay_path, artifact


def test_naval_csg_replay_omitted_seed_and_max_steps_use_artifact_defaults(
  monkeypatch, tmp_path: Path
) -> None:
  csg_replay = importlib.import_module("python.scenario.runtime.csg_replay")
  comm = importlib.import_module("python.testing.contracts.unit.comm")
  replay_path, artifact = _write_minimal_csg_replay_artifact(tmp_path)
  calls: list[tuple[str, int, int]] = []

  def fake_capture(scenario_path: str, *, seed: int, max_steps: int | None = None) -> dict:
    calls.append((scenario_path, seed, int(max_steps or 0)))
    return artifact

  monkeypatch.setattr(csg_replay, "capture_csg_replay", fake_capture)

  ok, msg = comm.run_comm_contract("naval_csg_replay", {"replay": str(replay_path)})
  assert ok is True, msg
  assert "passed (1 frames)" in msg
  assert calls == [("scenarios/test/minimal_csg.json", 20260930, 4)]


@pytest.mark.parametrize(
  "override",
  [
    {"seed": None},
    {"max_steps": None},
    {"seed": "not-an-int"},
    {"max_steps": "bad-steps"},
  ],
)
def test_naval_csg_replay_rejects_explicit_null_and_invalid_conversions_in_boundary(
  monkeypatch, tmp_path: Path, override: dict
) -> None:
  csg_replay = importlib.import_module("python.scenario.runtime.csg_replay")
  comm = importlib.import_module("python.testing.contracts.unit.comm")
  replay_path, _artifact = _write_minimal_csg_replay_artifact(tmp_path)
  called = False

  def fail_if_called(*args, **kwargs):
    nonlocal called
    called = True
    raise AssertionError("capture_csg_replay must not run on invalid conversion")

  monkeypatch.setattr(csg_replay, "capture_csg_replay", fail_if_called)

  spec = {"replay": str(replay_path), **override}
  ok, msg = comm.run_comm_contract("naval_csg_replay", spec)
  assert ok is False
  assert msg.startswith("native CSG replay regeneration failed:")
  assert called is False

  direct_ok, direct_msg = csg_replay.verify_csg_replay_artifact(str(replay_path), **override)
  assert direct_ok is False
  assert direct_msg.startswith("native CSG replay regeneration failed:")
  assert called is False
