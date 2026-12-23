# ADR: typed mechanism ports and recursive composition

Language:
- English canonical: `typed_mechanism_ports_adr.md`
- Chinese companion: [typed_mechanism_ports_adr.zh.md](typed_mechanism_ports_adr.zh.md)

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/typed_mechanism_ports_adr.md`
Owner: `architecture/mechanism-contracts`
Last verified: `2026-12-07` (bounded RFC #458 evidence update)

**Status:** proposed general qualification design; no broader production activation.
The bounded RFC #458 native reference exception is implemented separately from
qualification projections. Its `2026-12-07` `p3d` direct native/binding verification
and recorded formal cost evidence complete bounded P3-P6 engineering delivery.
Aggregate validation is **not all green**; inherited cross-owner guard debt and
the original partial summary remain explicit in the
[implementation record](../work/issues/rfc458_native_reference_implementation.md).
Broader production owner signoff and this proposed ADR's lifecycle remain separate.

## Decision

Use a separate mechanism-graph authoring layer that compiles into the existing
composition and stage contracts. Do not add a second runtime execution engine
or an untyped `execute(anything)` ABI. Primitive mechanism adapters declare
versioned input/output ports, units, reference frames, clock semantics,
visibility, required capabilities, state ownership and effect obligations.

The compiler validates a graph before provider or world publication. It emits a
canonical, qualification-only graph artifact that is then admitted through the
existing composition requested/resolved artifacts and native execution graph.
The native runtime remains the sole execution authority.

The lowering path has three explicit owners. The authoring node and edge IDs
are canonicalized by this frontend; the existing composition requested/resolved
artifacts carry the qualification identity; `StageNodeManifest` and native
system contributions decide the admitted shards, barriers and realized Flecs
systems. One authored node may lower to several native systems, and a composite
identity never grants execution rights by itself.

## Contract layers

1. **Port schema:** stable mechanism/port IDs, schema major/minor, physical
   units, coordinate frame, timestamp/freshness, truth-vs-belief visibility,
   optionality and explicit adapter policy.
2. **Execution contract:** state shards, read/write ownership, barriers, clock
   domain, latency and effect kind (pure transform, state update or world
   event).
3. **Graph identity:** canonical node/edge order, implementation references,
   parameters and admitted backend/clock policy. The identity is evidence for
   the existing composition owner; it is not a replacement hash authority.
4. **Failure boundary:** child failure reports committed effects and unknown
   state through the existing failure-domain taxonomy. A valid static graph
   does not imply successful dynamic execution or atomic rollback.

The minimum semantic table is: physical unit and frame are checked at the port
edge; per-second values are integrated by the owning stateful model while
per-tick values are explicitly marked; sampling/freshness is part of the port
contract; state writes become visible only at the owning publication/commit
barrier; a delayed edge names a positive delay window and its source node as
the state owner, whose declared state window covers that edge. These checks
do not prove numerical calibration or timestep invariance.

Numerical cadence and retained state are independent: a `per_second` sampler
or algebraic transform may declare `stateful=False`. Cadence alone no longer
requires a fictitious persistent-state declaration. Delayed feedback continues
to require a stateful source and sufficient explicit source-owned delay windows;
this is not automatic integration or a new scheduler. Existing serialized
graphs are not re-encoded. In particular the native reference v1 graph identities
retain their historical `stateful=True` workspace annotation and exact pins;
their `clock_policy.state_scope` / `persistent_state_shards` distinguish scratch
from the publisher's actual future-affecting state. A new authored stateless
variant has a different identity and does not acquire native admission through
the old v1 pin. General lifecycle/State-owner mapping remains a separate task.

## Compatibility and recursion

Connections require compatible schema versions, units, frames, freshness and
visibility. When an owner supplies a schema vocabulary, unknown port schemas
are rejected before publication. The vocabulary is an immutable, versioned
qualification artifact: each schema entry names its owner reference, and the
vocabulary digest participates in the graph identity. Explicit conversion or
estimation nodes are required when a connection would otherwise fabricate
information. Instantaneous same-window cycles are rejected; delayed/stateful
feedback must declare its positive edge delay and source-owned state boundary.
A composite preserves the maximum declared node/edge delay window and exports a typed
public port set and state/effect contract, so it can be validated as a node in
a parent graph.

The first proof should use two primitive adapters and one stateful adapter in a
qualification lane. It must include one compatible edge, one unit/frame or
schema mismatch, one forbidden cycle, one child fault, and one recursive
composite. Existing `builtin.default_compatibility` behavior and facade/Runtime producer
parity remain unchanged.

## Alternatives rejected

- Extending `Provider` handles alone does not express producer/consumer schema,
  units or information provenance.
- A second executable graph would create competing scheduling and failure
  authorities.
- Treating stage `after` declarations as realized Flecs phases would overclaim
  scheduler guarantees; compare against the existing realized topology
  evidence instead.

## Follow-up gates

Implementation issues may be opened only after this design is reviewed. Any
prototype must remain qualification-only, fail before publication on invalid
graphs, and reuse the existing composition identity, stage manifest and
failure-domain ownership.

## Option comparison and implementation checkpoint

| Option | Disposition in this proposed ADR |
| --- | --- |
| Extend native Provider/stage contracts directly | requires owner review for port/schema and shard admission |
| Non-executing typed frontend compiled to existing owners | proposed qualification route; does not realize a new scheduler |
| Independent execution graph/runtime | rejected because scheduling and world truth would have competing owners |

The prototype checks complete recursive input closure, capabilities, information
layers, clock compatibility and multiple producers. A qualification adapter now
consumes an owner-provided `StageNodeManifest` snapshot, requires one-to-one
node bindings and rejects adapter/diagnostic-only stages before checking the
explicit native-system mapping against exported realized order. The native
`WorldBatchRuntime` also exposes a read-only copy of the maintained manifest
registry for qualification diagnostics; it does not install or mutate scheduler
nodes. Immutable
parameters, backend reference and clock policy participate in graph/composite
identity. Strict stage admission additionally requires the owner contract fields
and rejects duplicate state-shard writers; the default qualification mode remains
compatible with the smaller evidence fixtures. A separate static projection
records each authored-node binding, the owner contract snapshot and stable graph,
registry and edge digests. It consumes the native snapshot object shape directly;
an optional realized-system name is only supplemental order evidence. The
projection is marked non-executable and rejects invalid, duplicate,
adapter-only and diagnostics-only bindings.
Multiple owner vocabularies may be combined into a versioned qualification
registry. Duplicate schema entries are accepted only when they name the same
owner; conflicting ownership fails closed. The registry is a composition seam
for explicit owner evidence, not the repository-wide canonical packet
vocabulary or an executable dispatcher.

## Ownership and retention audit (#292)

The Runtime admitted catalog lock owns descriptor admission: `descriptor_id`,
`owner_id`, category authorities, capabilities, implementation/version,
provenance and trust decision. Its `lock_id`, `lock_version`, contract/schema
versions, request/authority bindings, canonical bytes and `lock_sha256` remain
owned by the existing native composition contracts. The lock does not define
the Air pilot's port schema labels or their units, frames and sampling semantics.
Native `StageNodeManifest` owns stage packet names, shards and publication
policies; packet names alone do not define typed port compatibility. Neither
the vocabulary nor the qualification projection replaces either native owner.

| Qualification type and every field | Semantic owner and retention decision |
| --- | --- |
| `MechanismSchemaVocabulary.vocabulary_id`, `version` | Owner-supplied compiler namespace/revision; retain because these identify port evidence independently of catalog lock and implementation versions. |
| `MechanismSchemaVocabulary.entries` (`schema`, `owner_ref`) | Explicit owner declarations for port labels and implementation references; retain. `owner_ref` is not a Runtime admission or trust decision. `schema_names` is a derived membership view. |
| `MechanismSchemaVocabulary.identity_digest` | Derived frontend qualification evidence; retain its existing payload and bytes, without applying it to native canonicalization. |
| `MechanismSchemaVocabularyRegistry.registry_id`, `version`, `vocabularies` | Compiler input view selecting explicit owner vocabularies, **not a separately persisted artifact or catalog lock**. Retain source identities/revisions, sorted by vocabulary ID. `vocabulary_id` is a compiler interface alias for `registry_id`. |
| `MechanismSchemaVocabularyRegistry.entries`, `schema_names`, `identity_digest` | Derive the merged membership from source vocabularies, without a stored shadow entry tuple. Shared schema names require identical owners; conflicting owners fail at construction. Preserve the existing serialized `entries` view and digest for compatibility. |
| `NativeStageContractProjection.node_id`, `authored_node` | Frontend binding and typed authoring evidence: mechanism/version, ports, statefulness, clock/delay, implementation, capabilities, backend and clock policy. Retain separately from the native owner contract. Parameters remain bound by `graph_identity_digest`. |
| `NativeStageContractProjection.owner_contract` | Detached, frozen native snapshot; retain all selected manifest values verbatim. Never synthesize an owner manifest from authored ports. |
| `NativeStageContractProjection.stage_node_id`, `owner_module` | Derive from `owner_contract.node_id` and `.owner_module`; remove independent storage. Retain the serialized aliases to avoid changing existing qualification hashes. |
| `NativeStageContractProjection.identity_digest` | Derive from the existing serialized binding payload; remove independent storage so it cannot disagree with its frozen owner contract. |
| `StageManifestQualificationProjection.graph_identity_digest` | Retain the authored graph identity, including parameters, port semantics, vocabulary revisions and edges. It is distinct from the owner snapshot identity. |
| `StageManifestQualificationProjection.manifest_registry_digest` | Retain the existing digest of **bound** snapshots in graph-node order, including their versioned node IDs. This is not a hash of the entire runtime registry or a catalog lock. |
| `StageManifestQualificationProjection.node_contracts`, `edge_bindings` | Retain node-to-owner evidence and authored edges, including delayed edge windows/state owners. A native manifest does not own authored graph connectivity. |
| `StageManifestQualificationProjection.identity_digest` | Retain the existing combined qualification identity; no replacement for requested/resolved composition hashes. |
| `StageManifestQualificationProjection.qualification_only`, `executable` | Retain explicit `true`/`false` evidence markers; they grant no scheduler admission. |

The frozen owner contract retains `node_id`, `semantic_stage`, `owner_module`,
`input_packets`, `output_packets`, `read_state_shards`, `write_state_shards`,
`read_snapshot_policy`, `write_commit_policy`, `clock_domain`, `latency_policy`,
`sync_policy`, `allowed_same_window_edges`, `required_barriers`,
`event_families_emitted`, `diagnostic_trace_obligations`, `facade_visibility`
and `adapter_projection_allowed`. Optional legacy `native_system` remains
supplemental realized-order evidence; native manifests do not declare it.
Snapshot validation and hashing consume the same detached values. Strict
field/shape, publish-barrier and event checks remain necessary for caller-supplied
mapping fixtures: the Python binding does not expose the native validator.
Binding coverage, versioned node identity, writer conflicts and realized order
checks validate the authored selection, which the catalog lock does not cover.

Port freshness/visibility and authored numerical/publication clocks remain
distinct from manifest read/commit, latency and facade visibility policies.
None can be inferred from another or removed as a duplicate. The native
manifest has no separate version counter: its versioned `node_id` and complete
snapshot content must both remain in qualification digests. Callers reusing
qualification evidence can supply `expected_manifest_registry_digest` from
their expected snapshot; a different snapshot fails with
`mechanism.native_stage_manifest_stale`, including policy changes under an
unchanged node ID. Without an expected digest, projection qualifies only the
supplied snapshot and makes no claim that it is the current runtime registry.

Regression tests pin pre-change vocabulary, graph, node, manifest and projection
digests, plus the existing Air seeker fixture and recursive composite identity.
The native integration test binds an Air launch-to-observation graph to real
`fire_control_launch.v1` and `observation_export.v1` runtime snapshots. The
three seeker helper functions remain a bounded typed composition proof; the
native registry does not publish individual scheduler manifests for them.
No schema, implementation, manifest or canonicalization version is bumped.

This remains a static mechanism-graph contract pilot. Qualification/shadow
compilation and production admission are separate gates; an artifact emitted
through the existing manifest machinery is not automatically executable.

The bounded Air seeker proof uses the maintained native relative-angle-to-LOS,
LOS/range-to-world-position and stateful CV tracker implementations. It distinguishes
window publication from numerical rates per second. A fixed measurement schedule
and four timesteps reach the same four-second horizon within the documented
tolerance. A test-lane child exception after tracker mutation but before outer
packet publication projects an unknown outcome through #251; it proves no rollback.
The selected Air lane now enforces an explicit, versioned six-schema
qualification vocabulary while compiling; every entry names one of the three
maintained native implementations and the resulting vocabulary digest is
bound into the graph identity. This is a bounded owner mapping, not a
repository-wide packet vocabulary.
The snapshot publication seam is diagnostic only and does not install authored
graphs into native scheduling. Cross-domain schema selection and authored-graph
admission remain separate gates.

## Second-Domain Consumer Evaluation

This section retains the historical qualification checkpoint, not new reference-profile evidence.

The executable Ground evaluation is maintained in
`python/mechanisms/ground_effects.py` and
`tests/architecture/mechanisms/test_ground_effects_qualification.py`. It selects
the shared native **effects/damage to observation** boundary for a Ground
consumer. The native Ground fixture spawns `Ground_Platoon_MVP`, applies the
existing local effects diagnostic at body coordinates `(0.2, 0.1, 0.0)` metres,
and verifies reduced mission/survivability capability and a native
`EffectsEvent`/`DamageReport` pair with matching target and event ancestry.
The diagnostic call executes native code; the authored graph remains static.

### Measured owner and field mapping

The specified `ef_py` build exports three maintained manifests through
`WorldBatchRuntime.maintained_stage_node_manifests()`: `fire_control_launch.v1`,
`effects_damage.v1` and `observation_export.v1`. The Ground graph binds two of
these actual snapshots, with two nodes, one `DamageReport` edge and two
external inputs. It does not synthesize native contracts from Python ports.

| Consumer boundary | Native owner and measured contract | Typed authoring selection |
| --- | --- | --- |
| Ground effects resolution | `effects_damage.v1`, owned by `src/core/engine/simulation_kernel_damage_debug_api.cpp`; inputs `EffectsEvent`, `MunitionLifecyclePacket`; outputs include `DamageReport`; reads `engagement`, `physics`, `damage`; writes `damage` | External `event` (effect) and `munition` (truth) ports; `report` effect output. The shared native effects router handles the Ground target. |
| Damage observation | `observation_export.v1`, owned by `src/runtime/facade/runtime_facade.cpp`; inputs include `DamageReport`; outputs include `ObservationBatchPacket`; reads `engagement`, `damage`, `observation`; writes `observation` | `damage` effect input connected to `report`; `packet` agent-observation output. Other native packet inputs/outputs remain outside this bounded authored selection. |
| Publication policies | Effects: `committed`, `window_commit`, `event_driven_effects_resolution`, barrier `window_commit`. Observation: `committed`, `export_only`, `window_export`, barriers `window_commit`, `export` | Authored `window` clock denotes publication. Complete native policies, latency, synchronization, event families and trace obligations remain verbatim in the detached projection. |
| Compound packet semantics | Native packet owners retain field units, frames, target identity, damage deltas and event ancestry | Existing native packet names are vocabulary labels. Whole packets have no single unit/frame; this evaluation supplies no new field-level conversion, freshness guarantee or numerical calibration. |

The four Ground vocabulary entries retain the shared native owners' packet
names and source references. Merging them with the existing six Air perception
entries produces a ten-schema registry. Tests compile both domains together,
check identical registry/graph identities under reordered inputs, bind vocabulary
revision changes into graph identity, and reject conflicting ownership in either
direction before compilation. Native projection additionally checks the measured
owner modules and port-to-packet membership. Tests pin Ground graph/registry/
manifest/projection digests and reject changed native policy under the same node
ID using `expected_manifest_registry_digest`. Existing Air fixtures, native
elapsed-time/fault proof, vocabulary versions and pinned graph/composite hashes
remain unchanged; no existing schema or canonicalization version is bumped.

### Gaps and disposition

Native composition evidence confirms installed `GroundDamageStateUpdate` and
`GroundInfantryMovement` contributions. Their maintained sources are
`src/systems/domains/ground/damage_system_ground.h` and
`src/systems/domains/ground/movement_system.h`. The former updates `Health`,
`PlatformDamageState` and `GroundPlatformDamageState`; the latter owns
`Transform`/`Velocity` and reads `KeyEntity`, `MissionCommand` and
`GroundInfantryCapability`, plus environment queries. Movement does not consume
the damage capability, so registration order cannot justify a damage-to-movement
port edge. Neither dedicated Ground stage has a `StageNodeManifest` entry.
The inspected Naval motion, damage and logistics contributions also lack
dedicated entries. The successful Ground projection therefore covers the shared
effects/observation owners; it grants no qualification to those dedicated ticks.

The selected Ground bootstrap route is bounded and uncalibrated. A successful
hit/report does not establish Ground warhead mechanism-load admission, mobility
degradation or general damage realism. Projection does not establish complete
native packet closure, realized Flecs order for source-module bindings, clock
enforcement, rollback, or execution of the authored graph.
Raw diagnostic events/reports currently leave `producer_node_id` empty; the
facade packet export normalizer supplies `effects_damage.v1`. The Ground
diagnostic test verifies native types, target identity and event ancestry; it
does not demonstrate delivery of that diagnostic report through the facade or
an end-to-end executed authored edge.

**Disposition: broader production admission is not justified.** Retain the graph
frontend as a static qualification/authoring seam. The second-domain evaluation
demonstrates vocabulary composition and shared native contract projection;
dedicated stage manifests and owner-reviewed runtime graph lowering, scheduler,
clock/barrier and failure evidence remain prerequisites for broader admission.
Lifecycle stays `proposed`; projections remain `qualification_only=true` and
`executable=false`.

Historical qualification checkpoint notes (`docs/architecture/work/issues/rfc_qualified_composition_implementation.md`, retired to Git history in PRs `#355`–`#358`) remain recoverable via `git log`. Lifecycle remains proposed; this checkpoint does not establish owner approval or production admission.

