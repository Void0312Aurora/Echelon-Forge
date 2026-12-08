from __future__ import annotations

import pytest

import re
from pathlib import Path

from tests.support.xmacro_text import expand_header_field_incs


REPO_ROOT = Path(__file__).resolve().parents[3]
DTO_HEADER = REPO_ROOT / "src" / "runtime" / "contracts" / "runtime_dto_contracts.h"
FACADE_TYPES = REPO_ROOT / "src" / "runtime" / "facade" / "runtime_facade_types.h"


pytestmark = pytest.mark.static_check


def _text(path: Path) -> str:
  text = path.read_text(encoding="utf-8")
  return expand_header_field_incs(text)


def _struct_body(header: str, struct_name: str) -> str:
  pattern = rf"\bstruct\s+{re.escape(struct_name)}\b[^{{;]*\{{(?P<body>.*?)\n\}};"
  match = re.search(pattern, header, flags=re.DOTALL)
  assert match is not None, f"{struct_name} missing from {DTO_HEADER}"
  return match.group("body")


def test_runtime_dto_contract_header_does_not_include_core_or_engine_layers() -> None:
  include_lines = re.findall(
    r"^\s*#\s*include\s+[<\"]([^>\"]+)[>\"]",
    _text(DTO_HEADER),
    flags=re.MULTILINE,
  )
  forbidden = [
    include_path
    for include_path in include_lines
    if "core/" in include_path or "engine/" in include_path
  ]
  assert forbidden == []


def test_device_resident_output_descriptor_stays_additive_export_only_surface() -> None:
  header = _text(FACADE_TYPES)
  capabilities = _struct_body(header, "RuntimeCapabilities")

  assert "DeviceResidentOutputDescriptor" not in capabilities
  for forbidden in (
    "output_shape",
    "dtype",
    "element_count",
    "source_snapshot",
    "sync_or_export_barrier",
    "host_visible_availability",
    "diagnostics_label",
    "consumer_constraints",
  ):
    assert forbidden not in capabilities, (
      "RuntimeCapabilities must stay a support projection, not a "
      f"device-output transport schema; found {forbidden!r}"
    )


def test_host_visible_packets_do_not_inline_device_resident_descriptor_fields() -> None:
  header = _text(FACADE_TYPES)
  observation_packet = _struct_body(header, "ObservationBatchPacket")
  engagement_packet = _struct_body(header, "EngagementEventPacket")

  for forbidden in (
    "device_ptr",
    "device_pointer",
    "device_buffer",
    "device_address",
    "output_shape",
    "dtype",
    "element_count",
    "host_visible_availability",
    "consumer_constraints",
  ):
    assert forbidden not in observation_packet, (
      "ObservationBatchPacket must remain a host-visible export envelope; "
      f"found device-resident descriptor token {forbidden!r}"
    )
    assert forbidden not in engagement_packet, (
      "EngagementEventPacket must remain a host-visible export envelope; "
      f"found device-resident descriptor token {forbidden!r}"
    )
