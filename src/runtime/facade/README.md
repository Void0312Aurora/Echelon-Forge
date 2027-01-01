# `src/runtime/facade` Boundaries

`runtime/facade` is a maintained C++ application-layer API. It targets training environments, Python bindings, and future frontend mainlines, providing typed request/result instead of exposing the full details of the underlying world owner.

The facade should describe the platform as multi-domain/common-first rather
than air-only. It can expose maintained request/result methods for common setup,
air execution, naval tasking/engagement evidence, and ground-aware typed setup
evidence. It must not imply that ground movement, sensing, fires, damage, or a
full ground runtime are available.

## Allowed

- `RuntimeFacade`.
- Facade request/result/capability types.
- Bulk reset, setup, step, command, tasking, and observation operations.
- Tasking packet and engagement-event exports that carry common, air, and naval evidence contracts.
- Typed platform setup/capability evidence for early ground-aware admission.
- Dedicated diagnostics-trace query/export operations.
- Controlled wrapping of `WorldBatchRuntime`.
- Public header only exposes facade/contracts types; the underlying `WorldBatchRuntime` owner should remain in the implementation.

## Prohibited

- Implementing ECS systems or physics models.
- Inlining Python binding logic.
- Blindly copying all low-level APIs of `WorldBatchRuntime` into the facade API.
- Adding new mainline entry points without designed request/result.
- Directly including `core/engine/*` in `*_types.h` or facade public headers.
- Advertising held ground-domain runtime behavior through facade naming or capability flags.

## Production shared boundary

The production extension consumes the private `ef_facade_backend` image through
`RuntimeFacade` and its existing owned `RuntimeFacadeNativeBranch` interface.
The shared [export declaration](<runtime_facade_export.h>) applies to their
out-of-line methods and `RuntimeNativeSnapshotFacts::well_formed`; it is a
same-build boundary, not an installed SDK or cross-release ABI. Snapshot/branch
implementation and the broadphase provider registration stay backend-owned.
Production bindings omit the raw engine registration at compile time while
retaining the shared DTO registration order. Diagnostics keep their explicit
raw-engine binding path.

Installed Windows wheels place the backend DLL beside `ef_py`; ELF wheels keep
the backend in `lib/` and resolve it through the extension's `$ORIGIN/lib` RPATH.
Direct `import ef_py` must work outside the source tree without bootstrap calls,
build-directory environment variables, or caller-added DLL search paths.

## Owner-issued observation publication

Pristine CPU setup can select `admit_unit_catalog(UnitCatalogRequest)` through
the existing backend content operation. See [the catalog contract](../../../docs/systems/content/unit_catalog_admission.md)
for exact members, typed reference closure, all-World prepare-before-publication,
retained growth, legacy loading and bounded process-local selected-catalog branches. This is
not a general resource service or content-permission grant.

`resolve_default_loadout_station(world_index, platform, store)` reads the selected
World's actual factory definition and returns the lowest matching authored
station, including stores inside an ordered multi-store list. It uses the same
normalized definition as spawn, for retained selected catalogs and legacy
loading alike; it never reopens a JSON locator. Unknown/empty names, absent
stores, invalid Worlds, failed/stopped owners and unsupported backends fail
explicitly. This caller-serialized, read-only result is a detached configuration
fact, not live inventory, weapon availability, currentness or action authority.
The ordinary execution/release gates remain responsible for each actual shot.

`maintained_stage_node_manifests()` returns detached copies from the selected
backend (three default or nine reference entries) only for a healthy batch
with certified, realized World evidence. Otherwise it returns an empty list.
These contracts are neither execution receipts nor grants. Before injecting
inputs, `run_window` selects P7, P9 and P10 from that backend's immutable
catalog. Each must match its frozen v1 contract and have exclusive publication
of its shards. The seed constrains compatibility; it never supplies a missing
backend writer. The six native reference stages do not run a second time in
the facade. Explicit observation publication and exact fidelity admission
also check the same P10 producer.

