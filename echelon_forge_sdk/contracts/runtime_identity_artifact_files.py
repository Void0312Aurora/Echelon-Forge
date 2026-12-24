"""Read a selected local detached Runtime identity artifact pair.

This file adapter performs bounded local I/O and returns the exact immutable
bytes accepted by the canonical projection owner. It has no publication or
live runtime authority and does not discover the consumer's expected pin.
"""

from __future__ import annotations

from pathlib import Path

from echelon_forge_sdk.contracts.runtime_identity_projection import (
    MAX_ARTIFACT_BYTES,
    RuntimeIdentityArtifactSelection,
    RuntimeIdentityProjectionError,
    VerifiedRuntimeIdentityArtifact,
    is_runtime_identity_sha256,
    read_verified_runtime_identity,
)


PAYLOAD_NAME = "identity.json"
DIGEST_NAME = "identity.sha256"


def identity_digest_file_bytes(digest: str) -> bytes:
    """Use one exact spelling for the detached digest file."""
    if not is_runtime_identity_sha256(digest):
        raise RuntimeIdentityProjectionError("expected a lowercase SHA-256 digest")
    return (digest + "\n").encode("ascii")


def _read_bounded(path: Path, limit: int) -> bytes:
    # As in the native reader, retain an extra byte to detect oversized input.
    with path.open("rb") as stream:
        return stream.read(limit + 1)


def read_identity_artifact_payload_candidate(path: Path) -> bytes:
    """Read a payload candidate; callers must still verify the selected bytes."""
    return _read_bounded(path, MAX_ARTIFACT_BYTES)


def read_identity_artifact_files(
    artifact_dir: Path, *, selection: RuntimeIdentityArtifactSelection,
) -> VerifiedRuntimeIdentityArtifact:
    """Read one independently selected pair, preserving the verified bytes.

    Read caller-selected local regular files, not arbitrary path services.
    This does not promise path confinement or concurrent-writer consistency.
    The digest file must itself exactly match the expected digest spelling.
    The canonical projection owner validates the payload's independent pin,
    selected profile and shape. Neither file supplies the expected selection.
    """
    if not isinstance(selection, RuntimeIdentityArtifactSelection):
        raise RuntimeIdentityProjectionError("expected identity artifact selection")
    selection.validate()
    expected_digest = identity_digest_file_bytes(selection.pin.digest)
    if _read_bounded(artifact_dir / DIGEST_NAME, len(expected_digest)) != expected_digest:
        raise RuntimeIdentityProjectionError("identity detached digest does not match expected digest")
    payload = read_identity_artifact_payload_candidate(artifact_dir / PAYLOAD_NAME)
    return read_verified_runtime_identity(payload, selection=selection)
