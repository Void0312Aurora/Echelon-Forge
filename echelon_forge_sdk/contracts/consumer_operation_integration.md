# Shared selected-operation owner boundary

中文：[共享选定操作所有者边界](consumer_operation_integration.zh.md).

The selected [fixed-step control](consumer_time.md) and [durable step
admission](consumer_durable_steps.md) use the same actual Native request
sequence, admission slot, execution boundary and retained terminal owner
identity. Neither creates its own scheduler or competing admission registry.
The independent selected time read requires no reservation.

The effect boundary is the existing Native **whole single-World advance**.
The selected ordinary-room source identifies and qualifies the owner result;
it does not partition execution to that room or prove that no other entity or
mechanism exists in the World. Trusted assembly granting a fixed-step control
or durable operation must be authorized to advance the entire actual selected
World, not just to read the selected room. The qualification uses a neutral
ordinary-room fixture. It does not create general World control, room-local
simulation execution, arbitrary consumer parameters or a new mutation route.

If the durable owner holds the actual reservation first, independent
time-control acquisition refuses without effect. If an independently acquired
time-control grant holds the reservation first, durable admission refuses
at the actual occupied Native slot, commits no admission record, and the
current durable writer conservatively becomes faulted. The existing holder
remains unchanged. Releasing its exact no-run or completed terminal identity
does not recover or retry the faulted writer; a trusted caller may create
a **separately selected new journal and owner** and admit a new request with
a non-reused Native sequence after the slot is free. The old journal is not
reopened or silently replaced.

All Native operations remain caller-serialized and the trusted owner must
manage its granted operation within the chosen route. Legacy raw Native
steps are not globally intercepted by the SDK. Neither this coexistence nor
the durable selected record qualifies general distributed ownership,
multi-owner idempotency, process reattachment, broad scheduling or automatic
recovery of an interrupted effect.

Tests: [reverse contention](../../tests/runtime/bindings/test_consumer_operation_owner_integration.py)
and [durable-first adoption](../../tests/runtime/bindings/installed_consumer_owner_probe.py).
