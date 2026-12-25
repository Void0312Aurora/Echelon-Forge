"""Experiment-owned selected read adapters of existing passive evidence.

Trusted in-process assembly supplies the local regular-file paths and pin
selections. There is no path service, discovery, publisher admission, caller
identity, execution authority, durability promise or concurrent-writer
consistency. Each read revalidates; only detached exact bytes are returned.
"""

from __future__ import annotations

import json
from pathlib import Path

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_evidence import (
    INPUT_LOCK_EVIDENCE_SERVICE,
    INPUT_LOCK_EVIDENCE_V2_SERVICE,
    TRACE_MANIFEST_EVIDENCE_SERVICE,
    TRACE_MANIFEST_EVIDENCE_V2_SERVICE,
    InputLockEvidenceReading,
    InputLockEvidenceReadingV2,
    InputLockEvidenceSelection,
    InputLockEvidenceSelectionV2,
    RecordedTraceReading,
    RecordedTraceReadingV2,
    RecordedTraceSelection,
    RecordedTraceSelectionV2,
)
from echelon_forge_sdk.contracts.consumer_evidence_files import read_input_lock_artifact_bytes, read_recorded_trace_artifact_bytes
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection
from python.experiment.contracts import ContractError, canonical_bytes
from python.experiment.input_lock_artifacts import load_resolved_input_lock_artifacts, validate_resolved_input_lock_artifact_bytes
from python.experiment.resolved_input_lock import InputLockError, canonical_json_bytes
from python.experiment.trace import BranchTrace, TraceManifest, manifest_from_payload


class _SelectedEvidenceServiceLifecycle:
    """Shared exact contract identity and close-only local evidence lifecycle."""
    _contract: ConsumerServiceSelection

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return self._contract.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return self._contract.contract_ref

    @property
    def contract_version(self) -> str:
        return self._contract.contract_version

    @property
    def closed(self) -> bool:
        return self._source is None

    def close(self) -> None:
        self._source = None


class InputLockEvidenceConsumerService(_SelectedEvidenceServiceLifecycle):
    """Fixed owner-validated pair of static/unjoined InputLock artifacts.

    The existing pair loader owns domain validation and native binding. Its
    path-based API does not return bytes, so read back both selected files and
    require exact agreement with the admitted projection and independent pins.
    This never exposes reopened bytes based solely on a previous validation.
    """

    _contract = INPUT_LOCK_EVIDENCE_SERVICE

    def __init__(
        self, selection: InputLockEvidenceSelection, *, projection_path: Path,
        native_input_lock_path: Path, contract: ConsumerServiceSelection,
    ) -> None:
        if type(contract) is not ConsumerServiceSelection or contract != INPUT_LOCK_EVIDENCE_SERVICE:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if type(selection) is not InputLockEvidenceSelection:
            raise TypeError("expected InputLockEvidenceSelection")
        # Path-like conversion occurs only at the trusted assembly boundary.
        self._source: tuple[InputLockEvidenceSelection, Path, Path] | None = (
            selection, Path(projection_path).absolute(), Path(native_input_lock_path).absolute(),
        )

    def read(self) -> InputLockEvidenceReading:
        source = self._source
        if source is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        selection, projection_path, native_path = source
        try:
            candidate = load_resolved_input_lock_artifacts(
                projection_path=projection_path, native_input_lock_path=native_path,
            )
            projection_bytes, native_bytes = projection_path.read_bytes(), native_path.read_bytes()
        except (InputLockError, OSError, RecursionError) as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        if (
            candidate.digest != selection.native_input_lock_sha256
            or not matches_raw_bytes(native_bytes, sha256=candidate.digest)
            or not matches_raw_bytes(projection_bytes, sha256=selection.projection_sha256)
            or canonical_json_bytes(candidate.as_dict()) != projection_bytes
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "experiment input-lock selection mismatch")
        return InputLockEvidenceReading(selection, candidate.status, projection_bytes, native_bytes)



def _load_selected_trace(
    selection: RecordedTraceSelection, path: Path,
) -> tuple[TraceManifest, BranchTrace, bytes]:
    """Shared owner gate for exact selected recorded manifest reads."""
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
    return _decode_selected_trace(selection, raw)


def _decode_selected_trace(selection: RecordedTraceSelection, raw: bytes) -> tuple[TraceManifest, BranchTrace, bytes]:
    """One actual semantic decoder for both versioned captured artifact reads."""
    if not matches_raw_bytes(raw, sha256=selection.manifest_sha256):
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "experiment trace raw pin mismatch")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as error:
        # Decode errors include Python's integer-string-size limit and
        # malformed UTF-8. Do not give an invalid document to the owner.
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "experiment trace decode refused") from error
    try:
        manifest = manifest_from_payload(payload)
        # The owner sorts branches; aliases, duplicate JSON fields or
        # noncanonical wire bytes must not be silently repaired on read.
        if canonical_bytes(manifest.to_payload()) != raw:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "experiment trace is not canonical")
    except ContractError as error:
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
    if manifest.digest != selection.manifest_digest:
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "experiment trace manifest identity mismatch")
    branch = next((item for item in manifest.branches if item.branch.digest == selection.branch_digest), None)
    if branch is None:
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "selected experiment trace branch is absent")
    return manifest, branch, raw


