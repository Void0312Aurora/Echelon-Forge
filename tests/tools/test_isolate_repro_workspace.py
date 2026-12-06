"""Exercise the maintenance script against an isolated filesystem."""

from pathlib import Path
import os
import shutil
import subprocess

import pytest


@pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None, reason="requires POSIX Bash")
def test_isolate_repro_workspace_dry_run_and_apply(tmp_path: Path) -> None:
  source = Path(__file__).resolve().parents[2] / "tools/maintenance/isolate_repro_workspace.sh"
  script = tmp_path / "tools/maintenance/isolate_repro_workspace.sh"
  script.parent.mkdir(parents=True)
  shutil.copyfile(source, script)
  candidates = ("experiments/wm_sample", "datasets/takeoff_sample", "datasets/stable_flight_wm_sample")
  for name in (*candidates, "experiments/keep"):
    (tmp_path / name).mkdir(parents=True)
    (tmp_path / name / "marker.txt").write_text(name, encoding="utf-8")

  def run(*args: str) -> str:
    return subprocess.run(
      ["bash", str(script), *args], cwd=tmp_path.parent, check=True, capture_output=True, text=True
    ).stdout

  output = run()
  assert "[Candidates] experiments: 1" in output
  assert "[Candidates] datasets: 2" in output
  assert all((tmp_path / name).is_dir() for name in candidates)
  assert not list(tmp_path.glob("*/_archive_*"))
  assert not (tmp_path / "tools/experiments").exists()
  assert not (tmp_path / "tools/datasets").exists()

  run("--apply")
  for name in candidates:
    root, basename = name.split("/")
    assert not (tmp_path / name).exists()
    archived = list((tmp_path / root).glob(f"_archive_*/{basename}/marker.txt"))
    assert len(archived) == 1
    assert archived[0].read_text(encoding="utf-8") == name
  assert (tmp_path / "experiments/keep/marker.txt").is_file()

  # Empty/missing input roots are harmless and do not create archives.
  shutil.rmtree(tmp_path / "experiments")
  shutil.rmtree(tmp_path / "datasets")
  output = run("--apply")
  assert "[Candidates] experiments: 0" in output
  assert "[Candidates] datasets: 0" in output
  assert not (tmp_path / "experiments").exists()
  assert not (tmp_path / "datasets").exists()