## RFC #458: entity-scoped mechanism contracts and bounded native lowering

This follow-up to #229 uses the existing graph authoring/qualification frontend
and [Runtime Composition baseline](runtime_composition_baseline.md), with entity
bindings carried by the [platform blueprint ADR](platform_blueprint_assembly_adr.md).
It does not turn qualification projections into executable admission.

Distinguish immutable implementation configuration, entity properties, external
inputs, mutable state and outputs. Environmental samples are runtime inputs
owned by the environment service, with declared location, simulation time,
units/frame and freshness semantics where relevant. Identical queries may share
a sample; differing sampling contracts must not be silently coalesced.

State-write ownership is resolved over the actual state instance and scope, not
only a global shard name: independent entity instances may have independent
writers; a shared state instance needs an explicit owner or aggregation contract.
Composite boundaries preserve their typed ports and internal state/effect/clock
obligations. Delayed feedback and publication barriers retain the existing
semantics; advisory clock metadata is not proof of realized multirate execution.

Resolve bindings at construction and lower admitted contracts to existing
StageNodeManifest/system contribution and native state owners. Do not create a
second graph interpreter, untyped mechanism ABI, or parallel schema/identity
registry. Structural plan sharing must not erase parameter or state-instance
identity in the actual resolved evidence. A bounded native proof must compare
realized topology, timing, state publications and fault behavior against the
owner contract using generic non-combat fixtures. Until the required evidence
and owner admission exist for a selection, the frontend remains qualification-only.

