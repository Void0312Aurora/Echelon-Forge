# Durable selected Native admission and recovery

中文：[选定 Native 准入的持久化与恢复](consumer_durable_steps.zh.md).

This selected local history is distinct from both [live Native admission
status](consumer_admitted_step.md) and local read-attempt journals. It retains
actual owner admission, execution-boundary intent and actual terminal
adjudication for the maintained neutral ordinary-room Native step.

- Family: `session_lifecycle`
- Exact reference: `ef.runtime.ordinary_room_temperature.durable_step_recovery`
- Version: `1`
- Writer: trusted caller-serialized embedded owner assembly.
- Recovery: SDK-only selected local-file query, without a Native owner.

## Owner protocol

The [trusted writer](../../python/simulation/consumer_durable_steps.py)
reuses the actual Native selected-step admit/execute/status/release
functions. Assembly provides an existing current selected room/episode
and independently selects a journal UUID, exact canonical Native source,
capacity (1–4096 records) and local path. Exclusive creation never replaces
or attaches existing history. **There is no writer reopening/resume.**

1. `admit()` reserves an actual Native request with no effects, verifies the
   retained owner pending status and commits its exact detached source,
   request and prior publication position. Only a successful durable
   commit acknowledges the reference.
2. `execute(reference)` accepts only the exact currently managed acknowledged
   request and commits an execution-intent transition before entering
   the existing Native effect boundary. If persistence fails or the
   journal no longer has the exact admitted record, no advance occurs.
3. The wrapper reads the actual Native retained terminal identity and
   owner disposition, commits the corresponding terminal record, and
   only then calls the actual owner release. A Native execution exception
   propagates; where its actual terminal record is available the record is
   committed first. The wrapper never synthesizes an outcome from an
   exception, a timeout or client correlation.
4. Alternatively, `cancel_before_execution(reference)` uses actual Native
   owner cancellation and durably stores the exact no-run terminal
   adjudication before releasing the slot. It creates no execution intent.
5. No transition silently evicts history or re-executes an old request.
   A capacity refusal occurs before Native admission; subsequent Native
   request sequences are owner-issued and non-reused within their episode.

Storage failure after Native admission or at either later boundary faults
the writer permanently. A still-held Native slot is quarantined, not
automatically released, cancelled or resumed. If a terminal commit has
succeeded but owner release fails, the durable terminal remains and the
writer is still faulted. Closing a writer closes only local journal/status
access, not the Native owner or its outstanding slot.

Trusted assembly must exclusively manage these requests through this
protocol and serialize access to the whole Native owner and journal; the
raw Native API continues to support legacy calls independently. This
wrapper is **not** a claim that arbitrary raw Native mutations outside
the selected protocol are journaled. It does not export owner execution
or cancellation to an SDK consumer.

## Exact recovery

The [pure values](consumer_durable_steps.py) and [SDK-only reader](consumer_durable_step_files.py)
use the existing canonical Runtime identity projection, without a second
request/result identity scheme. A previously acknowledged
`DurableRoomStepRef` contains the independently selected
`RoomStepJournalSelection` and exact `SelectedRuntimeStep`.
The caller supplies those expectations independently rather than
discovering or trusting selection metadata from the journal.

```python
from echelon_forge_sdk.contracts.consumer_durable_step_files import RoomStepRecoveryReader

# independently selected local path and previously acknowledged reference
reader = RoomStepRecoveryReader(path, selection=reference.journal)
try:
    status = reader.recover(reference)
    print(status.phase, status.admission, status.progress)
finally:
    reader.close()
```

| Durable phase | Admission | Progress / outcome |
| --- | --- | --- |
| `ADMISSION_DURABLE` | `ADMITTED` | `STATUS_UNAVAILABLE`; no durable execution intent, no terminal identity. Not a live pending claim. |
| `EXECUTION_INTENT_DURABLE` | `ADMITTED` | `STATUS_UNAVAILABLE`; effect could have begun or completed, no durable terminal identity. No retry/resume. |
| `TERMINAL_DURABLE`, actual `PUBLISHED` | `ADMITTED` | `TERMINAL`; actual owner result identity and exact next publication index. |
| `TERMINAL_DURABLE`, actual `NOT_EXECUTED` | `ADMITTED` | `TERMINAL`; exact request never reached its own execution boundary. |
| `TERMINAL_DURABLE`, actual `OUTCOME_UNAVAILABLE` | `ADMITTED` | `STATUS_UNAVAILABLE`; actual owner-issued terminal identity, no asserted effect outcome. |
| `NOT_RETAINED` | `UNKNOWN` | `STATUS_UNAVAILABLE`; no owner facts. |

A durable intent is not proof the Native call happened. In particular,
process loss after successful Native publication but before its durable
terminal commit must recover as unavailable, not a reconstructed success
or a new execution. A previously committed result survives owner reset
and process death as detached historical evidence, not currentness or
a permission grant. Detected corruption, incompatible selection, lock
failure or a missing file causes explicit journal unavailability, not an
operation refusal or a result. Within the trusted-file boundary, an absent
selected row cannot distinguish logical deletion from unretained history:
it remains `NOT_RETAINED` / unknown, without inferring any execution effect
or allowing a retry.

The selected file is a trusted local SQLite database in rollback-journal
mode with `synchronous=EXTRA`. The writer's transaction boundaries rely
on SQLite's successful durable commit contract and supported local
filesystem/storage behavior. Recovery opens only the exact existing file
with permission for SQLite's own hot-journal rollback; it then uses
`query_only` and exposes no logical write operation. This is not a
cryptographically authenticated, tamper-proof database, remote store,
hostile file parser or verified power-loss/storage-hardware guarantee.
The current tests cover hard process loss (including an interrupted
actual terminal transaction), not all filesystem failures.

Held RFC gates remain: general cross-owner operation durability and
idempotency, concurrent admissions, owner restart/reattachment and
actual effect reconciliation after a lost terminal write, remote
admission/cancellation/recovery, general commit/partial adjudication,
distributed authority and cross-platform release qualification. The
selected protocol establishes bounded local owner evidence and explicit
unknown-effect recovery only.

Tests: [pure contract](../../tests/architecture/runtime_contracts/test_consumer_durable_steps_contract.py)
and [actual Native/SQLite faults and independent SDK-only process](../../tests/runtime/bindings/test_consumer_durable_room_step.py).
