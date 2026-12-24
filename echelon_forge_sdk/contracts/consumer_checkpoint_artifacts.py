"""Read selected local checkpoint metadata and inert neutral record text artifacts."""

from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.composition.identity import (
    canonical_v2_bytes, reject_duplicate_json_pairs, require_unicode_scalar,
)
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


def _decode_metadata(document: Any) -> NeutralRecordCheckpointMetadata:
    """Validate the shared metadata shape within independently selected bytes."""
    document = _object(
        document,
        {"schema_version", "historical_source_world", "captured_state_world",
         "snapshot_facts", "descriptor_pin", "artifact_pin"},
    )
    if document["schema_version"] != CHECKPOINT_EVIDENCE_SCHEMA:
        raise CheckpointMetadataArtifactError("unsupported checkpoint metadata schema")
    facts = _object(document["snapshot_facts"], {
        "step", "state_digest", "event_cursor", "rng_digest", "terminated", "episode_seed",
    })
    return NeutralRecordCheckpointMetadata(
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
        metadata = _decode_metadata(json.loads(data, object_pairs_hook=reject_duplicate_json_pairs))
        if metadata.canonical_bytes() != data:
            raise CheckpointMetadataArtifactError("expected canonical checkpoint metadata bytes")
        return NeutralRecordCheckpointEvidence(selection, metadata)
    except CheckpointMetadataArtifactError:
        raise
    except (ValueError, TypeError, OverflowError, RecursionError) as error:
        raise CheckpointMetadataArtifactError("invalid checkpoint metadata artifact") from error


def _read_regular_file_candidate(
    path: Path, *, size_bytes: int, error: ValueError,
) -> bytes:
    # Nonblocking open avoids FIFO rendezvous before type validation on
    # POSIX. On Windows O_BINARY keeps the exact artifact bytes unchanged.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise error
        with os.fdopen(fd, "rb", closefd=False) as stream:
            return stream.read(size_bytes + 1)
    finally:
        os.close(fd)


def read_checkpoint_metadata_file(
    path: Path, *, selection: PinnedByteSelection,
) -> NeutralRecordCheckpointEvidence:
    """Read one caller-selected local regular file; I/O errors propagate.

    Bounded reads and an independent selection reject truncation, extension
    and substitution. No directory discovery or path-confinement claim.
    """
    require_checkpoint_metadata_selection(selection)
    data = _read_regular_file_candidate(
        path, size_bytes=selection.size_bytes,
        error=CheckpointMetadataArtifactError("expected regular checkpoint metadata file"),
    )
    return read_checkpoint_metadata_bytes(data, selection=selection)


CHECKPOINT_TEXT_STATE_SCHEMA = "ef.neutral_record.checkpoint_text_state.v1"
MAX_CHECKPOINT_TEXT_STATE_BYTES = 65536


class CheckpointTextStateArtifactError(ValueError):
    """Selected bytes are incompatible with the detached neutral text state format."""


@dataclass(frozen=True)
class NeutralRecordCheckpointTextState:
    """Inert captured neutral record text and existing historical metadata only.

    Unlike the metadata-only service, this explicit artifact includes the one
    selected recorded text value. It includes no native state bytes, grant,
    executable model, continuation, live checkpoint or portable World.
    """

    metadata: NeutralRecordCheckpointMetadata
    text: str = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.metadata) is not NeutralRecordCheckpointMetadata or type(self.text) is not str:
            raise TypeError("expected detached checkpoint metadata and neutral record text")
        if len(self.text) > MAX_CHECKPOINT_TEXT_STATE_BYTES:
            raise CheckpointTextStateArtifactError("checkpoint text state exceeds supported byte bounds")
        try:
            require_unicode_scalar(self.text, "$.record_text")
        except ValueError as error:
            raise CheckpointTextStateArtifactError("expected neutral record Unicode scalar text") from error

    def canonical_bytes(self) -> bytes:
        data = canonical_v2_bytes({
            "schema_version": CHECKPOINT_TEXT_STATE_SCHEMA,
            "checkpoint_metadata": json.loads(self.metadata.canonical_bytes()),
            "record_text": self.text,
        })
        if len(data) > MAX_CHECKPOINT_TEXT_STATE_BYTES:
            raise CheckpointTextStateArtifactError("checkpoint text state exceeds supported byte bounds")
        return data


def require_checkpoint_text_state_selection(selection: PinnedByteSelection) -> None:
    if type(selection) is not PinnedByteSelection:
        raise CheckpointTextStateArtifactError("expected independently pinned checkpoint text state")
    if not 0 < selection.size_bytes <= MAX_CHECKPOINT_TEXT_STATE_BYTES:
        raise CheckpointTextStateArtifactError("checkpoint text state exceeds supported byte bounds")


@dataclass(frozen=True)
class NeutralRecordCheckpointTextStateEvidence:
    """Exact detached selection plus inert text; construction conveys no authority."""

    selection: PinnedByteSelection
    state: NeutralRecordCheckpointTextState = field(repr=False)

    def __post_init__(self) -> None:
        require_checkpoint_text_state_selection(self.selection)
        if type(self.state) is not NeutralRecordCheckpointTextState:
            raise TypeError("expected detached checkpoint text state")
        if not self.selection.matches(self.state.canonical_bytes()):
            raise CheckpointTextStateArtifactError("checkpoint text state does not match independently selected bytes")


def read_checkpoint_text_state_bytes(
    data: bytes, *, selection: PinnedByteSelection,
) -> NeutralRecordCheckpointTextStateEvidence:
    """Validate independent exact bytes and the shared metadata, without any owner admission."""
    require_checkpoint_text_state_selection(selection)
    if not selection.matches(data):
        raise CheckpointTextStateArtifactError("checkpoint text state does not match independently selected bytes")
    try:
        document = json.loads(data, object_pairs_hook=reject_duplicate_json_pairs)
        if type(document) is not dict or set(document) != {
            "schema_version", "checkpoint_metadata", "record_text",
        } or document["schema_version"] != CHECKPOINT_TEXT_STATE_SCHEMA:
            raise CheckpointTextStateArtifactError("unsupported checkpoint text state schema or fields")
        state = NeutralRecordCheckpointTextState(
            _decode_metadata(document["checkpoint_metadata"]), document["record_text"],
        )
        if state.canonical_bytes() != data:
            raise CheckpointTextStateArtifactError("expected canonical checkpoint text state bytes")
        return NeutralRecordCheckpointTextStateEvidence(selection, state)
    except CheckpointTextStateArtifactError:
        raise
    except (ValueError, TypeError, OverflowError, RecursionError) as error:
        raise CheckpointTextStateArtifactError("invalid checkpoint text state artifact") from error


def read_checkpoint_text_state_file(
    path: Path, *, selection: PinnedByteSelection,
) -> NeutralRecordCheckpointTextStateEvidence:
    """Bounded read of selected local regular file; no authority or path confinement."""
    require_checkpoint_text_state_selection(selection)
    data = _read_regular_file_candidate(
        path, size_bytes=selection.size_bytes,
        error=CheckpointTextStateArtifactError("expected regular checkpoint text state file"),
    )
    return read_checkpoint_text_state_bytes(data, selection=selection)
