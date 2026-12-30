from __future__ import annotations

import json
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


def dependency_fact_matches_current_bytes(
    fact: "ScenarioDependencyFact", *, require_exact_resources: bool = False,
) -> bool:
    """Check one retained compiler fact against the current selected file.

    ``ScenarioCompiler`` keeps the accepted bytes' digest in the compiled
    product.  Timestamp observations remain useful cache metadata, but they
    are not content identity: a replacement can preserve an mtime (or land on
    a filesystem with coarse timestamp resolution).  This helper deliberately
    reuses the fact's recorded digest profile and never returns a newly read
    payload to a downstream owner. The occurrence locator must still resolve to
    its recorded canonical target; checking only the old target would miss a
    same-mtime symlink retarget, even when the old file remains unchanged.
    """
    try:
        path = Path(fact.path).resolve(strict=True)
    except (OSError, RuntimeError):
        # pathlib <= 3.12 reports symlink loops as RuntimeError rather than
        # OSError. Neither a broken/looping locator nor missing target is current.
        return False
    if path != Path(fact.canonical_path or fact.path):
        return False
    try:
        raw_bytes = path.read_bytes()
        # World selection pins exact bytes even for a JSON member. Check the
        # same read as the v1 fact, without upgrading that historical profile.
        if require_exact_resources and fact.role == "resource" and fact.digest_profile == "semantic_json":
            if raw_sha256(raw_bytes) != fact.resource_sha256:
                return False
        if fact.digest_profile == "raw_bytes":
            actual_digest = raw_sha256(raw_bytes)
            semantic_digest = None
        else:
            value = json.loads(raw_bytes.decode("utf-8"))
            actual_digest = semantic_json_digest(value)
            semantic_digest = actual_digest
        if actual_digest != fact.content_digest:
            return False
        if fact.semantic_content_digest is not None:
            if semantic_digest is None:
                value = json.loads(raw_bytes.decode("utf-8"))
                semantic_digest = semantic_json_digest(value)
            if semantic_digest != fact.semantic_content_digest:
                return False
        return True
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return False


@dataclass(frozen=True)
class ScenarioDependencyFact:
    """Immutable dependency identity captured at the compiler read boundary."""

    path: str
    role: Literal["source", "import", "resource"]
    content_digest: str
    digest_profile: Literal["semantic_json", "raw_bytes"] = "semantic_json"
    canonical_path: str | None = None
    semantic_content_digest: str | None = None
    resource_sha256: str | None = None

    def __post_init__(self) -> None:
        if self.role not in ("source", "import", "resource"):
            raise ValueError("semantic dependency facts require a source, import or resource role")
        if _DIGEST_PATTERN.fullmatch(self.content_digest) is None:
            raise ValueError("semantic dependency facts require a SHA-256 digest")
        if self.digest_profile not in ("semantic_json", "raw_bytes"):
            raise ValueError("unknown scenario dependency digest profile")
        if self.role == "resource":
            if self.resource_sha256 is None or not _DIGEST_PATTERN.fullmatch(self.resource_sha256):
                raise ValueError("selected World resources require their raw SHA-256 digest")
            if self.digest_profile == "raw_bytes" and self.resource_sha256 != self.content_digest:
                raise ValueError("selected World resource conflicts with its raw dependency digest")
        elif self.resource_sha256 is not None:
            raise ValueError("only selected World resources carry a resource digest")
        if self.canonical_path is None:
            object.__setattr__(self, "canonical_path", str(Path(self.path).resolve()))
        if self.semantic_content_digest is None and self.digest_profile == "semantic_json":
            object.__setattr__(self, "semantic_content_digest", self.content_digest)
        if self.semantic_content_digest is not None and _DIGEST_PATTERN.fullmatch(
            self.semantic_content_digest
        ) is None:
            raise ValueError("semantic content requires a SHA-256 digest")


__all__ = [
    "ScenarioDependencyFact",
    "dependency_digest",
    "dependency_fact_matches_current_bytes",
    "semantic_json_digest",
]
