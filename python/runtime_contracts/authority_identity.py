"""Shared Authority v2 byte and detached-digest profile with owner error context."""

from __future__ import annotations

import json
from typing import Any

from echelon_forge_sdk.composition.identity import (
  IdentityEncodingError,
  DuplicateJsonKeyError,
  reject_duplicate_json_pairs,
  authority_digest_sha256 as _authority_digest_sha256,
  canonical_v2_bytes,
)


class AuthorityContractError(ValueError):
  """Raised when an authority payload or envelope fails closed."""


def canonical_json_bytes(value: Any) -> bytes:
  """Return UTF-8 RFC-8785 profile bytes with project schema restrictions."""
  try:
    return canonical_v2_bytes(value)
  except IdentityEncodingError as error:
    raise AuthorityContractError(str(error)) from None


def authority_digest_sha256(domain: str, media_type: str, payload_bytes: bytes) -> str:
  try:
    return _authority_digest_sha256(domain, media_type, payload_bytes)
  except IdentityEncodingError as error:
    raise AuthorityContractError(str(error)) from None


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
  try:
    return reject_duplicate_json_pairs(pairs)
  except DuplicateJsonKeyError as error:
    raise AuthorityContractError(f"duplicate object key: {error.key!r}") from None


def parse_canonical_json_bytes(payload_bytes: bytes) -> dict[str, Any]:
  if payload_bytes.startswith(b"\xef\xbb\xbf"):
    raise AuthorityContractError("UTF-8 BOM is forbidden")
  try:
    parsed = json.loads(
      payload_bytes.decode("utf-8"),
      object_pairs_hook=_reject_duplicate_pairs,
      parse_constant=lambda value: (_ for _ in ()).throw(AuthorityContractError(f"non-finite JSON constant: {value}")),
    )
  except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
    raise AuthorityContractError(f"invalid UTF-8/JSON authority payload: {exc}") from exc
  if not isinstance(parsed, dict):
    raise AuthorityContractError("authority payload must be a JSON object")
  if canonical_json_bytes(parsed) != payload_bytes:
    raise AuthorityContractError("payload is not canonical JSON v2")
  return parsed