### Closed reference package, not general authored-graph execution

The current bounded exception is the explicit `builtin.mechanism_reference.v1`
profile on `cpu_exact.reference`; `builtin.default_compatibility` remains frozen
at 94/37/3 component/resolved-system/kernel-system contributions, while reference
currently selects 101/43/3. Its exact generated closed plan reaches the same owner
admission, service builder, factory and native Flecs system authority. It does not
turn `qualification_only=true, executable=false` projections into dispatchers or
add a graph interpreter, scheduler, schema registry or implementation registry.

The [reference package and admission owner](../../../src/models/physics/reference_physics_admission.h)
pin the complete room, drag and recursive heated-room graph SHA-256 values,
including edges, ports, schemas, units/frames, freshness, state, clocks and defaults.
Regeneration or a matching implementation name alone grants no native execution
right. `ReferencePhysicsBody` has exactly one complete room/heated-room/drag
binding per entity. Structures may be shared; effective model parameters,
workspace, published state and binding identities remain entity-local.
Heated-room statically lowers its exact room child plus immutable heater source;
only `heater_source.power_w` is parent-overridable, child defaults stay hash-bound,
and there is one terminal publication, not a recursive runtime callback.

The existing [StageNodeManifest catalog](../../../src/runtime/contracts/stage_node_manifest_registry.h)
now exposes an owner-selected reference view, not a parallel registry. Its
no-argument/default maintained view keeps three entries; reference appends six
for nine. `WorldBatchRuntime` stores the admitted profile, so even zero-world
metadata uses the selected view without claiming a realized world. The existing
internal Python wrapper's closed-plan overload is a metadata inspection seam;
mechanism business execution remains through the maintained facade.

