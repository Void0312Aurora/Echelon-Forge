"""Static, opaque-byte handoff for the existing checkpoint metadata owner.

The input selections and expectations are caller-supplied facts. This module
does not interpret payload bytes, select a model, or establish owner admission.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from python.composition.byte_facts import matches_raw_bytes
from python.composition.declarations import ContentPin, Declaration, DeclarationKey
from python.composition.identity import reject_duplicate_json_pairs
from python.tasking_contracts.policy import PolicyCheckpoint


RAW_FILE_PROFILE = "raw-file-sha256.v1"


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
    if not isinstance(raw, bytes):
        raise ValueError("policy.checkpoint_static_descriptor_bytes_invalid")
    if not isinstance(expected_pin, ContentPin) or expected_pin.profile != RAW_FILE_PROFILE:
        raise ValueError("policy.checkpoint_static_descriptor_pin_profile_invalid")
    if not matches_raw_bytes(raw, sha256=expected_pin.digest):
        raise ValueError("policy.checkpoint_static_descriptor_pin_mismatch")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    except (ValueError, RecursionError) as exc:
        raise ValueError("policy.checkpoint_static_descriptor_json_invalid") from exc
    return PolicyCheckpoint.from_dict(document)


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
    descriptor = read_pinned_checkpoint_descriptor(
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
