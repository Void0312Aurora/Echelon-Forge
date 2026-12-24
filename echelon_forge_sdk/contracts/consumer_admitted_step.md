# Selected admitted Native step status

中文：[已准入选定 Native step 状态](consumer_admitted_step.zh.md).

The pure [completion contracts](consumer_completion.py) and the
[embedded adapter](../../python/simulation/consumer_completion.py) support
one actual owner-issued pre-effect admission record for the maintained
ordinary-room selected episode:

- Family: `session_lifecycle`
- Reference: `ef.runtime.ordinary_room_temperature.admitted_step_status`
- Version: `1`
- Deployment: caller-serialized embedded only.

This complements the existing [current completion status](consumer_completion.md).
The trusted Native owner selects the actual room and episode; the existing
[facade execution boundary](../../src/runtime/facade/runtime_facade_command_api.cpp)
is reused, not reimplemented. The consumer receives only a held read route,
not any owner-controlled admission, execution, cancellation or release capability.

## Owner lifecycle and scope

1. Trusted owner calls `admit_selected_room_step(episode, source)`
   using independently selected current Native references. Native checks
   the same actual source and prior publication, reserves a non-reused
   positive request sequence before effects and retains one slot. No
   simulation advancement occurs. An occupied slot refuses any new admission.
2. Trusted assembly creates `create_room_step_status_host(runtime, source, request)`.
   It resolves only that exact retained owner-issued request and source.
   Detaching the Host or readers does not release the Native record.
3. Trusted owner alone may call `execute_admitted_room_step(request)`,
   with exactly the pending owner request. Native rechecks the pre-effect
   boundary before advancing using the same legacy execution mechanism.
   A legacy step cannot implicitly execute that request.
4. An exact stale/retired or explicitly cancelled pending reservation ends
   without reaching its own execution boundary. A native exception is
   propagated and retires the reservation, with effect disposition
   unavailable. No automatic retry occurs.
5. The Native slot retains the owner-issued terminal identity and bounded
   status through later publication/episode retirement or reset. Trusted
   owner release is exact and only allowed after the slot is nonpending.
   No silent replacement/eviction occurs. A new slot uses a non-reused
   episode-local request sequence; exhaustion refuses.

All access must be externally serialized over the whole Native owner.
This is not a lease, durable storage, async operation supervisor, generic
correlation lookup, or cross-process authority.

| Native record state | Admission | Progress | Terminal identity / outcome |
| --- | --- | --- | --- |
| Admitted, no execution | `ADMITTED` | `PENDING` | None |
| Actual exact successful new publication | `ADMITTED` | `TERMINAL` | Owner-issued result and `PublishedRoomCompletion` with actual next publication index |
| Exact request never entered execution | `ADMITTED` | `TERMINAL` | Owner-issued result and `RoomStepNotExecuted` |
| Synchronous execution ended but no qualified publication | `ADMITTED` | `STATUS_UNAVAILABLE` | Owner-issued terminal result identity, no asserted effect outcome |
| Exact previously held record released | `UNKNOWN` | `STATUS_UNAVAILABLE` | None; retain passive target for context |

Every actually admitted Native request has one owner-issued terminal
identity after its own operation ends. In particular, the terminal identity
of an unavailable effect record names the actual bounded owner adjudication,
not a claimed published result or inferred effect completion. The original
`runtime_result_ref_is_current` and `runtime_request_ref_is_current` queries
continue to check current successful room-result publication only.
A retained `NOT_EXECUTED` record is evidence that this precise request
never reached execution, not evidence that unrelated owner operations
produced no effects. `OUTCOME_UNAVAILABLE` does not establish failure,
rollback, partial or commit disposition. A released record does not disprove
earlier admission. Detaching identities or constructing equivalent values
cannot grant owner access or produce authoritative status.

A separate [selected durable admission and recovery protocol](consumer_durable_steps.md)
keeps bounded exact local owner evidence. The maintained scope still holds general pre-effect admission across
owners, multiple concurrent pending requests, general cancellation,
general durable terminal history/reconnect recovery (including process death),
arbitrary operation routing, partial/commit/failure/effect adjudication,
interruption recovery and remote operation/wire/ABI. The actual assertion
here is one selected neutral Native step using existing owner execution,
with bounded in-memory exact status, not general `ConsumerOperationAccess`.

Tests: [detached status contract](../../tests/architecture/runtime_contracts/test_consumer_completion_contract.py)
and [actual Native admission, success, reset, stale, no-run, failure, release](../../tests/runtime/bindings/test_consumer_admitted_room_step.py).