The bounded [reference qualification projector](../../../python/mechanisms/reference_physics.py)
reuses `project_stage_manifest_qualification`: it checks the exact closed graph,
native DTO owner/packet contracts and an explicitly supplied native-system
pipeline order. It remains `qualification_only=true, executable=false`, not an
arbitrary graph adapter or a new admission owner. Only `reference.publish.v1`
declares persistent thermal/motion/pose/velocity writes. The five non-publishers
describe scratch as typed packets/read snapshots, with whole-workspace reset at
`reference_step_reset`; no fictitious persistent scratch writer is introduced.
Heated-room qualification identifies the exact pinned room child after static
heater folding, not a seventh native system or an executed parent graph. The
`p3d` native/binding checks join owner snapshots and actual active pipeline order;
catalog or projection source presence alone is still not realized-order evidence.

Binding identity hashes supplied parameter bytes. The Python author uses its
sorted, compact UTF-8 JSON encoder; native parsing checks compact ordered-unique
objects and finite allowed model numbers, but does **not** certify the Python
encoder's exact lexical canonical form. `750`, `750.0` and `7.5e+02` can lower to
the same numeric value while retaining different parameter/binding digests.
Booleans are not numbers. This does not change the existing composition-v1
configuration contract or its integer-only canonicalization.

