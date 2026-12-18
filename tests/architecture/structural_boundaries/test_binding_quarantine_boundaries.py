from __future__ import annotations

import pytest

from tests.architecture.structural_boundaries.helpers import *


pytestmark = pytest.mark.static_check


def test_bindings_core_keeps_explicit_diagnostics_and_legacy_allowlists() -> None:
  names = _simulation_kernel_binding_names()
  binding_set = set(names)
  text = bindings_core_text()


  assert BINDINGS_DIAGNOSTICS_ALLOWLIST.issubset(binding_set)
  assert BINDINGS_LEGACY_ALLOWLIST.issubset(binding_set)

  for name in binding_set:
    if name.startswith("debug_"):
      assert name in BINDINGS_DIAGNOSTICS_ALLOWLIST | BINDINGS_LEGACY_ALLOWLIST, (
        "new debug binding requires an explicit binding quarantine allowlist entry: "
        f"{name}"
      )

  # Classify every quarantined name, including bindings without debug_ prefixes.
  # The Ground native-probe surface retains its own exact allowlist below.
  def _registered(block: str) -> set[str]:
    return set(re.findall(r'\.def\s*\(\s*"([^"]+)"', block))

  quarantined_names = (
    _registered(_diagnostics_introspection_text(text))
    | _registered(
      _extract_function_block(text, "void bind_simulation_kernel_diagnostics_override_surface(")
    )
    | _registered(
      _extract_function_block(text, "void bind_simulation_kernel_legacy_compatibility_debug_surface(")
    )
  )
  maintained_names = _registered(
    _extract_function_block(text, "void bind_simulation_kernel_maintained_surface(")
  )
  allowlisted = BINDINGS_DIAGNOSTICS_ALLOWLIST | BINDINGS_LEGACY_ALLOWLIST
  assert quarantined_names == allowlisted, (
    f"unclassified bindings: {sorted(quarantined_names - allowlisted)}; "
    f"stale allowlist entries: {sorted(allowlisted - quarantined_names)}"
  )
  assert not allowlisted & maintained_names, (
    f"quarantined binding also on maintained surface: {sorted(allowlisted & maintained_names)}"
  )


def test_ground_native_probe_surface_is_exactly_its_allowlist_and_never_maintained() -> None:
  """Native-probe Ground tooling stays quarantined and enumerable.

  The surface serves `native_probe_only` tooling, so its names must be exactly the
  allowlist (no silent growth), each registered once (a second `.def` on an earlier
  surface would silently shadow it through nanobind overload order), and no Ground
  native-probe name may appear on the maintained surface, where it would read
  as supported API. #490 classifies the full endurance query loop here too;
  maintained facade/contract promotion still needs a reviewed Ground owner package.
  """
  text = bindings_core_text()
  assert "bind_simulation_kernel_diagnostics_ground_native_probe_surface(simulation_kernel);" in text
  ground_block = _extract_function_block(
    text,
    "void bind_simulation_kernel_diagnostics_ground_native_probe_surface(",
  )
  ground_names = set(re.findall(r'\.def\s*\(\s*"([^"]+)"', ground_block))
  assert ground_names == BINDINGS_GROUND_NATIVE_PROBE_ALLOWLIST

  class_start = text.index('nb::class_<SimulationKernel> simulation_kernel(m, "SimulationKernel");')
  every_registration = re.findall(r'\.def\s*\(\s*"([^"]+)"', text[class_start:])
  duplicated = sorted(
    name
    for name in BINDINGS_GROUND_NATIVE_PROBE_ALLOWLIST
    if every_registration.count(name) != 1
  )
  assert duplicated == [], f"native-probe Ground bindings registered more than once: {duplicated}"

  maintained_block = _extract_function_block(
    text,
    "void bind_simulation_kernel_maintained_surface(",
  )
  maintained_names = set(re.findall(r'\.def\s*\(\s*"([^"]+)"', maintained_block))
  leaked = sorted(ground_names & maintained_names)
  assert leaked == [], (
    f"native-probe bindings also registered on the maintained surface: {leaked}"
  )


@pytest.mark.parametrize("name", (
  "has_ground_infantry_endurance",
  "get_ground_infantry_endurance_state",
  "get_ground_infantry_work_sample",
))
def test_ground_endurance_query_loop_is_native_probe_only(name: str) -> None:
  """Pin all three roles independently of the general allowlist's contents."""
  text = bindings_core_text()
  ground_block = _extract_function_block(
    text,
    "void bind_simulation_kernel_diagnostics_ground_native_probe_surface(",
  )
  registration = rf'\.def\s*\(\s*"{name}"\s*,\s*&SimulationKernel::{name}\b'
  assert name in BINDINGS_GROUND_NATIVE_PROBE_ALLOWLIST
  assert len(re.findall(registration, ground_block)) == 1
  assert len(re.findall(rf'\.def\s*\(\s*"{name}"', text)) == 1, (
    f"{name} must be registered only on the Ground native-probe surface"
  )


