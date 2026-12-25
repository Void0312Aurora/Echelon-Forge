"""Selected passive experiment evidence contracts, without experiment authority.

The EF owner applies its maintained document and profile checks. These portable values retain
exact file bytes and the independently selected expected identities; they do not
verify execution, grant access, issue receipts, or describe restorable state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes
from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection


INPUT_LOCK_EVIDENCE_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.EXPERIMENT_RESEARCH,
    "echelon_forge.experiment.input_lock_artifacts", "1",
)
TRACE_MANIFEST_EVIDENCE_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.REPLAY_OFFLINE,
    "echelon_forge.experiment.recorded_trace_manifest", "1",
)


def _text(value: str, name: str) -> None:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")


def _sha256(value: str, name: str) -> None:
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError(f"{name} must be a lowercase SHA-256 digest")


def _exact_bytes(value: bytes, expected: str, name: str) -> None:
    if type(value) is not bytes or not matches_raw_bytes(value, sha256=expected):
        raise ValueError(f"{name} must be the selected immutable bytes")


@dataclass(frozen=True)
class InputLockEvidenceSelection:
    """Preselected local artifact pair; source_ref is a logical caller label.

    Both SHA-256 values are raw file facts, never discovered by this service.
    The native file digest is also the owner's input-lock identity; the full
    projection's digest additionally binds its unjoined metadata. The label
    does not authenticate the publisher or authorize a path.
    """

    source_ref: str
    projection_sha256: str
    native_input_lock_sha256: str

    def __post_init__(self) -> None:
        _text(self.source_ref, "source_ref")
        _sha256(self.projection_sha256, "projection_sha256")
        _sha256(self.native_input_lock_sha256, "native_input_lock_sha256")


@dataclass(frozen=True)
class InputLockEvidenceReading:
    """Detached InputLock bytes and owner's declared status, not a run outcome."""

    selection: InputLockEvidenceSelection
    declared_status: str
    projection_bytes: bytes = field(repr=False)
    native_input_lock_bytes: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.selection) is not InputLockEvidenceSelection:
            raise TypeError("expected InputLockEvidenceSelection")
        _text(self.declared_status, "declared_status")
        _exact_bytes(self.projection_bytes, self.selection.projection_sha256, "projection_bytes")
        _exact_bytes(
            self.native_input_lock_bytes, self.selection.native_input_lock_sha256, "native_input_lock_bytes",
        )


@dataclass(frozen=True)
class RecordedTraceSelection:
    """Selected recorded manifest and exact in-manifest branch.

    The manifest digest and branch digest are the experiment owner's distinct
    domain-separated content identities, not the raw file SHA-256. All three
    are supplied independently of the candidate bytes. No branch is guessed.
    The entire selected manifest is visible to the trusted reader; this is
    not a per-branch visibility or principal authorization service.
    """

    source_ref: str
    manifest_sha256: str
    manifest_digest: str
    branch_digest: str

    def __post_init__(self) -> None:
        _text(self.source_ref, "source_ref")
        _sha256(self.manifest_sha256, "manifest_sha256")
        _sha256(self.manifest_digest, "manifest_digest")
        _sha256(self.branch_digest, "branch_digest")


@dataclass(frozen=True)
class RecordedTraceReading:
    """Exact manifest bytes, evidence label, and selected recorded branch facts.

    Snapshot digests are references in the recorded trace, not snapshot
    contents, cursors, replay tokens or proof that a runtime reached a state.
    The label is the manifest owner's declared evidence grade, not an upgrade
    of the reference or candidate record to maintained runtime authority.
    """

    selection: RecordedTraceSelection
    evidence_label: str
    session_digest: str
    origin_snapshot_digest: str
    final_recorded_snapshot_digest: str
    transition_count: int
    manifest_bytes: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.selection) is not RecordedTraceSelection:
            raise TypeError("expected RecordedTraceSelection")
        _text(self.evidence_label, "evidence_label")
        _sha256(self.session_digest, "session_digest")
        _sha256(self.origin_snapshot_digest, "origin_snapshot_digest")
        _sha256(self.final_recorded_snapshot_digest, "final_recorded_snapshot_digest")
        if type(self.transition_count) is not int or self.transition_count < 0:
            raise ValueError("transition_count must be a nonnegative integer")
        _exact_bytes(self.manifest_bytes, self.selection.manifest_sha256, "manifest_bytes")