The existing closed room admission also accepts an **optional detached
compiled-definition artifact** on the same mechanism binding DTO. Only the
ordinary room definition is selected: the native owner independently checks its
exact key/version, kind, owner, media/format/profile, fixed complete graph pin,
and immutable bytes (including the same native graph-package verification) in
spawn preflight before minting the existing owner token. Omitted artifacts
retain the native embedded default; an explicitly supplied incompatible artifact
is rejected, not ignored. The existing binding identity already includes the
graph digest, so an exact product handoff conveys evidence without changing that
identity or native execution. The
[maintenance reader](../../../tools/maintenance/README.md#room-only-static-definition-identity-artifacts)
can pass its detached verified bytes to this DTO; receipt/source verification is
still a maintenance responsibility, not a runtime signature or a general
external artifact admission/distribution format. No other definition, profile,
execution method, or snapshot/fork/replacement support is added.

The [native systems](../../../src/systems/physics/reference_physics_systems.cpp)
realize six serial phase nodes after `PostUpdate`: sample environment, thermal
flow, thermal integration, motion force, motion integration and publish.
`IEnvironmentModel::get_atmosphere_at` supplies fresh per-step temperature/wind
at entity local-ENU placement in that package sampling phase, not a global
pre-update snapshot or cached configuration. The epoch is
`reference_package_step_start_after_post_update`. Thermal integration is explicit
Euler in seconds; drag uses explicit velocity update and semi-implicit position
update. Both validate finite positive `dt` and bounded stability coefficients
(`dt*conductance/capacity <= 1`, `dt*drag/mass <= 1`); these are not calibration,
multirate or timestep-invariance claims.

Every reference candidate validates before any reference scalar/vector commit.
The publication transaction covers this package only, not default-world rollback.
`FailureState` catches child/query faults within Flecs callbacks; after `progress`
the kernel raises into the existing batch fault fence, and reset owns clearing it.
No raw binding executes these stages. Manual exact trace/direct execution/clock
restore and native snapshot/fork remain outside reference admission and fail closed;
model/state hot replacement is also outside admission.

The `2026-12-07` `p3d` build verified immutable code revision
`4401e4941f99b762629b4968d821cc20b9327d80`, source tree
`99d640f3b019408c2a79597aad40a44713459e3f`. RFC #458 direct native/Python,
realized-order, publication/time/fault, deterministic and bounded default-path
regressions passed. They provide fresh evidence for bounded P3-P6 engineering
delivery: two distinct thermal/drag models, independent parameter/state bindings,
the exact recursive heated-room child and observable fresh environment inputs.
No interchangeable second solver behind identical ports is added as a gate.
Formal shared-process and fresh-process construction/step/memory/throughput runs
completed successfully, and strict cost-summary checks completed with zero errors.
The exact evidence remains in the
[evidence ledger](../work/issues/rfc458_native_reference_implementation.md#verification-and-cost-evidence-ledger).
These same-build overhead baselines imply neither algorithm speedup nor an
arbitrary performance threshold.

Bounded P3-P6 engineering delivery is complete; aggregate validation is **not all
green**. Isolated pre-implementation and frozen-source runs reproduced the same
binding-quarantine failures with byte-identical relevant files, establishing
inherited cross-owner contract/guard debt. Guard rules, allowlists and expected
counts were not weakened. The original `p3d` summary also remains partial because
its header selector includes an obsolete nonexistent input, not a native build
failure; follow-up proof and exact dispositions stay in the ledger. Broader
production owner admission and the ADR's `proposed` lifecycle are separate.
Default parity uses frozen identities/registration, same-build entry-point
comparison and maintained regressions, not an old-binary differential. No
cross-platform replay, third-party replacement or broad calibration is claimed.
Documentation-only edits after the frozen code revision are not a rebuilt native
artifact. Earlier Air/Ground measurements, failed/interrupted HEI attempts and
the failed cost smoke retain their historical scope; they are not the new `p3d`
results. Engineering status derives from the recorded evidence, not issue closure.
