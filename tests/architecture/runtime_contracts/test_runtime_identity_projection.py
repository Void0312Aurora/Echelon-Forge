"""Passive, engine-independent qualification of the proposed v1 projection."""

from __future__ import annotations

import hashlib
import importlib
import json
from copy import deepcopy
from dataclasses import FrozenInstanceError

import pytest

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.runtime_identity_projection import (
  RuntimeIdentityArtifactSelection,
  RuntimeIdentityProjectionError,
  negotiate_runtime_identity_read_contract,
  project_runtime_identity,
  read_runtime_identity,
  read_verified_runtime_identity,
  runtime_identity_read_contract,
)


_VERSION = "ef.runtime-identity-projection.v1"
_MAX_WORD = (1 << 64) - 1
_CPP_KIND = {
  "RuntimeIdentity128": "runtime_identity_128",
  "RuntimeHostIdentity": "runtime_host_identity",
  "RuntimeIncarnationRef": "runtime_incarnation_ref",
  "RuntimeWorldRef": "runtime_world_ref",
  "RuntimeEntityRef": "runtime_entity_ref",
  "RuntimeEpisodeRef": "runtime_episode_ref",
  "RuntimeRequestRef": "runtime_request_ref",
  "RuntimeResultRef": "runtime_result_ref",
}


def _generated_schema(kind: str):
  return importlib.import_module(
    f"tools.maintenance.dto_schema.schemas.runtime_contracts.{kind}_fields"
  ).SCHEMA


def _ordinary_value(kind: str, values) -> dict:
  return {
    field.name: (
      next(values)
      if field.cpp_type == "std::uint64_t"
      else _ordinary_value(_CPP_KIND[field.cpp_type], values)
    )
    for field in reversed(_generated_schema(kind).fields)
  }


def _decimal_text(value: dict) -> dict:
  return {
    key: _decimal_text(item) if isinstance(item, dict) else str(item)
    for key, item in value.items()
  }


def _encode(document: dict) -> bytes:
  # All valid fields/content in this profile are ASCII. The independent stdlib
  # encoder is therefore an exact oracle, without reusing the production writer.
  return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _read(payload: bytes, kind: str) -> dict:
  return read_runtime_identity(
    payload, expected_kind=kind, expected_sha256=hashlib.sha256(payload).hexdigest()
  )


@pytest.mark.parametrize("kind", _CPP_KIND.values())
def test_generated_value_shape_and_exact_bytes(kind: str) -> None:
  schema = _generated_schema(kind)
  assert schema.name == kind
  values = iter([_MAX_WORD, 9007199254740993, 0, 1, 17, 23, 31, 41, 53, 61, 71, 83])
  ordinary = _ordinary_value(kind, values)
  expected = _encode({
    "kind": kind, "schema_version": _VERSION, "value": _decimal_text(ordinary),
  })
  payload, digest = project_runtime_identity(kind, ordinary)
  assert payload == expected
  assert digest == hashlib.sha256(expected).hexdigest()
  assert _read(payload, kind) == ordinary
  assert project_runtime_identity(kind, dict(reversed(tuple(ordinary.items())))) == (
    payload, digest
  )


def test_read_contract_describes_the_actual_detached_reader() -> None:
  from itertools import repeat

  contract = runtime_identity_read_contract()
  assert contract.schema_version == _VERSION
  assert contract.digest_profile == "raw-file-sha256.v1"
  assert contract.supported_kinds == tuple(sorted(_CPP_KIND.values()))
  assert contract.max_artifact_bytes == 4096
  with pytest.raises(FrozenInstanceError):
    contract.schema_version = "other-version"

  for kind in contract.supported_kinds:
    negotiated = negotiate_runtime_identity_read_contract(
      kind=kind, schema_version=_VERSION, digest_profile="raw-file-sha256.v1",
    )
    assert negotiated == contract
    value = _ordinary_value(kind, repeat(_MAX_WORD))
    payload, digest = project_runtime_identity(kind, value)
    assert len(payload) <= negotiated.max_artifact_bytes
    selected = RuntimeIdentityArtifactSelection(
      kind, negotiated.schema_version, ContentPin(negotiated.digest_profile, digest),
    )
    assert read_verified_runtime_identity(payload, selection=selected).value_copy() == value


