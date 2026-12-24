"""Coherent snapshot and contiguous commit journal of a selected neutral record.

Detached record facts and positions are not Native World state, permission or
a recoverable owner handle. Only the actual record owner publishes revisions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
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
NEUTRAL_RECORD_JOURNAL_CAPACITY = 64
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

    def __post_init__(self) -> None:
        if type(self.selection) is not ConsumerServiceSelection or self.selection != NEUTRAL_RECORD_JOURNAL_SERVICE:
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
            if self.oldest_retained_revision != expected_oldest:
                raise ValueError("record journal retention bounds do not match head")
            if self.after.revision < expected_oldest - 1:
                raise ValueError("record journal page cannot hide expired positions")
        previous = self.after.revision
        for commit in self.commits:
            if type(commit) is not NeutralRecordCommit or commit.revision != previous + 1:
                raise ValueError("record journal commits must be contiguous")
            previous = commit.revision
        if previous > self.head.revision or (not self.commits and previous != self.head.revision):
            raise ValueError("record journal page must advance to or towards the head")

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
    after: RecordJournalCursor, limit: int,
) -> NeutralRecordJournalPage:
    """Project a coherent bounded owner or durable history observation."""
    if type(after) is not RecordJournalCursor:
        raise RecordJournalRefusal(RecordJournalRefusalCode.INVALID_CURSOR)
    if after.source != head.source:
        raise RecordJournalRefusal(RecordJournalRefusalCode.WRONG_SOURCE)
    if type(limit) is not int or limit <= 0:
        raise RecordJournalRefusal(RecordJournalRefusalCode.INVALID_LIMIT)
    if after.revision > head.revision:
        raise RecordJournalRefusal(RecordJournalRefusalCode.CURSOR_AHEAD)
    oldest = commits[0].revision if commits else None
    if oldest is not None and after.revision < oldest - 1:
        raise RecordJournalRefusal(RecordJournalRefusalCode.CURSOR_EXPIRED)
    offset = 0 if oldest is None else after.revision - oldest + 1
    return NeutralRecordJournalPage(after, head, oldest, commits[offset:offset + limit])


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

    def read_events(self, *, after: RecordJournalCursor, limit: int) -> NeutralRecordJournalPage: ...

    def close(self) -> None:
        """Release only this selected consumer access."""
        ...
