# Selected passive Experiment evidence (Consumer SDK #636)

[中文](consumer_evidence.zh.md)

This is a bounded implemented extension of the existing caller-serialized
[embedded read Host](../../python/simulation/consumer_host.py). The portable
[contract values](consumer_evidence.py) do not import EF and are not general
Experiment, recording or state-transfer clients. The actual
[read adapters](../../python/experiment/consumer_evidence.py) live with the
Experiment owner. Trusted EF assembly chooses the exact contract, local
regular-file paths and the independently established pins before the Consumer
attaches. The Consumer cannot submit arbitrary paths or select another source
through these services. `source_ref` is an assembly label, not authentication,
resource acquisition, path confinement, publisher attestation or a grant.

| Exact family / contract / version | Existing owner reused | Qualified scope |
| --- | --- | --- |
| `experiment_research` / `echelon_forge.experiment.input_lock_artifacts` / `1` | [InputLock artifact writer and reader](../../python/experiment/input_lock_artifacts.py), [Experiment InputLock](../../python/experiment/resolved_input_lock.py) | Selected unjoined canonical projection bytes and their distinct, canonical native input payload bytes with independent expected raw SHA-256 values. |
| `replay_offline` / `echelon_forge.experiment.recorded_trace_manifest` / `1` | [Trace manifest](../../python/experiment/trace.py) and [Experiment digest/contract admission](../../python/experiment/contracts.py), exercised with the actual [reference trace producer](../../python/experiment/reference_session.py) | Selected canonical manifest bytes, retained declared evidence label and exact selected recorded branch's reference endpoints/count. Qualification is embedded local read, not offline-package distribution, playback or executable replay. |

InputLock's existing path reader checks the projection schema and canonical
form, and the pair reader checks the distinct native file's exact bytes against
the owner's input-lock identity. Since that owner API returns a candidate, not
raw files, the adapter then requires the reopened projection bytes to equal the
owner-admitted canonical candidate and the native bytes to match its digest;
both must also match the independent selection. Projection metadata may change
without changing the native digest, so neither pin substitutes for the other.
This is the **unjoined** projection path only. `declared_status` is the owner's
static document value (even an unjoined projection can say `completed`), not an
execution outcome. It is not proof of comparable execution or terminal durable
receipt publication. It neither joins nor issues a `RunReceipt`.

Recorded trace manifests use two different digest semantics: raw SHA-256 of
whole canonical file bytes and the owner's domain-separated manifest digest.
The selected branch digest is a third independent semantic reference. The
adapter calls the actual manifest decoder and compares its canonical
re-encoding with the exact file bytes: validation includes branch reachability,
canonical order, session membership and each transition's chain. It does not
silently reorder noncanonical input, invent a missing branch, or reconstruct
missing transitions or state. `final_recorded_snapshot_digest` is the last
transition target, or origin for an empty branch. This simply reads recorded
references, not state contents nor a live cursor. The whole selected manifest
is visible to the trusted Consumer; selected branch facts do not implement
branch-granular visibility. The producer's evidence label is retained exactly;
`toy`/`synthetic`/`runtime_candidate` are not maintained runtime authority.

Each fresh adapter is one local closeable `SelectedReadService`. Every read,
including Host attach preflight, validates the selected current source and
returns immutable bytes. Wrong contract, pin, missing file, malformed owner
contract, absent branch or source change refuses instead of falling back or
silently repinning. The adapter does not cache successful admission or retain
an open execution owner. Closing a local adapter/session/connection leaves the
underlying files, owners and already detached data untouched. No concurrency,
transactional pair publication, untrusted upload parsing, arbitrary path I/O,
streaming large files, persistence service or cryptographic signer authority
is promised by this trusted local slice.

## Remaining owner gates (unchanged full target)

These are not completed by the selected reads, and the existing non-runnable
[held boundary shapes](consumer_services.py) remain applicable. Do not make a
successful stub or use the source pin as a privilege. Advance only with actual
owner integration and concern-specific qualification, without narrowing any
original #636 acceptance scope.

