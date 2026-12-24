"""Exact, independently pinned raw source decoding for selected compiler ingress."""

from __future__ import annotations

import json
from typing import Any

from echelon_forge_sdk.composition.identity import (
    encode_codepoint_finite_json_bytes,
    reject_duplicate_json_pairs,
)
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection


def decode_prebound_json(data: bytes, selection: PinnedByteSelection, *, label: str) -> dict[str, Any]:
    """Verify the bytes actually decoded; no paths, defaults or reserialization."""
    if type(selection) is not PinnedByteSelection or not selection.matches(data):
        raise ValueError(f"{label} bytes do not match independent pin/size")
    raw = json.loads(data.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    if not isinstance(raw, dict):
        raise ValueError(f"{label} must contain a JSON object")
    # Validate finite JSON and UTF-8 scalar text before the actual compiler.
    encode_codepoint_finite_json_bytes(raw)
    return raw
