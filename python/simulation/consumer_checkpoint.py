"""Selected passive metadata read through the actual neutral checkpoint owner."""

from __future__ import annotations

from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_checkpoint import (
    NEUTRAL_RECORD_CHECKPOINT_EVIDENCE,
    NeutralRecordCheckpointEvidence,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from python.simulation.neutral_record_transfer import (
    NeutralRecordCheckpoint,
    NeutralRecordTransferError,
    describe_world_record_checkpoint,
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
