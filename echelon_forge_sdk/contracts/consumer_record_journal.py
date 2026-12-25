"""Coherent snapshot and contiguous commit journal of a selected neutral record.

Detached record facts and positions are not Native World state, permission or
a recoverable owner handle. Only the actual record owner publishes revisions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
from typing import Protocol, runtime_checkable
from uuid import UUID

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerService, ConsumerServiceSelection
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    DIGEST_PROFILE,
    is_runtime_identity_sha256,
    read_runtime_identity,
)


NEUTRAL_RECORD_JOURNAL_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING,
    "ef.neutral_record.commit_journal",
    "1",
)
NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING,
    "ef.neutral_record.commit_journal",
    "2",
)
NEUTRAL_RECORD_DELIVERY_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING,
    "ef.neutral_record.commit_delivery",
    "1",
)
NEUTRAL_RECORD_DURABLE_DELIVERY_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING,
    "ef.neutral_record.commit_delivery",
    "2",
)
NEUTRAL_RECORD_RESUMABLE_DELIVERY_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING,
    "ef.neutral_record.commit_delivery",
    "3",
)
NEUTRAL_RECORD_JOURNAL_CAPACITY = 64
MAX_RECORD_JOURNAL_BYTES = 16 * 1024 * 1024
MAX_RECORD_REVISION = (1 << 64) - 1


class RecordCommitKind(str, Enum):
    WRITE = "write"
    TRANSFER = "transfer"
    RESTORE = "restore"


class RecordJournalRefusalCode(str, Enum):
    INVALID_CURSOR = "invalid_cursor"
    WRONG_SOURCE = "wrong_source"
    CURSOR_EXPIRED = "cursor_expired"
    CURSOR_AHEAD = "cursor_ahead"
    INVALID_LIMIT = "invalid_limit"
    INVALID_BYTE_LIMIT = "invalid_byte_limit"
    BYTE_LIMIT_TOO_SMALL = "byte_limit_too_small"


class RecordJournalRefusal(ValueError):
    """Retained cursor-policy refusal, not execution or delivery outcome."""

    def __init__(self, code: RecordJournalRefusalCode) -> None:
        if type(code) is not RecordJournalRefusalCode:
            raise TypeError("expected RecordJournalRefusalCode")
        self.code = code
        super().__init__(code.value)


def _revision(value: int) -> None:
    if type(value) is not int or not 0 <= value <= MAX_RECORD_REVISION:
        raise ValueError("record revision must be uint64")


def _world_identity(data: bytes) -> None:
    if type(data) is not bytes:
        raise TypeError("expected detached World identity bytes")
    # Shape and canonicality only; owner admission is independently required.
    read_runtime_identity(data, expected_kind="runtime_world_ref", expected_sha256=raw_sha256(data))


@dataclass(frozen=True)
class RecordJournalSource:
    """Exact selected record view, issued owner generation and member facts.

    Generation names one actual record-owner reset lifetime, not a Native
    World, a transport session or a persisted owner locator. Member labels
    and pins are passive facts of the independently selected route.
    """

    selection: ConsumerServiceSelection
    generation: UUID
    agent_id: str
    reset_index: int
    descriptor_pin: ContentPin
    artifact_pin: ContentPin
    max_retained_bytes: int | None = None

    def __post_init__(self) -> None:
        if type(self.selection) is not ConsumerServiceSelection:
            raise ValueError("expected exact neutral record journal service")
        if self.selection == NEUTRAL_RECORD_JOURNAL_SERVICE:
            if self.max_retained_bytes is not None:
                raise ValueError("v1 record journal has no byte-retention quota")
        elif self.selection == NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE:
            if not valid_record_byte_limit(self.max_retained_bytes):
                raise ValueError("v2 record journal requires a bounded byte-retention quota")
        else:
            raise ValueError("expected exact neutral record journal service")
        if type(self.generation) is not UUID:
            raise TypeError("expected record owner generation UUID")
        if type(self.agent_id) is not str or not self.agent_id:
            raise ValueError("expected exact member label")
        if type(self.reset_index) is not int or self.reset_index <= 0:
            raise ValueError("expected positive selected member reset index")
        if any(
            type(pin) is not ContentPin or pin.profile != DIGEST_PROFILE or not is_runtime_identity_sha256(pin.digest)
            for pin in (self.descriptor_pin, self.artifact_pin)
        ):
            raise ValueError("expected exact raw record resource pins")


@dataclass(frozen=True)
class RecordJournalCursor:
    """Exact committed position in a selected owner generation, not an ack."""

    source: RecordJournalSource
    revision: int

    def __post_init__(self) -> None:
        if type(self.source) is not RecordJournalSource:
            raise TypeError("expected exact record journal source")
        _revision(self.revision)


@dataclass(frozen=True)
class NeutralRecordCommit:
    """One actual record commit, including its historical attachment facts.

    A successful identical text rewrite is a distinct commit. Text is
    recorded caller data, not physical World truth. Projected Native World
    identity remains historical and never confers access or currentness.
    """

    revision: int
    kind: RecordCommitKind
    text: str
    world_identity: bytes = field(repr=False)
    copied_from: bytes | None = field(repr=False)

    def __post_init__(self) -> None:
        _revision(self.revision)
        if self.revision == 0:
            raise ValueError("generation baseline is not a commit")
        if type(self.kind) is not RecordCommitKind or type(self.text) is not str:
            raise TypeError("expected actual record commit kind and text")
        _world_identity(self.world_identity)
        if self.kind is RecordCommitKind.WRITE:
            if self.copied_from is not None:
                raise ValueError("a direct record write has no copy provenance")
        else:
            _world_identity(self.copied_from)
            if self.copied_from == self.world_identity:
                raise ValueError("copy provenance must be a distinct historical World")


def valid_record_byte_limit(limit: int | None) -> bool:
    return type(limit) is int and 0 < limit <= MAX_RECORD_JOURNAL_BYTES


def record_commit_bytes(source_digest: str, commit: NeutralRecordCommit) -> bytes:
    """Canonical ASCII owner commit body used by the local history codec.

    The byte budget covers these bodies, not database storage overhead, source
    metadata or Python object size. The digest is the exact selected source pin.
    """
    return json.dumps([
        source_digest, commit.revision, commit.kind.value, commit.text,
        commit.world_identity.hex(), None if commit.copied_from is None else commit.copied_from.hex(),
    ], ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def record_commit_size(commit: NeutralRecordCommit) -> int:
    # All source digests are 64 ASCII hex characters. Their spelling cannot
    # change body size; no need to construct a second source identifier.
    return len(record_commit_bytes("0" * 64, commit))


def retain_record_commits(
    commits: tuple[NeutralRecordCommit, ...], *, max_retained_bytes: int | None,
) -> tuple[NeutralRecordCommit, ...]:
    """Owner selection of the longest available contiguous suffix within both bounds."""
    tail = commits[-NEUTRAL_RECORD_JOURNAL_CAPACITY:]
    if max_retained_bytes is None:
        return tail
    remaining = max_retained_bytes
    kept = 0
    for commit in reversed(tail):
        # Canonical ASCII JSON requires at least one byte per text character.
        # Avoid encoding an arbitrarily large incoming text before refusal.
        size = record_commit_size(commit) if len(commit.text) <= remaining else remaining + 1
        if size > remaining:
            if not kept:
                raise RecordJournalRefusal(RecordJournalRefusalCode.BYTE_LIMIT_TOO_SMALL)
            break
        remaining -= size
        kept += 1
    return tail[-kept:] if kept else ()


@dataclass(frozen=True)
class NeutralRecordJournalSnapshot:
    """One coherent selected record slot and its exact commit cursor.

    At revision zero the slot is empty. A later snapshot contains the actual
    latest commit from that very same owner-state publication.
    """

    cursor: RecordJournalCursor
    value: NeutralRecordCommit | None

    def __post_init__(self) -> None:
        if type(self.cursor) is not RecordJournalCursor:
            raise TypeError("expected exact record journal cursor")
        if self.cursor.revision == 0:
            if self.value is not None:
                raise ValueError("empty generation cannot contain a commit")
        elif type(self.value) is not NeutralRecordCommit or self.value.revision != self.cursor.revision:
            raise ValueError("record value must correspond to the exact snapshot revision")
        elif self.cursor.source.max_retained_bytes is not None:
            # The head must independently fit; a byte-bounded owner never
            # evicts its latest commit or publishes a cursor without a value.
            retain_record_commits((self.value,), max_retained_bytes=self.cursor.source.max_retained_bytes)


@dataclass(frozen=True)
class NeutralRecordJournalPage:
    """Contiguous actual commits after one retained comparison position.

    The bounds describe this serialized pull's journal; not a readiness,
    durability, receipt, visibility grant or general Native event snapshot.
    """

    after: RecordJournalCursor
    head: RecordJournalCursor
    oldest_retained_revision: int | None
    commits: tuple[NeutralRecordCommit, ...]

    def __post_init__(self) -> None:
        if type(self.after) is not RecordJournalCursor or type(self.head) is not RecordJournalCursor:
            raise TypeError("expected exact record journal bounds")
        if self.after.source != self.head.source or self.after.revision > self.head.revision:
            raise ValueError("record journal page bounds do not match")
        if type(self.commits) is not tuple:
            raise TypeError("expected immutable commit tuple")
        if self.head.revision == 0:
            if self.oldest_retained_revision is not None or self.commits:
                raise ValueError("empty generation cannot contain retained commits")
        else:
            _revision(self.oldest_retained_revision)
            expected_oldest = max(1, self.head.revision - NEUTRAL_RECORD_JOURNAL_CAPACITY + 1)
            if self.head.source.max_retained_bytes is None:
                valid_oldest = self.oldest_retained_revision == expected_oldest
            else:
                valid_oldest = expected_oldest <= self.oldest_retained_revision <= self.head.revision
            if not valid_oldest:
                raise ValueError("record journal retention bounds do not match head")
            if self.after.revision < self.oldest_retained_revision - 1:
                raise ValueError("record journal page cannot hide expired positions")
        previous = self.after.revision
        for commit in self.commits:
            if type(commit) is not NeutralRecordCommit or commit.revision != previous + 1:
                raise ValueError("record journal commits must be contiguous")
            previous = commit.revision
        if previous > self.head.revision or (not self.commits and previous != self.head.revision):
            raise ValueError("record journal page must advance to or towards the head")
        if self.head.source.max_retained_bytes is not None and (
            self.retained_body_bytes > self.head.source.max_retained_bytes
        ):
            raise ValueError("record journal page exceeds source retention bounds")

    @property
    def retained_body_bytes(self) -> int:
        """Canonical body bytes in this page, not its encoded wire length."""
        return sum(record_commit_size(commit) for commit in self.commits)

    @property
    def next_cursor(self) -> RecordJournalCursor:
        """Explicit continuation; reading never acknowledges or consumes."""
        if not self.commits:
            return self.after
        return RecordJournalCursor(self.after.source, self.commits[-1].revision)

    @property
    def has_more(self) -> bool:
        return self.next_cursor != self.head


def project_record_journal_page(
    head: RecordJournalCursor, commits: tuple[NeutralRecordCommit, ...], *,
    after: RecordJournalCursor, limit: int, max_bytes: int | None = None,
) -> NeutralRecordJournalPage:
    """Project a coherent bounded owner or durable history observation."""
    if type(after) is not RecordJournalCursor:
        raise RecordJournalRefusal(RecordJournalRefusalCode.INVALID_CURSOR)
    if after.source != head.source:
        raise RecordJournalRefusal(RecordJournalRefusalCode.WRONG_SOURCE)
    if type(limit) is not int or limit <= 0:
        raise RecordJournalRefusal(RecordJournalRefusalCode.INVALID_LIMIT)
    if max_bytes is not None and not valid_record_byte_limit(max_bytes):
        raise RecordJournalRefusal(RecordJournalRefusalCode.INVALID_BYTE_LIMIT)
    if after.revision > head.revision:
        raise RecordJournalRefusal(RecordJournalRefusalCode.CURSOR_AHEAD)
    oldest = commits[0].revision if commits else None
    if oldest is not None and after.revision < oldest - 1:
        raise RecordJournalRefusal(RecordJournalRefusalCode.CURSOR_EXPIRED)
    offset = 0 if oldest is None else after.revision - oldest + 1
    page = commits[offset:offset + limit]
    if max_bytes is not None:
        remaining = max_bytes
        count = 0
        for commit in page:
            size = record_commit_size(commit) if len(commit.text) <= remaining else remaining + 1
            if size > remaining:
                if not count:
                    raise RecordJournalRefusal(RecordJournalRefusalCode.BYTE_LIMIT_TOO_SMALL)
                break
            remaining -= size
            count += 1
        page = page[:count]
    return NeutralRecordJournalPage(after, head, oldest, page)


@runtime_checkable
class NeutralRecordJournalAccess(ConsumerService, Protocol):
    """Selected direct synchronous snapshot and contiguous retained pull."""

    @property
    def contract_ref(self) -> str: ...

    @property
    def contract_version(self) -> str: ...

    @property
    def closed(self) -> bool: ...

    def snapshot(self) -> NeutralRecordJournalSnapshot: ...

    def read_events(
        self, *, after: RecordJournalCursor, limit: int, max_bytes: int | None = None,
    ) -> NeutralRecordJournalPage: ...

    def close(self) -> None:
        """Release only this selected consumer access."""
        ...

class RecordDeliveryRefusalCode(str, Enum):
    INVALID_ACK = "invalid_ack"
    WRONG_SUBSCRIPTION = "wrong_subscription"
    ACK_NOT_PENDING = "ack_not_pending"
    CHECKPOINT_ALREADY_EXISTS = "checkpoint_already_exists"
    CHECKPOINT_CAPACITY_EXHAUSTED = "checkpoint_capacity_exhausted"
    CHECKPOINT_IN_USE = "checkpoint_in_use"


class RecordDeliveryRefusal(ValueError):
    """Local delivery acknowledgment refusal, not an owner commit outcome."""

    def __init__(self, code: RecordDeliveryRefusalCode) -> None:
        if type(code) is not RecordDeliveryRefusalCode:
            raise TypeError("expected RecordDeliveryRefusalCode")
        self.code = code
        super().__init__(code.value)


@dataclass(frozen=True)
class RecordDeliveryReceipt:
    """Exact local subscription and delivered commit range to acknowledge.

    This value alone is not an authorization token, proof of consumer
    processing, durable acknowledgment, or authority to reattach to an owner.
    """

    subscription_id: UUID
    delivery_id: UUID
    after: RecordJournalCursor
    through: RecordJournalCursor

    def __post_init__(self) -> None:
        if type(self.subscription_id) is not UUID or type(self.delivery_id) is not UUID:
            raise TypeError("expected local subscription and delivery identities")
        if type(self.after) is not RecordJournalCursor or type(self.through) is not RecordJournalCursor:
            raise TypeError("expected exact delivery cursors")
        if (
            self.after.source.selection != NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE
            or self.through.source != self.after.source
            or self.through.revision <= self.after.revision
        ):
            raise ValueError("expected nonempty exact byte-bounded delivery range")


@dataclass(frozen=True)
class NeutralRecordDelivery:
    """A detached retained page and its exact ack receipt, if nonempty."""

    page: NeutralRecordJournalPage
    receipt: RecordDeliveryReceipt | None

    def __post_init__(self) -> None:
        if type(self.page) is not NeutralRecordJournalPage:
            raise TypeError("expected exact retained record page")
        if self.page.after.source.selection != NEUTRAL_RECORD_BYTE_JOURNAL_SERVICE:
            raise ValueError("delivery requires an exact byte-bounded journal")
        if not self.page.commits:
            if self.receipt is not None:
                raise ValueError("empty delivery must not require acknowledgment")
        elif (
            type(self.receipt) is not RecordDeliveryReceipt
            or self.receipt.after != self.page.after
            or self.receipt.through != self.page.next_cursor
        ):
            raise ValueError("receipt must bind the exact delivered commit range")


@runtime_checkable
class NeutralRecordDeliveryAccess(ConsumerService, Protocol):
    """Direct local acknowledged delivery of actual retained record commits."""

    @property
    def contract_ref(self) -> str: ...

    @property
    def contract_version(self) -> str: ...

    @property
    def closed(self) -> bool: ...

    @property
    def acknowledged_cursor(self) -> RecordJournalCursor:
        """Last local acknowledged position; detached even after close."""
        ...

    def poll(self) -> NeutralRecordDelivery:
        """At most one pending page; retry redelivers the identical page."""
        ...

    def acknowledge(self, receipt: RecordDeliveryReceipt) -> RecordJournalCursor:
        """Advance only this subscription after exact pending acknowledgment."""
        ...

    def close(self) -> None: ...
