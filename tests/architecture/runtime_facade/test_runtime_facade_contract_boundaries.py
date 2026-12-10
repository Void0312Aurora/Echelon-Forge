from __future__ import annotations

import pytest

from tests.architecture.runtime_facade.helpers import *


pytestmark = pytest.mark.static_check


def test_runtime_contract_headers_do_not_include_engine_headers() -> None:
  header_paths = [
    *RUNTIME_CONTRACTS.glob("*.h"),
    *RUNTIME_FACADE.glob("*_types.h"),
  ]
  violations: list[tuple[str, int, str]] = []
  for path in header_paths:
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
      stripped = line.strip()
      if stripped.startswith("#include") and '"core/engine/' in stripped:
        violations.append((str(path.relative_to(REPO_ROOT)), lineno, stripped))

  assert not violations, f"runtime contract/facade type headers include engine headers: {violations}"

def test_runtime_facade_public_header_hides_engine_owner_storage() -> None:
  header = (RUNTIME_FACADE / "runtime_facade.h").read_text(encoding="utf-8")
  assert '#include "core/engine/world_batch_runtime.h"' not in header
  assert "class WorldBatchRuntime;" not in header
  assert "std::unique_ptr<WorldBatchRuntime>" not in header

def test_runtime_facade_does_not_include_or_call_gpu_helpers() -> None:
  gpu_markers = (
    '#include "gpu/',
    "#include <gpu/",
    "gpu::",
    "probe_gpu_device",
    "probe_device(",
    "last_visual_experiment_stats",
    "last_execution_observation_stats",
    "last_flight_shaping_stats",
    "device_resident",
    "last_visual_output_device_ptr",
    "last_execution_observation_output_device_ptr",
    "last_flight_shaping_output_device_ptr",
  )
  violations: list[tuple[str, str]] = []
  for path in sorted(RUNTIME_FACADE.glob("*")):
    if path.suffix not in {".h", ".cpp"}:
      continue
    source = path.read_text(encoding="utf-8")
    for marker in gpu_markers:
      if marker in source:
        violations.append((str(path.relative_to(REPO_ROOT)), marker))

  assert not violations, f"RuntimeFacade must not depend on GPU helper/probe implementation: {violations}"

def test_runtime_facade_capabilities_stay_independent_from_cuda_experiment_signals() -> None:
  source = runtime_facade_source_text()
  capabilities_body = source.split("RuntimeCapabilities RuntimeFacade::capabilities() const noexcept {", 1)[1]
  capabilities_body = capabilities_body.split(
    "RuntimeFidelityAdmission RuntimeFacade::admit_fidelity_request(",
    1,
  )[0]

  forbidden_markers = (
    "EF_ENABLE_CUDA_EXPERIMENTS",
    "EF_ENABLE_CUDA_RESIDENT_BACKEND",
    "cuda_runtime_built",
    "cuda_runtime_available",
    "device_count",
    "active_device",
    "compute_major",
    "compute_minor",
    "runtime_version",
    "free_global_mem_bytes",
    "total_global_mem_bytes",
    "device_name",
    "error_message",
    "probe_gpu_device",
    "gpu::probe_device",
    "last_visual_experiment_stats",
    "last_execution_observation_stats",
    "last_flight_shaping_stats",
    "used_cuda",
    "device_view",
    "device_ptr",
    "last_visual_output_device_ptr",
    "last_execution_observation_output_device_ptr",
    "last_flight_shaping_output_device_ptr",
  )
  violations = [marker for marker in forbidden_markers if marker in capabilities_body]
  assert not violations, (
    "RuntimeFacade.capabilities() must stay fail-closed and must not read CUDA "
    f"availability/helper/probe/device-resident signals: {violations}"
  )

def test_core_runtime_does_not_probe_gpu_for_facade_capability_projection() -> None:
  forbidden_markers = (
    "RuntimeCapabilities",
    "supports_exact_gpu_backend",
    "supports_resident_state",
    "supports_shadow_compare",
    "probe_gpu_device",
    "gpu::probe_device",
    "last_visual_experiment_stats",
    "last_execution_observation_stats",
    "last_flight_shaping_stats",
    "last_visual_output_device_ptr",
    "last_execution_observation_output_device_ptr",
    "last_flight_shaping_output_device_ptr",
  )
  violations: list[tuple[str, str]] = []
  for path in sorted(CORE_SRC.rglob("*")):
    if path.suffix not in {".h", ".cpp", ".cc", ".cxx"}:
      continue
    source = path.read_text(encoding="utf-8")
    for marker in forbidden_markers:
      if marker in source:
        violations.append((str(path.relative_to(REPO_ROOT)), marker))

  assert not violations, f"core runtime must not project maintained GPU/resident/shadow capabilities: {violations}"
