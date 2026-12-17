"""Exact raw-byte facts, independent of domain admission and media policy."""

from __future__ import annotations

import hashlib
from pathlib import Path


def raw_sha256(value: bytes) -> str:
    """Compute SHA-256 over the given bytes without normalization."""
    return hashlib.sha256(value).hexdigest()


def matches_raw_bytes(value: bytes, *, sha256: str, size: int | None = None) -> bool:
    """Check a known digest and, when supplied, size without reserializing bytes."""
    return (size is None or len(value) == size) and raw_sha256(value) == sha256

def raw_file_facts(path: Path) -> tuple[str, int]:
    """Read an already selected file once, returning raw SHA-256 and byte count.

    The caller owns path selection, exception mapping, pins and admission.
    Counting the hashed chunks avoids a separate size observation.
    """
    digest = hashlib.sha256()
    byte_length = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            byte_length += len(chunk)
    return digest.hexdigest(), byte_length
