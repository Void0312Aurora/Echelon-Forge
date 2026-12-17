from __future__ import annotations

import importlib
import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]


class LazyBindingResolutionTests(unittest.TestCase):
  def _load_module_from_path(self, module_name: str, relative_path: str):
    module_path = REPO_ROOT / relative_path
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    self.assertIsNotNone(spec)
    self.assertIsNotNone(spec.loader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

  def _run_binding_probe(self, *options: str) -> None:
    from python.runtime_bootstrap import build_dir

    env = os.environ.copy()
    env["CMO_BUILD_DIR"] = build_dir()
    proc = subprocess.run(
      [
        sys.executable, "-I", "-B",
        str(Path(__file__).with_name("binding_lifecycle_probe.py").resolve()),
        "--repo-build", *options,
      ],
      cwd=REPO_ROOT,
      env=env,
      capture_output=True,
      text=True,
      timeout=90,
      check=False,
    )
    self.assertEqual(proc.returncode, 0, (proc.stdout, proc.stderr))
    self.assertEqual(proc.stderr, "", (proc.stdout, proc.stderr))

  def test_common_import_prefers_repo_build_ef_py(self) -> None:
    self._run_binding_probe("--common", "--normal-only")

  def test_forced_native_reimport_is_rejected(self) -> None:
    self._run_binding_probe()
    self._run_binding_probe("--removal-only")

  def _run_mock_probe(self, name: str) -> None:
    # Never expose the real extension or a stub to the shared pytest process.
    # The child has its own complete module and package-attribute cache.
    before = sys.modules.copy()
    proc = subprocess.run(
      [sys.executable, "-I", "-B", str(Path(__file__).resolve()), name],
      cwd=REPO_ROOT,
      capture_output=True,
      text=True,
      timeout=60,
      check=False,
    )
    self.assertEqual(proc.returncode, 0, (proc.stdout, proc.stderr))
    self.assertEqual(proc.stderr, "", (proc.stdout, proc.stderr))
    for module_name in (
      "ef_py", "gym_envs.scenario_loader.common", "python.scenario.compiler.common",
      "python.scenario.compiler.reward_metadata", "python.rl.runtime.world_batch.command_chain_cache",
    ):
      self.assertIs(sys.modules.get(module_name), before.get(module_name))

  def test_objective_common_modules_delay_enum_resolution_until_runtime_use(self) -> None:
    self._run_mock_probe("_check_objective_common")

  def _check_objective_common(self) -> None:
    class _StubEfPy:
      pass

    with mock.patch.dict(sys.modules, {"ef_py": _StubEfPy()}):
      loader_common = self._load_module_from_path(
        "_diagnostics_loader_common_stubbed",
        "gym_envs/scenario_loader/common.py",
      )
      compiler_common = self._load_module_from_path(
        "_diagnostics_compiler_common_stubbed",
        "python/scenario/compiler/common.py",
      )

      with self.assertRaisesRegex(AttributeError, "ConditionalObjectiveProperty"):
        loader_common.OBJECTIVE_PROPERTY_MAP["altitude"]
      with self.assertRaisesRegex(AttributeError, "ConditionalObjectiveProperty"):
        compiler_common._OBJECTIVE_PROPERTY_MAP["altitude"]

  def test_world_batch_command_chain_cache_delays_binding_resolution_until_snapshot_use(self) -> None:
    self._run_mock_probe("_check_command_chain")

  def _check_command_chain(self) -> None:
    class _StubEfPy:
      MissionCommand = staticmethod(lambda: SimpleNamespace(command_code=0))

    with mock.patch.dict(sys.modules, {"ef_py": _StubEfPy()}):
      command_chain_cache = self._load_module_from_path(
        "_diagnostics_command_chain_cache_stubbed",
        "python/rl/runtime/world_batch/command_chain_cache.py",
      )

      self.assertTupleEqual(command_chain_cache.MISSION_COMMAND_FIELDS, ("command_code",))
      self.assertIsNone(command_chain_cache.task_order_snapshot(None))
      with self.assertRaisesRegex(RuntimeError, r"ef_py\.TaskOrder\(\)"):
        command_chain_cache.task_order_snapshot(SimpleNamespace(task_id=1))
      with self.assertRaisesRegex(RuntimeError, r"ef_py\.LeaderIntent\(\)"):
        command_chain_cache.leader_intent_snapshot(SimpleNamespace(phase_id=1))
      with self.assertRaisesRegex(RuntimeError, r"ef_py\.PilotReport\(\)"):
        command_chain_cache.pilot_report_snapshot(SimpleNamespace(report_type=1))

  def test_reward_metadata_delays_objective_shaping_binding_until_conditional_objectives_exist(self) -> None:
    self._run_mock_probe("_check_reward_metadata")

  def _check_reward_metadata(self) -> None:
    class _StubEfPy:
      class ConditionalObjectiveProperty:
        Unknown = object()

      class ConditionalObjectiveOp:
        GreaterEqual = object()

      class ConditionalObjectiveTargetKind:
        Literal = object()

      @staticmethod
      def ConditionalObjectiveSpec():
        return SimpleNamespace(reward_bonus=0.0, conditions=[])

      @staticmethod
      def ConditionalObjectiveCondition():
        return SimpleNamespace(
          property_code=None,
          op_code=None,
          target_kind=None,
          target_scale=0.0,
          target_value=0.0,
        )

    with mock.patch.dict(sys.modules, {"ef_py": _StubEfPy()}):
      reward_metadata = importlib.import_module("python.scenario.compiler.reward_metadata")

      self.assertIsNone(reward_metadata._build_objective_shaping_config({}, required=False))
      compiled = reward_metadata._compile_conditional_objectives(
        [{"type": "conditional", "reward": 25.0, "conditions": []}]
      )
      self.assertEqual(len(compiled), 1)
      with self.assertRaisesRegex(RuntimeError, r"ef_py\.ObjectiveShapingConfig\(\)"):
        reward_metadata._build_objective_shaping_config({}, required=True)


if __name__ == "__main__":
  sys.path.insert(0, str(REPO_ROOT))
  if len(sys.argv) == 1:
    unittest.main()
  assert "ef_py" not in sys.modules
  assert len(sys.argv) == 2 and sys.argv[1] in {
    "_check_objective_common", "_check_command_chain", "_check_reward_metadata",
  }
  getattr(LazyBindingResolutionTests(), sys.argv[1])()
  assert "ef_py" not in sys.modules