`publish_observation_packet(ObservationBatchRequest)` selects the existing
`observation_export.v1` final export owner, not a physics writer. It returns an
immutable `RuntimeObservationPublication`, with the ordered-ref/output-selection
configuration digest, independently issued binding generation, monotonic
publication index, actual native source step and actual simulation timestamp.
The implementation is `runtime.facade.observation_export.v1`; admitted native
composition remains the implementation's source/execution authority. A name or
digest never grants read, decision or commit rights.

This explicit path supports one World with unique live kinematic entities and
at least one selected output. It reuses the complete existing native snapshot
expectation/validation owner before and after reading, including exact settings,
clock/RNG and admitted resource closure. It deliberately pays that codec's cost;
it is not a fast-path or performance claim. Unsupported reference physics,
legacy mutable catalogs, alternate rasters/overlays or unreflected component populations
remain unsupported here. Existing detached `export_observation_packet` exports
remain unchanged and do not gain publication/freshness semantics.

All fallible preparation precedes the sole publication update. A preparation
failure publishes nothing and retains the previous owner slot; if the native
source itself changed or failed, that previous receipt is nevertheless stale.
There is no native mutation to roll back and no partial/unknown native commit
claim. Repeated exports at one timestamp advance publication, not physical time.
Only the latest successful publication in the selected binding is current;
configuration/World changes create a fresh binding, even if an old selection is
later selected again. Native mutation/step, reset/restore, failure and shutdown
are independently checked at `observation_publication_is_current`. Another
World's reset does not retire this source. Moving a facade retains ownership;
destroying it retires all receipts without retaining its native state.

Operations are in-process and caller-serialized, not concurrent leases or
durable snapshots. The packet returned to Python is a detached deep value copy;
editing it does not edit the immutable publication or native truth. Packet
provenance names the binding/publication and native source step separately.
This owner-specific adoption does not select a general Dynamics executor,
change the frozen stage manifest/graph, confer truth to diagnostics, or complete
damage contribution/final-publisher, State permissions or Agency closure work.
The existing Experiment `RuntimeFacadeAgentObservationProvider` can explicitly
select this route with `publication_request_factory`; it checks the issued
publication before numeric projection and never silently falls back to detached
export. Existing default and branch readers keep their separate contracts.

## Native public owner identity (P4)