# Version 2 is a separate exact service contract. No existing varchar/pin
# selection is silently upgraded into a size-admitted artifact read.
INPUT_LOCK_EVIDENCE_V2_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.EXPERIMENT_RESEARCH,
    INPUT_LOCK_EVIDENCE_SERVICE.contract_ref, "2",
)
TRACE_MANIFEST_EVIDENCE_V2_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.REPLAY_OFFLINE,
    TRACE_MANIFEST_EVIDENCE_SERVICE.contract_ref, "2",
)


@dataclass(frozen=True)
class InputLockEvidenceSelectionV2:
    """Independently scoped size and raw-pin selection of both artifact roles."""
    source_ref: str
    projection: PinnedByteSelection
    native_input_lock: PinnedByteSelection

    def __post_init__(self) -> None:
        _text(self.source_ref, "source_ref")
        if type(self.projection) is not PinnedByteSelection or type(self.native_input_lock) is not PinnedByteSelection:
            raise TypeError("expected exact projection and native input-lock byte selections")
        if self.projection.pin.digest == self.native_input_lock.pin.digest:
            raise ValueError("input-lock artifact roles must have distinct pins")

    @property
    def identity(self) -> InputLockEvidenceSelection:
        return InputLockEvidenceSelection(
            self.source_ref, self.projection.pin.digest, self.native_input_lock.pin.digest,
        )


@dataclass(frozen=True)
class RecordedTraceSelectionV2:
    """Size-selected manifest with independently supplied semantic identities."""
    source_ref: str
    manifest: PinnedByteSelection
    manifest_digest: str
    branch_digest: str

    def __post_init__(self) -> None:
        _text(self.source_ref, "source_ref")
        if type(self.manifest) is not PinnedByteSelection:
            raise TypeError("expected exact manifest byte selection")
        _sha256(self.manifest_digest, "manifest_digest")
        _sha256(self.branch_digest, "branch_digest")

    @property
    def identity(self) -> RecordedTraceSelection:
        return RecordedTraceSelection(
            self.source_ref, self.manifest.pin.digest, self.manifest_digest, self.branch_digest,
        )


@dataclass(frozen=True)
class InputLockArtifactBytes:
    """Exact independently selected bytes only; not owner-admitted status."""
    selection: InputLockEvidenceSelectionV2
    projection: bytes = field(repr=False)
    native_input_lock: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.selection) is not InputLockEvidenceSelectionV2:
            raise TypeError("expected InputLockEvidenceSelectionV2")
        if not self.selection.projection.matches(self.projection):
            raise ValueError("projection artifact bytes do not match selection")
        if not self.selection.native_input_lock.matches(self.native_input_lock):
            raise ValueError("native input-lock artifact bytes do not match selection")


@dataclass(frozen=True)
class RecordedTraceArtifactBytes:
    """Exact selected manifest bytes, without claiming owner-level semantics."""
    selection: RecordedTraceSelectionV2
    manifest: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.selection) is not RecordedTraceSelectionV2:
            raise TypeError("expected RecordedTraceSelectionV2")
        if not self.selection.manifest.matches(self.manifest):
            raise ValueError("trace artifact bytes do not match selection")


@dataclass(frozen=True)
class InputLockEvidenceReadingV2:
    """Owner-declared status plus exactly the size-admitted pair."""
    artifacts: InputLockArtifactBytes
    declared_status: str

    def __post_init__(self) -> None:
        if type(self.artifacts) is not InputLockArtifactBytes:
            raise TypeError("expected InputLockArtifactBytes")
        _text(self.declared_status, "declared_status")

    @property
    def selection(self) -> InputLockEvidenceSelectionV2:
        return self.artifacts.selection


@dataclass(frozen=True)
class RecordedTraceReadingV2:
    """Exact manifest plus the same actual owner-validated branch facts as v1."""
    artifacts: RecordedTraceArtifactBytes
    evidence: RecordedTraceReading

    def __post_init__(self) -> None:
        if type(self.artifacts) is not RecordedTraceArtifactBytes or type(self.evidence) is not RecordedTraceReading:
            raise TypeError("expected exact trace artifact and owner evidence")
        if self.evidence.selection != self.artifacts.selection.identity or self.evidence.manifest_bytes != self.artifacts.manifest:
            raise ValueError("owner trace evidence does not match the size-selected artifact")

    @property
    def selection(self) -> RecordedTraceSelectionV2:
        return self.artifacts.selection
