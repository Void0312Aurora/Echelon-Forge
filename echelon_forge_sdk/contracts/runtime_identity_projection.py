"""Canonical, passive value projection for the public v1 identity family.

This maintained detached v1 contract projects ordinary structured values, never
native object memory. A decoded value or matching digest conveys no runtime
admission, reference freshness, lease, permission, or supported ABI.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes, raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.composition.identity import canonical_v2_bytes, reject_duplicate_json_pairs
from echelon_forge_sdk.composition.values import freeze_json_value, thaw_json_value


SCHEMA_VERSION = "ef.runtime-identity-projection.v1"
DIGEST_PROFILE = "raw-file-sha256.v1"
MAX_ARTIFACT_BYTES = 4096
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


def is_runtime_identity_sha256(digest: Any) -> bool:
  """Check the exact lowercase SHA-256 text spelling of this detached profile."""
  return (type(digest) is str and len(digest) == 64
          and all(c in "0123456789abcdef" for c in digest))


def require_runtime_identity_profile(schema_version: str, digest_profile: str) -> None:
  """Admit the selected detached format only; no ABI or live validity inference."""
  if (type(schema_version) is not str or schema_version != SCHEMA_VERSION
      or type(digest_profile) is not str or digest_profile != DIGEST_PROFILE):
    raise RuntimeIdentityProjectionError("unsupported runtime identity version or digest profile")


@dataclass(frozen=True)
class RuntimeIdentityReadContract:
  """Compatibility facts for this maintained detached artifact reader only."""

  schema_version: str
  digest_profile: str
  supported_kinds: tuple[str, ...]
  max_artifact_bytes: int


def runtime_identity_read_contract() -> RuntimeIdentityReadContract:
  """Describe the supported detached format before selecting or reading files."""
  return RuntimeIdentityReadContract(
    SCHEMA_VERSION, DIGEST_PROFILE, tuple(sorted(_FIELDS)), MAX_ARTIFACT_BYTES,
  )


def negotiate_runtime_identity_read_contract(
  *, kind: str, schema_version: str, digest_profile: str,
) -> RuntimeIdentityReadContract:
  """Require an explicitly selected supported kind and format, without fallback.

  Success establishes format compatibility only. It verifies neither a selected
  pin nor artifact bytes and grants no live authority, ABI or freshness.
  """
  _require_kind(kind)
  require_runtime_identity_profile(schema_version, digest_profile)
  return runtime_identity_read_contract()


@dataclass(frozen=True)
class RuntimeIdentityArtifactSelection:
  """Independent owner selection, never synthesized from artifact metadata."""

  kind: str
  schema_version: str
  pin: ContentPin

  def validate(self) -> None:
    _require_kind(self.kind)
    if not isinstance(self.pin, ContentPin):
      raise RuntimeIdentityProjectionError("expected identity artifact content pin")
    require_runtime_identity_profile(self.schema_version, self.pin.profile)
    digest = self.pin.digest
    if not is_runtime_identity_sha256(digest):
      raise RuntimeIdentityProjectionError("expected a lowercase SHA-256 digest")


@dataclass(frozen=True)
class VerifiedRuntimeIdentityArtifact:
  """Detached bytes and immutable decoded value, not a live owner receipt.

  A consumer of caller-provided bytes must still perform its own selected-pin
  check. Merely constructing this value is not admission.
  """

  selection: RuntimeIdentityArtifactSelection
  data: bytes = field(repr=False)
  value: Mapping[str, Any] = field(repr=False)

  def value_copy(self) -> dict[str, Any]:
    """Obtain the ordinary detached value without mutating the verified snapshot."""
    return thaw_json_value(self.value)


def project_runtime_identity(
  kind: str, value: Any, *, schema_version: str = SCHEMA_VERSION, digest_profile: str = DIGEST_PROFILE,
) -> tuple[bytes, str]:
  """Return canonical artifact and SHA-256 of its exact, complete bytes.

  All scalar fields are represented as unsigned decimal text irrespective of
  their magnitude. Zero is retained as passive data, not deemed well formed.
  """
  _require_kind(kind)
  require_runtime_identity_profile(schema_version, digest_profile)
  document = {
    "schema_version": SCHEMA_VERSION,
    "kind": kind,
    "value": _convert(kind, value, reading=False, path="value"),
  }
  payload = canonical_v2_bytes(document)
  return payload, raw_sha256(payload)


def read_verified_runtime_identity(
  payload: bytes, *, selection: RuntimeIdentityArtifactSelection,
) -> VerifiedRuntimeIdentityArtifact:
  """Own the exact bytes and value verified against independently selected metadata."""
  if not isinstance(selection, RuntimeIdentityArtifactSelection):
    raise RuntimeIdentityProjectionError("expected identity artifact selection")
  selection.validate()
  if (
    type(payload) is not bytes
    or len(payload) > MAX_ARTIFACT_BYTES
    or not matches_raw_bytes(payload, sha256=selection.pin.digest)
  ):
    raise RuntimeIdentityProjectionError("identity artifact does not match expected bytes")
  try:
    document = json.loads(payload.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
  except (ValueError, RecursionError) as exc:
    raise RuntimeIdentityProjectionError("identity artifact is not valid UTF-8/JSON") from exc
  document = _object(document, {"schema_version", "kind", "value"}, "artifact")
  if document["schema_version"] != selection.schema_version or document["kind"] != selection.kind:
    raise RuntimeIdentityProjectionError("identity artifact version or kind mismatch")
  value = _convert(selection.kind, document["value"], reading=True, path="value")
  expected_payload, _ = project_runtime_identity(
    selection.kind, value, schema_version=selection.schema_version, digest_profile=selection.pin.profile,
  )
  if payload != expected_payload:
    raise RuntimeIdentityProjectionError("identity artifact is not canonical")
  return VerifiedRuntimeIdentityArtifact(selection, payload, freeze_json_value(value))


def read_runtime_identity(
  payload: bytes, *, expected_kind: str, expected_sha256: str
) -> dict[str, Any]:
  """Compatibility reader for the default detached v1/raw-file profile."""
  _require_kind(expected_kind)
  if not is_runtime_identity_sha256(expected_sha256):
    raise RuntimeIdentityProjectionError("identity artifact does not match expected bytes")
  selection = RuntimeIdentityArtifactSelection(
    expected_kind, SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, expected_sha256),
  )
  return read_verified_runtime_identity(payload, selection=selection).value_copy()
