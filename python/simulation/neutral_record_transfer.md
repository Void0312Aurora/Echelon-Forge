# Selected Native World / neutral text-record transfer and history

This is the concrete, additive owner-scope decision for the #545 W5, #549
A3/A4 and #564 resource-identity path. It does **not** admit transfer of an
arbitrary Policy model, a scheduler, or a reference-physics World.

## Responsibilities

- The maintained native facade/branch owns its actual World identity, state
  expectation and guarded fork. Its unchanged supported codec checks restored
  canonical World/RNG/clock/settings and executable composition before
  returning a child. The Python binding exposes the existing move-owned fork
  result, including its native status and explicit one-time child extraction.
  This is new access to an existing operation, not a new snapshot format.
- The maintained Policy resource reader and admission/loader own static
  descriptor/artifact selection; the roster validates its actual member/reset
  epoch. The independently supplied descriptor and artifact pins are both
  required. The fixed resource body
  `echelon_forge.neutral_text_record.v1\n` selects exactly one explicit schema
  and is never the dynamic content of the record.
- The selected `NeutralTextRecordOwner` owns one local plain string and its
  attached actual World expectation. No decision output exists (the required
  Policy lifecycle interface refuses `decide`). Reset clears the record;
  close retires it. A changed record revision is not a persisted external
  identity or owner lease.
- The `python.simulation.neutral_record_transfer` integration owner depends
  only downwards: on the existing roster/binding contracts and native facade.
  No reverse dependency into the Policy or simulation owners, alternate
  registry/admission engine, general model codec, or joint state store.

## Supported state and transfer

A live endpoint comprises actual roster/member reference, independently selected
resource pin pair and record-owner-issued revision expectation. An independent
World selection comprises actual facade plus slot (or an already-owned
native branch), current public World value reference and current opaque native
state expectation. A live reference alone is insufficient to establish
freshness of state.

1. `record_world_text(endpoint, world, text)` validates the actual resource-bound
   endpoint and current selected World and associates the exact text value with
   that actual selected World state. The text is inert caller-owned input to
   the record, not a claim of physical or observed World truth. It is not
   interpreted. Owner reset or data replacement retires the old record
   expectation; a current record can still have a stale World attachment.
2. `transfer_world_record(world, source, destination, ...)` requires distinct
   live admitted record owners using the same exact descriptor/artifact pins,
   Policy descriptor and owner grant. The source record must be nonempty and
   attached to the independently selected actual current World/state. The
   destination record owner must be empty at its exact current revision.
   It was separately admitted and loaded; no model reload is used to represent
   dynamic state.
3. The actual native guarded fork creates a private child with independent
   World identity. The exact source record's text is copied to a prepared record
   attached to the child's actual public identity and native state expectation.
   Only the detached value of the former source World identity is preserved as
   historical provenance, not a live source scope. The source record remains
   unchanged; the result carries the child and a new destination revision.
4. All ordinary preflight/native refusal paths precede record commit. The child
   remains local until record preparation and rechecks succeed. The successful
   final data-only assignment is a single record-owner state swap. The
   destination is not silently overwritten after its revision changes. A
   fresh source/receiver must be independently selected on any later transfer.

No generic reentrancy, concurrent lease, cross-owner locking, rollback, or
distributed/atomic multi-owner transaction is asserted. Operations are
synchronous non-reentrant calls over the selected concrete owner. Failure does
not authorize later callbacks or arbitrary owner state disposal. In-process
expectation checks are state invariants, not security, permissions, or code
authentication. Low-level record/model lifecycle callbacks are trusted within
the existing owner: they change and retire record-local revision only, and
cannot manufacture the binding or roster's completed reset epoch. Every record
write and transfer must independently resolve an actual already-current
admitted member as well as the record revision. The World reference shapes are
detached value identifiers; their actual issuer and native state expectation
provide the currentness check.

This concrete contract transports **actual dynamic record data** plus the already
supported Native World state, not copied static specifications, old scheduler
clocks/cadence/caches, arbitrary opaque model state, admission receipts or live
owner identity. The source and child do not implicitly become a shared owner.
Repeated copy into a separately reset receiver is distinct from moving/replacing
the source. The existing default-compatible native admission/refusal remains
authoritative; the reference-physics World profile, including the W2 room
reference profile, is still not admitted for native state transfer. The W2
observation handoff has an independent owner and is not inferred from the fact
that a neutral text record can be attached to a default World.