@pytest.mark.parametrize("supplied, expected_error", [
  ({"kind": "runtime_unknown"}, "unsupported runtime identity kind"),
  ({"kind": None}, "unsupported runtime identity kind"),
  ({"schema_version": "ef.runtime-identity-projection.v2"},
   "unsupported runtime identity version or digest profile"),
  ({"schema_version": 1}, "unsupported runtime identity version or digest profile"),
  ({"digest_profile": "raw-file-sha256.v2"},
   "unsupported runtime identity version or digest profile"),
  ({"digest_profile": b"raw-file-sha256.v1"},
   "unsupported runtime identity version or digest profile"),
])
def test_read_contract_refuses_incompatible_selections(supplied, expected_error) -> None:
  requested = {"kind": "runtime_identity_128", "schema_version": _VERSION,
               "digest_profile": "raw-file-sha256.v1"}
  requested.update(supplied)
  with pytest.raises(RuntimeIdentityProjectionError, match=expected_error):
    negotiate_runtime_identity_read_contract(**requested)


def test_negotiated_contract_does_not_verify_artifact_or_pin() -> None:
  kind = "runtime_identity_128"
  contract = negotiate_runtime_identity_read_contract(
    kind=kind, schema_version=_VERSION, digest_profile="raw-file-sha256.v1",
  )
  payload, digest = project_runtime_identity(kind, {"high": 1, "low": 2})
  selected = RuntimeIdentityArtifactSelection(
    kind, contract.schema_version, ContentPin(contract.digest_profile, digest),
  )
  with pytest.raises(RuntimeIdentityProjectionError, match="expected bytes"):
    read_verified_runtime_identity(payload + b"\n", selection=selected)

  oversized = b" " * (contract.max_artifact_bytes + 1)
  oversized_selected = RuntimeIdentityArtifactSelection(
    kind, contract.schema_version,
    ContentPin(contract.digest_profile, hashlib.sha256(oversized).hexdigest()),
  )
  with pytest.raises(RuntimeIdentityProjectionError, match="expected bytes"):
    read_verified_runtime_identity(oversized, selection=oversized_selected)


@pytest.mark.parametrize("kind", _CPP_KIND.values())
def test_zero_shape_is_passive_data_not_a_validity_claim(kind: str) -> None:
  from itertools import repeat

  ordinary = _ordinary_value(kind, repeat(0))
  payload, _ = project_runtime_identity(kind, ordinary)
  assert _read(payload, kind) == ordinary


@pytest.mark.parametrize("kind", _CPP_KIND.values())
def test_generated_shape_is_closed_in_both_directions(kind: str) -> None:
  from itertools import repeat

  ordinary = _ordinary_value(kind, repeat(_MAX_WORD))
  for missing in ordinary:
    incomplete = {key: item for key, item in ordinary.items() if key != missing}
    with pytest.raises(RuntimeIdentityProjectionError):
      project_runtime_identity(kind, incomplete)
    with pytest.raises(RuntimeIdentityProjectionError):
      _read(_encode({
        "kind": kind, "schema_version": _VERSION, "value": _decimal_text(incomplete),
      }), kind)
  extra = {**ordinary, "unexpected": 1}
  with pytest.raises(RuntimeIdentityProjectionError):
    project_runtime_identity(kind, extra)
  with pytest.raises(RuntimeIdentityProjectionError):
    _read(_encode({"kind": kind, "schema_version": _VERSION, "value": _decimal_text(extra)}), kind)


@pytest.mark.parametrize("word", [True, -1, 1.0, "1", 1 << 64, None, []])
def test_writer_rejects_non_uint64_in_deep_field(word) -> None:
  from itertools import repeat

  value = _ordinary_value("runtime_result_ref", repeat(1))
  value["request"]["episode"]["world"]["incarnation"]["host"]["boot_id"]["high"] = word
  with pytest.raises(RuntimeIdentityProjectionError, match=r"boot_id\.high"):
    project_runtime_identity("runtime_result_ref", value)


