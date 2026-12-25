"""Trusted direct pull from actual neutral record-owner commit publications."""

from __future__ import annotations

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_record_journal import (
    NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE,
    NEUTRAL_RECORD_JOURNAL_SERVICE,
    NeutralRecordJournalPage,
    NeutralRecordJournalSnapshot,
    RecordJournalCursor,
)
from python.simulation.neutral_record_transfer import (
    NeutralRecordEndpoint,
    NeutralRecordTransferError,
    SelectedNeutralRecordJournal,
)


class NeutralRecordJournalService:
    """Selected progressing view of one actual record-owner reset generation.

    The initial endpoint must be independently selected and current like
    the existing fixed record read. Each pull resolves the same live member
    and exact resource pins, then checks the actual record owner + generation.
    The generation remains valid across legitimate record writes, not reset.
    This is explicitly a view of the owner's recorded slot, NOT an admitted
    live read of attached Native Worlds. All access is caller-serialized.
    """

    def __init__(
        self, endpoint: NeutralRecordEndpoint, *, contract_ref: str, contract_version: str,
    ) -> None:
        route = next((route for route in (
            NEUTRAL_RECORD_JOURNAL_SERVICE, NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE,
        ) if route.matches(self.family, contract_ref=contract_ref, contract_version=contract_version)), None)
        if route is None:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        try:
            selected = SelectedNeutralRecordJournal(endpoint)
        except NeutralRecordTransferError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        if route != selected.source.selection:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        self._selected: SelectedNeutralRecordJournal | None = selected
        self._route = route

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return NEUTRAL_RECORD_JOURNAL_SERVICE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return NEUTRAL_RECORD_JOURNAL_SERVICE.contract_ref

    @property
    def contract_version(self) -> str:
        return self._route.contract_version

    @property
    def closed(self) -> bool:
        return self._selected is None

    def _access(self) -> SelectedNeutralRecordJournal:
        if self._selected is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        return self._selected

    def snapshot(self) -> NeutralRecordJournalSnapshot:
        try:
            return self._access().snapshot()
        except NeutralRecordTransferError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error

    def read_events(
        self, *, after: RecordJournalCursor, limit: int, max_bytes: int | None = None,
    ) -> NeutralRecordJournalPage:
        try:
            return self._access().read_events(after=after, limit=limit, max_bytes=max_bytes)
        except NeutralRecordTransferError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error

    def close(self) -> None:
        """Release only the local access, not the record or other consumers."""
        self._selected = None
