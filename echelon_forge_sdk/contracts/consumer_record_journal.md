# Selected neutral record snapshot and commit journal

中文：[选定中性记录快照和提交日志](consumer_record_journal.zh.md).

The [passive SDK declarations](consumer_record_journal.py) support a
consistent single-record snapshot + cursor and contiguous commit pull.
Unlike the [sampled ordinary-room publication](consumer_sampled_publication.md),
this is a concrete **commit-linked journal** at the actual
[`NeutralTextRecordOwner`](../../python/simulation/neutral_record_transfer.py)
mutation boundary, not an observer guessing events from latest readings.

- Family: `snapshot_events_streaming`
- Contract: `ef.neutral_record.commit_journal` version `1`, or explicitly selected byte-bounded version `2`
- Deployment: trusted, caller-serialized embedded local access.
- Retention: version 1 keeps the most recent 64 actual commits per live
  record generation (count-bound), preserving the existing owner's text size
  semantics. Version 2 additionally bounds the canonical retained commit
  body bytes in one independently selected durable generation.

The selected source is the actual record slot of one admitted owner reset
generation, with exact initially current roster member and resource descriptor
and artifact pins. Trusted assembly explicitly selects this **record owner
slot**, not a World view. This is a distinct service from the
[fixed record + World read](../../python/simulation/consumer_record.md).
The latter requires its exact data revision and Native attachment to remain
current; the journal intentionally allows legitimate record commits within the
selected owner generation. It reads recorded caller data and historical
attachment facts, not physical World truth or a gate to access attached
Worlds. A record owner can write data against a freshly selected different
World under its existing mutation rules; that publication belongs to the
same record journal.

```python
from python.simulation.consumer_record_journal import NeutralRecordJournalService

# endpoint is an independently selected, initially current actual neutral
# record endpoint, supplied by the trusted owner assembly.
reader = NeutralRecordJournalService(
    endpoint,
    contract_ref="ef.neutral_record.commit_journal",
    contract_version="1",
)
try:
    baseline = reader.snapshot()
    # The trusted owner may publish actual record commits through existing
    # write/transfer/restore routes, independent of consumer polling.
    page = reader.read_events(after=baseline.cursor, limit=16)
    next_page = reader.read_events(after=page.next_cursor, limit=16)
finally:
    reader.close()
```

## Commit and barrier ownership

The concrete existing owner state is a single immutable publication with
the actual record value and existing opaque expectation token, generated
reset-lifetime ID, uint64 commit index, and bounded tuple of actual detached
commit rows. One owner-side assignment publishes them together; preparation
and refused mutations do not append a row or advance the index. This reuses
the current resource, member, record-revision and Native guards rather than
adding a separate observer or public write endpoint. All Native and record
access remains caller-serialized; no concurrent atomic multi-owner
transaction is claimed.

- Successful `record_world_text` calls emit `WRITE`, including identical
  text rewrites and an empty string (not the absence of a value).
- Successful actual destination `transfer_world_record` emits `TRANSFER`,
  with its newly selected child's World identity and historical source
  World identity. The source is unchanged.
- Successful actual destination `restore_world_record_checkpoint` emits
  `RESTORE`. Capturing/checkpointing or inspecting does not mutate the
  record. Existing policy decisions remain unsupported.
- A reset starts a new empty record generation at revision zero and discards
  the old retained journal. Closing retires the generation. Neither is
  represented as a pretend delivered event in the old generation. There
  is no per-record deletion operation within a live generation.

The owner bounds the journal independent of the number of subscribers,
reads or Native simulation steps. The immutable, detached
`NeutralRecordCommit` stores actual commit kind/revision, text, canonical
Native World identity and (for actual copies only) distinct historical
source World identity. No past Native handle, expectation, callback, resource
loader or policy grant is retained in an event. The selected
`snapshot()` takes one actual co-published owner state and returns
its exact current record/cursor. At generation baseline revision zero
the value is absent; otherwise the value is the same commit as its
cursor. No extra sample or simulation query advances the publication.