The separate `read_wind_field(world_index, altitude_m)` operation returns an
owner-issued reading of the existing analytic wind-to vector consumed by Air,
not an admitted Policy observation. `bind_wind_field_writer(id, expected)` grants
only trusted native whole-wind setup; `commit_wind_field(parameters, writer)`
returns admitted, stale-source or invalid-parameters outcomes. Terrain authority
is independent. Unsupported backends fail rather than constructing receipts.
See [the owner contract](../../models/environment/README.md#independent-analytic-wind-field)
for units, normalization, currentness, reset/restore and continuation limits.

The actual maintained C++ CPU facade and native branch publish the existing v1
public value shapes (Python bindings expose read-only value copies).
`RuntimeFacade::runtime_incarnation_ref()` identifies an actual published
facade; `runtime_world_ref(index)` and `runtime_world_ref_is_current(expected)`
capture/check a selected live world. A native branch has one local slot 0 and
its own published incarnation; it provides the equivalent world operations.
A single native owner implementation image has one stable process-local host
and boot identity and a monotonic non-reused generation allocator shared by
facade incarnation creation and native kernel lifetimes. The static native
and production shared backend are separate maintained embedding routes; mixed
images in one address space, process-fork inheritance and any cross-process
identity service are outside the supported host contract. The host IDs are not
derived from a plan, content digest, address, or seed, and are not authentication.

World generation is the numeric value in the *same* actual kernel lifetime token
that W2 readout and W5 snapshot expectations already use. Reset, destructive
restore, destruction and shrink/regrow invalidate old world values; a sibling
not reset or removed keeps its own generation. Moving a facade/branch retains
its owner; a newly created branch/checkpoint has a different incarnation even
when its copied contents compare equal. Failed batches, stopped owners and
nonmatching scopes are refused. Identity currentness alone does not establish
snapshot freshness or transfer admission.

Only the actual W2 admitted ordinary room is supported for public entity
references in this step. `runtime_entity_ref(readout)` requires the existing
owner-checked **current** publication; its native entity ID is the full
generation-bearing Flecs allocation handle and its positive entity generation
is the existing stable native spawn serial within the enclosing world lifetime.
The same serial is captured internally by the W2 readout, distinguishing even
reused native handles under the current owner. Legacy bare `WorldEntityRef`
remains a local selector, not authority. `runtime_entity_ref_is_current(expected)`
verifies the actual live admitted room and the exact enclosing world and spawn
serial. An unchanged room identity is not proof that old temperature values
remain current; consumers must validate the W2 readout separately. No generic
entity lookup, private provider access, state transfer, authorization, model
execution or mutation is granted by a detached value or successful check.

**P4 validity scope.** Only these actual-owner operations are admitted:
in-process, caller-serialized issuance and currentness queries returning
values, not general access through public refs. The facade checks the live
backend, enclosing world generations and actual admitted source/retirement;
the kernel world-generation and room-publication queries already acquire the
composition operation lock internally. Consumers use the actual owner to
validate the applicable publication at the operation boundary, including the
existing synchronous source checks for the selected Agency consumer. An
identity check is not a snapshot-freshness check. No naked ref, detached
artifact, or successful comparison keeps the authority or storage alive,
dereferences a world, or grants permission for a later operation.

This is the P4 operation-scoped validity contract, not a public active lease,
concurrent read guarantee or shared transaction. The existing native
`WorldLease` / `ConstWorldLease` discipline still applies to raw world access;
the owner must validate any required active lease before admitting retained
or concurrent reference access to runtime truth. Public DTO-based access of
that kind is not admitted here (with or without a detached proof). Returning
a value under the current owner operation requires no caller-held world
lease; the absent-lease case does not authorize raw access. These v1 values
are never raw memory wire/storage encodings; the sole detached artifact
projection remains the passive maintainer adapter.

One actual selected ordinary-room episode is supported at the existing
single-world facade step boundary. `runtime_episode_ref(readout)` selects
one live admitted room and issues the existing public episode value; it does
not advance the world. The selected episode's ID and generation come from
its actual enclosing reset/world lifetime, not a seed, digest or caller
constructor. Reissuing the same selected room is stable. Reassigning to a
different room or crossing an unsupported batch size within that world epoch
is refused (even after shrinking back); reset/recreation permits a new
selection. This is a selected native episode, not a parallel episode
controller or the generic experiment/session adapter.

Existing `step_batch()` is the sole execution boundary. Before advance the
owner retires the prior completion and, for a qualifying selected source,
reserves a non-reused positive episode-local **internal attempt sequence**.
The sequence is not the publication index; a reserved sequence does not issue
a public request and need not yield a completion. The request and its one
authoritative terminal-result identity are admitted together only after
successful native advance and an actual new publication of the same selected
room (exact next publication index, same owner/serial, W2 currentness).
The request's sequence is taken from that attempt, not reconstructed from
the result publication.

`runtime_request_ref(readout)` and `runtime_result_ref(readout)` return the
latest completed request/result for that exact current publication, and
reject initial, unselected, stale, foreign, or not-completed input.
`runtime_episode_ref_is_current`, `runtime_request_ref_is_current` and
`runtime_result_ref_is_current` consult the actual owner selection and current
publication; failed-closed owners reject all. The existing native exception
remains authoritative for failed steps. Failed or otherwise unqualified
attempts have no publicly admitted request or result; unsuccessful provenance
capture also must not turn a successful legacy step into a failure. Read-only
Python value copies expose all nested identities. Legacy unselected
step/readout behavior is unchanged.

The original one-terminal-identity obligation for every publicly admitted
request is unchanged. This selected owner supports completed successful
public receipts only; it does not admit pending requests or a general failed
terminal-result owner. Any future owner admitting requests before completion
must account for failed terminal ownership and currentness/retirement under
that obligation, not reuse this successful-completion qualification. Arbitrary
episodes, host-control commands, unsuccessful/async/streaming/historical
results and general execution admission remain
unsupported. A public shape alone does not prove currentness, authority,
publication, transfer or a release ABI.

## Owner-scoped State source readouts

The ordinary-room temperature and effective terrain elevation readouts share
the internal `StateSourceReference` fact vocabulary: semantic kind/label,
logical revision, representation label/revision and weak actual-owner scope.
It is not another public identity family or a persistent representation codec.
Bindings issue read-only copies without constructors. Only the corresponding
live facade method checks currentness; matching detached facts is not access
to state or proof of present validity.

`read_terrain_elevation(world_index, x_m, y_m)` captures the existing scalar
effective elevation under the native composition operation lock. It rejects
nonfinite coordinates, missing/unimplemented providers, failed/stopped owners
and unfinished native pipelines. Reset, destructive restore, recreation and
shrink/regrow retire the enclosing World scope. Independent worlds and native
owners can use the same local semantic label without sharing an instance.
Historical values remain readable after retirement. Existing off-raster
analytic fallback semantics are retained: this is not a measured paired terrain
sample or a declaration of datum, coverage, coherent surface or move permission.

`read_terrain_elevation_region(world_index, bounds)` returns measured cell extrema
for a half-open `TerrainCellBounds` rectangle in column/row order. Analytic
fallback, invalid coverage and unsupported backends do not yield a region.
`refine_terrain_elevation_region` requires a strict subset of the same current
source. `terrain_elevation_region_is_current` checks World, provider, revisions,
geometry and extrema. `correspond_terrain_elevation_region` can issue a fresh
receipt across an exact storage permutation, never across republication, reset
or another World. Extrema cannot stand in for a point precondition, reconstruct
a surface or confer decision rights.

`set_terrain_raster_layout` selects only an exact supported storage permutation
of an already admitted metric raster, not a new source or numerical resolution.
The Environment owner publishes it after preparing all arrays and advances the
representation revision without changing logical elevation. Returning to the
previous layout does not make an old readout current. Unsupported backends or
analytic-only sources return false. This readout admits neither rich Environment
queries nor transfer authority. The separate native snapshot/branch owner supports
the exact selected Eastern terrain/settings pair with private receiver preparation
and independent re-export verification. An already loaded, pinned Eastern
metadata layer follows complete history only. It invalidates previous snapshot
expectations and observation publications, not an otherwise current elevation
readout. Other overlays and alternate rasters still fail.
Caller-serialized
operation scope, not a retained lease or transactional read/write API, applies.

### Native ChildOf root partition (C++ only)

`read_child_of_partition(WorldEntityRef)` selects an existing top-level,
stable-serial-bearing SimObject and returns an immutable sorted child/parent
index with `StateKind::Relation` source facts. The selection is owner-local,
not a grant, generic pair reader, hierarchy editor or portable entity identity.
`parent_of(id)` distinguishes an absent member from the root's zero parent.

Every read and `child_of_partition_is_current` check inspects actual native
storage under the composition operation lock before reusing a cached index.
The compatibility writer can change hierarchy without a facade callback, so
cache counters alone are insufficient. Membership/parent/serial changes retire
an observed index; independent roots/Worlds and component-only changes do not.
The revision is an **observed index publication**, not a causal mutation journal:
unobserved remove/re-add ABA with the same exact values is not detected. A check
that observes an invalid selected partition evicts its cache, without publishing
a replacement. Held indexes remain readable history. Reset, destructive restore,
owner destruction and recreation retire their actual World scope. The derived
cache is not serialized and does not alter existing native ChildOf transfer bytes.

Missing/non-root/unstamped selections, selected invalid serials, in-flight native
pipelines and failed batches fail through the existing owner fences. This first
adopter is C++-only; no Python constructor or raw-world API is added. Operations
remain caller-serialized and do not implement generic partition permissions,
conflicting writes/commit, multi-parent relations or recursive World operators.

## Native snapshot expectations (#545 W1/W5)

The maintained native C++/Python CPU facade and its native branches expose an optional
owner-checked path for **existing** branch creation. Read
`native_snapshot_expectation(world_index)` (or
`RuntimeFacadeNativeBranch::snapshot_expectation()`) and pass that expectation
back to `fork_native_branch_if_current`. The expectation is an immutable,
ephemeral precondition, not a restorable payload, persistent handle, new
transfer capability, or cross-owner identity. Its detached `facts()` keep
the existing world/RNG digest and step/event-cursor semantics and can still
compare equal across owners. The expectation additionally binds the native
clock, scenario settings, event history and admitted composition identity
to the live kernel incarnation; it never retains the kernel.

- Construction establishes the incarnation via the constructor's reset. Native
  reset (including batch, isolated-world, batch setup and world layout reset),
  destructive world restore, shutdown and world destruction retire prior
  expectations. An identical seed or byte-identical restored world is not an
  exception; shrink/regrow cannot revive an old expectation. Surviving sibling
  worlds and independent branches retain their own owners.
- A rejected read-only request or invalid restore preflight does not retire an
  otherwise unchanged owner. Once destructive world restore starts, even a
  failed or rolled-back transfer retires the old incarnation. Other mutations
  are checked against the actual transferable state; a state-identical mutation
  is not itself a new epoch. Legacy facade logical step/event-cursor semantics
  remain unchanged (the actual native clock is checked separately).
- A consumer that needs only live source currentness can use
  `validate_native_snapshot_expectation(world_index, expected)` (branch:
  `validate_snapshot_expectation(expected)`). The real owner uses the same
  check as the guarded fork and returns `Current`, `RetiredExpectation`,
  `WrongOwner`, `StaleState`, `SourceRejected` or `InvalidRequest`. It
  neither creates a branch nor grants an ongoing lease, transfer right or
  authorization to a different owner. The Python facade and native branch
  expose these read-only expectation/currentness methods as well. The Python
  expectation has no caller construction or persistence surface; its
  detached `facts` property returns a copy.
- A checked fork returns `Forked` with an independent child, or no child with
  a specific status and diagnostic: `RetiredExpectation`, `WrongOwner`,
  `StaleState`, `SourceRejected`, `InvalidRequest`, or `CloneFailed`.
  Capture can throw for an unadmitted or unavailable source. Batch failure
  fencing and the existing unsupported world-profile check take precedence;
  wrong/retired owner checks run before full serialization, and matching
  owners must also pass the actual settings codec admission. A legitimate
  expectation can be reused only while its supported state and owner
  incarnation remain current. Python exposes the same guarded operation,
  returning the native result's read-only status/diagnostic and a one-time
  `take_branch()` for the independently owned child; a refusal or already
   consumed result has no child.
- Native branch `read_observation_packet(refs)` returns both agent observations
  and instrument states in the requested order through the same logical-handle
  remap. It uses the existing instrument read/default contract, not a new sensor
  or permission surface. Legacy mutable definition loads still fail snapshot
  admission. The default profile can use an explicitly retained selected catalog.
- The exact native capture and compare-to-clone operation share the kernel's
  existing recursive composition lifecycle lock. Facade/branch calls must
  still be externally serialized and must not re-enter an active operation
  from a callback; this is **not** a general thread-safe facade or transaction
  API. The old immediate fork/checkpoint remains
  compatible and uses the same serialized native transfer boundary.
- A clone/checkpoint is not published solely on successful restore return
  values. Its private restored child must re-export the same canonical
  logical world, RNG, clock and scenario-settings payloads through the
  existing codecs, with the same admitted executable graph, domain mask
  and phase policy. Scope-local incarnations, generation counters and
  Flecs ids remain independent; this does not transfer arbitrary provider
  state or manifest metadata. A mismatch rejects the child, leaving the
  source owner intact. The additional export is part of this verification;
  no new cost qualification is claimed.
- Forks and checkpoints compose original caller handles using the two verified
  [World capture indexes](../../core/engine/README.md#local-entity-identity-during-native-cloning),
  not raw local names or root lookups. This covers repeated `ChildOf` names,
  unique nested children and the existing component reference remapping.
  A source partition readout or writer never becomes a child capability.
- The child uses the source's actual built-in execution profile, even for an
  empty `MechanismReferenceV1` world. For room, heated room and linear drag,
  [the engine](../../core/engine/README.md#reference-physics-publication) restores
  committed feedback and clock history after re-admitting each binding. An
  empty pilot-action list advances the branch. A pilot command targeting a
  reference body fails preflight without consuming horizon or adding a writer.
  A readout, grant or stale expectation does not follow the copied body.
  Open/failed windows, reference + selected unit catalog, arbitrary model
  graphs and non-reproducible settings remain outside this transfer contract.

`ef_composition_evidence_test` exercises `NativeSnapshotExpectation` and
`reference_physics_facade`; `ef_test` exercises the admitted model and clock
round trip in `reference_physics_admission`.

Source verification includes the [complete SimObject population](../../core/engine/README.md#local-entity-identity-during-native-cloning).
A hidden `SimObject` invalidates capture even if every visible row matches a
previous observation. The guarded check and fork return `SourceRejected`,
not a current expectation or a branch containing only the visible subset.

Transfer admission checks the selected World's installed scheduler and its own
published provider references, not just the declared registration graph. An
open exact-stage frame or deferred command buffer rejects capture without
flushing it. Guarded fork reports `SourceRejected`; the existing immediate fork
returns no branch. See [state ownership and remaining limits](../../../docs/architecture/reference/world_state_ownership.md).

## Whole-batch native checkpoints

`capture_world_batch(expected, refs)` captures the complete certified default CPU
batch. Supply one current expectation per World in index order. The ordered,
nonempty selection must contain distinct `(world_index, entity_id)` pairs. It
may interleave Worlds and need not name every World: it chooses the returned
mapping, not which history is saved. Capture reserves the Worlds in index order
and checks each source again. Hosts must still serialize operations.

`RuntimeFacade.restore_world_batch(checkpoint)` reconstructs a private batch.
Each receiver validates its logical state, clocks, RNG, events, settings,
resources and execution selection before any facade or receiver-local refs are
returned. Refs preserve the selected order. Later growth uses the admitted
shared catalog; mutable state is per World. The Python checkpoint's `world_count`
reports the cohort size. `same_state_as` compares every history and the ordered
slots. Single-World calls still reject larger cohorts rather than returning the
first World. No cross-backend, reset-recipe or trainer transfer is implied.

## Single-World facade checkpoint

`capture_single_world(expected, entity_ids)` requires a current native
expectation for the sole World and a nonempty ordered selection of distinct,
transferable entity ids. It supports the certified default CPU composition
with all domains and semantic causal phases, using built-in definitions or
an admitted retained unit catalog. Legacy mutable definition loads are not
transferable. The opaque `RuntimeNativeWorldCheckpoint` is reusable within the
process after source retirement. It is not a serialized save or a live lease.

Recording a new event can invalidate an expectation without advancing a step.
The detached `event_cursor` still follows the step. A guarded fork and a
single-World checkpoint instead include the [recorder history](../../core/engine/native_engagement_history.cpp).
`same_state_as` distinguishes histories at the same step. Export packets from
the receiver with its own ids, not the retired source's ids.

`RuntimeFacade.restore_single_world(checkpoint)` creates a fresh facade and
returns it with the receiver-local ids in the requested order. Unlike an
action-only branch, this receiver also accepts ordinary batch commands. The
shared native codec restores and re-exports the logical World, RNG, clock,
scenario settings and supported resources against the admitted executable
graph. `same_state_as` compares this history, step, plan, catalog identity and
ordered logical selection, not local ownership or currentness. Old references,
writers, grants and Python owners do not follow the selection. Hosts serialize
access and bind new local owners before use.

## Exact metric Field setup

`admit_terrain_resource(request, expected)` is a synchronous selected-resource
setup operation, not a generic descriptor importer. The existing CPU Environment
owner admits only `eastern_plain.metric_terrain` version `1` with its exact raw
descriptor pin, complete fixed file closure, `local_enu_m` frame, original
unspecified source datum, metre unit and fixed tile coverage. A relocated root
is only a locator. Other backends return `UnsupportedBackend` rather than
accepting setup they do not implement.

The owner-issued elevation `expected` readout is checked under the same kernel
operation lock as candidate reads and publication. It scopes the target World,
provider and logical/representation revisions; stale or foreign readouts do not
publish. Unsupported selections and rejected bytes preserve active data and
source facts. Successful replacement is a new logical publication. Subsequent
row/column layout conversion retains logical identity and changes only storage
representation. No concurrent caller-held lease or cross-owner transaction is
introduced.

The optional `field_overlay_pin` selects only the exact frozen Eastern metadata
companion. Absence selects raster alone, never directory discovery. The provider
checks and decodes both against one private raster before publishing. This
operation does not admit arbitrary overlays or populations, Ground
runtime behavior, datum conversion, AMR or arbitrary raster reconstruction.
Complete native history is separate from setup. See the
[Environment owner boundary](../../models/environment/README.md#admission-and-evidence-boundary)
for its exact admission and consumer evidence.

The existing synchronous CPU setup call now explicitly selects the native
kernel's internal scoped terrain writer and uses its sole final publication
path. It does not interpret the readout as a write grant. An already selected
writer for the same current Field causes `ResourceRejected` rather than a second
overlapping writer. Direct internal native setup consumers can bind/commit that
writer through `WorldBatchRuntime`; there is no new retained-writer facade or
Python/public ABI. See [native setup ownership](../../core/engine/README.md#scoped-terrain-setup-publication).

Destructive `apply_world_layout` (one World) and `apply_world_setup` or
`apply_world_setup_batch` (all Worlds) select analytic terrain, including
when the profile is omitted. They replace the old metric raster, companion
and region index with the original procedural surface before spawning.
A plain `reset_batch` starts another episode with the selection intact.
Rejected preflight leaves the prior selection current. Execution faults still
fence the batch; setup does not promise rollback after mutation.

## Generated detail layout

Generated facade X-macro lists under `detail/` are grouped into `batch`,
`runtime`, and `window`. Keep new lists in the matching facade directory and
update the corresponding declarative source in
`tools/maintenance/dto_schema/schemas/<domain>/`; the schema and output domains
need not have the same name. Do not add flat `.inc` files directly to `detail/`.

## Escape Hatch Retirement

`RuntimeFacade` no longer exposes a raw `WorldBatchRuntime` escape hatch. Maintained frontends must use facade-level request/result APIs, and low-level diagnostics or capability verification should instantiate `WorldBatchRuntime` directly in a diagnostics/test scope instead of drilling through the facade.

Mainline frontends must not cache raw `WorldBatchRuntime`, re-expose a compatibility runtime from an adapter, or branch based on raw runtime availability. When a long-term capability is needed, add a designed facade request/result method and bind that facade method at the Python layer.

Keep raw diagnostics/test access in one explicit adapter; do not reintroduce `RuntimeFacade.runtime_compatibility_quarantine()`.

When adding long-term APIs, priority should be given to supplementing facade request/result types, and binding the facade at the Python layer, rather than directly exposing new low-level runtime methods.

## Diagnostics Surface

`DiagnosticsTrace` is a maintained facade surface in its own right. It may
share kernel evidence with engagement export, but the facade must expose a
dedicated diagnostics query path instead of requiring consumers to piggyback on
`export_engagement_event_packet()` just to read traces.

Engagement export is also the maintained facade path for N4 pre-fire/contact
and bounded engagement-evidence DTOs such as track packets, launch
requests/events, effects, damage, and diagnostics traces. Keep those as
exported evidence surfaces; do not move engagement ownership into the facade.

## Split Threshold

Use this counting rule for `RuntimeFacade` governance:

- Count maintained public request/result methods only.
- Exclude constructors and simple accessors.
- When the maintained count approaches roughly 40 methods, plan the next split
  around Session, Setup, Execution, Observation, Diagnostics, Engagement, and
  Capability groups before expanding the mainline surface further.
