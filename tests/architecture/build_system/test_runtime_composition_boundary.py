from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]
VERIFIER = REPO_ROOT / "cmake/verify_runtime_composition_boundary.cmake"
pytestmark = pytest.mark.static_check


def _properties() -> dict[str, str]:
  return {
    "core_links": "ef_runtime_composition_adapter|ef_runtime_composition_contracts|ef_content",
    "shared_links": "EchelonForge::kernel|ef_runtime_composition_adapter|ef_runtime_composition_contracts",
    "adapter_links": "EchelonForge::kernel|ef_runtime_composition_contracts|nlohmann_json::nlohmann_json",
    "adapter_interface_includes": "/fixture/native/kernel/include",
    "contract_interface_includes": "",
    "kernel_interface_includes": "/fixture/native/kernel/include",
    "core_definitions": "EF_RUNTIME_COMPOSITION_TESTING|flecs_STATIC",
    "shared_definitions": "EF_FACADE_BACKEND_BUILD=1|flecs_STATIC",
    "source_test_definitions": "",
    "retired_target": "0",
    "testing": "1",
  }


def _verify(tmp_path: Path, properties: dict[str, str]) -> subprocess.CompletedProcess[str]:
  cmake = shutil.which("cmake")
  if cmake is None:
    pytest.skip("CMake is required to execute the boundary verifier")
  manifest = tmp_path / "manifest.txt"
  manifest.write_text("".join(f"{name}={value}\n" for name, value in properties.items()), encoding="utf-8")
  return subprocess.run(
    [cmake, f"-DMANIFEST={manifest}", "-P", str(VERIFIER)],
    capture_output=True, text=True, check=False,
  )


@pytest.mark.parametrize("testing", [True, False])
def test_runtime_boundary_accepts_only_transitive_kernel_includes_and_private_test_seam(
  tmp_path: Path, testing: bool,
) -> None:
  properties = _properties()
  if not testing:
    properties["testing"] = "0"
    properties["core_definitions"] = "flecs_STATIC"
  result = _verify(tmp_path, properties)
  assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("field,value,message", [
  ("shared_links", "ef_runtime_composition_contracts", "does not consume ef_runtime_composition_adapter"),
  ("core_links", "ef_runtime_composition_adapter", "does not consume ef_runtime_composition_contracts"),
  ("adapter_links", "ef_runtime_composition_contracts", "does not consume EchelonForge::kernel"),
  ("adapter_links", "EchelonForge::kernel|ef_runtime_composition_contracts|ef_core", "unadmitted dependency"),
  ("adapter_interface_includes", "/fixture/native/kernel/include|/fixture/src", "beyond the kernel interface"),
  ("contract_interface_includes", "/fixture/src", "publish private source includes"),
  ("shared_definitions", "EF_RUNTIME_COMPOSITION_TESTING", "test construction seam reaches"),
  ("source_test_definitions", "EF_RUNTIME_COMPOSITION_TESTING", "test construction seam reaches"),
  ("core_definitions", "", "lost their private construction seam"),
  ("retired_target", "1", "retired mixed composition target"),
])
def test_runtime_boundary_rejects_real_property_drift(
  tmp_path: Path, field: str, value: str, message: str,
) -> None:
  properties = _properties()
  properties[field] = value
  result = _verify(tmp_path, properties)
  assert result.returncode != 0
  assert message in result.stdout + result.stderr


def test_runtime_boundary_rejects_test_macro_in_production_static_core(tmp_path: Path) -> None:
  properties = _properties()
  properties["testing"] = "0"
  result = _verify(tmp_path, properties)
  assert result.returncode != 0
  assert "Production static core contains the test construction seam" in result.stderr