@pytest.mark.parametrize("word", [0, True, "", "+1", "-1", "01", " 1", "١",
                                  str(1 << 64), "9" * 21, None, []])
def test_reader_rejects_noncanonical_deep_field(word) -> None:
  from itertools import repeat

  kind = "runtime_result_ref"
  value = _decimal_text(_ordinary_value(kind, repeat(1)))
  value["request"]["episode"]["world"]["incarnation"]["host"]["boot_id"]["high"] = word
  with pytest.raises(RuntimeIdentityProjectionError, match=r"boot_id\.high"):
    _read(_encode({"kind": kind, "schema_version": _VERSION, "value": value}), kind)


def test_nested_missing_field_and_digest_mismatch() -> None:
  from itertools import repeat

  kind = "runtime_result_ref"
  value = _ordinary_value(kind, repeat(1))
  payload, digest = project_runtime_identity(kind, value)
  different = deepcopy(value)
  different["request"]["episode"]["world"]["incarnation"]["host"]["boot_id"]["high"] = 2
  changed_payload, changed_digest = project_runtime_identity(kind, different)
  assert changed_digest != digest
  with pytest.raises(RuntimeIdentityProjectionError, match="expected bytes"):
    read_runtime_identity(changed_payload, expected_kind=kind, expected_sha256=digest)
  del different["request"]["episode"]["world"]["incarnation"]["host"]["boot_id"]["low"]
  with pytest.raises(RuntimeIdentityProjectionError, match=r"boot_id"):
    project_runtime_identity(kind, different)
  with pytest.raises(RuntimeIdentityProjectionError, match=r"boot_id"):
    _read(_encode({"kind": kind, "schema_version": _VERSION,
                   "value": _decimal_text(different)}), kind)
  assert _read(payload, kind) == value


@pytest.mark.parametrize("alteration", [
  lambda data: data + b"\n",
  lambda data: b"\xef\xbb\xbf" + data,
  lambda data: data.replace(b'"high":', b'"h\\u0069gh":'),
  lambda data: data.replace(b'"high":', b'"high":"1","high":'),
  lambda data: data.replace(b'projection.v1', b'projection.v2'),
  lambda data: data.replace(b'runtime_identity_128', b'runtime_host_identity'),
  lambda data: data.replace(b'"value":', b'"extra":0,"value":'),
  lambda data: b"\xff",
])
def test_reader_rejects_noncanonical_bytes_even_with_matching_digest(alteration) -> None:
  kind = "runtime_identity_128"
  payload, _ = project_runtime_identity(kind, {"high": 1, "low": 2})
  with pytest.raises(RuntimeIdentityProjectionError):
    _read(alteration(payload), kind)


def test_expected_kind_is_independently_selected() -> None:
  payload, digest = project_runtime_identity("runtime_identity_128", {"high": 1, "low": 2})
  with pytest.raises(RuntimeIdentityProjectionError, match="kind mismatch"):
    read_runtime_identity(payload, expected_kind="runtime_host_identity", expected_sha256=digest)
  with pytest.raises(RuntimeIdentityProjectionError, match="unsupported"):
    project_runtime_identity("not_a_shape", {})
  with pytest.raises(RuntimeIdentityProjectionError, match="unsupported"):
    read_runtime_identity(payload, expected_kind="not_a_shape", expected_sha256=digest)


def test_reader_requires_actual_immutable_bytes_and_selected_digest_text() -> None:
  kind = "runtime_identity_128"
  payload, digest = project_runtime_identity(kind, {"high": 1, "low": 2})
  with pytest.raises(RuntimeIdentityProjectionError):
    read_runtime_identity(bytearray(payload), expected_kind=kind, expected_sha256=digest)
  with pytest.raises(RuntimeIdentityProjectionError):
    read_runtime_identity(payload, expected_kind=kind, expected_sha256=digest.encode("ascii"))
