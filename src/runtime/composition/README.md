# Runtime Composition Adapter

Language: English canonical; [Chinese companion](README.zh.md).

## Ownership

This directory owns Runtime-specific admission and lowering, not another generic
composition engine. `ef_runtime_composition_adapter` consumes the independently
configurable [native kernel](../../../native/kernel/README.md) and the read-only
`ef_runtime_composition_contracts` target. It has no engine, facade, Flecs,
nanobind, Python or Node dependency.

- [`runtime_factory.h`](runtime_factory.h) describes Runtime factory identity:
  provider/plugin/version, canonical configuration, scope and complete native
  service declarations. `RuntimeFactory` lowers that metadata to a kernel factory
  declaration. The actual `FactoryCatalog` owns registrations, immutable metadata
  snapshots and factories; there is no parallel Runtime registration map.
- [`composition_validation.cpp`](composition_validation.cpp) adds catalog identity
  and native service-type agreement to the read-only
  [value validator](../contracts/composition/composition_validation.h). That
  contract-owned validator retains Runtime scopes/services, backend/policy
  admission, independently recomputed identity and claimed stable order. Actual
  kernel declarations and explicit binding own ID uniqueness, reference matching
  and required slots; selected dependency edges use the kernel graph mechanism.
  A valid structural plan alone grants no execution authority.
- [`lifecycle_adapter.h`](lifecycle_adapter.h) exposes `RuntimeComposition` and
  `realize_runtime_composition`. The adapter lowers admitted Runtime DTOs to a
  prepared kernel plan. A real kernel `CompositionSession` owns provider
  instances, effect rollback/commit, scope generations, replacement and teardown.

Read-only manifest ingestion, value validation, canonical configuration,
requested/resolved identity, projection and evidence live under
[`runtime/contracts/composition`](../contracts/composition). Authority consumes
that contract target, never the lifecycle adapter. The former mixed
`ef_composition` archive and local catalog/context/handle/result/lifecycle
implementations are retired; internal callers use the actual kernel types.
Identical ASCII/lowercase-hex value predicates share the standard-only
[`byte_text.h`](../contracts/byte_text.h); composition's plugin set fields and
UTF-8 sorting share [`value_primitives.h`](../contracts/composition/value_primitives.h).
Identifier/version grammars, authority-v2 canonical numbers and projection's
accumulating configuration policy remain distinct owner rules.
Graph/topology, reference-parameter and evidence owners hash their own exact
bytes directly through `echelon_forge/kernel/hash.h`; the former projection hash
forwarder is retired rather than retained as an internal convenience API.

## Domain and lifecycle boundary

Runtime owns the admitted five-scope layout (`application`, `backend`, `batch`,
`world`, `episode`), v1 ASCII/NFC admission, signed-int64/no-float configuration,
requested/resolved canonical bytes, service vocabulary and execution policy.
Decoded duplicate object names fail before DTO ingestion. The structural reader
has no knowledge of Runtime identifiers, backend authority or canonical profiles.

Replacement keeps Runtime's component/system contributions and registration
order, scope/reconfiguration/evidence policies, all service bindings and native
service types stable. Backend selection can change only at application/backend
scope; unaffected providers and contribution plugin identities stay immutable.
Both current and replacement barrier allowlists and provider restart policies
apply before kernel replacement, for both same-plan and replacement rebuilds.
Every affected provider in both snapshots must permit `rebuild_scope_generation`;
a candidate cannot relax a current provider's `process_restart` requirement.
Unaffected ancestors' restart policies do not reject a suffix rebuild.
The adapter retains only immutable domain snapshots and their service-type
policy evidence, not lifecycle records.

The kernel is the sole generation authority. Candidate callbacks observe the
current Runtime identity; after the kernel publishes a replacement, retired
callbacks observe the replacement identity and generation. During that call a
staged immutable Runtime snapshot is selected by the kernel's published scope
generation; no owner-maintained generation is advanced. Owner operations retain
shared lifetime and serialize domain queries/rebuild/stop, including callbacks.

For delayed owner lifecycle requests, `capture_scope(scope)` issues a
non-owning `ScopeExpectation` from the actual live kernel generation.
`validate_scope` checks it at the time of the query; guarded `rebuild_scope`
overloads validate and rebuild under the same owner operation lock. A foreign
owner or replaced scope is rejected before construction; a rejected or rolled
back rebuild preserves the expectation. Descendant expectations expire when
their ancestor is rebuilt; unaffected scopes and moved owner wrappers retain
their identity. Stop invalidates all expectations. This is an in-process
expectation, not a persisted identity or a reader lease. Only stable owner
operation boundaries issue or validate expectations. Reentrant rebuild callbacks
cannot capture one, and validation reports `lifecycle_operation_in_progress`
rather than shutting down the owner; stop callbacks report shutdown. Existing
identity and generation inspection retains its callback semantics. Existing
synchronous rebuild overloads retain their admitted barrier/restart policy.

## Native integration

[`runtime/providers`](../providers/README.md) binds concrete engine/model
implementations through `RuntimeFactory`, kernel `ProviderInstance` and kernel
`LifecycleEffect`. Both static `ef_core`/`ef_facade` and the separately compiled
shared `ef_facade_backend` link the adapter. Factories are not looked up per tick.
Concrete Flecs publication, ownership guards and executable graph admission stay
with their native owners.

Consumers receive kernel `BorrowedService<T>` values, not owning service leases.
Retain the borrow rather than its `try_get()` pointer across scope replacement or
stop; query `scope_key()` for its structural scope. Semantic `type_info` equality
is a same-process check, not a cross-build plugin ABI or module pin. Owners must
quiesce service users at an admitted barrier before lifecycle control changes;
serializing lifecycle operations does not make active service use concurrent-safe.
The private production rebuild gate retains its no-mid-step/raw-world/mutated-
truth restrictions; normal world replacement still recreates the owner.

Effects stage external state during construction, commit after all providers
exist, and implement idempotent `noexcept` rollback/dispose. Overlapping old/new
publication requires token-owned replacement handover. The kernel keeps the first
context failure and compensates transferred effects even if a factory ignores
an error. An irreversible publication is not admitted by adding a wrapper.

## Verification boundaries

The focused lifecycle executable covers domain admission and real kernel
transactions, factory metadata/full offer mutation, sticky first context errors,
rollback order, replacement identity publication, stale borrows, callback
reentrancy, moved-wrapper lifetime and concurrent control serialization. It is
not a substitute for the full engine/provider/facade/authority and fault suites.

The authority boundary checks its read-only source/link closure. Test-only
provider access uses target-private definitions on the static test route, not a
source property shared with the production backend. Review actual compile/link
commands and fresh production wheel/sdist-derived installed consumers alongside
regressions. Passing a focused executable alone does not establish complete
migration acceptance or later host-language/producer/retirement stages.
