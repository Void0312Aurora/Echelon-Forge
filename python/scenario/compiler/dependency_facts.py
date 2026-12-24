from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from python.composition.identity import encode_codepoint_finite_json_bytes
from python.composition.byte_facts import raw_sha256


_DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")


def semantic_json_digest(value: Any) -> str:
    """Digest the semantic JSON value consumed by the scenario compiler."""
    return raw_sha256(encode_codepoint_finite_json_bytes(value))


def dependency_digest(path: str, raw_bytes: bytes, value: Any) -> tuple[str, str]:
    """Return the historical dependency digest and its explicit profile."""
    # v1 selects the digest profile from the canonical dependency, not the
    # spelling of the occurrence (a .json symlink can select a raw payload).
    if Path(path).resolve().suffix == ".json":
        return semantic_json_digest(value), "semantic_json"
    return raw_sha256(raw_bytes), "raw_bytes"


@dataclass(frozen=True)
class ScenarioDependencyFact:
    """Immutable dependency identity captured at the compiler read boundary."""

    path: str
    role: Literal["source", "import", "resource"]
    content_digest: str
    digest_profile: Literal["semantic_json", "raw_bytes"] = "semantic_json"
    canonical_path: str | None = None
    semantic_content_digest: str | None = None

    def __post_init__(self) -> None:
        if self.role not in ("source", "import", "resource"):
            raise ValueError("semantic dependency facts require a source, import or resource role")
        if _DIGEST_PATTERN.fullmatch(self.content_digest) is None:
            raise ValueError("semantic dependency facts require a SHA-256 digest")
        if self.digest_profile not in ("semantic_json", "raw_bytes"):
            raise ValueError("unknown scenario dependency digest profile")
        if self.canonical_path is None:
            object.__setattr__(self, "canonical_path", str(Path(self.path).resolve()))
        if self.semantic_content_digest is None and self.digest_profile == "semantic_json":
            object.__setattr__(self, "semantic_content_digest", self.content_digest)
        if self.semantic_content_digest is not None and _DIGEST_PATTERN.fullmatch(
            self.semantic_content_digest
        ) is None:
            raise ValueError("semantic content requires a SHA-256 digest")


__all__ = ["ScenarioDependencyFact", "dependency_digest", "semantic_json_digest"]
