from __future__ import annotations

from tempfile import TemporaryDirectory
import unittest
from pathlib import Path
from unittest.mock import patch

from python import artifact_paths


class ArtifactPathResolutionTests(unittest.TestCase):
  def _assert_archived_path_resolves(self, requested: str, archived: str) -> None:
    with TemporaryDirectory() as tmp_dir:
      repo_root = Path(tmp_dir)
      expected = repo_root / archived
      expected.parent.mkdir(parents=True)
      expected.touch()
      with patch.object(artifact_paths, "_REPO_ROOT", repo_root):
        resolved = artifact_paths.resolve_artifact_path(requested)

      self.assertIsNotNone(resolved)
      self.assertEqual(Path(str(resolved)), expected.resolve())

  def test_archived_execution_model_path_resolves(self) -> None:
    self._assert_archived_path_resolves(
      "experiments_tmp/20260318_p5_takeoff_to_landing_continuous_v3_retrain_v1/final_model.zip",
      (
        "experiments/_archive_20260322_test_results/root_level/experiments_tmp/"
        "20260318_p5_takeoff_to_landing_continuous_v3_retrain_v1/final_model.zip"
      ),
    )

  def test_archived_leader_model_path_resolves(self) -> None:
    self._assert_archived_path_resolves(
      "experiments/20260319_p7_leader_c2_reporting_smoke_v2/final_model.zip",
      (
        "experiments/_archive_20260322_test_results/"
        "20260319_p7_leader_c2_reporting_smoke_v2/final_model.zip"
      ),
    )


  def test_missing_absolute_path_outside_repo_remains_absolute(self) -> None:
    with TemporaryDirectory() as tmp_dir:
      repo_root = Path(tmp_dir) / "repo"
      repo_root.mkdir()
      requested = Path(tmp_dir) / "outside" / "missing.txt"
      with patch.object(artifact_paths, "_REPO_ROOT", repo_root):
        self.assertEqual(artifact_paths.resolve_artifact_path(requested), str(requested.resolve()))

  def test_resolution_failure_is_not_retried_as_an_outside_path(self) -> None:
    with TemporaryDirectory() as tmp_dir:
      repo_root = Path(tmp_dir)
      requested = repo_root / "missing.txt"
      for error_type in (OSError, RuntimeError, ValueError):
        with self.subTest(error_type=error_type):
          with patch.object(artifact_paths, "_REPO_ROOT", repo_root), patch.object(
            Path, "resolve", side_effect=[error_type("resolution failed"), requested]
          ) as resolve:
            with self.assertRaisesRegex(error_type, "resolution failed"):
              artifact_paths.resolve_artifact_path(requested)
            resolve.assert_called_once()


if __name__ == "__main__":
  unittest.main()
