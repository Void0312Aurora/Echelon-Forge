from __future__ import annotations

import pytest

from tests.architecture.structural_boundaries.helpers import *


pytestmark = pytest.mark.static_check


def test_wp22_bindings_core_keeps_explicit_diagnostics_and_legacy_allowlists() -> None:
  names = _simulation_kernel_binding_names()
  binding_set = set(names)
  text = bindings_core_text()


  assert BINDINGS_DIAGNOSTICS_ALLOWLIST.issubset(binding_set)
  assert BINDINGS_LEGACY_ALLOWLIST.issubset(binding_set)

  for name in binding_set:
    if name.startswith("debug_"):
      assert name in BINDINGS_DIAGNOSTICS_ALLOWLIST | BINDINGS_LEGACY_ALLOWLIST, (
        "new debug binding requires an explicit WP22-E allowlist entry: "
        f"{name}"
      )

  assert "set_contact_list" in BINDINGS_DIAGNOSTICS_ALLOWLIST
  assert "debug_set_legacy_movement_command" in BINDINGS_LEGACY_ALLOWLIST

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


def test_wp22_ground_native_probe_surface_is_exactly_its_allowlist_and_never_maintained() -> None:
  """Native-probe Ground tooling stays quarantined and enumerable.

  The surface serves `native_probe_only` tooling, so its names must be exactly the
  allowlist (no silent growth), each registered once (a second `.def` on an earlier
  surface would silently shadow it through nanobind overload order), and no Ground
  native-probe name may appear on the maintained surface, where it would read
  as supported API. Other Ground query ownership remains pending in #490.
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


def test_ground_and_arnis_queries_preserve_the_pending_owner_boundary() -> None:
  """Keep #490 observable independently of retiring the historical count.

  This existing constraint is unresolved; current binding exposure is not an
  owner decision. Do not waive it or restore the obsolete numeric snapshot.
  """
  maintained_block = _extract_function_block(
    bindings_core_text(),
    "void bind_simulation_kernel_maintained_surface(",
  )
  maintained_names = set(re.findall(r'\.def\s*\(\s*"([^"]+)"', maintained_block))
  leaked = sorted(name for name in maintained_names if re.search(r"ground|arnis", name))
  assert leaked == [], (
    "Ground/Arnis bindings belong on the native-probe surface until a reviewed Ground "
    f"owner package promotes a facade/contract replacement; found on maintained: {leaked}"
  )


def test_wp22_bindings_core_direct_world_entity_drilling_stays_quarantined() -> None:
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
  quarantine_helper = _extract_function_block(
    text,
    "diagnostics_legacy_binding_entity_quarantine_lookup(SimulationKernel &self"
  )

  assert "self.acquire_world_lease()" not in maintained_block
  assert "lookup_entity(" not in maintained_block
  assert "self.acquire_world_lease()" not in override_block
  assert "self.acquire_world_lease()" in quarantine_helper
  assert "world_lease.world().entity(" in quarantine_helper
  assert "diagnostics_legacy_binding_entity_quarantine_lookup(" in diagnostics_block
  assert "diagnostics_legacy_binding_entity_quarantine_lookup(" in legacy_block
  assert "self.acquire_world_lease()" not in diagnostics_block
  assert "self.acquire_world_lease()" not in legacy_block
  assert "lookup_entity(" not in text

def test_wp22_legacy_debug_setter_routes_through_bridge_helpers_not_direct_component_writes() -> None:
  text = bindings_core_text()
  legacy_block = _extract_function_block(
    text,
    "void bind_simulation_kernel_legacy_compatibility_debug_surface("
  )
  setter_block = _extract_binding_lambda_block(
    legacy_block,
    "debug_set_legacy_movement_command",
  )

  assert "diagnostics_quarantined_legacy_movement_bridge_write(" in setter_block
  assert "diagnostics_legacy_binding_entity_quarantine_lookup(self, entity_id)" in setter_block
  assert "e.set<MovementCommand>" not in setter_block
  assert "make_legacy_autopilot_movement_command(" not in setter_block
  assert "set_compatibility_autopilot_movement_command(" not in setter_block
  assert "deactivate_compatibility_movement_command(e)" not in setter_block
  bridge_helper_block = _extract_function_block(
    text,
    "void diagnostics_quarantined_legacy_movement_bridge_write("
  )
  assert "set_compatibility_autopilot_movement_command(" in bridge_helper_block
  assert "deactivate_compatibility_movement_command(e)" in bridge_helper_block

def test_wp22_debug_movement_mirror_and_pending_shells_carry_quarantine_snapshot_markers() -> None:
  text = bindings_core_text()
  diagnostics_block = _diagnostics_introspection_text(text)
  legacy_block = _extract_function_block(
    text,
    "void bind_simulation_kernel_legacy_compatibility_debug_surface("
  )

  for binding_name in (
    "debug_get_pending_movement_command",
    "debug_get_pending_action_command",
  ):
    binding_block = _extract_binding_lambda_block(
      diagnostics_block,
      binding_name,
    )
    assert "diagnostics_mark_read_only_snapshot(" in binding_block
    assert '"diagnostics_pending_transport_shell"' in binding_block
    assert 'out["diagnostics_transport_shell"] = true;' in binding_block
    assert 'out["read_only_snapshot"] = true;' not in binding_block
    assert 'out["maintained_truth"] = false;' not in binding_block
    assert 'out["state_access_mode"] = "read_only_transport_shell";' in binding_block
    assert 'out["transport_shell_truth_owner"] =' in binding_block
    assert "read-only transport shell snapshot" in binding_block

  legacy_getter_block = _extract_binding_lambda_block(
    legacy_block,
    "debug_get_legacy_movement_command",
  )
  assert "diagnostics_mark_read_only_snapshot(" in legacy_getter_block
  assert '"diagnostics_legacy_mirror"' in legacy_getter_block
  assert 'out["diagnostics_legacy_mirror"] = true;' in legacy_getter_block
  assert 'out["state_access_mode"] = "read_only_legacy_mirror";' in legacy_getter_block
  assert 'out["mirror_truth_owner"] = "typed_control_state_bridge_projection";' in legacy_getter_block
  assert "read-only legacy movement shell mirror" in legacy_getter_block

  marker_helper = _extract_function_block(
    text,
    "void diagnostics_mark_read_only_snapshot("
  )
  assert 'out["diagnostics_only"] = true;' in marker_helper
  assert 'out["quarantined_surface"] = true;' in marker_helper
  assert 'out["read_only_snapshot"] = true;' in marker_helper
  assert 'out["maintained_truth"] = false;' in marker_helper
  assert (
    'out["diagnostics_quarantine_marker"] = "read_only_diagnostics_quarantine";'
    in marker_helper
  )


def test_wp22_typed_air_control_state_seam_stays_small_and_owner_named() -> None:
  control_state_text = _text(MISSION_COMMAND_CONTROL_STATE)
  resolution_text = _text(AIR_CONTROL_RESOLUTION)

  assert "struct MissionCommandTypedAirControlState {" in control_state_text
  assert "MissionCommandTypedAirControlState typed_air_control{};" in control_state_text
  assert "mission_command_typed_air_control_active(" in control_state_text
  assert "reset_mission_command_typed_air_control_state(" in control_state_text
  assert "set_mission_command_typed_air_control_state(" in control_state_text
  assert "active_typed_air_control_state(" in resolution_text
  assert "MissionCommandTypedAirControlState" in resolution_text


def test_wp22_command_link_pending_transport_headers_keep_typed_owner_markers_explicit() -> None:
  command_link = _text(REPO_ROOT / "src" / "components" / "command" / "command_link.h")
  bridge = _text(REPO_ROOT / "src" / "components" / "command" / "legacy_command_bridge.h")
  command_api = _text(REPO_ROOT / "src" / "core" / "engine" / "simulation_kernel_command_api.cpp")
  command_link_system = _text(REPO_ROOT / "src" / "systems" / "systems" / "command_link_system.h")

  for required in (
    "refresh_pending_movement_command_diagnostics_shell(",
    "typed_air_control_bridge",
  ):
    assert required in command_link

  for required in (
    "refresh_compatibility_typed_air_control_from_pending_action_bridge(",
    "refresh_optional_pending_action_typed_air_control_bridge(",
  ):
    assert required in bridge

  for required in (
    "refresh_pending_action_command_typed_air_control_bridge(*pending);",
    "refresh_pending_movement_command_diagnostics_shell(*pending);",
  ):
    assert required in command_api

  for required in (
    "refresh_optional_pending_action_typed_air_control_bridge(",
    "refresh_pending_movement_command_diagnostics_shell(pending);",
  ):
    assert required in command_link_system
