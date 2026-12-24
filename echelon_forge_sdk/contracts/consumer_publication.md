# Selected latest-publication pull

中文：[选定源的最新发布拉取](consumer_publication.zh.md).

The SDK's [publication contracts](consumer_publication.py) describe a direct
synchronous **latest-only** read from an actual owner and an optional
comparison to a previous selected cursor. They are pure Python value and
protocol declarations, independent of the Native module. This narrow
embedded slice does not provide the full snapshot/events/streaming family.

The [trusted ordinary-room adapter](../../python/simulation/consumer_publication.py)
is the only maintained producer for this exact v1 service selection:

- Family: `snapshot_events_streaming`
- Contract reference: `ef.runtime.ordinary_room_temperature.latest_publication`
- Contract version: `1`
- Deployment: caller-serialized embedded, not offline or remote.

Trusted assembly supplies the actual room-only
[`RoomTemperatureObservationOwner`](../../python/simulation/room_temperature_observation.py),
already selected by its owner-issued `RuntimeEntityRef`. It must explicitly
choose the above service reference and version. The adapter reuses the
[existing room Consumer read](../../python/simulation/consumer_room.md)
and its actual Native currentness, publication and exact-source checks on
every invocation. A fixed native result selection is a different view of
one completion and is explicitly refused by the progressing latest-only
adapter.

```python
from python.simulation.consumer_publication import RoomTemperatureLatestPublicationAccess

# source is the trusted assembly's independently selected actual room owner.
access = RoomTemperatureLatestPublicationAccess(
    source,
    contract_ref="ef.runtime.ordinary_room_temperature.latest_publication",
    contract_version="1",
)
try:
    first = access.read_latest()
    # A later read compares to the exact caller-selected prior position.
    later = access.read_latest(cursor=first.position.cursor)
    print(later.position.progress, later.position.skipped_publication_count)
finally:
    access.close()
```

The consumer may use the SDK's `LatestPublicationAccess[RoomTemperaturePublication]`
protocol without importing the actual adapter. As with other selected boundaries,
a structural type check does not admit access. This parameterized direct read
is not discovered or invoked through the parameterless selected-read Host
protocol.

## Cursor and comparison semantics

A `PublicationCursor` carries an exact view selection, the complete passive
Runtime identity bytes, their selected kind/schema/digest pin, and an unsigned
64-bit native publication index. The identity retains host/boot,
incarnation/world and entity generations. The Native adapter uses the
existing [v1 canonical projection owner](runtime_identity_projection.py);
it does not translate caller-supplied cursor values into a raw Native lookup.
Matching identity bytes or digest alone confer neither authorization nor
freshness. The actual trusted adapter compares the whole cursor source to its
independently prebound source.

A `PublicationPosition` includes the latest owner-read cursor and the
explicitly supplied prior cursor, if any:

| Comparison | Progress | Skipped publication count |
| --- | --- | --- |
| No prior cursor | `BASELINE` | `None` (earlier coverage unknown) |
| Same index | `SAME_INDEX` | 0 |
| Exactly one index later | `NEXT` | 0 |
| More than one index later | `GAP` | latest minus prior minus one |

The maintained room owner increments its publication index once per successful
reference package publication. A gap counts intervening indices relative to
the supplied cursor; it says nothing about delivery or actual acknowledgement
of those indices. The adapter retains no rows and cannot fetch skipped
publications. It returns only the latest read. Old same-source positions may
be supplied again for comparison, including from a separate adapter bound to
that same exact live source. They are not delivery acknowledgements and carry
no admission or lifetime grant. Reading with no prior cursor again makes a
baseline, not a claim of loss-free coverage. Same index reports no index
advance, not a general World or event equality proof.

Refusal is explicit for malformed cursors, wrong source/view/generation,
a cursor ahead of the owner publication, and a regression below the
adapter's previously returned highest index. A stale/retired owner scope
refuses through the existing selected room read even if the supplied
position equals a past publication; no automatic rebinding occurs. A bad
cursor cannot select a different owner. Other owner refusals, unsupported
contract and local close follow `ConsumerRefusal`; unexpected implementation
exceptions remain observable.

The result `RoomTemperaturePublication` is an immutable detached scalar
and actual source facts. The last publication interval is preserved, including
`None` for initial unavailable evidence; it is not calculated elapsed time
across a gap. Every returned reading is historical once it leaves the read.
Caller serialization of **all** access to the selected Native owner (including
step/resize/reset) remains required. Close releases only this local reader and
cannot retire the room or another independent reader.

There is no general World snapshot, coherent multi-member observation, stream
subscription, notification, event schema, retention, reconnect/resume, replay
of missing records, transport wire/ABI, or control/operations authority here.
Detached recorded history is a separate [artifact contract](consumer_history.md).
A distinct [owner-retained sampled pull](consumer_sampled_publication.md)
provides explicit bounded sampling at the trusted owner boundary, not a
reliable Native stream or general snapshot barrier. Those unresolved
owner gates and all other original #636 owner gates remain held.

The concrete boundary and actual owner tests are
[`test_consumer_latest_publication_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_latest_publication_contract.py)
and
[`test_consumer_latest_publication.py`](../../tests/runtime/bindings/test_consumer_latest_publication.py);
the separate real selected room read and Policy contracts remain independently
tested. Source tests do not imply installed or cross-platform qualification.
