"""Selected metadata read and explicit artifact publication through the actual neutral checkpoint owner."""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_checkpoint import (
    NEUTRAL_RECORD_CHECKPOINT_EVIDENCE,
    NeutralRecordCheckpointEvidence,
)
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import (
    NeutralRecordCheckpointTextStateEvidence,
    require_checkpoint_metadata_selection,
    require_checkpoint_text_state_selection,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from python.simulation.neutral_record_transfer import (
    NeutralRecordCheckpoint,
    NeutralRecordTransferError,
    describe_world_record_checkpoint,
    describe_world_record_checkpoint_text_state,
)


class NeutralRecordCheckpointConsumerService:
    """Caller-serialized, local inspection of one independently pinned checkpoint.

    Trusted assembly supplies the actual opaque owner and the expected exact
    metadata bytes' pin and length, not a detached locator or a grant. The
    consumer receives only the selected read protocol and passive metadata.
    """

    def __init__(
        self, checkpoint: NeutralRecordCheckpoint, selection: PinnedByteSelection,
        *, contract_ref: str, contract_version: str,
    ) -> None:
        if type(selection) is not PinnedByteSelection:
            raise TypeError("expected independently pinned checkpoint metadata")
        if not NEUTRAL_RECORD_CHECKPOINT_EVIDENCE.matches(
            self.family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        self._selection: tuple[NeutralRecordCheckpoint, PinnedByteSelection] | None = (checkpoint, selection)

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return NEUTRAL_RECORD_CHECKPOINT_EVIDENCE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return NEUTRAL_RECORD_CHECKPOINT_EVIDENCE.contract_ref

    @property
    def contract_version(self) -> str:
        return NEUTRAL_RECORD_CHECKPOINT_EVIDENCE.contract_version

    @property
    def closed(self) -> bool:
        return self._selection is None

    def read(self) -> NeutralRecordCheckpointEvidence:
        selection = self._selection
        if selection is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        checkpoint, expected = selection
        try:
            metadata = describe_world_record_checkpoint(checkpoint)
        except NeutralRecordTransferError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        if not expected.matches(metadata.canonical_bytes()):
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "neutral_record.checkpoint_metadata_mismatch")
        return NeutralRecordCheckpointEvidence(expected, metadata)

    def close(self) -> None:
        """Release this adapter only; retirement is owned by the checkpoint."""
        self._selection = None


def publish_neutral_record_checkpoint_metadata(
    checkpoint: NeutralRecordCheckpoint, path: Path, *, selection: PinnedByteSelection,
) -> NeutralRecordCheckpointEvidence:
    """Publish the actual selected owner metadata, never its state or a receipt.

    Trusted, caller-serialized local assembly supplies the owner, an independent
    selection and an absent destination in an existing directory. Publish a
    complete file without overwriting any existing path, on a local filesystem
    supporting hard links. Refusal and I/O failures propagate; there is no
    fallback, implicit selection, path confinement or power-loss guarantee.
    """
    require_checkpoint_metadata_selection(selection)
    service = NeutralRecordCheckpointConsumerService(
        checkpoint, selection,
        contract_ref=NEUTRAL_RECORD_CHECKPOINT_EVIDENCE.contract_ref,
        contract_version=NEUTRAL_RECORD_CHECKPOINT_EVIDENCE.contract_version,
    )
    try:
        evidence = service.read()
    finally:
        service.close()
    _publish_exclusive(path, evidence.metadata.canonical_bytes())
    return evidence


def publish_neutral_record_checkpoint_text_state(
    checkpoint: NeutralRecordCheckpoint, path: Path, *, selection: PinnedByteSelection,
) -> NeutralRecordCheckpointTextStateEvidence:
    """Publish explicitly selected neutral record text and historical metadata only.

    Unlike the metadata-only service this contains caller data. Trusted owner
    assembly chooses the exact owner and independently pinned state artifact;
    no raw native state, grants or unrelated records are published.
    """
    require_checkpoint_text_state_selection(selection)
    try:
        state = describe_world_record_checkpoint_text_state(checkpoint)
    except NeutralRecordTransferError as error:
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
    data = state.canonical_bytes()
    if not selection.matches(data):
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "neutral_record.checkpoint_text_state_mismatch")
    evidence = NeutralRecordCheckpointTextStateEvidence(selection, state)
    _publish_exclusive(path, data)
    return evidence


def _publish_exclusive(path: Path, data: bytes) -> None:
    temporary_path = None
    try:
        # Stage complete bytes in the destination filesystem, then exclusively
        # link them into place. A preexisting file or symlink is never replaced.
        with NamedTemporaryFile(prefix=".checkpoint-", dir=path.parent, delete=False) as stream:
            temporary_path = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
