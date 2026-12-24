# Selected neutral record snapshot and commit journal

中文：[选定中性记录快照和提交日志](consumer_record_journal.zh.md).

The [passive SDK declarations](consumer_record_journal.py) support a
consistent single-record snapshot + cursor and contiguous commit pull.
Unlike the [sampled ordinary-room publication](consumer_sampled_publication.md),
this is a concrete **commit-linked journal** at the actual
[`NeutralTextRecordOwner`](../../python/simulation/neutral_record_transfer.py)
mutation boundary, not an observer guessing events from latest readings.

- Family: `snapshot_events_streaming`
- Contract: `ef.neutral_record.commit_journal` version `1`
- Deployment: trusted, caller-serialized embedded local access.
- Retention: most recent 64 actual commits per live record generation
  (count-bound; recorded Python text has the existing owner's size semantics,
  not a new global byte limit or wire encoding).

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
`has_more` describe this serialized pull only.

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

Recovery from expiration explicitly obtains a new coherent snapshot, then
continues from its cursor, without manufacturing missing events. Revision
exhaustion refuses mutation rather than wrapping a cursor. Cursor values
are passive positions and never allow obtaining a new owner/session or
authorize a read. This is an in-memory contiguous **record** commit
sequence within the declared retention, not an assertion that a consumer
received all delivered data.

**Original #636 gates remain:** no general World/Information snapshot or
multi-owner concurrent snapshot barrier, reliable Native publication/event
log, arbitrary event schema, visible tombstone across reset, push/backpressure,
transport wire/ABI, remote authorization, crash/durable journal recovery,
or cross-source correlation qualification. Additional source owners must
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
or durable qualification.
