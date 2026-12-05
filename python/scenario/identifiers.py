"""Stable identifiers shared by scenario compilation and mission adapters."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def stable_ref_id(payload: Any) -> int:
    """Build the historical deterministic 64-bit reference ID."""
    try:
        text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    except Exception:
        text = repr(payload)
    digest = hashlib.sha1(text.encode("utf-8")).digest()
    value = int.from_bytes(digest[:8], "big", signed=False)
    return value or 1