## Resume, refusal and lifetime

Under the selected live route, each pull first checks the independently
selected actual member/resource owner and exact owner generation. Stale
or retired member/owner/generation refuses; no implicit reselection,
source switch or detached-data authority. A stale attached World state
does not change a historical committed record; this is intentional, not
a proof of current Native attachment. Close releases one read access
only, not the owner, record or another reader.

`read_events(after=cursor, limit=N)` needs an explicit exact source and
uint64 revision, and a positive integer limit. It returns actual contiguous
commits strictly after the cursor, up to the limit. There is no automatic
acknowledgement, sample, delivery right or shared hidden consumption
position. Repeated pulls within retention and independent subscriptions
can resume at the same cursor. `head`, `oldest_retained_revision` and
`has_more` describe this serialized pull only. An optional
`max_bytes` (positive integer, at most 16 MiB) bounds the sum of canonical
commit body lengths in the returned page, in **both** versions. It returns the
longest next contiguous prefix fitting both limits. `retained_body_bytes`
reports that sum, not transport or Python memory size.

| Cursor relation | Behavior |
| --- | --- |
| Revision zero in an empty generation | Empty page; same continuation. |
| Valid retained next commit(s) | Contiguous actual commits, increasing revision. |
| Revision equals head | Empty page; same continuation. |
| Immediate next commit is the oldest retained | Valid resume even when the cursor's own commit was evicted. |
| Immediate next commit already evicted | `CURSOR_EXPIRED`; no silent jump. |
| Revision ahead of head | `CURSOR_AHEAD`. |
| Wrong exact contract/source owner generation or member/pins | `WRONG_SOURCE`. |
| Invalid cursor or nonpositive/noninteger limit | `INVALID_CURSOR` / `INVALID_LIMIT`. |
| Invalid optional byte limit | `INVALID_BYTE_LIMIT`. |
| First next commit exceeds requested byte limit | `BYTE_LIMIT_TOO_SMALL`; increase the cap, no skip or empty continuation. |

Recovery from expiration explicitly obtains a new coherent snapshot, then
continues from its cursor, without manufacturing missing events. Revision
exhaustion refuses mutation rather than wrapping a cursor. Cursor values
are passive positions and never allow obtaining a new owner/session or
authorize a read. This is an in-memory contiguous **record** commit
sequence within the declared retention, not an assertion that a consumer
received all delivered data.

## Optional durable selected-generation history

Trusted local assembly may call `enable_neutral_record_durable_history(endpoint,
path)` on the independently selected **empty** actual admitted record generation
before any mutation. It returns the exact `RecordJournalSource`, to retain
separately from the trusted path. Existing files are never opened as writers,
replaced, truncated or searched. A repeated attach or nonempty/stale endpoint
refuses. Use `NeutralRecordHistoryReader(path, source=source)` from the SDK-only
[`consumer_record_history`](consumer_record_history.py) module to recover a
bounded, coherent detached history without Native or an attached owner. It
uses the same commit DTO, source, cursor, expiration and page semantics as the
live journal. `recover()` gives a snapshot, exact retained commits and retirement
evidence together; `read_events` on that value is a passive projection of the
same immutable observation, not another live read or acknowledgment.

Each genuine WRITE, TRANSFER or RESTORE (including text import via WRITE) at
that existing owner boundary atomically commits its exact source-linked canonical
record, head and bounded eviction in local SQLite DELETE/EXTRA mode **before**
publishing the in-memory revision. There is no sampling or second owner state
machine. A failed/ambiguous storage transaction or failure after acknowledgment
quarantines that actual record owner: reads, further mutations, reset and retry
refuse; no child branch is returned on failed transfer/restore. If the durable
commit was acknowledged but the caller did not receive the live publication,
recovery may still report that owner-issued durable commit. It cannot prove
that any corresponding live attachment was returned, is current, or exists.
No historical owner is reconstructed. The default version 1 keeps the
original 64-commit count-based bound. A reserved file left by initialization
failure is not reused.

