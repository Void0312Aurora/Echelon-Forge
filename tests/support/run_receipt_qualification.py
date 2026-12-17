"""Synthetic RunReceipt construction for qualification, not host issuance."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from python.runtime_contracts.authority_identity import authority_digest_sha256, canonical_json_bytes
from python.runtime_contracts.authority_specifications import ENVELOPE_VERSION
from python.runtime_contracts.run_receipt import validate_run_receipt, validate_run_receipt_payload
from python.runtime_contracts.run_receipt_specifications import (
  AUTHORITY_KIND, SCHEMA_VERSION, CONTRACT_VERSION, WRITER_ROLE, DOMAIN, MEDIA_TYPE,
  HASH_ALGORITHM, CANONICALIZATION,
)


def build_run_receipt(**fields: Any) -> dict[str, Any]:
  payload = validate_run_receipt_payload({
    "authority_kind": AUTHORITY_KIND,
    "schema_version": SCHEMA_VERSION,
    "contract_version": CONTRACT_VERSION,
    "writer_role": WRITER_ROLE,
    "hash_algorithm": HASH_ALGORITHM,
    **deepcopy(fields),
  })
  return validate_run_receipt({
    "canonicalization": CANONICALIZATION,
    "domain": DOMAIN,
    "envelope_version": ENVELOPE_VERSION,
    "media_type": MEDIA_TYPE,
    "payload": payload,
    "payload_sha256": authority_digest_sha256(DOMAIN, MEDIA_TYPE, canonical_json_bytes(payload)),
    "signatures": [],
  })
