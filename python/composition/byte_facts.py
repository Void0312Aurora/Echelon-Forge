"""Exact raw-byte facts, independent of domain admission and media policy."""

from __future__ import annotations

import hashlib


def raw_sha256(value: bytes) -> str:
    """Compute SHA-256 over the given bytes without normalization."""
    return hashlib.sha256(value).hexdigest()


def matches_raw_bytes(value: bytes, *, sha256: str, size: int | None = None) -> bool:
    """Check a known digest and, when supplied, size without reserializing bytes."""
    return (size is None or len(value) == size) and raw_sha256(value) == sha256
