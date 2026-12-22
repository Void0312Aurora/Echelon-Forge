"""Canonical, passive value projection for the public v1 identity family.

This reviewable implementation projects ordinary structured values, never
native object memory. A decoded value or matching digest conveys no runtime
admission, reference freshness, lease, permission, or supported ABI.
"""

from __future__ import annotations

import json
from typing import Any

from python.composition.byte_facts import matches_raw_bytes, raw_sha256
from python.composition.identity import canonical_v2_bytes, reject_duplicate_json_pairs


SCHEMA_VERSION = "ef.runtime-identity-projection.v1"
_WORD = "uint64"
_WORD_MAX = (1 << 64) - 1

# The version is intentionally frozen rather than inferred at runtime from a
# changing schema. Tests compare every field/type with the generated DTO source;
# generation changes cannot silently alter this artifact profile.
_FIELDS: dict[str, tuple[tuple[str, str], ...]] = {
  "runtime_identity_128": (("high", _WORD), ("low", _WORD)),
  "runtime_host_identity": (
    ("host_id", "runtime_identity_128"),
    ("boot_id", "runtime_identity_128"),
  ),
  "runtime_incarnation_ref": (
    ("host", "runtime_host_identity"),
    ("incarnation_epoch", _WORD),
  ),
  "runtime_world_ref": (
    ("incarnation", "runtime_incarnation_ref"),
    ("world_slot", _WORD),
    ("world_generation", _WORD),
  ),
  "runtime_entity_ref": (
    ("world", "runtime_world_ref"),
    ("entity_id", _WORD),
    ("entity_generation", _WORD),
  ),
  "runtime_episode_ref": (
    ("world", "runtime_world_ref"),
    ("episode_id", "runtime_identity_128"),
    ("episode_generation", _WORD),
  ),
  "runtime_request_ref": (
    ("episode", "runtime_episode_ref"),
    ("request_sequence", _WORD),
  ),
  "runtime_result_ref": (("request", "runtime_request_ref"),),
}


class RuntimeIdentityProjectionError(ValueError):
  """An identity value or artifact is outside the versioned projection."""


def _object(value: Any, names: set[str], path: str) -> dict[str, Any]:
  if type(value) is not dict or set(value) != names:
    raise RuntimeIdentityProjectionError(f"{path}: expected exactly the declared fields")
  return value


def _word(value: Any, *, reading: bool, path: str) -> int | str:
  if reading:
    if (
      type(value) is not str
      or not value.isascii()
      or not value.isdigit()
      or len(value) > 20
      or (len(value) > 1 and value.startswith("0"))
    ):
      raise RuntimeIdentityProjectionError(f"{path}: expected canonical uint64 decimal text")
    number = int(value)
  else:
    number = value
  if type(number) is not int or not 0 <= number <= _WORD_MAX:
    raise RuntimeIdentityProjectionError(f"{path}: expected uint64")
  return number if reading else str(number)


def _convert(kind: str, value: Any, *, reading: bool, path: str) -> dict[str, Any]:
  fields = _FIELDS[kind]
  object_value = _object(value, {name for name, _ in fields}, path)
  result = {}
  for name, field_kind in fields:
    field_path = f"{path}.{name}"
    if field_kind == _WORD:
      result[name] = _word(object_value[name], reading=reading, path=field_path)
    else:
      result[name] = _convert(field_kind, object_value[name], reading=reading, path=field_path)
  return result


def _require_kind(kind: str) -> None:
  if type(kind) is not str or kind not in _FIELDS:
    raise RuntimeIdentityProjectionError("unsupported runtime identity kind")


def project_runtime_identity(kind: str, value: Any) -> tuple[bytes, str]:
  """Return the canonical artifact and SHA-256 of its exact, complete bytes.

  All scalar fields are represented as unsigned decimal text irrespective of
  their magnitude. Zero is retained as passive data, not deemed well formed.
  """
  _require_kind(kind)
  document = {
    "schema_version": SCHEMA_VERSION,
    "kind": kind,
    "value": _convert(kind, value, reading=False, path="value"),
  }
  payload = canonical_v2_bytes(document)
  return payload, raw_sha256(payload)


def read_runtime_identity(
  payload: bytes, *, expected_kind: str, expected_sha256: str
) -> dict[str, Any]:
  """Decode only the exact selected version, kind, shape and canonical bytes."""
  _require_kind(expected_kind)
  if (
    type(payload) is not bytes
    or type(expected_sha256) is not str
    or not matches_raw_bytes(payload, sha256=expected_sha256)
  ):
    raise RuntimeIdentityProjectionError("identity artifact does not match expected bytes")
  try:
    document = json.loads(payload.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
  except (ValueError, RecursionError) as exc:
    raise RuntimeIdentityProjectionError("identity artifact is not valid UTF-8/JSON") from exc
  document = _object(document, {"schema_version", "kind", "value"}, "artifact")
  if document["schema_version"] != SCHEMA_VERSION or document["kind"] != expected_kind:
    raise RuntimeIdentityProjectionError("identity artifact version or kind mismatch")
  value = _convert(expected_kind, document["value"], reading=True, path="value")
  expected_payload, _ = project_runtime_identity(expected_kind, value)
  if payload != expected_payload:
    raise RuntimeIdentityProjectionError("identity artifact is not canonical")
  return value
