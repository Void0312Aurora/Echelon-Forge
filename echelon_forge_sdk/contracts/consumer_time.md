# Selected Dynamics/time facts and fixed-step control

中文：[选定 Dynamics/时间事实和固定步控制](consumer_time.zh.md).

The [SDK declarations](consumer_time.py) contain selected time facts,
an exact fixed-step grant value and typed read/control protocols. They are
independent of Native bindings, game logic, UI clocks or any scheduling
implementation. The [actual embedded owner adapter](../../python/simulation/consumer_time.py)
implements only the following exact neutral room contract versions:

| Family | Contract reference | Version | Supported access |
| --- | --- | --- | --- |
| `dynamics_time` | `ef.runtime.ordinary_room_temperature.time_facts` | 1 | Read actual selected configured cadence, elapsed World clock and publication position |
| `dynamics_time` | `ef.runtime.ordinary_room_temperature.time_facts` | 2 | Separately selected read of v1 facts plus optional actual committed World-step position |
| `dynamics_time` | `ef.runtime.ordinary_room_temperature.fixed_step_control` | 1 | Trusted acquisition, one actual pre-admitted fixed step, status, cancel before execution, release |

All are caller-serialized embedded local contracts. A reader is independent
of a controller and does not grant authority to acquire one. The trusted owner
assembly selects the actual room-only
[`RoomTemperatureObservationOwner`](../../python/simulation/room_temperature_observation.py),
and for control, its **independently owner-issued Native episode** (using
the existing actual selected ordinary-room, single-World owner). The exact
service reference/version must be selected. A result-pinned room is a separate
historical/completion view and not a progressing time read.

## Time facts, not a synthetic clock

The time read reuses the [actual latest publication](consumer_publication.md)
and its exact owner/source/Native lifetime checks, combined under the existing
caller serialization with Native `world_time_step` on that selected World and
the narrow Native `selected_room_elapsed_simulation_time_seconds` query. The
latter independently verifies the exact current World/room and expected
publication before reading the selected backend's actual elapsed clock.

| Field | Meaning |
| --- | --- |
| `configured_step_seconds` | Actual Native World's configured fixed-step interval (seconds), not a requested or inferred rate |
| `publication_cursor` | Exact actual room source identity and publication index, not World step or event cursor |
| `last_publication_interval_seconds` | Actual owner-observed last publication interval, distinct from current configured cadence; initial index has unavailable interval (`None`) |
| `simulation_time_seconds` | Actual elapsed simulation time (seconds) since the current World's clock reset; zero is valid owner evidence |
| `world_step_index` | Always unavailable (`None`) in v1; optional actual committed World-step index in v2, never inferred |

Do not multiply publications by configured or measured cadence to derive
absolute simulation time. A publication index is not a World clock,
scheduler commit count or general event position. The existing public
Native snapshot-facts path refuses this extensible room state-transfer
scope; AgentObservation has a timestamp-zero fallback when no world clock
info is available. Neither is used to synthesize time or silently claim
clock availability. The maintained Flecs CPU backend reads actual
`world_time_total` via `SimulationKernel::elapsed_simulation_time_seconds`,
after its existing composition, active-world and completed-pipeline checks.
The kernel uses its existing `ecs_reset_clock` reset and actual pipeline
progression, not a separate SDK accumulator. An unavailable, invalid or
unhealthy clock or unsupported backend refuses the query, never returns a
fabricated zero. The elapsed duration is a current World fact, not an
absolute wall-clock timestamp or a historical publication timestamp.

The detached generic SDK shape may represent missing elapsed time; this
maintained actual producer supplies it or refuses. V1 continues to return
`None` for the World-step index. Consumers seeking the additional owner
fact must explicitly select time-facts version 2, either through
`RoomTimeFactsService` or the trusted
`create_room_time_facts_host(owner, contract_version="2")`.

V2 additionally reads the real
`selected_room_committed_world_step_index` at the same independently
selected current World/room/publication, under the same caller-serialized
boundary. The healthy Native kernel certifies zero at a real reset and
increments once after a committed complete successful step; the source's
own publication index may be independent. Unknown lineage (e.g. unqualified
raw Flecs access or standalone state-shard restore) is `None`, not zero, and
does not become known again merely by advancing; a genuine reset can
establish a new position. Stale/foreign/failed owners and unsupported
backends refuse rather than return a synthesized count. As Flecs const-world
leases can mutate, existing compatibility reads using raw leases may retire
this count even if the read itself observes no effect.

The [owner migration design](../../docs/architecture/work/issues/rfc636_authoritative_world_step_design.md)
remains HELD: a verified in-process Native clone can inherit exact live
owner lineage, but the legacy branch/snapshot sequence and clock codec are
still separate, the reference room profile still refuses Native state transfer,
and v2 does not certify general state transfer, other providers, scheduling
barriers, event positions, or a production adoption gate. No compatibility
claim or general capability is implied by this bounded selected Embedded
route. V2 remains read-only; the version-1 control contract still checks
only independently selected v1 expectations.

## Actual control grant and owner arbitration

