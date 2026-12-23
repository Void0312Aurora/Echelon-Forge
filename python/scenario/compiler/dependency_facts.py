from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Literal

from python.composition.identity import encode_codepoint_finite_json_bytes


_DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")


def semantic_json_digest(value: Any) -> str:
    """Digest the semantic JSON value consumed by the scenario compiler."""
    return hashlib.sha256(encode_codepoint_finite_json_bytes(value)).hexdigest()


@dataclass(frozen=True)
class ScenarioDependencyFact:
    """Immutable semantic fact captured at the compiler read boundary."""

    path: str
    role: Literal["source", "import"]
    content_digest: str

    def __post_init__(self) -> None:
        if self.role not in ("source", "import"):
            raise ValueError("semantic dependency facts require a source or import role")
        if _DIGEST_PATTERN.fullmatch(self.content_digest) is None:
            raise ValueError("semantic dependency facts require a SHA-256 digest")


__all__ = ["ScenarioDependencyFact", "semantic_json_digest"]