### Explicit byte-bounded version 2

Trusted assembly can select
`enable_neutral_record_durable_history(endpoint, path, max_retained_bytes=N)`
before the first commit. The exact integer quota is in [1, 16 MiB], pinned
as part of the independently retained v2 source. On successful attachment,
previous v1 journal access to that empty generation refuses rather than
silently changing its retention policy. The record's revision/expectation
does not change. New live selections explicitly request contract version 2.
On reset, the replacement generation starts with the v1 profile until
trusted assembly selects a new durable history. This profile does not grant
new members or World access.

Both owner state and durable history retain the longest available contiguous
suffix fitting the count and byte limits. An individual commit exceeding the
quota is refused before record mutation, eviction or storage transaction.
A refused private transfer/restore never returns its prepared child World.
Quota refusal preserves the actual owner revision and does not quarantine it;
unknown storage outcomes still quarantine it. Evicted history is never
regenerated from missing facts. Byte accounting is the sum of exact canonical
ASCII JSON commit body lengths including source digest, revision and kind,
escaped text and detached World identity/provenance. It is not a cap on
database file size, rollback journal, filesystem allocation, process memory,
or aggregate histories. The v2 writer commits head, oldest retained revision,
retained-body byte count and eviction together, and verifies the actual
resulting transactional history before acknowledging. The independent reader
verifies the exact schema and selected source, validates row widths and
aggregate retained byte count before loading v2 commit bodies, and refuses
missing rows or inconsistent metadata. It cannot detect coherent malicious
rewrites of the trusted store.

The old v1 source, stored bytes and ordinary table schema remain unchanged;
the new SDK reads them without migration. Old readers are not v2 readers.
No reverse read compatibility is promised for a v2 file. Both versions
validate exact persistent table shapes and canonical body digests. Neither
profile guarantees that SQLite frees disk pages or physical power-loss
durability.

On successful explicit owner reset/close a durable RESET/CLOSED retirement marker
precedes retirement of that generation; it is not proof that a new reset
generation was successfully returned to a caller. A reset creates a distinct empty local
owner generation with no writer; using durability again requires a new independent
selection and exclusively created new file. Failed retirement quarantines the old
owner, not a silent reset. UNKNOWN is absence of a durable retirement marker,
not evidence that a live owner/process is available; process loss and other
member invalidation may leave UNKNOWN. The reader verifies independently selected
source and contiguous retained revision/body digests; detected corruption, missing
file or lock failure refuses. The file and directory are trusted assembly inputs,
not an authenticated/tamper-proof store. Filesystem durability depends on SQLite
and storage; coherent malicious rewrites/deletion cannot always be detected.
This is no Native state restore, execution receipt, generated task logic, remote
or cross-owner transaction.

Evidence: [actual owner durable history tests](../../tests/runtime/bindings/test_consumer_record_history.py)
cover genuine mutations, bounded expiry, retirement, exact SDK-only recovery,
wrong source substitution, pre/post-commit failure quarantine, exact v1
persisted-byte compatibility, actual v2 byte eviction and bounded continuation,
and hard process exits before SQLite COMMIT or after acknowledgment.

## Optional acknowledged local delivery

The separately negotiated `ef.neutral_record.commit_delivery` version `1`
exposes the existing **v2 byte-bounded owner journal** through a direct,
trusted, caller-serialized subscription. It leaves the two original journal
contracts, stateless pulls, writer, and durable file format unchanged.
Trusted assembly must independently select the current actual endpoint,
the exact starting journal cursor, and fixed positive count (at most 64)
and canonical body byte limits (at most 16 MiB). Invalid, foreign, ahead,
expired or currently too-small selections refuse at acquisition. It never
infers a subscription starting point or chooses a different source.

