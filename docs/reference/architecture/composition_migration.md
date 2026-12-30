# Composition Implementation Reference

Language: English canonical | [简体中文](composition_migration.zh.md)

Document kind: `reference`
Lifecycle: `maintained`
Canonical: `docs/reference/architecture/composition_migration.md`
Owner: `architecture/composition`

## Purpose and authority

Locate the maintained composition implementation and its owner boundaries. This
reference is not a second specification or acceptance gate. The
[Runtime Composition Baseline](../../architecture/standards/runtime_composition_baseline.md)
and the accepted decisions in [#558](https://github.com/Void0312Aurora/Echelon-Forge/issues/558)
remain authoritative for their respective scopes; current code and execution evidence
describe actual implementation. Use the [authority rule](../../README.md#authority-rule)
when they disagree.

## Implementation and verification owners

| Responsibility | Maintained implementation or entry point |
| --- | --- |
| Shared structural mechanics and identity | [Python composition](../../../python/composition/README.md) and the [native kernel](../../../native/kernel/README.md) |
| Runtime semantic ownership, authoring and producer | [Runtime composition owner](../../../python/simulation/composition/README.md), [Runtime value contracts](../../../python/runtime_contracts/README.md), [producer](../../../python/simulation/composition/producer.py) and [artifact graph CLI](../../../tools/maintenance/runtime_composition_artifacts.py) |
| Normal consumer ownership | [Experiment](../../../python/experiment/) (including its [InputLock owner](../../../python/experiment/resolved_input_lock.py)), [Scenario compiler](../../../python/scenario/compiler/) and [Scenario runtime](../../../python/scenario/runtime/) |
| Verification of production admission (tests, not authority owners) | [Production Authority test](../../../src/tests/test_runtime_authority_production.cpp), [Authority contract test](../../../src/tests/test_runtime_authority_contract.cpp) and [independent JS oracle](../../../tests/composition/authority_oracle.test.mjs) |
| General developer navigation and verification | [Code Navigation](code_navigation.md) and [Testing & CI](../../guides/engineering/testing_and_ci.md) |

Preserve the documented distinction between shared generic mechanics, owner
admission and independent verification; reuse does not confer production authority.
The maintained UAA family/consumer and seven-question disposition is recorded in
the [resource-family ledger](../../architecture/reference/uaa_resource_family_ledger.md)
([中文](../../architecture/reference/uaa_resource_family_ledger.zh.md)).
Named persisted identities retain their separate contracts; do not silently reseal
artifacts. Retain real owner-specific semantics and independent admission oracles,
not duplicate generic implementations. The former production Cordis package is
retired; the independent JS oracle remains test-only. Changes must reconcile
affected consumers, exports, artifacts, packaging, tests and living documentation
under the existing [migration closure policy](../../../CONTRIBUTING.md#architecture-conformance-ownership-reuse-first-and-migration-closure).
The accepted [scope freeze](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7704666608)
and the owner contracts, not this lookup, control any proposed scope change.

## Migration disposition

**K0–K7 accepted; #558 closed as completed.** The
[final maintainer decision](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7909900645)
on 2026-12-21 accepts the complete original frozen Kernel scope, including the bounded
residual cost disposition, at exact integrated revision
[`2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94`](https://github.com/Void0312Aurora/Echelon-Forge/commit/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94).
Its designated [smoke](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781690434),
[coverage](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781690427)
and [CUDA compile/link](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781773337)
jobs passed (10/10, 1/1 and 1/1 respectively). These are historical receipts for
that revision, not an assertion about subsequent CI or CUDA runtime; recorded
skips are not passes. Measured warm empty-workload native initialization/fork
costs and C++ allocation-event counts remain adverse against pre-K3; the
decision accepts those bounded observations, not a general steady-state claim.
Neither a universal performance improvement nor new domain
capabilities, a performance SLA or a product release was accepted. Further
optimization or capability work needs its own scope and review.

The former implementation TODO, detailed intermediate receipts and superseded
checkpoints are retired from this living reference, not rewritten:
[pre-acceptance English snapshot](https://github.com/Void0312Aurora/Echelon-Forge/blob/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94/docs/reference/architecture/composition_migration.md),
[Chinese snapshot](https://github.com/Void0312Aurora/Echelon-Forge/blob/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94/docs/reference/architecture/composition_migration.zh.md),
and the [immutable K7 evidence](https://github.com/Void0312Aurora/Echelon-Forge/tree/31e9636f9e07e680842aa47f00544b58017eac23)
retain the detailed records and links. The final decision supersedes the
then-open status in those snapshots; the earlier observations retain their
original revision, outcome and evidence limitations.

## World, Agency and resource adoption boundaries

This is a descriptive owner/migration map for the open
[#545](https://github.com/Void0312Aurora/Echelon-Forge/issues/545),
[#549](https://github.com/Void0312Aurora/Echelon-Forge/issues/549) and
[#564](https://github.com/Void0312Aurora/Echelon-Forge/issues/564) objectives, not
another gate, new public ABI or an acceptance decision. The proposed remediation
IDs ([common](https://github.com/Void0312Aurora/Echelon-Forge/issues/545#issuecomment-7988994878),
[World](https://github.com/Void0312Aurora/Echelon-Forge/issues/545#issuecomment-7989002012),
[Agency](https://github.com/Void0312Aurora/Echelon-Forge/issues/549#issuecomment-7989002202),
[resources](https://github.com/Void0312Aurora/Echelon-Forge/issues/564#issuecomment-7989048786))
are navigation to original obligations, not a claim that their wider APIs have
been selected or all work implemented. Earlier scoped W0–W5/A0–A4/U0–U4 evidence
remains scoped; the original issues stay open. #558's frozen dispositions and
#636's separate host/SDK product ownership are unchanged.

### State, authority and continuation owners

| Actual family / owner | Identity, mutation and derived data | Supported continuation / remaining boundary |
| --- | --- | --- |
| Native Entity and ChildOf / [codec](../../../src/core/engine/native_world_state_codec.cpp), [partition owner](../../../src/core/engine/simulation_kernel_relations.cpp), [public values](../../../include/echelon_forge/runtime_contracts/runtime_identity.h) | Native scoped generations and actual owner checks; the C++ facade exposes an immutable sorted read-only index for one top-level SimObject ChildOf subtree. Each read/currentness check re-inspects native membership, parent edges and stable serials before cache reuse. Detached local IDs remain non-authoritative. | Existing guarded default World branch includes supported component/ChildOf, clock/RNG and settings closure. The partition is an observed derived index, not a write grant, mutation journal, generic pair reader or transfer payload. Multi-parent representation and generic partition permissions remain open. |
| Thermal/motion publication / [reference owner](../../../python/mechanisms/reference_physics.py), [readout](../../../src/runtime/contracts/mechanisms/room_temperature_readout.h) | One final publisher; sampler/algebra workspace is disposable. Ordinary-room readout shares owner-scoped semantic source/revision facts with the independent Environment Field owner; Kelvin reprojection preserves its source. | Frozen v1 graph bytes remain unchanged. Native reference state transfer, spatial thermal Field, general refinement/reconstruction and other State owner adoption remain open. |
| Analytic/raster/zone/overlay Field / [environment interface](../../../src/core/interfaces/environment_model.h), [implementation](../../../src/models/environment/default_environment_model.cpp), [source contract](../../../src/models/environment/README.md#effective-elevation-source-and-storage-layout) | Effective elevation has an actual provider source/World scope, logical publication and representation revision. Exact metric-raster storage permutation preserves values and existing height/slope/ground-query consumers, invalidates old representation receipts and retains feature overlays. Selected Eastern terrain and companion settings now form a complete native transfer pair with private receiver preparation. | Exact frozen population admission unchanged; standalone loaded raster/overlay settings export still fails. Only complete World history carries the already loaded, pinned Eastern metadata layer; alternate raster populations fail. Scalar fallback is not datum/coverage or a paired surface claim; rich optional query defaults remain unavailable. No new numerical resolution, AMR or general retile/partition. |
| Generated Environment resources / [bundle contract](../../systems/environment/world_resource_bundles.md) | Exact inputs, producer-source evidence and dependency recipes produce immutable manifest/projection/derived products. Typed recursive Environment operators use explicit conflict/property/unit rules. Optional catalog/member passthrough products form an independent actual native-content handoff. Instance-only changes do not mutate resources. | Historical products need no current sources; rebuild needs exact inputs/current producer. Catalog/prefab-only edits reuse Environment products. The admitting facade independently loads retained catalog bytes through native Content; nonadmitting targets fail. General cross-domain recursion and mutable/cross-process catalog transfer remain open; the separate existing analytic wind Field below is not a generated resource. |
| Policy/controller/scheduler / [binding](../../../python/tasking_contracts/policy.py), [scheduler](../../../python/tasking_contracts/common/decision_runtime.py), [Air continuation owner](../../../python/rl/runtime/air_continuation.py) | Policy descriptor/resource identity differs from current role binding/reset epoch. Current observation/action owners remain authoritative; held output is scheduler state, not new decision or a fresh grant. | The exact scripted Air owner now captures/restores phase, three private controllers, effective timestep, scheduler clocks/cadence/decision index and detached held PilotAction. Restore independently verifies both static release pins, rechecks held-output authorization and publishes a fresh binding epoch; no original callback/grant/member ref is retained. Composed built-in native-branch parity is bounded evidence, not external catalog transfer or coordinated cross-owner publication. General Joint admitted Policy and whole Agency remain open; the concrete scripted Joint/Agency-history closure is described separately below. Static roster specs are not a checkpoint and fresh replacement is not succession. |
| Joint messages / [link and consumer](../../domains/joint/standards/command_link_and_reporting_baseline.md) | Explicit directed transport topology and availability differ from command edges; current owner callbacks and the optional Agency owner recheck destination scope. Queue/delivery/rejection are not execution or a subordinate report. An explicit Air/source adapter emits historical status only after a selected native step completes; broader outcome reports remain domain-owned. | Link-only history remains distinct. Concrete non-Policy-bound Joint continuation closes actual Air controller/StationHold/director models, scheduler, queue/RNG/availability, delivered inbox and receipt/rejection tails. Optional Agency history retains organization/assignment epochs, eligibility and audit, never active grants. The caller independently selects an exact graph, current callback and compatible independent Agency receiver; current rights are rechecked on consumption. Custom/admitted Policy members and unsupported/shared mutable closure fail. Native/resource coordination, general outcome reports, role subscriptions/fusion and cross-World persistence remain open. |
| Selected inert record / [transfer owner](../../../python/simulation/neutral_record_transfer.md) | Actual current native World + independently admitted record/resource owner; known shared scheduler/binding/model owners rejected before capture/retirement. | Existing selected default World/text continuation is real but does not establish general Policy or organization closure. Historical restore never revives the original live member epoch. |
| Accepted Air navigation / [task owner](../../../python/simulation/joint/air_tasking.py), [navigation history](../../../python/simulation/joint/air_task_replay.py) | Exact graph, positions and controlled roster; independent compatible Agency receiver and present continuation admission. Same-World handoff keeps the native owner. Replay needs a host-reproduced prefix; explicit native capture instead retains one admitted World and remaps ordered slots. | All paths retain tasks, deadlines, ordering, cadence, held actions, private state and step numbering without restoring grants or old report epochs. Only handoff retires the source. Full native restore verifies settings and resources before and after admission. An attached [queue and inbox](../../domains/joint/standards/command_link_and_reporting_baseline.md#continuing-the-navigation-queue-and-inbox) follow the task; external writers, custom state and successor acceptance remain separate. |

### Actual State rights, commit and cache inventory

This inventory describes existing owner operations, not a universal permission
service. A typed selection, source fact, representation digest or detached
readout never becomes an access grant. Trusted native setup/raw diagnostics
remain distinct from an admitted Policy's action scope.

| Actual State / scope | Read and decision boundary | Contributor and final publication | Future-affecting state versus disposable values |
| --- | --- | --- | --- |
| Ordinary room Entity temperature | The native owner issues a selected admitted room/serial/World/publication readout and rechecks currentness. Kelvin/Celsius reprojection preserves source, not a grant or arbitrary scalar inverse. | Admitted reference graph/parameters select the process; one room publisher commits validated candidates. Policy admission is separate. | Published temperature and admitted settings affect future execution. Sampler/algebra workspace and detached projections are disposable. Reference-state transfer remains unsupported. |
| Effective terrain Field | Environment serves height in metres at selected local XY; readout pins provider/World/logical/representation revisions. Fallback does not promise datum/coverage/paired surface semantics or movement permission. | Trusted setup binds an exclusive whole-Field writer; overlap fails. Existing decoder prepares before Environment publication. Rejected input retains binding; success consumes it. | Retained bytes, analytic settings and overlays affect future height/slope/ground consumers. Layout is representation, not ownership. Samples are disposable; source/layout/reset invalidates old receipts. Sibling Worlds remain independent. |
| [Measured elevation regions](../../../src/models/environment/README.md#measured-elevation-region-relations) | Provider-issued half-open logical-cell coverage retains source/logical/representation revision, declared frame/datum, geometry and exact metre extrema. Strict refinement may have overlapping parents; overlap is symmetric, not a dependency cycle. | Immutable range receipts grant neither movement nor mutation. Existing LOS consumes the conservative proof, otherwise its original first-blocker sampler runs. Kernel profile/fixture/frame compatibility setters honor an active terrain writer; frame also honors wind reservation. | Range/index are disposable, lossy and receiver-local. Exact storage correspondence issues a new current receipt, never revives the old one. New source/frame/publication rejects correspondence. No reconstruction, cross-World grant, AMR or independent cell/partition commit owner. |
| Analytic wind Field / [actual owner](../../../src/models/environment/README.md#independent-analytic-wind-field) | Native readout observes the same world-frame m/s vector consumed by Air, at selected finite metre altitude; independent wind provider/World/publication facts do not grant Policy access or claim rich weather queries. | Explicit trusted whole-wind writer excludes overlap and legacy setter bypass. Finite parameters validate before normalization; provider publishes scalar config once. Invalid parameters retain the reservation; success consumes it. Wind and terrain writers coexist. | Speed/NAV-from direction/altitude shear persist in existing native settings; samples are disposable. Wind changes preserve elevation/index; terrain/layout preserve wind. Frame, changed settings, reset/restore/removal retire the applicable source. No independent spatial ownership or generalized weather validity claim. |
| Native ChildOf Relation, selected root | Native membership/parent/stable-serial storage is re-inspected on every read/check; foreign scope or malformed serial fails. The immutable index grants no hierarchy mutation. | Existing native factory/ChildOf lifecycle is the hierarchy writer. No generic hierarchy commit API is selected. | ChildOf affects cascade/lifetime and supported codec closure. Sorted index is disposable; changed observed partitions retire. Unobserved ABA remains value-current, not a mutation journal. |
| Directed command-link transport Relation | Explicit topology/availability is checked before send; graph command relations and live Agency command/information rights are separate. | Trusted setup reserves exact disjoint edge sets; overlap/direct bypass rejects. The host-range consumer stages readings and the sole serialized link owner commits the complete set plus cancellation/receipts/counts. Invalid input publishes nothing. | RNG, clock, queue, availability, sequence and receipt/count state belong to transport continuation. Live writer reservations do not: reset/restore/close retire them and receivers bind fresh scopes. No implicit relay/capacity/propagation/fusion or derived route cache. |
| Native surface-ship station Relation | Existing ShipMotion reads directed source → live reference with metre radius/local bearing; shared targets and feedback cycles are legal, unlike build-DAG recursion. The readout checks command/intent consistency, endpoint serials and World lifetime. Its label orders the source serials numerically, not by local id. | Trusted native setup reserves exact source sets; disjoint scopes coexist, overlap/full-command bypass and pending orders reject. All rows/targets validate before one station-only scalar publisher; invalid input leaves the population intact. The actual CSG transit caller admits its group once. | Commands/intent affect future motion; sorted relation selections are derived caches. Commit retires intersecting selections but unrelated scope/World indices remain current. Live target motion is not relation mutation. Reset/restore retire writer authority; no Agency/read/decision permission, portable writer or mutation journal is implied. |
| Naval physical Entity population | Naval reads prior published state and admitted configuration, not unpublished sibling candidates. | Each bound ship prepares privately; all validate before scalar publication. Failure latches; reset recovers. | Physical state/configuration/native clock and stable wave phase affect continuation. Per-call solver candidates are disposable; independent receiver content is still required. |
| Policy/controller/scheduler | Observation/action owner independently admits exact role/interface/fields and rechecks live rights; transport/read access grants no decision/write right. | Admitted Policy emits bounded action; domain/native owner applies it. Held action is not a new decision/grant/truth write. | Model/controllers, reset epoch, held output and scheduler cadence/index/time are future-affecting. Detached observations are not general checkpoints. |

The transport row is the selected existing **non-tree Relation** adopter. Edges
are directed, many-to-many and may contain legal cycles. Availability is a
per-edge Boolean at a finite nonnegative simulation clock, not a distance unit,
frame or numerical approximation. The host-range adapter independently selects
same-World metre positions and inclusive ceilings; topology is not local sensing.
Outage cancels only the selected edge's pending traffic; recovery needs fresh
send. Equal due times keep sequence order, exact TTL expiry wins, backward clocks
fail, and no transitive route is inferred. The maintained test
`test_non_tree_transport_relation_allows_cycles_and_multiple_sources_without_transitive_routes`
covers legal cycles/multiple sources and unrelated-edge isolation. Build
dependencies remain an acyclic producer graph; neither this Relation nor the
uninterpreted Environment relationship payload enters that sorter.

The [scoped edge publisher](../../domains/joint/standards/command_link_and_reporting_baseline.md#scoped-direct-edge-availability-publisher)
is a real non-tree Relation write/commit adopter, distinct from the read-only
ChildOf index. It covers overlap/conflict, disjoint edge isolation, exact batch
publication, current owner/lifecycle and retained historical values without
restoring authority. Host-range rehost/succession callers close the prior
reservation explicitly. There is no derived route cache to invalidate, no
generic read/decision ACL, and no native physical Relation mutation in this slice.

The [native station setup](../../domains/naval/README.md#native-station-relation-setup)
is now an independent physical Relation adopter in the existing Naval owner. It
does not use ChildOf or transport edges as a proxy: actual station changes reach
the existing movement law, with source-partition conflict/atomicity and independent
derived-index invalidation. Generic spatial Field partitions, arbitrary ECS pair
editing and recursive refinement/correspondence remain separate obligations.

Generic permission matrices, independent spatial write partitions, wider native
physical Relation refinement/correspondence, lossy reconstruction
and error budgets, cross-owner transactions and wider numerical validity remain
explicit open original objectives. The setup token and transport test do not
establish those capabilities.

The Environment owner now has a concrete
[recursive elevation query-partition index](../../../src/models/environment/README.md#recursive-elevation-query-partitions)
consumed by its existing terrain LOS query. Parent/child coverage and exact
source-cell min/max correspondence are explicit; an inconclusive summary returns
to original cells rather than reconstructing a coarse surface. The disposable
cache survives exact storage permutations, is discarded on raster replacement
and is rebuilt by independent restored receivers. This closes that selected
derived-index consumer, not generic refinement/permissions, cross-World
correspondence, independent spatial write owners or a new logical Field.

The same owner also issues [measured region relations](../../../src/models/environment/README.md#measured-elevation-region-relations)
with explicit cell coverage, geometry, frame/datum, source revisions and exact
extrema. Recursive strict refinement and common children of overlapping parents
are supported. Exact storage correspondence issues a fresh current receipt,
while old representation receipts stay stale; incompatible sources/frames,
replacement publications and foreign providers do not correspond. These are
typed read-only range relations consumed by LOS, not a generic Relation writer,
reconstruction or independent spatial ownership. Both region facts and indexes
are disposable and rebuilt under the receiver's own source. Provider trusted
reads remain separate from admitted Policy information/decision rights. Existing
kernel profile/fixture/frame compatibility setters respect a live terrain setup
writer, with frame mutation also checking the wind reservation.

### Resource consumers, lifecycle and migration

The [actual Air AeroState owner](../../../src/systems/domains/air/README.md#aerodynamic-state-publication-and-lifetime)
now privately prepares its complete matched population and publishes only after
all atmosphere samples and source/current-target validation succeed. AoA/sideslip
history remains future-affecting native State; candidate storage and callback
health are not a transferable solver. Native retry/codec/direct/trace/reset use
the existing fail-stop boundary. This is neither a grant nor atomicity for force
contributors, other Air stages, sensing/damage or the complete World step.

The existing [propulsion owner](../../../src/systems/domains/air/README.md#propulsion-publication-and-lifetime)
and [gravity/thrust contributor](../../../src/systems/physics/README.md#gravitythrust-contribution-publication)
now have their own complete matched-population preparation/publication and native
failure fences. They preserve numerical helpers, control/mass participation,
damage and fuel semantics; no new State store, force merge policy or scheduler is
introduced. Each boundary is independent of earlier force clearing and later
aerodynamic/contact publication. Spool/AB history stays in its existing native
component/codec, while contribution candidates remain invocation-local.

The [selected metric terrain consumer](../../systems/environment/world_resource_bundles.md#selected-metric-terrain-consumer)
now closes the existing World bundle → Scenario → native Environment setup handoff
for `eastern_plain.metric_terrain@1`. It retains the exact ten-file native closure,
opaque binary/raw read facts and historical source independence, reuses unaffected
Environment products, and re-admits on reset through current native readouts.
Native Environment remains the decoder/publisher; private temporary locators are
removed after either outcome. Nonadmitting targets and frame/rotation conflicts
fail before discarding the selection. Complete native snapshot/fork/checkpoint
now pairs settings with selected Eastern terrain and independently verifies the
private restored receiver. A separately loaded, held Eastern companion follows
complete native history only. Standalone resource settings and other populations
remain rejected. This is an actual resource consumer, not another metric Field,
general refinement/cross-domain operator or full UAA family migration.

| Family / actual consumer | Current disposition | Availability, replacement and unresolved work |
| --- | --- | --- |
| Scenario/prefab → Experiment/Training [input lock](../../../python/training/input_lock.py) | **Corrected normal path:** actual-read canonical identity coalesces aliases while retaining occurrence roles and rejecting contradictory facts. Compile-time semantic evidence feeds the lock; in-memory diagnostic paths mint no file facts. The opt-in training factory passes its admitted compiled result into the real WorldBatch owner instead of recompiling mutable paths. | Preserve historical semantic-JSON vs raw-other target profiles and existence-only OOB prerequisites. Timestamp is historical metadata, not current content identity: ordinary or same-mtime changes reject stale admission while the old object retains its captured facts; recompilation selects a new current product. This bounded handoff is not a filesystem lease or whole-run execution receipt. |
| Environment/bundle → ordinary Scenario/native setup | **Added strict selection:** same independently pinned immutable bundle can feed separate scenarios. Typed role inventories, producer/phase and source/object edges are verified; recipes bind typed selection. Recursive Environment operators and optional exact catalog/member closure use existing owners. Direct/file consumers share detached key/manifest/product provenance and reject caller conflicts; only file admission emits actual-read facts. | Historical products remain source-independent; clean/incremental reject incompatible inputs consistently. Missing payloads fail without version substitution or hot reload. Catalog uses private operation-scoped temporary locators only for native file admission, then native retained bytes; legacy database/catalog conflicts and nonadmitting targets fail. General cross-domain recursive composition, another metric Field and complete State transfer remain open. |
| Executing Air configuration resource | **Migrated default:** independent descriptor/body selection reaches existing `from_checkpoint_resource` and actual owner loader. | Explicit `legacy_body_only=True` retains the supported body-pin path. Remove it only after supported callers/artifacts are dispositioned. SB3 ZIP/sidecar, other trained models and executable trust require distinct owner selection; input adapter has no scripted checkpoint claim. |
| Gym leader scripted executive | **Retained configured adapter:** existing registry constructs the selected Air model; explicit reset reselects action dimension, timestep, transition altitude, runway length and agent/model identity. Equal selections reuse/reset the runtime; changed selections prepare/reset a fresh receiver before replacing and closing the prior owner. | Failed candidate selection/reset propagates without publication. This closes stale setup reuse, not full leader/native continuation, live hot reload, rights admission or migration to the incompatible four-action release profile. |
| Trained SB3 ZIP/launch sidecar → frozen execution and training test/resume/init/best-EMA | **Retained-byte adoption:** existing `load_sb3_policy` reads once, inspects and loads the same immutable ZIP and required sidecar; provider and training callers delegate to it. `SB3CheckpointSelection` optionally selects independent raw pins for each member. Real loaded weight/optimizer/replay manifests are checked for launch config before returning. Initialization copies policy weights only, preserving the new run optimizer/history; matching shape/dtype conflicts fail before target mutation. Best-EMA saves include required sidecars and propagate write failures. | Trusted unpinned local loading remains explicit compatibility, not release identity. No universal descriptor, executable trust or Policy/action grant. Actual trained caller and installed model-consumer evidence are separate; general training/RNG/native continuation remains owner work. Pair writes are not filesystem-atomic; independent pins/compatibility/manifests check member consistency. |
| Presentation registry → retained HTTP bytes → GLTFLoader → WebGL | **Migrated shipped registry:** six strict selections anchored to the owning repository, not CWD. Snapshot identity excludes display locator and load generation. The [browser](../../../tests/viz/test_spectator_browser.py) checks the selected digest, decodes the same buffer and updates existing units even while paused. [Contract](../../../python/content/presentation_resource.md) separates independent selection from trusted-descriptor preflight. | Failed server selection leaves the prior snapshot. A changed selection detaches old meshes; client decode failure shows an explicit procedural fallback. Preview rereads mutable locators on explicit reload. UAV revision 2 corrects the declared license against retained credits with new descriptor pins and unchanged GLBs; no simulation or release authority. |
| Research → semantic platform/catalog → native definitions | **Selected native catalog adopter:** ordinary CPU facade and no-RL provider select exact manifest/member bytes, close required typed references and prepare all factory tables before publication. [Contract](../../systems/content/unit_catalog_admission.md). Research remains distinct from native admission. | Strict v1 has no duplicate precedence, ambient fallback or later legacy mutation. Existing airbase content is a shipped actual adopter; legacy directory loading remains explicit. Broader RCS/catalog and Python loadout migration, resource-backed branches and full #236 cutover remain open; no research promotion or rights grant. |
| Room mechanism product / runtime composition packages / frozen terrain | **Retained specialized owners:** existing exact pins, actual source/product readers, native admission and package closure. | No universal resource store or descriptor migration. Room reader still compares current source; frozen terrain still selects exact population; package five-scope closure is not repository-wide availability. |
| Experiment artifacts and learned/generated private values | **Owner-specific:** provenance/config/output roles remain distinct; not every output, derived cache or learned private state is a published reusable resource. | Explicit persistent publication, selected dependencies, compatibility, rights and retention needed per actual producer. No automatic promotion, acquisition or executable model loading. |

Internal selection/publication/rights policies already trigger U4 evaluation;
absence of an external requester does not make it N/A. Existing local/repository
and installed-package paths are retained for these consumers. An immutable
per-owner package is an alternative when a concrete offline consumer requires
it; remote acquisition/cache/distribution or a repository split needs a separate
owner-selected route. No network provider is introduced. Preserve K6's exact
repo-only exclusions and the [release asset gate](../../specifications/engineering/release_and_dependency_policy.md#third-party-and-asset-gate):
integrity, provenance text and source availability alone do not clear rights or
grant redistribution. Missing resources fail according to the selected owner,
not a global silent download or rebuild policy.

The retained-catalog extension closes one actual resource-backed branch gap:
the native owner binds the Content-issued immutable snapshot into its complete
expectation, prepares a fresh factory using existing catalog admission, restores
supported native state and rechecks all child exports before return. World bundle
and Air/Joint consumers exercise this path after source removal. Factory caches,
World state and live epochs are independent; immutable resources alone are shared.
The unbound scenario-settings wire codec remains built-in-only. Earlier references
to open catalog transfer below concern legacy mutable tables, durable/cross-process
or otherwise unsupported resource closure, not this selected process-local path.
See the [actual contract](../../systems/content/unit_catalog_admission.md#publication-and-lifetime).

### Original objective trace and next owner decisions

The following is **partial implementation**, not objective-level completion:

Current caller reconciliation: the physical native station owner above supplies
the concrete Relation scope/final-publisher/cache witness; it does not close
arbitrary Relation permissions/refinement. Retained World prefabs now also admit
existing CSG groups through the same root/import merge and CSG compiler, retaining
Environment product reuse and original source-existence/frame/collision checks.
Those groups reach actual native transit/station admission, not a second topology
interpreter. Same-native accepted Air tasks have explicit independent-receiver
private-state handoff. A separate [navigation checkpoint](../../domains/joint/standards/command_link_and_reporting_baseline.md#restoring-accepted-navigation-on-a-fresh-world)
restores one admitted World with unchanged assignments, not automatic successor
inheritance. Earlier open items below must be read with these
specific completed consumers, not as instructions to rebuild them.

The independent analytic wind Field also has its own source/currentness and
exclusive trusted writer, separate from terrain and its query partitions. The
explicit [Joint resource/model-state receiver](../../decisions/policy_observation_action_contract_adr.md#explicit-joint-resource-and-state-owner-continuation)
now reuses ordinary descriptor/body verification and Registry admission for a
non-built-in same-contract director. History retains immutable model-owner values
and exact resource pins; the independently selected receiver factory/state adapter
re-admits, restores/re-captures and reauthorizes held output before a fresh epoch.
The actual native/Air composition forwards that selection. Older general Joint
open wording below concerns undeclared/unsupported model state and broader owner
combinations, not a remaining built-in-only restriction. Cross-World accepted-task,
external human state and complete trainer/RNG closure remain distinct obligations.

| Work package | Actual disposition / remaining owner work |
| --- | --- |
| W-A0 | Owner/closure map above; broader per-scope native State and domain inventory remains open. |
| W-A1 / W-A2 | Actual room Entity, Environment elevation Field and C++ ChildOf root-partition index share scoped source/revision facts. The ordinary facade admits exact `eastern_plain.metric_terrain@1` with owner currentness and failed-publication atomicity; exact layout permutation preserves logical values. Internal terrain setup now selects an exclusive whole-Field writer, rejects stale/foreign/overlapping contributors, retains authority after rejected input and consumes it at the Environment owner's sole final publication. This is not a Policy/read grant or cell owner. The ChildOf index revalidates native membership/edges/serials and isolates root/World lifetimes. Generic Relation permissions, multi-parent/recursive refinement, semantic frame/coverage compatibility and broader derived-index adoption remain open. |
| W-A3 | Cadence no longer implies `stateful=True`; delayed feedback still requires retained source state. Frozen v1 identities preserved. The existing observation export owner now offers an explicit immutable publication: exact ordered selection/config, independent binding epoch, same-time publication sequence, actual native clock/step and complete native source freshness through existing codecs. Legacy detached packets remain unchanged. This is a non-reference export adopter, not yet damage contribution/final state publication, generalized authority or whole Dynamics closure; those remain open. |
| W-A4 / W-A5 | Real selected Environment + prefab compiler, historical reads, incremental reuse and Scenario/Experiment/native setup. Typed recursive Environment reference/include/compose/overlay/patch/derive reuse the existing producer with conservative conflict/unit/provenance rules. Optional exact native catalog/member products reach an explicitly admitting facade through the original Content/factory owner. Ordinary recursive imports and strict retained prefab CSG groups share the original merge/compiler; existing source-existence/frame/collision checks feed actual native transit/station admission, preserving Environment reuse. Full cross-domain recursive operators and broader resource-backed State transfer remain open; neither catalog nor CSG is a second metric Field. |
| W-A6 | Exact admitted Air private-model/scheduler/held-output continuation and concrete scripted Joint model/scheduler/transport/inbox closure are implemented. The selected two-aircraft composition prepares one native branch plus both decision/transport owners before returning a child. Accepted navigation supports same-World handoff, host replay and independent single-World restore with ordered entity remapping. No active grants follow the history. General Joint admitted Policy, other mission types and legacy mutable/cross-process resource transfer remain open. |
| W-A7 | Exact elevation storage permutation and room source projection retain selected semantics across independent State owners. Broader fidelity compatibility/validity remains open; no numerical equivalence, reconstruction, AMR, multi-rate solver or camera-driven physical fidelity is inferred. |
| AG-0 / AG-1 | Bounded Joint owner now separates subject/incarnation, position, assignment, host, endpoint and source; rehost/retirement/succession and vacant history preserve monotonic assignment epochs. Whole-organization cardinality/lifetime integration and native embodiment remain open. |
| AG-2 / AG-3 | Independent topology, scoped command grants/current callback at issue and inbox consumption, immutable owner inbox and external injection preflight. Explicit depth-bounded command delegation inherits exact target/scope, rechecks live parent chains and cascades revocation without restoring rights from history. Information grants recheck current source/recipient/grantor, classification, scope and validity. Delivery/submission share the fractional due boundary; expiry remains owner-specific. A competing Air source needs explicit exact accepted-envelope replacement plus current incoming rights while the task is valid; same-source ordering and cancel/deadline remain distinct. Fixed simple relay paths now reuse the sole transport queue and exact hop availability, preserve ultimate issuer identity and survive supported history; no fallback, per-hop packet model or rights inference. General issuer priority, wider Joint conflict adjudication, delegation vocabularies and richer routing remain open. |
| AG-4 / AG-5 | Preselected native Air/source emits immutable completed-step status, including a snapshot of that entity's native sensor contacts, through reverse transport/current per-report access. A selected source/recipient assignment, role binding and ordered field ceiling now enter existing Policy owner-input; a role can select contact count while the contact list stays out of Policy context. Current access is rechecked around callbacks and omitted payload stays out of injected context. Rehost/retirement/reset/failed step fence new emission; current rights govern historical reads. Requested command/phase is not command completion or mission success. Broader domain outcomes/role projections/subscriptions/fusion and native embodiment movement remain open. |
| AG-6 / AG-7 | Concrete Joint model/scheduler/queue/inbox continuation accepts a compatible independent Agency receiver; organization history restores no grants. Accepted Air navigation supports handoff and independent World restore for unchanged assignments, with present admission and fresh report epochs. An attached CommandLink restores its queue and unconsumed inbox on independently selected topology. Optional Air input-returned receipts and exact-request replay retain admitted field/scheduler evidence before action validation; current rights and native submission remain authoritative, with no live fallback or reset rewind. The built-in Joint director can opt into ordinary Policy admission and exact local continuation with fresh receiver epoch/current held-output authorization; native/Air/catalog composition retains that selection. Arbitrary Joint models/resources, other transport owners, authenticated human input handoff and whole-organization closure remain open. |
| AG-8 | One native non-engaging scene composes the ten bounded outcomes and compares repeated automated/recorded-input traces. Eight architectural outputs have explicit destinations and remaining identity/taxonomy/graph/lifecycle/migration decisions below. This is not umbrella acceptance or actual authenticated UI/native destruction qualification. |
| UA0 / UA1 / UA2a | Family map plus existing exact-reference reuse; normal compiler-to-lock defect corrected without changing historical profile/cache policy. Family-complete compatibility remains open. |
| UA2b / UA3 / UA4 | Actual Environment, executing Air, retained trained SB3 ZIP/sidecar, strict ordinary Viz and selected native airbase-catalog adopters. Gym configured reset/replacement and retained-byte SB3 policy-only initialization/best-EMA routes are implemented with their existing owners, not forced onto the incompatible fixed Air release profile. Broader RCS/catalog/Python loadout, other model callers, release trust/rights and family-wide coverage remain open. |
| UA5 / UA6 | Environment lineage, exact resource retention/replacement and selected private receiver ownership; general research publication/rights and unsupported resource/model lifecycle remain owner-specific open work. |
| UA7 / UA8 | Concrete internal U4 alternatives evaluated above; optional provider implementation conditional, final cross-owner objective/migration acceptance pending. |

### Implementation dependencies and acceptance still required

The linked Draft changes repair the selected consumers; the following rows
remain implementation work, not waived acceptance or a new architecture decision.
Exact commit/tree and run receipts belong in the corresponding PRs, not this
living map. A dependency listed as unimplemented has no implementation PR yet;
the umbrella remains its tracking location until an owner-scoped change exists.

| Remaining work | Owner / current dependency | Required next implementation and behavioral acceptance |
| --- | --- | --- |
| W-A0/1/2: heterogeneous State, Relation, partition/permissions/cache | Native State/provider owners; [#645](https://github.com/Void0312Aurora/Echelon-Forge/pull/645), #545 | ChildOf revalidates native edges/serials; whole-Field terrain/wind and exact-edge transport have distinct owner scopes. Native station Relation has exact-source/disjoint writers, sole scalar publication and intersecting-cache invalidation with actual CSG adoption. Measured elevation regions now expose recursive contained refinement, overlapping parents, exact storage correspondence, typed frame/datum/coverage/currentness and actual LOS consumption; terrain/frame legacy setters honor setup reservations. Broader actual-owner read/decision rights and validity remain open. Independent spatial commit/lifetime owners require a concrete separate requirement and coordination contract, not tiling alone. No generic reconstruction, arbitrary pair editor or universal permission service is inferred. |
| W-A3/7 and linked W-A6: Dynamics | Mechanism/native publishers; [#644](https://github.com/Void0312Aurora/Echelon-Forge/pull/644), #545 | The existing surface-ship process now computes all bound ships privately, validates the population before scalar publication, latches child/invalid-state failures and integrates native retry/reset/export fences. Existing maneuvering equations/configuration, native clock, previous-step damage and stable wave phase remain owned by Naval; moving station feedback reads the prior publication independent of table order. Healthy closure has no retained private solver history; scalar-only facade branches and independently content-loaded native receivers are distinct from unsupported implicit catalog transfer. This is a concrete second physical process adopter, not whole Dynamics/fidelity/validity completion. The CUDA fixed-air metadata remains declarative: qualification used `EF_ENABLE_CUDA_RESIDENT_BACKEND=OFF`, so device assertions were not reached. Mixed-fidelity compatibility, broader publishers and integrated cross-owner continuation remain open. |
| W-A4/5, UA2b/5: recursive resources and public metric Field | Scenario/Environment/content/backend owners; [#642](https://github.com/Void0312Aurora/Echelon-Forge/pull/642), #645, #545/#564 | Exact existing metric admission retains all-cell/layout, held-consumer and failure evidence. The selected Eastern metric terrain has an Environment-owned descriptor/geometry/metadata/retained-byte transfer closure. Recursive Environment operators and a separate exact catalog/member World product now feed ordinary Scenario/facade setup. Native Content independently admits the population; nonadmitting/detached targets reject the catalog handoff. General cross-domain recursive operators, a second metric Field and broader raster/catalog transfer remain open. Preserve frozen population, Ground quarantine and explicit unsupported paths; remaining requirements are not waived. |
| W-A6, AG-6, UA6: continuation | Native World, resource, Policy/controller, scheduler and Joint owners; [#638](https://github.com/Void0312Aurora/Echelon-Forge/pull/638), [#643](https://github.com/Void0312Aurora/Echelon-Forge/pull/643), #545/#549/#564 | The [selected Air/Joint composition](../../decisions/policy_observation_action_contract_adr.md#selected-native--air--joint-continuation) prepares a native branch, private controllers/schedulers and actual Joint transport/inboxes. Separate [accepted-task execution handoff](../../domains/joint/standards/command_link_and_reporting_baseline.md#explicit-accepted-task-execution-handoff) retains the native owner and attached link in place; navigation history can instead restore one fresh native facade, task executor and selected CommandLink with independent inbox selections. Neither transfers grants or source callbacks. General Joint admitted Policy, other transport profiles and legacy mutable/cross-process resources remain open. Require future parity, stale-epoch and prepublication-failure evidence. |
| AG-0/1/2/3/4/5/7/8: organization | Joint/domain tasking and information owners; #643, #549 | Retain bounded identity/grant/rehost/succession/history, exact-target/scope depth-bounded delegation, actual Air completed-step report, live access and selected role-field Policy view. The native host-range adapter connects movement to direct-edge availability and rehost/source lineage. The combined replay keeps two tasks through commander succession, hands off execution on the same World and issues a new report without restoring rights. Separate navigation tests restore two successive Worlds and compare linked receivers with pending reports and commands. Complete broader delegation/conflicts, domain outcomes/role projections/subscriptions/fusion and authenticated human/automated handoff. Preserve every §9 outcome and §10 output below. |
| UA0/1/2a/3/4: family adoption | Compiler/Experiment, Air/trained model, catalog and Presentation owners; [#639](https://github.com/Void0312Aurora/Echelon-Forge/pull/639)–[#641](https://github.com/Void0312Aurora/Echelon-Forge/pull/641), #564 | Retain canonical actual-read/real training handoff, installed Air, retained SB3 ZIP/sidecar test/resume/frozen consumer, exact browser replacement and strict native catalog regressions. Gym reset reselects configuration and prepares a fresh receiver before replacement; SB3 policy-only initialization and best-EMA sidecar save/reload use the retained-byte loader. These completed routes retain their own evidence. Broader catalog/RCS/Python loadout, other callers and full training/RNG/World replay remain open; disposition packaging/version/rights/load admission before retiring supported paths. |
| UA5/7/8 and integrated acceptance | Resource/release and all preceding owners; #545/#549/#564 | Preserve provenance/rights/publication/availability distinctions and original selected semantics; choose external packaging/provider only when justified. After implementation dependencies, qualify the actual current-main candidate through all required native/browser/wheel/Windows/CUDA/coverage lanes. Draft-skipped checks or targeted HEI passes do not satisfy full CI; #638's canceled Linux facade/wheel check still needs a complete candidate run. |

For the State slice, ordinary-room Entity publication/readout, ordinary
Environment Field source/epoch checks and the C++ ChildOf root-partition index
are actual independent adopters. Positive
ordinary-facade metric setup now selects one exact existing resource, checks its
current owner-issued readout, and verifies all-cell/layout and existing ground
consumer behavior. Native frozen-raster conversion, exact logical values and
row-major snapshots remain separate evidence. The internal setup writer covers
one exclusive complete-Field write/commit, not generic Relation/partition
permissions. The independent catalog World handoff is a second resource domain,
not a second metric Field or general resource continuation.

Shared I1–I5 map to exact definitions, native/member currentness and distinct
historical restore above; I2 heterogeneous semantic State identity is still
partial. O1/O3/O4 map to the owner/read/commit map; O2 contribution/final publisher
and O5 persistent-versus-cache are not generalized beyond actual owners.
C1/C3/C6 map to typed selection and separate native admission; C2 recursive
multi-parent structure and C4 contextual operations/conflicts remain partial;
C5 keeps build DAG, semantic relations and transport/feedback separate.
L1/L2/L3 map to owner generations, availability and immutable historical lifetime;
L4 optional replacement is not hot swap; L5 only actual operation publication
outcomes are claimed; L6 complete supported closure is owner-specific; L7 keeps
physical step, decision cadence, transport time and wall time independent.
M1–M7 retain the accepted heterogeneous/multiscale applicability direction, not
implemented AMR/learned reduction/multi-rate/fidelity switching or proof of
physical validity. These remaining selected objectives are not waived by
classifying their unselected algorithms as non-goals.

For the original Agency organization test, keep all ten outcomes separate:

| #549 §9 | Current actual proof / missing behavior |
| --- | --- |
| 1 Authorized issue | Graph command relation plus exact current Agency source/target/grantor and scoped grant checks exist for the maintained Joint owner. Explicit same-target/scope delegation has bounded depth, live ancestors and cascading revocation; broader delegation/conflict adjudication remains open. |
| 2 Declared delivery | Explicit direct topology and optional fixed simple relay paths reuse deterministic end-to-end queue/order/loss/TTL. Every selected hop/node is checked; outage cancels affected pending traffic and fences slower inbox consumption. No inferred path, fallback or per-hop packet engine. |
| 3 Subordinate execution/report | Both actual Air scenario and accepted-navigation execution produce the same Air-owned immutable completed-step value. The combined organization scene consumes real navigation task ids/clocks, not builder-invented outcomes. Requested command/phase remains distinct from task success; complete domain outcomes and Naval parity remain open. |
| 4 Information provenance | Native Air completion → reverse transport → current recipient grant → selected Policy input. Navigation uses the executor's actual Agency and node/entity selection. The publishing position distinguishes shared sources at equal assignment revisions. A Policy grant names the role, versioned view and output field ceiling, distinct from host whole-report access. Historical reads check admission time and current rights even after same-id narrowing during a callback. Existing native Track owners are unchanged; sensor provenance, broader role projections/subscriptions and fusion remain open. |
| 5 Embodiment movement | Explicit native entity/assignment selection drives inclusive directed distance ceilings. The commander is deliberately co-hosted with a moving native entity; native contacts appear while an asymmetric edge becomes reachable in the combined scene. Sensor state and range availability remain independent, not propagation/relay or cross-World lifetime. |
| 6 Failure without organization deletion | Direct edge/endpoint and selected relay-hop cancellation/recovery preserve graph and unrelated traffic. Native host-range publication drives hop availability through the existing exact-edge writer; restored receivers retain route values and select fresh scopes. |
| 7 Prior valid task continues | The simulation-side Air navigation task adapter accepts a finite task through current Agency/native admission, then uses fresh observations and local scripted Policy decisions during link/endpoint/original-grant loss. Task deadlines are exclusive at step start; cancellation, changed assignment/rehost/succession, native World or navigation command fences execution. Coordinated World, task and attached transport restore requires unchanged assignments and matching active native commands; a pending native command alone is not an executable task. |
| 8 Succession | The combined scene records issue, withdrawal, identical reissue and appointment for a vacant position. Only the exact pending grant from that owner changes the incumbent and increments the assignment epoch. Two subordinate tasks survive; old view/Policy/range selections fail. A replacement task needs a fresh grant and delivery. Neither same-World handoff nor fresh-World navigation restore grants a new incumbent the previous incumbent's tasks. |
| 9 Human/automated parity | The scene replaces the actual commander roster member in both directions with unchanged Agency identity, role, authority and accepted tasks. A fresh decision, delivery and acceptance change one task. Separately the periodic Air input adapter and release-pinned controller switch inside a hold interval with fresh admission and native execution. No authenticated operator, UI, trained model or private-state migration claim. |
| 10 Rights-limited views | Current Agency consumption gates progress and geometry views. Only two progress fields enter the scene's navigation Policy. Wrong recipient, raw payload, unavailable endpoint and successor selection fail before that input; withdrawal of information or command rights inside the replacement callback stops issue. Role names alone confer no access. Broader organization views/subscriptions remain open. |

The [accepted-task contract](../../domains/joint/standards/command_link_and_reporting_baseline.md#accepted-navigation-task-during-disconnection)
and source/native authoring tests preserve the distinction between delivery TTL,
new command authority, accepted-task validity and continued local execution.
The existing isolated Air wheel probe separately covers this installed route.
The [combined native organization scene](../../../tests/runtime/simulation/test_joint_organization_replay.py)
now separately records all ten bounded outcomes and compares full traces. It
does not relax AG-6 native/Policy/resource coordination, physical-destruction
lifecycle qualification or succession task-state handoff. The task adapter uses
existing owners, not a generic organization service or scheduler.

The eight §10 outputs have these current destinations, not a blanket acceptance:

| Output | Current record and remaining decision |
| --- | --- |
| 1 Pinned audit | This implementation map plus the exact-candidate source/hash/test receipt; an uncommitted candidate is not a clean hosted-CI revision. |
| 2 Ontology | [Maintained owner/cardinality map](../../domains/joint/standards/command_link_and_reporting_baseline.md#maintained-organization-composition-and-owner-map): separate subject/role/position/host/endpoint/source, one current incumbent per position. General multi-incumbent ontology still needs a scoped maintainer decision. |
| 3 Taxonomy / graph boundaries | The same map gives eight relation families' direction, cardinality, time, cycle, conflict and precedence, including explicit unsupported behavior. No substitute COCOM-like enums or universal edge type. |
| 4 Command graph owner | Current Joint graph is a declaration/permission view, joined by node-to-position references to the Agency lifecycle owner; it does not own organization lifetime. Promoting this to a general Agency graph decision remains open. |
| 5 Minimum versioned boundary | Existing `scripted_joint_task_graph.v1`, Policy observation/action versions and `air.completed_step_status.v1`; current Agency values remain same-build process-local. No new persisted/wire compatibility promise. |
| 6 Lifecycle | The baseline records selected issue/delivery/task/report ordering, separate clock/expiry conventions, disconnection/recovery/rehost/retirement/succession and stale binding fences. Native host loss fences execution/reporting without automatically changing Agency lifetime. Same-World handoff and single-World navigation restore preserve task/deadline/order subject to independent admission and unchanged assignments. Succession requires separate acceptance. |
| 7 Validation | One non-engaging native scene/replay plus focused owner negatives; endpoint outage is not native physical-destruction proof, and a recorded adapter is not a human UI. |
| 8 Migration | Retain actual Joint Tasking/native DTOs, CommandLink/DataLink owners, Policy/AgentRole admission and declaration-only Agency Registry. Share only the Air completion value across its two actual executors; keep domain payloads opaque and existing static graph-only compatibility explicit. No replacement organization service or obsolete forwarding shell is introduced. |

These records do not imply a new review, remote issue action, general ontology
acceptance or closure of the original Agency obligations.

The seven original resource questions map to: (1) actual family dispositions
above; (2) existing key/kind/owner/pin and owner-specific closure, not a mandatory
base descriptor; (3) evaluated local/package/remote alternatives, route still
owner-selected; (4) Environment source/generator/product lineage, broader
publication pending; (5) per-family setup/live/replacement behavior, not one
lifecycle machine; (6) research evidence, semantic definition and presentation
remain explicit separate associations; (7) preserve K6 and licensing exclusions,
any new external pack/split needs a concrete distribution decision.

M1 retains conversion/projection/aggregation/reconstruction distinctions; selected
exact readout projection and elevation storage permutation are implemented. M2 keeps logical process
and implementation separate without inferring dynamical equivalence. M3 keeps
representation/topology/discretization/cadence independent; removing the cadence
statefulness restriction does not implement multirate execution. M4 keeps one
final authority and complete supported closure; mixed-fidelity runtime lifecycle
is deferred. M5 requires domain validity/assumptions/evidence, not real-world
validity inferred from parity. M6 preserves the Compiler/Experiment/Dynamics/
Native/Kernel/Presentation owners. M7 keeps simulation fidelity, observation,
rights and rendering independent; no render-detail authority escalation.

The maintained [actual Dynamics adopter crosswalk](../../operations/reference/physics_engine_inventory.md#8-actual-dynamics-adopter-contract-crosswalk)
now maps W-T05/06/11 and M1–M7 over all native registration groups, Environment/
observation queries and Python Policy/Agent/Joint consumers. It distinguishes
logical process, implementation/config/binding, future-affecting state, cadence
and actual publication/failure outcomes. SubmarineMotion now prepares a complete
private population and publishes physical/diagnostic state only after validation,
with kernel retry/reset/transfer fencing. In-place Air/sensor/damage
paths do not inherit room/ShipMotion/SubmarineMotion atomicity. Typed State-reference/permission
and validity adoption remains open where the named owner still lacks it; the
inventory does not substitute a generic runtime or another reference witness.