| Work package / concern | Next accountable owner boundary | Required evidence before promotion |
| --- | --- | --- |
| WP4 `InformationViewsBoundary` | Actual Information/publication and permission owners establish view role, visibility, source revision, scope and admission; current neutral record reader is one selected source, not a role service. | Distinct views/principals, coherent owner revisions, source/currentness failures, stale/forbidden/absent distinctions, authorization/revocation and no cross-scope leakage. |
| WP6 `SnapshotEventsStreamingBoundary` | Native snapshot/publication and event/telemetry/observation owners; stable coherent barrier plus cursor, retention and delivery semantics. | Same-revision snapshot-to-change handoff, reliable versus sampled/coalesced guarantees, ordered updates, duplicates/gaps/resume, bounded queues/backpressure, reconnect/source-switch invalidation and visibility tests. |
| WP6 `ReplayOfflineBoundary` | Actual recorded-source publication, exact resource/manifest closure, typed recorded-time/version identity with documented absence and gaps; admitted playback, executable replay separately. | Durable and reopened owner records, verified resource/identity closure and seek/range/gap/source-switch negatives; no inference of state completeness from trace references or presentation records. |
| WP7 `StateTransferBoundary` | Native state codec and World/Agency/clock/RNG/task/resource/Policy owners, explicit compatibility and identity remapping. | Complete scoped state manifest and admitted deterministic native roundtrip/branch with baseline isolation, stale/incompatible/missing-state and partial/unknown outcomes; not the ReferenceSession's in-memory branches. |
| WP7 `ExperimentResearchBoundary` | Experiment definition/input closure, actual Runtime execution and durable receipt/association owners; job admission, run/attempt/scope, lifecycle and reconciliation. | Real owner-produced execution evidence, status/failure/cancellation/recovery and restart durability; comparable metrics/trace/artifact/input bindings under qualified execution. Static InputLock reads cannot promote these. |
| WP7 `BatchLearningBoundary` | Actual WorldBatch/failure-domain and data ownership; ordering, validity, membership, layout and lifecycle. | Exact member scopes, failure/survivors/reset fences, coherent input/output masks, buffer/device ownership and actual throughput evidence; optional learning adapters consume, not own native execution. |
| Diagnostics/evidence `DiagnosticsEvidenceBoundary` | Runtime/operation/receipt and security owners publish access-qualified diagnostics and exact witnesses. | Actual owner-produced bound receipt/durable artifact provenance, scoped diagnostic release/fault identities and failure/unknown states. Existing receipt validator and synthetic qualification fixtures are not a production issuance service. |

## Maintained qualification

[`tests/experiment/test_consumer_evidence.py`](../../tests/experiment/test_consumer_evidence.py)
runs the actual Experiment builder and two-file writer on a neutral static
fixture, and a neutral `hold` reference session with a nonempty root and empty
child branch. It exercises disconnected portable values, immutable exact bytes,
owner schema and chain refusal, independent raw versus semantic pins, metadata
changes without input identity change, path alias/missing/source drift,
reopen-after-validation fault injection, declared status without receipt,
canonical/duplicate-field refusal, exact multi-service Host preflight and
closing only the selected connection. It qualifies no native execution or
production receipt and no arbitrary recording format.

## Separately negotiated bounded evidence-file contract (version 2)

The same service references additionally accept exact version `2` through
the V2 owner services. Trusted assembly supplies independent raw byte pins
and sizes for each artifact role plus positive per-file byte budgets. All
budgets are checked before reads; candidate files must be regular and at most
the selected size plus one byte is consumed. InputLock roles remain distinct.
The owner applies the existing canonical decoders to those same captured
bytes, not an independently reopened version. Contract `1` is retained.

The SDK-only `consumer_evidence_files.py` returns exact independently selected
artifact bytes, not semantic status or branch evidence. The actual Experiment
owner still validates canonical representation, InputLock identity, trace
branch and chain. Exact returned bytes survive path changes; a fresh read of
a changed candidate refuses. No path discovery, multi-file transaction,
signer, receipt, general replay or production execution authority is introduced.
All remaining owner gates above are unchanged.