```python
from python.simulation.consumer_record_journal import NeutralRecordDeliveryService

# endpoint and previously saved_cursor independently selected by owner
# assembly; a durable v2 owner is already configured.
delivery = NeutralRecordDeliveryService(
    endpoint,
    contract_ref="ef.neutral_record.commit_delivery",
    contract_version="1",
    after=saved_cursor,
    limit=16,
    max_bytes=65536,
)
try:
    batch = delivery.poll()
    if batch.receipt is not None:
        # Process the actual committed records; acknowledge only on success.
        consume(batch.page.commits)
        saved_cursor = delivery.acknowledge(batch.receipt)
finally:
    delivery.close()
```

- Each nonempty poll stages exactly one immutable page and exact local receipt
  (subscription UUID, delivery UUID, after/through cursors). Empty polls
  have no receipt and do not create pending state.
- Until the pending receipt is acknowledged, repeated polls re-deliver the
  identical page and receipt, after rechecking the selected actual owner
  currentness. Neither polling nor delivery retries advance the continuation.
- An exact acknowledgment advances only this local subscription; the most
  recent accepted receipt may be retried idempotently, even when another
  page is pending. Invalid, foreign, old or altered nonpending receipts
  refuse. These are not permissions, proof of processing, execution outcomes
  or durable acknowledgment records.
- The one pending page is bounded by the supplied count/byte limits. A slow
  subscriber does not block owner writes or pin owner retention. Redelivery
  of a pending page is possible after journal eviction, but after acknowledgment
  the next poll explicitly refuses an expired cursor if intervening commits
  have been lost. No silent skip, fabricated gap event or automatic resync.
- Reset, close, changed member/resource, or faulted actual record generation
  refuses and retires the local access on the next owner-currentness check,
  including pending redelivery and acknowledgment. Local close drops the
  pending page and leaves any previously returned acknowledgment cursor
  available as detached data, not live access.
- Recovery requires a new independently selected live endpoint and explicit
  starting cursor. The SDK-only history reader can recover actual commit
  records independently; it cannot recover the subscription's acknowledgment
  state. Persist a last accepted cursor separately if desired, or explicitly
  select a fresh snapshot baseline; neither implies all earlier records
  were delivered or processed.

The subscription does not add a second event producer or an admission/transport
layer. It exposes bounded acknowledged pull under the existing owner contract;
all calls across the owner and its subscribers remain caller-serialized.
There is no asynchronous push, owner-blocking backpressure, global subscriber
count or process-memory bound, persistent acknowledgment, exactly-once processing, public service wire/ABI, general
World/Information event source, concurrent multi-owner barrier or remote lease.
The actual history tests also exercise independent subscriptions, delivery
and acknowledgment retries, eviction, exact recovery cursor reattachment,
and owner retirement/failure while a page is pending.

**Original #636 gates remain:** no general World/Information snapshot or
multi-owner concurrent snapshot barrier, reliable Native publication/event
log, arbitrary event schema, visible tombstone across reset, general push/backpressure,
transport wire/ABI, remote authorization, generalized crash/durable journal
recovery beyond this selected local record, or cross-source correlation
qualification. Additional source owners must
implement and validate their own publication boundary. This concrete
record journal neither turns the latest/sampled room adapters into reliable
event producers nor substitutes for the remaining original WP6 requirements.

Evidence:
[`test_consumer_record_journal_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_record_journal_contract.py)
checks passive DTO invariants and
[`test_consumer_record_journal.py`](../../tests/runtime/bindings/test_consumer_record_journal.py)
uses actual resource-admitted owners and Native Worlds to exercise write,
copy, restore, refusal, snapshot/cursor coherence, contiguous resume, expiry,
independent read, stale attachment distinction, and reset/retirement.
Source tests alone do not prove installed, cross-platform, remote, concurrent
or general Native crash/durability qualification.