class RecordedTraceEvidenceConsumerService(_SelectedEvidenceServiceLifecycle):
    """Byte-bound read/query of a selected canonical owner trace manifest.

    Query just one explicitly selected branch's recorded reference endpoints
    and transition count, with the source's evidence label unchanged. No
    trace execution, state materialization, playback or history service.
    """

    _contract = TRACE_MANIFEST_EVIDENCE_SERVICE

    def __init__(
        self, selection: RecordedTraceSelection, *, manifest_path: Path,
        contract: ConsumerServiceSelection,
    ) -> None:
        if type(contract) is not ConsumerServiceSelection or contract != TRACE_MANIFEST_EVIDENCE_SERVICE:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if type(selection) is not RecordedTraceSelection:
            raise TypeError("expected RecordedTraceSelection")
        self._source: tuple[RecordedTraceSelection, Path] | None = (selection, Path(manifest_path).absolute())

    def read(self) -> RecordedTraceReading:
        source = self._source
        if source is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        selection, path = source
        manifest, branch, raw = _load_selected_trace(selection, path)
        return _recorded_trace_reading(selection, manifest, branch, raw)



def _recorded_trace_reading(
    selection: RecordedTraceSelection, manifest: TraceManifest, branch: BranchTrace, raw: bytes,
) -> RecordedTraceReading:
    origin = branch.branch.origin_snapshot_digest
    return RecordedTraceReading(
        selection=selection, evidence_label=manifest.session.evidence_label,
        session_digest=manifest.session.digest, origin_snapshot_digest=origin,
        final_recorded_snapshot_digest=(branch.transitions[-1].target_snapshot_digest if branch.transitions else origin),
        transition_count=len(branch.transitions), manifest_bytes=raw,
    )


class InputLockEvidenceConsumerServiceV2(_SelectedEvidenceServiceLifecycle):
    """Separate exact contract, with explicit independent pre-I/O byte limits."""

    _contract = INPUT_LOCK_EVIDENCE_V2_SERVICE

    def __init__(
        self, selection: InputLockEvidenceSelectionV2, *, projection_path: Path,
        native_input_lock_path: Path, max_projection_bytes: int, max_native_bytes: int,
        contract: ConsumerServiceSelection,
    ) -> None:
        if type(contract) is not ConsumerServiceSelection or contract != INPUT_LOCK_EVIDENCE_V2_SERVICE:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if type(selection) is not InputLockEvidenceSelectionV2:
            raise TypeError("expected InputLockEvidenceSelectionV2")
        if type(max_projection_bytes) is not int or max_projection_bytes <= 0 or type(max_native_bytes) is not int or max_native_bytes <= 0:
            raise ValueError("evidence byte budgets must be positive integers")
        self._source = (selection, Path(projection_path).absolute(), Path(native_input_lock_path).absolute())
        self._max_projection_bytes = max_projection_bytes
        self._max_native_bytes = max_native_bytes

    def read(self) -> InputLockEvidenceReadingV2:
        source = self._source
        if source is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        selection, projection, native = source
        try:
            artifacts = read_input_lock_artifact_bytes(
                selection, projection_path=projection, native_input_lock_path=native,
                max_projection_bytes=self._max_projection_bytes, max_native_bytes=self._max_native_bytes,
            )
            candidate = validate_resolved_input_lock_artifact_bytes(artifacts.projection, artifacts.native_input_lock)
        except (ValueError, InputLockError, OSError, RecursionError) as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        return InputLockEvidenceReadingV2(artifacts, candidate.status)


class RecordedTraceEvidenceConsumerServiceV2(_SelectedEvidenceServiceLifecycle):
    """Size-admitted exact captured manifest through the unchanged owner decoder."""

    _contract = TRACE_MANIFEST_EVIDENCE_V2_SERVICE

    def __init__(
        self, selection: RecordedTraceSelectionV2, *, manifest_path: Path,
        max_manifest_bytes: int, contract: ConsumerServiceSelection,
    ) -> None:
        if type(contract) is not ConsumerServiceSelection or contract != TRACE_MANIFEST_EVIDENCE_V2_SERVICE:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if type(selection) is not RecordedTraceSelectionV2:
            raise TypeError("expected RecordedTraceSelectionV2")
        if type(max_manifest_bytes) is not int or max_manifest_bytes <= 0:
            raise ValueError("evidence byte budget must be a positive integer")
        self._source = (selection, Path(manifest_path).absolute())
        self._max_manifest_bytes = max_manifest_bytes

    def read(self) -> RecordedTraceReadingV2:
        source = self._source
        if source is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        selection, path = source
        try:
            artifacts = read_recorded_trace_artifact_bytes(
                selection, manifest_path=path, max_manifest_bytes=self._max_manifest_bytes,
            )
        except (ValueError, OSError) as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        manifest, branch, raw = _decode_selected_trace(selection.identity, artifacts.manifest)
        return RecordedTraceReadingV2(
            artifacts, _recorded_trace_reading(selection.identity, manifest, branch, raw),
        )
