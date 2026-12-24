"""Stable identifiers shared by scenario compilation and mission adapters."""

from __future__ import annotations

import hashlib
from typing import Any

from echelon_forge_sdk.composition.identity import encode_ascii_escaped_python_json_v1_bytes


def stable_ref_id(payload: Any) -> int:
    """Build the historical deterministic 64-bit reference ID."""
    try:
        data = encode_ascii_escaped_python_json_v1_bytes(payload)
    except Exception:
        data = repr(payload).encode("utf-8")
    digest = hashlib.sha1(data).digest()
    value = int.from_bytes(digest[:8], "big", signed=False)
    return value or 1
