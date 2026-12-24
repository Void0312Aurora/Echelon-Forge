# Owner-retained sampled publication pull

中文：[所有者保留的采样发布拉取](consumer_sampled_publication.zh.md).

The [SDK declarations](consumer_sampled_publication.py) define a bounded
retention position, exact retention scope and selected pull protocol. They
are pure Python value/protocol declarations without Native dependency. The
[ordinary-room producer](../../python/simulation/consumer_sampled_publication.py)
is the maintained concrete adapter for this distinct service:

- Family: `snapshot_events_streaming`
- Contract reference: `ef.runtime.ordinary_room_temperature.sampled_publications`
- Contract version: `1`
- Deployment: trusted caller-serialized embedded.

This is **owner-retained sampled material**, not a reliable Native event
log. Native currently exposes an actual latest room publication; it does
not expose a maintained historical publication owner or coherent general
snapshot/cursor barrier. The trusted assembly constructs one retention
owner from an independently selected actual
[`RoomTemperatureObservationOwner`](../../python/simulation/room_temperature_observation.py)
with room-only lifetime (fixed-result owners are refused), and chooses an
explicit positive retention capacity in samples. The adapter shares the
[existing selected latest read](consumer_publication.md) and all its actual
Native identity/publication checks. Nothing in the SDK chooses another owner.

```python
from python.simulation.consumer_sampled_publication import (
    RoomTemperatureSampledPublicationOwner,
)

# Trusted assembly supplies the independently selected live room-only owner.
retention = RoomTemperatureSampledPublicationOwner(room_owner, capacity=16)
subscriber = retention.subscribe(
    contract_ref="ef.runtime.ordinary_room_temperature.sampled_publications",
    contract_version="1",
)
try:
    # Trusted owner scheduling explicitly samples an actual Native read.
    retention.sample()
    # Consumers only receive the selected subscriber interface.
    page = subscriber.read_retained(limit=4)
    next_page = subscriber.read_retained(limit=4, after=page.next_cursor)
finally:
    subscriber.close()
    retention.close()
```

Construction, opening a subscription, and pulling do not sample. Native
advancement does not automatically append anything. The owner explicitly
calls `sample()`; each successful sampling reads the actual current
publication of the preselected source. An identical same-index sample is
deduplicated without eviction, and conflicting facts for the same index
refuse without replacing the retained row. Index regression is refused by
the existing latest read. Each new sample is appended in strictly increasing
Native index order; when full, the oldest **sample** is evicted. Capacity and
cumulative sample-eviction count are independent of gaps in the Native index
sequence. Observations of missed indices are never reconstructed or filled.

All native advancement, replacement, closure, sampling, subscribe and pull
remain externally serialized by the trusted caller. The exact selected
source lifetime is checked at subscription and every pull using the
existing owner guard **without sampling**; stale Native owners refuse even
when detached records remain in memory. This lifetime check does not turn
a retained historical observation into live/current data. Unexpected owner
exceptions remain observable; local closure and selected owner refusals
use the existing conservative `ConsumerRefusal` boundary.

Each retention owner has a fresh in-memory generation UUID, including
rebuilding retention for the same Native source. A
`SampledPublicationCursor` contains the exact retained service, actual
complete Native source identity (including Native lifetime/generation),
retention generation, and actual uint64 publication index. Equality is an
exact position test, not admission, a delivery acknowledgement, persistence
or a transferable live-access token.

| Explicit pull request | Meaning |
| --- | --- |
| `after=None` (baseline) | Start at the oldest retained sample; coverage before it is unknown. |
| Valid retained `after` | Return strictly later, actual retained samples in increasing order, at most `limit`. |
| `after` at newest retained | Empty page, same continuation cursor. |
| Empty retention, no prior | Empty page, no cursor/bounds. |
| Malformed cursor / nonpositive or noninteger limit | `INVALID_CURSOR` / `INVALID_LIMIT`. |
| Wrong exact service, Native source or retention generation | `WRONG_CURSOR_SCOPE`. |
| Index before oldest retained | `CURSOR_EXPIRED`, no automatic catch-up (even if the claimed old index might not have been sampled). |
| Index inside range but not sampled, or any index with empty buffer | `CURSOR_NOT_RETAINED`. |
| Index ahead of newest **retained** | `CURSOR_AHEAD_OF_RETENTION`, even if Native itself has progressed. |

Every page returns immutable retained records, oldest/newest retained bounds,
cumulative `evicted_sample_count`, and explicit continuation via
`next_cursor`. `has_more` describes additional retained material at this
serialized pull only. Gaps between consecutive selected records reuse
`PublicationPosition`: the skipped count describes intervening Native
indices, not reconstructed observations, loss-free delivery or acknowledged
events. With baseline the skipped count is unknown. An expired cursor may
be explicitly abandoned by taking a new baseline; no silent fast-forward
or loss-free recovery is promised.

Independent subscribers use the same bounded buffer but no shared hidden
consumption cursor or acknowledgement state. Repeated requests while
their positions remain retained reproduce the same selected material
(subject to later upper bound/eviction metadata and availability).
Subscribers cannot sample, mutate or advance Native through the supported
interface. Closing one subscription does not close siblings or the
retention owner. Closing the retention owner revokes every subscription
and releases its samples and owner references; it does not retire the
underlying Native entity. Already returned detached DTOs remain historical
material, not access authority.

**Unresolved original #636 gates**: a maintained Native reliable event stream
with source-owned revisions/journal/retention, an atomic general snapshot
with a barrier establishing a matching stream cursor, event schemas and
ordered tombstones, reliable push/backpressure/acknowledgement and recovery
after owner/transport failures, transport wire/ABI and routed session
admission are not supplied by this bounded sampled slice. The original WP6
requirements still apply. No general World snapshot, visibility/policy
authority or operational mutation authority is conferred. Recorded detached
history remains a separate [artifact contract](consumer_history.md).

Evidence:
[`test_consumer_sampled_publication_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_sampled_publication_contract.py)
checks passive shape and invariant validation;
[`test_consumer_sampled_publication.py`](../../tests/runtime/bindings/test_consumer_sampled_publication.py)
uses the actual neutral room Native owner to verify explicit sampling,
duplicate/gap/eviction, independent pull and closure, exact scope, stale
owner refusal and conflict injection. Source tests alone are not installed,
cross-platform or remote qualification.
