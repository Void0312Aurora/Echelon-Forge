from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from python.composition.identity import encode_codepoint_finite_json_bytes


_DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")


def semantic_json_digest(value: Any) -> str:
    """Digest the semantic JSON value consumed by the scenario compiler."""
    return hashlib.sha256(encode_codepoint_finite_json_bytes(value)).hexdigest()


def dependency_digest(path: str, raw_bytes: bytes, value: Any) -> tuple[str, str]:
    """Return the historical dependency digest and its explicit profile."""
    if Path(path).suffix == ".json":
        return semantic_json_digest(value), "semantic_json"
    return hashlib.sha256(raw_bytes).hexdigest(), "raw_bytes"


@dataclass(frozen=True)
class ScenarioDependencyFact:
    """Immutable dependency identity captured at the compiler read boundary."""

    path: str
    role: Literal["source", "import", "resource"]
    content_digest: str
    digest_profile: Literal["semantic_json", "raw_bytes"] = "semantic_json"

    def __post_init__(self) -> None:
        if self.role not in ("source", "import", "resource"):
            raise ValueError("semantic dependency facts require a source, import or resource role")
        if _DIGEST_PATTERN.fullmatch(self.content_digest) is None:
            raise ValueError("semantic dependency facts require a SHA-256 digest")
        if self.digest_profile not in ("semantic_json", "raw_bytes"):
            raise ValueError("unknown scenario dependency digest profile")


__all__ = ["ScenarioDependencyFact", "dependency_digest", "semantic_json_digest"]