## Local checkpoint and explicit restoration

Direct guarded transfer is not a historical checkpoint: it requires the
original selected World, record and member to remain current throughout. A
historical checkpoint instead owns a private, already-restored native branch
and an independently captured inert record value.

- `capture_world_record_checkpoint(world, source)` selects an already-owned
  *native branch*, its current publication/state, and the actual current
  resource-admitted source record. The native `checkpoint()` operation owns
  cloning the canonical supported World bodies and continuation metadata. It
  preserves the branch's remaining horizon and intervention metadata; it
  does not choose a new fork request. The captured native branch remains
  private. Source currentness and actual record membership are rechecked
  before returning the local opaque `NeutralRecordCheckpoint`. A facade
  selection is not a branch checkpoint source; the existing guarded transfer
  from a facade remains supported, after which the resulting branch and
  record can be captured. No new Native format or codec is introduced.
- The checkpoint holds the actual private branch selection and its native
  expectation, the exact text at capture, historical source World identity,
  and detached descriptor/artifact pins, Policy descriptor and owner grant
  for compatibility. It does **not** retain the original live source branch,
  roster/member authority, model, or admission receipt. Source evolution,
  reset, retirement, or destruction after capture does not revoke the
  independently owned historical state. `valid()` checks the private actual
  native selection; `close()` retires that owner and releases the private
  branch, idempotently. No public construction from detached facts,
  copy/deepcopy, or serialization of this local owner is supported.
- `restore_world_record_checkpoint(checkpoint, destination)` checks the
  actual local checkpoint owner and its current private World state, then
  resolves the receiver's *independently admitted* and fresh empty actual
  record endpoint. Exact descriptor/artifact pins, Policy descriptor and
  existing grant must match those captured. The private branch's maintained
  `checkpoint()` makes a new, distinct restored child with current World
  identity and state expectation. Attach the historical text to that actual
  child, keeping the old source ref only as provenance. Recheck both actual
  owners before a single data-only destination assignment. No child is
  published until successful commit. Multiple restores to independently
  selected empty receivers remain independent of one another and of the
  checkpoint. Closing the checkpoint does not retire prior restored owners.
- A still-current, nonempty original record is refused. Explicitly resetting
  that record owner and resolving its new member/revision enables intentional
  restoration of the saved text; the retired member/record epoch is never
  resurrected. Independently admitted distinct destination owners may also
  restore. Incompatible, stale, nonempty, retired or detached selections
  fail without publishing a child or replacing the receiver. A fresh member
  reference or the `stateful` flag alone is not restoration proof.

Both capture/restore and direct transfer are synchronous, non-reentrant calls
under the maintained owner API's serialized call discipline. No arbitrary
model state codec, stored artifact serializer, scheduler-clock/held-output
continuation, generic joint transaction, cross-process transport, or owner
grant expansion follows from this actual historical restoration capability.

The original wider W5/A3/A4/G4 obligations for other owner states, model/private
state compatibility, other resources, owner scopes, and joint State transfer
remain explicit open scope. No general codec is implied by a `stateful` flag.


## Selected passive consumer read

`read_world_record(world, endpoint)` uses the existing actual member,
resource-pin and record revision checks, then checks the independently
selected World and the record's attached state expectation. It returns an
inert immutable `NeutralTextRecordReading` (text, detached World and copied-from
value identifiers, independently selected descriptor/artifact pins), without
returning the actual expectation, owner, roster, or model. It neither changes
the record nor performs transfer/capture/restore. A missing or stale record
or mismatched/stale World is refused; an actual recorded empty string is a
valid text value. The same external serialized owner-call discipline applies.
See the [selected consumer service](consumer_record.md) for its exact
profile, independent local lifecycle and limits.

The maintained neutral record owner also co-publishes each successful
write/transfer/restore commit with its record state and generation, exposed
through the separate [selected record journal](../../echelon_forge_sdk/contracts/consumer_record_journal.md).
This commit sequence observes actual record mutations, not Native World
steps. Reset retires the previous record generation; it does not produce
a reliable cross-generation event or general state-transfer receipt.
