"""Read a local detached checkpoint metadata artifact, not serialized state."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.composition.identity import canonical_v2_bytes, reject_duplicate_json_pairs
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_checkpoint import (
    CHECKPOINT_EVIDENCE_SCHEMA,
    NeutralRecordCheckpointEvidence,
    NeutralRecordCheckpointMetadata,
)


MAX_CHECKPOINT_METADATA_BYTES = 16384


class CheckpointMetadataArtifactError(ValueError):
    """Selected bytes are incompatible with the detached checkpoint format."""


def require_checkpoint_metadata_selection(selection: PinnedByteSelection) -> None:
    """Reject unsupported selections before I/O, without deriving a candidate pin."""
    if type(selection) is not PinnedByteSelection:
        raise CheckpointMetadataArtifactError("expected independently pinned checkpoint metadata")
    if not 0 < selection.size_bytes <= MAX_CHECKPOINT_METADATA_BYTES:
        raise CheckpointMetadataArtifactError("checkpoint metadata exceeds supported byte bounds")


def _object(value: Any, fields: set[str]) -> dict[str, Any]:
    if type(value) is not dict or set(value) != fields:
        raise CheckpointMetadataArtifactError("expected exact checkpoint metadata fields")
    return value


def _uint64(value: Any) -> int:
    if (
        type(value) is not str or not value.isascii() or not value.isdecimal()
        or len(value) > 20 or (len(value) > 1 and value.startswith("0"))
    ):
        raise CheckpointMetadataArtifactError("expected checkpoint uint64 decimal text")
    # Range and cross-field invariants remain owned by the metadata contract.
    return int(value)


def _pin(value: Any) -> ContentPin:
    encoded = _object(value, {"profile", "digest"})
    return ContentPin(encoded["profile"], encoded["digest"])


def read_checkpoint_metadata_bytes(
    data: bytes, *, selection: PinnedByteSelection,
) -> NeutralRecordCheckpointEvidence:
    """Check an independent exact pin, then the existing canonical metadata contract.

    The result is historical and inert. No local or native authority, artifact
    provenance, state restoration or successful execution is established.
    """
    require_checkpoint_metadata_selection(selection)
    if not selection.matches(data):
        raise CheckpointMetadataArtifactError("checkpoint metadata does not match independently selected bytes")
    try:
        document = _object(
            json.loads(data, object_pairs_hook=reject_duplicate_json_pairs),
            {"schema_version", "historical_source_world", "captured_state_world",
             "snapshot_facts", "descriptor_pin", "artifact_pin"},
        )
        if document["schema_version"] != CHECKPOINT_EVIDENCE_SCHEMA:
            raise CheckpointMetadataArtifactError("unsupported checkpoint metadata schema")
        facts = _object(document["snapshot_facts"], {
            "step", "state_digest", "event_cursor", "rng_digest", "terminated", "episode_seed",
        })
        metadata = NeutralRecordCheckpointMetadata(
            historical_source_world=canonical_v2_bytes(document["historical_source_world"]),
            captured_state_world=canonical_v2_bytes(document["captured_state_world"]),
            step=_uint64(facts["step"]),
            state_digest=facts["state_digest"],
            event_cursor=_uint64(facts["event_cursor"]),
            rng_digest=facts["rng_digest"],
            terminated=facts["terminated"],
            episode_seed=_uint64(facts["episode_seed"]),
            descriptor_pin=_pin(document["descriptor_pin"]),
            artifact_pin=_pin(document["artifact_pin"]),
        )
        if metadata.canonical_bytes() != data:
            raise CheckpointMetadataArtifactError("expected canonical checkpoint metadata bytes")
        return NeutralRecordCheckpointEvidence(selection, metadata)
    except CheckpointMetadataArtifactError:
        raise
    except (ValueError, TypeError, OverflowError, RecursionError) as error:
        raise CheckpointMetadataArtifactError("invalid checkpoint metadata artifact") from error


def read_checkpoint_metadata_file(
    path: Path, *, selection: PinnedByteSelection,
) -> NeutralRecordCheckpointEvidence:
    """Read one caller-selected local regular file; I/O errors propagate.

    Bounded reads and an independent selection reject truncation, extension
    and substitution. No directory discovery or path-confinement claim.
    """
    require_checkpoint_metadata_selection(selection)
    # Nonblocking open avoids FIFO rendezvous before type validation on
    # POSIX. On Windows O_BINARY keeps the exact artifact bytes unchanged.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise CheckpointMetadataArtifactError("expected regular checkpoint metadata file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(selection.size_bytes + 1)
    finally:
        os.close(fd)
    return read_checkpoint_metadata_bytes(data, selection=selection)
