# Selected reference trace history and comparison (Consumer SDK #636)

[中文](consumer_history.zh.md)

`echelon_forge.experiment.recorded_trace_history` version `1` is an exact
Embedded selected-read contract in the `replay_offline` family. It extends the
[existing Experiment evidence read](consumer_evidence.md) with detached
reference traversal, not general historical state, playback or executable
replay. Trusted EF assembly preselects one exact `RecordedTraceSelection`
(source label, raw SHA-256, owner manifest digest and branch digest) and its
local file before the Consumer attaches. It does not expose paths, arbitrary
branch selection, owner objects or permissions to the Consumer.

The actual [Experiment owner adapter](../../python/experiment/consumer_history.py)
reuses the very same selected manifest validation gate as the existing evidence
service. Every Host attach preflight and later read verifies exact pinned
bytes, the existing [TraceManifest](../../python/experiment/trace.py) decoder,
canonical re-encoding, exact owner manifest and branch identities. It also
requires the declared maintained reference backend profile and `toy` or
`synthetic` evidence label; these declarations are not publisher attestation
or production execution authority. The source must be trusted, caller-
serialized, selected local regular files. No receipt, runtime operation,
World mutation or native snapshot/state codec is called by the adapter.

The pure [SDK contract](consumer_history.py) contains no reverse EF imports.
`RecordedTraceHistory` is the *entire selected branch's* detached immutable
reference projection, including session/policy identity and retained owner
evidence label, branch lineage (label, parent digest, depth) and origin step.
The projection exposes recorded transition identities, source/target snapshot
reference digests, provenance and declared termination; it does not reproduce
recorded action/reward payloads, infer missing state, or publish general events.
The existing learner/evaluation `TraceProjection` has distinct seed-split,
nonempty-transition and consumer-purpose requirements; do not create a fake
seed split or lose empty branches to implement historical traversal.

## Local traversal and explicit coverage

| View | Recorded extent (half-open step span) | Row |
| --- | --- | --- |
| `TRANSITION_RECORDS` | `[origin_step, origin_step + transition_count)` | Exact owner transition digest and source/target snapshot **reference** digests, declared termination and provenance. |
| `SNAPSHOT_REFERENCES` | `[origin_step, origin_step + transition_count + 1)` | Origin digest followed by each transition's recorded target digest. No snapshot contents. |

The owner verifies contiguous transition chains and branch reachability. These
spans describe the recorded local selection only, not whole-World time or
recording completeness across sources. A branch with no transitions has zero
transition rows and one origin reference. Before and after a span is
`OUTSIDE_RECORDED_RANGE`, not an observation of zero/missing runtime events.
Corrupted internal chains fail the actual owner admission rather than filling
an apparent gap. The exclusive end is a valid exhausted cursor yielding an
empty page. No clipping or silent switch to another source, branch or view.

```python
from echelon_forge_sdk.contracts.consumer_history import RecordedHistoryKind

# history = reader.read() on an exact owner-selected local route
kind = RecordedHistoryKind.SNAPSHOT_REFERENCES
page = history.page(kind, limit=16)
while page.next_cursor is not None:
    page = history.page(kind, limit=16, cursor=page.next_cursor)
# A selected in-range step can be addressed explicitly:
page = history.page(kind, limit=16, cursor=history.cursor_at(kind, history.origin_step))
```

The typed immutable page includes selection, view, span, start step, rows
and optional exact scoped cursor. Cursor identity binds the entire source
selection including branch and view; cross-scope cursors refuse.
`RecordedHistoryError` distinguishes malformed local query, wrong cursor
scope, outside recorded range and incompatible comparison source. These
are **local detached** errors, not `RunReceipt`, owner outcomes or grants.
A caller can construct valid local cursor values; there are no opaque access
secrets. `limit` is a positive local row count, not an upper bound on owner
file I/O or whole-branch materialization. `page()` does not reopen files or
invoke a provider. There is no live stream transport, backpressure, retention
lease, reconnect guarantee, cross-release resume token or general event
cursor. Previously detached rows remain usable after selected source change
or reader/connection closure; a later actual provider read rechecks the pin
and refuses drift, without replacing detached data.

## Exact same-manifest reference comparison

`compare_recorded_snapshot_references(left, right, limit=..., cursor=...)`
requires the same exact source label, raw and semantic manifest identities,
session identity, policy identity and evidence label. Two branches of that
manifest can be independently selected by trusted assembly (for example,
separate single-selection local Hosts; one Host does not resolve ambiguous
same-contract bindings). It aligns only the intersection of their retained
snapshot-reference step spans; each page has both extents, shared extent,
ordered pairs and a next cursor bound to the **ordered** pair of complete
selections. No shared step is explicit (`shared_span=None`, empty rows), not
a false equality or difference. Steps exclusive to one branch aren't invented
or shifted. `same_reference` is digest equality of the declared reference at
the exact recorded step: it is not physical state equality, causal effect,
metric equivalence, cross-run comparability, or runtime reproducibility.

## Evidence and unchanged owner obligations

[`tests/experiment/test_consumer_history.py`](../../tests/experiment/test_consumer_history.py)
uses actual maintained `ReferenceSession` instances with neutral canary
records, including a root, an empty branch, a nonzero-origin branch, branch
reference divergence and convergence, and non-overlapping siblings. It
validates owner reference identities, transition/snapshot extent, typed
paging/seek/end, no implicit filling, wrong source/branch/view/cursor,
profile/chain/pin refusals, same-manifest comparison scope, actual Host attach,
source drift and local connection close. The `consumer_evidence` regression
suite verifies the shared owner gate still has its previous behavior.

The already implemented native neutral record service uses one selected
current record and its actual World attachment, preserving copied-from
provenance. It does not supply a generalized archived checkpoint history or
admit a Consumer state codec. Consequently WP4 actual role/view/visibility
and revocation; WP6 owner-published coherent snapshot/event/telemetry/observation
streams, retention/resume/gap/source-switch, recorded source discovery,
resource/recording closure, meaningful historical state/time and playback;
WP7 native state closure, restore/remap/branch/execution, experiment lifecycle,
RunReceipt, reproducibility and batch/learning remain held under their original
owner requirements. This narrow selection neither replaces nor reduces those
acceptance criteria. See [held boundaries](consumer_services.py) and
[passive evidence owner gates](consumer_evidence.md).