```python
from python.simulation.consumer_time import (
    RoomTimeFactsService,
    acquire_room_fixed_step_control,
)

# Trusted assembly independently chose actual room_owner and actual Native
# episode. Read-only recipients may instead attach to the time-facts Host.
reader = RoomTimeFactsService(
    room_owner,
    contract_ref="ef.runtime.ordinary_room_temperature.time_facts",
    contract_version="1",
)
try:
    before = reader.read()
    # This call is TRUSTED OWNER acquisition, not a read capability.
    control = acquire_room_fixed_step_control(
        room_owner, episode, expected=before,
        contract_ref="ef.runtime.ordinary_room_temperature.fixed_step_control",
        contract_version="1",
    )
    try:
        pending = control.read_status()
        result = control.execute()
        after = reader.read()
        released = control.release()
    finally:
        control.close()
finally:
    reader.close()
```

The trusted acquisition verifies exact expected time contract, source and
time facts against the current actual read before reserving anything.
The actual Native owner
[`admit_selected_room_step`](../../src/runtime/facade/runtime_facade_command_api.cpp)
independently verifies the exact room/episode and prior publication, reserves
one owner-issued request before effects and retains one slot. This **same
Native slot** is the arbitration across independently assembled control
accesses of the source, not a separate SDK mutex, clock or scheduler. A
competing holder is refused while the slot is occupied (including retained
terminal status). Unrelated actual Native facades have separate slots;
multiple read-only services coexist without acquiring or keeping that slot.

The detached `grant` binds checked time facts to the actual owner-admitted
source/request and prior publication. A consumer cannot supply an arbitrary
request, source, step count, cadence or executable callback to the held
control methods. The grant value confers no authority and cannot reconstruct
a controller. Only the already-issued direct local holder can use its
exact prebound Native reservation. Trusted assembly retains responsibility
for any external Native calls and serializes all operations on that owner.

- `execute()` rechecks the exact time facts and uses the actual admitted
  Native step once. An expired/stale owner reservation returns its observed
  terminal/nonretained state without executing; pre-effect time mismatch
  or failed read refuses and attempts to cancel the pending reservation.
  Native execution exceptions propagate; the actual retained status may
  be outcome-unavailable, never a synthesized failure, success, rollback or
  retry permission.
- `read_status()` reuses the
  [existing selected Native status](consumer_admitted_step.md); it does not
  execute. Duplicate `execute()` or `cancel_before_execution()` after a
  terminal or no-longer-retained request returns the owner's observed state
  without another effect.
- `cancel_before_execution()` acts on exactly the pending reservation using
  the owner, with an actual not-executed terminal identity. It cannot
  retract a committed publication.
- `release()` first cancels if still pending, releases the exact nonpending
  retained Native slot, revokes local control, and returns the detached
  last observed status (not a durable receipt). `close()` does the same
  idempotently when the caller does not need that detached observation.
  An already externally released record does not allow a later request to
  be contacted. Failure during release attempts exact Native non-effect cleanup, revokes
  local access and propagates; do not assume owner cleanup succeeded. Closing a time reader never affects
  a controller; releasing a controller never closes the actual World.

Wrong view/version, malformed/wrong-source or stale expected time facts,
foreign epoch, occupied slot, retired owner, closed access and actual
owner failures refuse explicitly. Failed acquisition after obtaining a
Native reservation attempts exact cancellation/release before propagating
the error; it never falls back to unsupervised execution. No action occurs
on merely reading, comparing, projecting, opening, cancelling or releasing.
One actual successful step publishes one new room publication, and the
owner decides its outcome; the SDK does not calculate a result.

The legacy trusted Native step route is not intercepted by a new SDK
global lock. If it runs while an explicit reservation is pending, the
actual owner retires that request as not executed; the legacy operation
cannot inherit its correlation. Reset/replacement and external release
likewise do not rebind old grants. This is one-step owner control, not a
persistent cross-window time lease or blanket exclusion of every privileged
Native operation. Python local trusted access is not a remote security boundary.

## Outstanding owner obligations

Original #636 WP2/WP3/W6/W7 requirements remain: authoritative general
clock/step/barrier reads; multiple World/provider time and control scope
admission; persistent controller/lease/principal authority, conflicts,
revocation/drain/reconnect; actual Window Coordinator contracts, scheduled
execution, pause/resume/stop/rate/cadence/input acceptance and their outcomes;
multi-rate/adaptive/numerical or cross-World scheduling; concurrent,
partial/unknown effect and durable recovery; transport wire/ABI and remote
authorization. This selected fixed-step increment does not complete W3's
full owner publication and competing-input/cadence acceptance, and does
not establish any game-specific mechanism or native state-transfer support.

Tests:
[`test_consumer_time_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_time_contract.py)
(validates passive facts and exact grant linkage) and
[`test_consumer_selected_time.py`](../../tests/runtime/bindings/test_consumer_selected_time.py)
(actual Native read and elapsed reset/progression, exact room/publication
refusals, competing grants, independent readers and World owners,
successful publication, duplicate execution, cancel/release,
stale/replaced selection, native failure and targeted pre-effect fault
injection). Source tests do not prove installed, cross-platform, remote,
concurrent or durable qualification.
