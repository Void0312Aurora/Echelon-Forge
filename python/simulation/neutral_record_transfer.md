# Selected Native World / neutral text-record transfer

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

The original wider W5/A3/A4/G4 obligations for other owner states, model/private
state compatibility, other resources, owner scopes, and joint State transfer
remain explicit open scope. No general codec is implied by a `stateful` flag.