def test_ground_and_arnis_queries_preserve_the_pending_owner_boundary() -> None:
  """Keep the no-maintained-leak constraint unchanged after #490 classification.

  Native-probe classification does not approve a maintained Ground facade.
  Do not waive this guard or restore the obsolete numeric snapshot.
  """
  maintained_block = _extract_function_block(
    bindings_core_text(),
    "void bind_simulation_kernel_maintained_surface(",
  )
  maintained_names = set(re.findall(r'\.def\s*\(\s*"([^"]+)"', maintained_block))
  leaked = sorted(name for name in maintained_names if re.search(r"ground|arnis|eastern_plain", name))
  assert leaked == [], (
    "Ground/Arnis bindings belong on the native-probe surface until a reviewed Ground "
    f"owner package promotes a facade/contract replacement; found on maintained: {leaked}"
  )


def test_bindings_core_direct_world_entity_drilling_stays_quarantined() -> None:
  text = bindings_core_text()
  maintained_block = _extract_function_block(
    text,
    "void bind_simulation_kernel_maintained_surface("
  )
  diagnostics_block = _diagnostics_introspection_text(text)
  legacy_block = _extract_function_block(
    text,
    "void bind_simulation_kernel_legacy_compatibility_debug_surface("
  )
  override_block = _extract_function_block(
    text,
    "void bind_simulation_kernel_diagnostics_override_surface("
  )
  assert "self.acquire_world_lease()" not in maintained_block
  assert "lookup_entity(" not in maintained_block
  assert "self.acquire_world_lease()" not in override_block
  assert "self.acquire_world_lease()" not in diagnostics_block
  assert "self.acquire_world_lease()" not in legacy_block
  assert "lookup_entity(" not in text


def test_synthetic_terrain_adapter_is_only_in_the_noninstallable_raw_source_test_module() -> None:
  """No production/diagnostics registration or generic fixture input survives."""
  cmake = _text(CMAKE_LISTS)
  adapter = "src/interfaces/python/testing/bindings_ground_terrain_test.cpp"
  access = "src/core/engine/testing/simulation_kernel_terrain_test_access.cpp"
  block = re.search(
    r"if \(BUILD_TESTING AND NOT EF_PRODUCTION_FACADE_ONLY\)(.*?)\nendif\(\)",
    cmake,
    re.DOTALL,
  )
  assert block is not None
  assert adapter in block[1] and access in block[1]
  assert "target_sources(ef_py PRIVATE" in block[1]
  assert "target_compile_definitions(ef_py PRIVATE" in block[1]
  assert "EF_ENVIRONMENT_TESTING" in block[1]
  assert "EF_GROUND_TERRAIN_PYTHON_TESTING" in block[1]
  assert cmake.count(adapter) == 1
  assert re.search(
    r"if \(NOT BUILD_TESTING OR EF_PRODUCTION_FACADE_ONLY\)\s*"
    r"install\(TARGETS ef_py DESTINATION \.\)\s*endif\(\)",
    cmake,
  )
  for target in ("ef_facade_backend", "ef_py_diagnostics"):
    assert not re.search(
      rf"target_(?:compile_definitions|sources)\({target}\b[^)]*"
      r"(?:EF_ENVIRONMENT_TESTING|EF_GROUND_TERRAIN_PYTHON_TESTING|bindings_ground_terrain_test)",
      cmake,
      re.DOTALL,
    )
  module = _text(BINDINGS_DIR / "python_module.cpp")
  assert re.search(
    r"#ifdef EF_GROUND_TERRAIN_PYTHON_TESTING\s*bind_ground_terrain_for_testing\(m\);\s*#endif",
    module,
  )
  adapter_text = _text(REPO_ROOT / adapter)
  assert "defined(EF_PRODUCTION_FACADE_ONLY)" in adapter_text
  assert "defined(EF_PYTHON_DIAGNOSTICS_MODULE)" in adapter_text
  assert "SimulationKernelTerrainTestAccess::replace_raster" in adapter_text
  assert "_replace_ground_terrain_for_testing" in adapter_text
  assert "_replace_ground_terrain_for_testing" not in bindings_core_text()
  for path in (
    "src/core/interfaces/environment_model.h",
    "src/core/engine/simulation_kernel.h",
    "src/core/engine/simulation_kernel.cpp",
    "src/models/environment/default_environment_model.cpp",
  ):
    text = _text(REPO_ROOT / path)
    assert "load_arnis_terrain_bundle" not in text
    assert "load_arnis_field_overlay" not in text
  environment = _text(REPO_ROOT / "src/models/environment/default_environment_model.cpp")
  assert '"arnis_cmo_bundle.v1"' not in environment
  assert '"arnis_cmo_features"' not in environment
