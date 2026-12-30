"""Checkpoint metadata and static, opaque-byte resource handoff.

The input selections and expectations are caller-supplied facts. This module
does not interpret payload bytes, select a model, or establish owner admission.
"""

from __future__ import annotations

import json
import string
from dataclasses import dataclass, field
from typing import Mapping

from python.composition.byte_facts import matches_raw_bytes, raw_sha256
from python.composition.declarations import ContentPin, Declaration, DeclarationKey
from python.composition.identity import reject_duplicate_json_pairs
from python.composition.values import inspect_field_keys


RAW_FILE_PROFILE = "raw-file-sha256.v1"
CHECKPOINT_SCHEMA_VERSION = "echelon_forge.policy_checkpoint_binding.v1"
_CHECKPOINT_METADATA_FIELDS = (
    "schema_version",
    "checkpoint_ref",
    "artifact_sha256",
    "policy_id",
    "policy_version",
    "observation_view_ref",
    "observation_major",
    "observation_minor",
    "action_interface_ref",
    "action_major",
    "action_minor",
    "owner_ref",
)


@dataclass(frozen=True)
class PolicyCheckpoint:
    """Owner-issued metadata for an external policy artifact.

    This records compatibility and content identity only.  Loading the model
    bytes and implementing the domain action endpoint remain owner operations.
    """

    checkpoint_ref: str
    artifact_sha256: str
    policy_id: str
    policy_version: str
    observation_view_ref: str
    observation_major: int
    observation_minor: int
    action_interface_ref: str
    action_major: int
    action_minor: int
    owner_ref: str
    schema_version: str = CHECKPOINT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        for field_name in (
            "checkpoint_ref",
            "policy_id",
            "policy_version",
            "observation_view_ref",
            "action_interface_ref",
            "owner_ref",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        if self.schema_version != CHECKPOINT_SCHEMA_VERSION:
            raise ValueError("unsupported policy checkpoint schema version")
        if not isinstance(self.artifact_sha256, str):
            raise ValueError("artifact_sha256 must be a 64-character hexadecimal digest")
        digest = self.artifact_sha256.lower()
        if len(digest) != 64 or any(character not in string.hexdigits for character in digest):
            raise ValueError("artifact_sha256 must be a 64-character hexadecimal digest")
        object.__setattr__(self, "artifact_sha256", digest)
        for field_name in (
            "observation_major",
            "observation_minor",
            "action_major",
            "action_minor",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be a non-negative integer")

    def as_dict(self) -> dict[str, object]:
        return {name: getattr(self, name) for name in _CHECKPOINT_METADATA_FIELDS}

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> PolicyCheckpoint:
        """Read exactly the exported static metadata, without granting admission.

        The schema version is mandatory in persisted metadata. Source and owner
        references are declarations, not evidence of their provenance. The
        result does not restore any receipt or establish replacement authority.
        """
        if not isinstance(value, Mapping):
            raise ValueError("policy.checkpoint_metadata_object_invalid")
        data = dict(value)
        if any(not isinstance(key, str) for key in data):
            raise ValueError("policy.checkpoint_metadata_key_invalid")
        facts = inspect_field_keys(data, _CHECKPOINT_METADATA_FIELDS)
        if not facts.exact:
            raise ValueError(
                "policy.checkpoint_metadata_fields_invalid:"
                f"missing={sorted(facts.missing)},unexpected={sorted(facts.unexpected)}"
            )
        return cls(**data)

    def verified_artifact_bytes(self, artifact: bytes | bytearray | memoryview) -> bytes:
        """Return a detached immutable byte value matching the declared digest.

        This is a static content-identity check only. It neither selects nor
        trusts a source, invokes an owner, nor confers an admission receipt.
        """
        if not isinstance(artifact, (bytes, bytearray, memoryview)):
            raise PolicyCheckpointLoadError("policy.checkpoint_artifact_bytes_invalid")
        try:
            # Read the selected buffer, not a subclass's serialization format.
            payload = artifact if type(artifact) is bytes else memoryview(artifact).tobytes()
        except (TypeError, ValueError) as exc:
            raise PolicyCheckpointLoadError("policy.checkpoint_artifact_bytes_invalid") from exc
        digest = raw_sha256(payload)
        if digest != self.artifact_sha256:
            raise PolicyCheckpointLoadError(
                "policy.checkpoint_artifact_digest_mismatch:"
                f"{digest}!={self.artifact_sha256}"
            )
        return payload


class PolicyCheckpointLoadError(ValueError):
    """Raised for checkpoint byte verification or owner handoff failures."""


@dataclass(frozen=True)
class VerifiedCheckpointResource:
    """Detached static resource value, not a receipt or a security capability."""

    descriptor: PolicyCheckpoint
    descriptor_pin: ContentPin
    declaration: Declaration
    data: bytes = field(repr=False)
    descriptor_bytes: bytes = field(repr=False)


def read_pinned_checkpoint_descriptor(
    raw: bytes, *, expected_pin: ContentPin
) -> PolicyCheckpoint:
    """Verify selected descriptor bytes and read the existing closed metadata."""
    descriptor, _ = _read_checkpoint_snapshot(raw, expected_pin=expected_pin)
    return descriptor


def _read_checkpoint_snapshot(
    raw: bytes, *, expected_pin: ContentPin
) -> tuple[PolicyCheckpoint, bytes]:
    """Hash, decode and retain the same immutable bytes, including for bytes subclasses."""
    if not isinstance(raw, bytes):
        raise ValueError("policy.checkpoint_static_descriptor_bytes_invalid")
    if type(raw) is not bytes:
        raw = memoryview(raw).tobytes()
    if not isinstance(expected_pin, ContentPin) or expected_pin.profile != RAW_FILE_PROFILE:
        raise ValueError("policy.checkpoint_static_descriptor_pin_profile_invalid")
    if not matches_raw_bytes(raw, sha256=expected_pin.digest):
        raise ValueError("policy.checkpoint_static_descriptor_pin_mismatch")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    except (ValueError, RecursionError) as exc:
        raise ValueError("policy.checkpoint_static_descriptor_json_invalid") from exc
    return PolicyCheckpoint.from_dict(document), raw


def verify_checkpoint_resource(
    descriptor_bytes: bytes,
    artifact: bytes | bytearray | memoryview,
    *,
    expected_descriptor_pin: ContentPin,
    expected_metadata: PolicyCheckpoint,
) -> VerifiedCheckpointResource:
    """Match independently selected metadata and return its verified byte value.

    The expected metadata must be chosen independently of the candidate
    descriptor and supplies the expected artifact digest. Exact equality is
    a static metadata comparison, not a compatibility negotiation or grant.
    """
    if not isinstance(expected_metadata, PolicyCheckpoint):
        raise ValueError("policy.checkpoint_static_expected_metadata_invalid")
    descriptor, descriptor_bytes = _read_checkpoint_snapshot(
        descriptor_bytes, expected_pin=expected_descriptor_pin
    )
    expected_fields = PolicyCheckpoint.as_dict(expected_metadata)
    actual_fields = PolicyCheckpoint.as_dict(descriptor)
    mismatches = [name for name, value in expected_fields.items() if actual_fields[name] != value]
    if mismatches:
        raise ValueError("policy.checkpoint_static_metadata_mismatch:" + ",".join(mismatches))
    data = PolicyCheckpoint.verified_artifact_bytes(descriptor, artifact)
    declaration = Declaration(
        DeclarationKey("policy.checkpoint", descriptor.checkpoint_ref, descriptor.policy_version),
        "static.checkpoint_resource",
        descriptor.owner_ref,
        content_pin=ContentPin(RAW_FILE_PROFILE, descriptor.artifact_sha256),
    )
    return VerifiedCheckpointResource(
        descriptor, expected_descriptor_pin, declaration, data, descriptor_bytes
    )
