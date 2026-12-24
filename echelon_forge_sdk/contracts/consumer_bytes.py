"""Independent selection of exact immutable raw bytes.

This passive selection is used by the selected resource and authoring reads.
It is not a locator, grant, signature, or proof that an owner has admitted the
referenced bytes. Each service retains its own interpretation and access rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes
from echelon_forge_sdk.composition.declarations import ContentPin


@dataclass(frozen=True)
class PinnedByteSelection:
    """An independently supplied v1 raw-byte pin and exact byte count."""

    pin: ContentPin
    size_bytes: int

    def __post_init__(self) -> None:
        if (
            type(self.pin) is not ContentPin
            or self.pin.profile != "raw-file-sha256.v1"
            or re.fullmatch(r"[0-9a-f]{64}", self.pin.digest) is None
        ):
            raise ValueError("expected a raw-file-sha256.v1 content pin")
        if type(self.size_bytes) is not int or self.size_bytes < 0:
            raise ValueError("expected a nonnegative integer byte count")

    def matches(self, data: bytes) -> bool:
        """Check these exact facts, never reserialize or resolve the bytes."""
        return type(data) is bytes and matches_raw_bytes(
            data, sha256=self.pin.digest, size=self.size_bytes,
        )
