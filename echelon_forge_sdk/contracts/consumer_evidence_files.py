"""SDK-only exact evidence artifact reads, with no Experiment owner authority."""
from __future__ import annotations

from pathlib import Path

from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection, read_regular_file_candidate
from echelon_forge_sdk.contracts.consumer_evidence import (
    InputLockArtifactBytes,
    InputLockEvidenceSelectionV2,
    RecordedTraceArtifactBytes,
    RecordedTraceSelectionV2,
)


def _check_budget(selection: PinnedByteSelection, limit: int) -> None:
    if type(limit) is not int or limit <= 0:
        raise ValueError("evidence byte budget must be a positive integer")
    if selection.size_bytes > limit:
        raise ValueError("selected evidence exceeds byte budget")


def _read(path: Path, selection: PinnedByteSelection) -> bytes:
    return read_regular_file_candidate(
        Path(path), size_bytes=selection.size_bytes,
        error=ValueError("evidence candidate must be a regular file"),
    )


def read_input_lock_artifact_bytes(
    selection: InputLockEvidenceSelectionV2, *,
    projection_path: Path, native_input_lock_path: Path,
    max_projection_bytes: int, max_native_bytes: int,
) -> InputLockArtifactBytes:
    """Check both independent budgets before opening either exact file.

    Only the in-process trusted caller supplies paths. This is a detached byte
    verifier, not path discovery, a semantic decoder or an atomic filesystem
    transaction. The Experiment owner independently validates the captured pair.
    """
    if type(selection) is not InputLockEvidenceSelectionV2:
        raise TypeError("expected InputLockEvidenceSelectionV2")
    _check_budget(selection.projection, max_projection_bytes)
    _check_budget(selection.native_input_lock, max_native_bytes)
    # Distinct roles must have distinct selected digests; one inode cannot
    # supply both roles. Refuse aliases even if a concurrent writer changes it.
    if Path(projection_path).samefile(native_input_lock_path):
        raise ValueError("input-lock artifact paths must differ")
    return InputLockArtifactBytes(
        selection, _read(projection_path, selection.projection),
        _read(native_input_lock_path, selection.native_input_lock),
    )


def read_recorded_trace_artifact_bytes(
    selection: RecordedTraceSelectionV2, *, manifest_path: Path, max_manifest_bytes: int,
) -> RecordedTraceArtifactBytes:
    """Read the exact pinned raw manifest; branch/digest semantics stay owner-owned."""
    if type(selection) is not RecordedTraceSelectionV2:
        raise TypeError("expected RecordedTraceSelectionV2")
    _check_budget(selection.manifest, max_manifest_bytes)
    return RecordedTraceArtifactBytes(selection, _read(manifest_path, selection.manifest))
