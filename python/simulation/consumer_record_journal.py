"""Trusted direct pull from actual neutral record-owner commit publications."""

from __future__ import annotations

from uuid import UUID, uuid4

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection
from echelon_forge_sdk.contracts.consumer_record_history import RecordDeliveryCheckpoint, RecordDeliveryCheckpointSelection
from echelon_forge_sdk.contracts.consumer_record_journal import (
    NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE,
    NEUTRAL_RECORD_DELIVERY_SERVICE,
    NEUTRAL_RECORD_DURABLE_DELIVERY_SERVICE,
    NEUTRAL_RECORD_RESUMABLE_DELIVERY_SERVICE,
    NEUTRAL_RECORD_JOURNAL_CAPACITY,
    NEUTRAL_RECORD_JOURNAL_SERVICE,
    NeutralRecordDelivery,
    NeutralRecordJournalPage,
    NeutralRecordJournalSnapshot,
    RecordDeliveryReceipt,
    RecordDeliveryRefusal,
    RecordDeliveryRefusalCode,
    RecordJournalCursor,
    RecordJournalRefusal,
    RecordJournalRefusalCode,
    valid_record_byte_limit,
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


class NeutralRecordDeliveryService:
    """One local bounded delivery over the existing actual v2 record journal.

    Trusted assembly selects the current endpoint, starting cursor and page
    limits. All calls, including owner mutations and calls on other
    subscriptions, remain caller-serialized. Retention and commit progression
    belong to the actual owner; a slow consumer does not pin its history.
    V3 additionally permits an explicit same-live-owner checkpoint resume.
    """

    def __init__(
        self, endpoint: NeutralRecordEndpoint, *, contract_ref: str, contract_version: str,
        after: RecordJournalCursor, limit: int, max_bytes: int,
        subscription_id: UUID | None = None,
    ) -> None:
        route = self._require_route(contract_ref, contract_version)
        durable = route != NEUTRAL_RECORD_DELIVERY_SERVICE
        if (durable and type(subscription_id) is not UUID) or (not durable and subscription_id is not None):
            raise ValueError("only durable delivery accepts an independently selected subscription UUID")
        self._require_limits(limit, max_bytes)
        # Validate the actual selected cursor before constructing the durable
        # baseline; retain the original typed cursor refusal/contract order.
        selected = self._preflight(endpoint, after, max_bytes)
        checkpoint = None
        if durable:
            checkpoint = RecordDeliveryCheckpoint(RecordDeliveryCheckpointSelection(subscription_id, after, limit, max_bytes))
            self._open_checkpoint(selected, checkpoint, resume=False)
        self._initialize(selected, route, after, limit, max_bytes, checkpoint)

    @staticmethod
    def _require_route(contract_ref: str, contract_version: str) -> ConsumerServiceSelection:
        route = next((route for route in (
            NEUTRAL_RECORD_DELIVERY_SERVICE, NEUTRAL_RECORD_DURABLE_DELIVERY_SERVICE,
            NEUTRAL_RECORD_RESUMABLE_DELIVERY_SERVICE,
        ) if route.matches(
            ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING,
            contract_ref=contract_ref, contract_version=contract_version,
        )), None)
        if route is None:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        return route

    @staticmethod
    def _require_limits(limit: int, max_bytes: int) -> None:
        if type(limit) is not int or not 0 < limit <= NEUTRAL_RECORD_JOURNAL_CAPACITY:
            raise RecordJournalRefusal(RecordJournalRefusalCode.INVALID_LIMIT)
        if not valid_record_byte_limit(max_bytes):
            raise RecordJournalRefusal(RecordJournalRefusalCode.INVALID_BYTE_LIMIT)

    @staticmethod
    def _preflight(
        endpoint: NeutralRecordEndpoint, after: RecordJournalCursor, max_bytes: int,
    ) -> SelectedNeutralRecordJournal:
        try:
            selected = SelectedNeutralRecordJournal(endpoint)
            if selected.source.selection != NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE:
                raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
            # Require the independently chosen starting cursor to refer to
            # this exact current retained range. Preflight neither stages a
            # delivery nor advances the selected owner.
            selected.read_events(after=after, limit=1, max_bytes=max_bytes)
            return selected
        except NeutralRecordTransferError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error

    @staticmethod
    def _open_checkpoint(
        selected: SelectedNeutralRecordJournal, checkpoint: RecordDeliveryCheckpoint, *, resume: bool,
    ) -> None:
        try:
            selected._open_delivery_checkpoint(checkpoint, resume=resume)
        except NeutralRecordTransferError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error

    def _initialize(
        self, selected: SelectedNeutralRecordJournal, route: ConsumerServiceSelection,
        after: RecordJournalCursor, limit: int, max_bytes: int,
        checkpoint: RecordDeliveryCheckpoint | None,
    ) -> None:
        self._selected: SelectedNeutralRecordJournal | None = selected
        self._route = route
        self._checkpoint = checkpoint
        self._subscription_id = checkpoint.selection.subscription_id if checkpoint is not None else uuid4()
        self._acknowledged = after
        self._limit = limit
        self._max_bytes = max_bytes
        self._pending: NeutralRecordDelivery | None = None
        self._last_ack = checkpoint.receipt if checkpoint is not None else None

    @classmethod
    def resume(
        cls, endpoint: NeutralRecordEndpoint, *, contract_ref: str, contract_version: str,
        expected_checkpoint: RecordDeliveryCheckpoint,
    ) -> NeutralRecordDeliveryService:
        """Trusted v3 reattachment to one exact, still-live owner/writer.

        Assembly independently selects the current actual endpoint and the
        entire expected durable acknowledgment. No old owner is recovered;
        even an SDK-recovered checkpoint is only an expectation, never a
        reattachment grant or proof that the owner still exists.
        """
        route = cls._require_route(contract_ref, contract_version)
        if route != NEUTRAL_RECORD_RESUMABLE_DELIVERY_SERVICE:
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if type(expected_checkpoint) is not RecordDeliveryCheckpoint:
            raise TypeError("exact independently selected delivery checkpoint required")
        selection = expected_checkpoint.selection
        after = expected_checkpoint.acknowledged_cursor
        selected = cls._preflight(endpoint, after, selection.max_bytes)
        cls._open_checkpoint(selected, expected_checkpoint, resume=True)
        access = object.__new__(cls)
        access._initialize(selected, route, after, selection.limit, selection.max_bytes, expected_checkpoint)
        return access

    def __reduce_ex__(self, protocol: int):
        # Copying one live access could otherwise duplicate its pending
        # delivery and cursor while aliasing an owner-issued claim.
        raise TypeError("selected record delivery access is not transferable")

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return NEUTRAL_RECORD_DELIVERY_SERVICE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return NEUTRAL_RECORD_DELIVERY_SERVICE.contract_ref

    @property
    def contract_version(self) -> str:
        return self._route.contract_version

    @property
    def closed(self) -> bool:
        return self._selected is None

    @property
    def acknowledged_cursor(self) -> RecordJournalCursor:
        return self._acknowledged

    def _access(self) -> SelectedNeutralRecordJournal:
        if self._selected is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        return self._selected

    def poll(self) -> NeutralRecordDelivery:
        selected = self._access()
        try:
            if self._checkpoint is not None:
                # Keep durable access tied to the exact owner file/checkpoint,
                # even if a prior pending page has left the retained range.
                try:
                    selected._require_delivery_checkpoint(self._checkpoint)
                except BaseException:
                    self.close()
                    raise
            if self._pending is not None:
                # A retry is a delivery of the previously selected page,
                # even after owner retention eviction; never read a newer
                # range or bypass currentness of the selected owner.
                selected.require_current()
                return self._pending
            page = selected.read_events(after=self._acknowledged, limit=self._limit, max_bytes=self._max_bytes)
        except NeutralRecordTransferError as error:
            self.close()
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        if not page.commits:
            return NeutralRecordDelivery(page, None)
        receipt = RecordDeliveryReceipt(
            self._subscription_id, uuid4(), page.after, page.next_cursor,
        )
        self._pending = NeutralRecordDelivery(page, receipt)
        return self._pending

    def acknowledge(self, receipt: RecordDeliveryReceipt) -> RecordJournalCursor:
        selected = self._access()
        try:
            selected.require_current()
        except NeutralRecordTransferError as error:
            self.close()
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        if type(receipt) is not RecordDeliveryReceipt:
            raise RecordDeliveryRefusal(RecordDeliveryRefusalCode.INVALID_ACK)
        if receipt.subscription_id != self._subscription_id:
            raise RecordDeliveryRefusal(RecordDeliveryRefusalCode.WRONG_SUBSCRIPTION)
        if receipt == self._last_ack:
            if self._checkpoint is not None:
                try:
                    selected._require_delivery_checkpoint(self._checkpoint)
                except NeutralRecordTransferError as error:
                    self.close()
                    raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
                except BaseException:
                    self.close()
                    raise
            # Only the most recent exact ack is retained as an idempotent
            # retry; it must leave any newer pending delivery untouched.
            return self._acknowledged
        if self._pending is None or self._pending.receipt != receipt:
            raise RecordDeliveryRefusal(RecordDeliveryRefusalCode.ACK_NOT_PENDING)
        if self._checkpoint is not None:
            try:
                next_checkpoint = self._checkpoint.project_next(self._pending)
                selected._acknowledge_delivery_checkpoint(self._checkpoint, next_checkpoint)
            except NeutralRecordTransferError as error:
                self.close()
                raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
            except BaseException:
                # An acknowledged SQLite transaction can have succeeded despite
                # loss of its response. Never retry or advance this local access.
                self.close()
                raise
            self._checkpoint = next_checkpoint
        self._acknowledged = receipt.through
        self._last_ack = receipt
        self._pending = None
        return self._acknowledged

    def close(self) -> None:
        """Drop local pending delivery and release the selected owner access."""
        selected, self._selected = self._selected, None
        self._pending = None
        self._last_ack = None
        if selected is not None:
            selected._release_delivery_access()
