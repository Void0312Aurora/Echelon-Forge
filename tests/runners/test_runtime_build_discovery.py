from __future__ import annotations

import importlib
import os
import sys


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
  sys.path.insert(0, REPO_ROOT)


def test_runtime_build_dirs_prefers_artifacts_and_linux_order(tmp_path, monkeypatch) -> None:
  runtime = importlib.import_module("python.runtime_bootstrap")
  monkeypatch.delenv("CMO_BUILD_DIR", raising=False)
  monkeypatch.setattr(runtime, "_is_windows", lambda: False)

  for name in ("build-local-win", "build-workshop", "build-gpu", "build", "build-facade-local", "build-ground-endurance"):
    (tmp_path / name).mkdir()
  (tmp_path / "build-gpu" / "ef_py.cpython-test.so").write_text("", encoding="utf-8")

  assert runtime.build_dirs(str(tmp_path)) == [
    str(tmp_path / "build-gpu"),
  ]


def test_runtime_build_dirs_prefers_newest_linux_artifact(tmp_path, monkeypatch) -> None:
  runtime = importlib.import_module("python.runtime_bootstrap")
  monkeypatch.delenv("CMO_BUILD_DIR", raising=False)
  monkeypatch.setattr(runtime, "_is_windows", lambda: False)

  for name in ("build-workshop", "build"):
    (tmp_path / name).mkdir()
  stale_artifact = tmp_path / "build-workshop" / "ef_py.cpython-test.so"
  current_artifact = tmp_path / "build" / "ef_py.cpython-test.so"
  stale_artifact.write_text("", encoding="utf-8")
  current_artifact.write_text("", encoding="utf-8")
  os.utime(stale_artifact, (100.0, 100.0))
  os.utime(current_artifact, (200.0, 200.0))

  assert runtime.build_dirs(str(tmp_path))[:2] == [
    str(tmp_path / "build"),
    str(tmp_path / "build-workshop"),
  ]


def test_runtime_build_dirs_discovers_ground_endurance_on_windows(tmp_path, monkeypatch) -> None:
  runtime = importlib.import_module("python.runtime_bootstrap")
  monkeypatch.delenv("CMO_BUILD_DIR", raising=False)
  monkeypatch.setattr(runtime, "_is_windows", lambda: True)
  endurance = tmp_path / "build-ground-endurance"
  endurance.mkdir()
  (endurance / "ef_py.cp311-win_amd64.pyd").write_text("", encoding="utf-8")

  assert runtime.build_dirs(str(tmp_path)) == [str(endurance)]


def test_runtime_build_dirs_keeps_windows_local_priority(tmp_path, monkeypatch) -> None:
  runtime = importlib.import_module("python.runtime_bootstrap")
  monkeypatch.delenv("CMO_BUILD_DIR", raising=False)
  monkeypatch.setattr(runtime, "_is_windows", lambda: True)

  for name in ("build-local-win", "build-workshop"):
    (tmp_path / name).mkdir()
  (tmp_path / "build-local-win" / "Release").mkdir()
  (tmp_path / "build-local-win" / "Release" / "ef_py.cp311-win_amd64.pyd").write_text("", encoding="utf-8")
  (tmp_path / "build-workshop" / "ef_py.cpython-test.so").write_text("", encoding="utf-8")

  assert runtime.build_dirs(str(tmp_path))[:2] == [
    str(tmp_path / "build-local-win"),
    str(tmp_path / "build-workshop"),
  ]
