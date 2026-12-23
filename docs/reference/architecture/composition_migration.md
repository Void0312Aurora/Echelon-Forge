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
| Native Entity and ChildOf / [codec](../../../src/core/engine/native_world_state_codec.cpp), [public values](../../../include/echelon_forge/runtime_contracts/runtime_identity.h) | Native scoped generations and actual owner checks; components publish through their admitted native systems. Detached local entity IDs are not cross-owner authority. | Existing guarded default World branch includes supported component/ChildOf, clock/RNG and settings closure. Arbitrary non-hierarchical ECS pairs remain rejected; no general semantic Relation identity or multi-parent representation contract. |
| Thermal/motion publication / [reference owner](../../../python/mechanisms/reference_physics.py), [readout](../../../src/runtime/contracts/mechanisms/room_temperature_readout.h) | One final publisher; sampler/algebra workspace is disposable. Ordinary-room readout shares owner-scoped semantic source/revision facts with the independent Environment Field owner; Kelvin reprojection preserves its source. | Frozen v1 graph bytes remain unchanged. Native reference state transfer, spatial thermal Field, general refinement/reconstruction and other State owner adoption remain open. |
| Analytic/raster/zone/overlay Field / [environment interface](../../../src/core/interfaces/environment_model.h), [implementation](../../../src/models/environment/default_environment_model.cpp), [source contract](../../../src/models/environment/README.md#effective-elevation-source-and-storage-layout) | Effective elevation has an actual provider source/World scope, logical publication and representation revision. Exact metric-raster storage permutation preserves values and existing height/slope/ground-query consumers, invalidates old representation receipts and retains feature overlays. | Exact frozen population admission unchanged; analytic settings/zones follow existing export, loaded raster/overlay export explicitly fails. Scalar fallback is not datum/coverage or a paired surface claim; rich optional query defaults remain unavailable. No new numerical resolution, AMR, general retile/partition or resource-backed reconstruction. |
| Generated Environment resources / [bundle contract](../../systems/environment/world_resource_bundles.md) | Exact inputs, producer-source evidence and dependency recipes produce immutable manifest/projection/derived products. Instance-only changes do not mutate these resources. | Historical selected products can be read without current sources; rebuilding needs selected inputs/current producer. Prefab-only changes reuse environment products; current producer-source changes conservatively invalidate products. This is not full five-operation recursive World composition or a second admitted raster/catalog domain. |
| Policy/controller/scheduler / [binding](../../../python/tasking_contracts/policy.py), [scheduler](../../../python/tasking_contracts/common/decision_runtime.py), [Air owner](../../../python/rl/runtime/air_policy.py) | Policy descriptor/resource identity differs from current role binding/reset epoch. Current observation/action owners remain authoritative; held output is scheduler state, not new decision or a fresh grant. | Actual Air controller/private integrator, held action and cadence are future-affecting. Admitted model/roster transfer remains unsupported; static roster specs are not a checkpoint. Existing fresh member replacement is not succession or model continuation. |
| Joint messages / [link and consumer](../../domains/joint/standards/command_link_and_reporting_baseline.md) | Explicit directed transport topology and availability differ from command edges; current owner callback can recheck command scope. Queue/delivery/rejection are not execution or a subordinate report. | Link-only checkpoint covers supported immutable pending payloads, RNG, clock, availability and receipts. It excludes delivered inboxes, models, grants and native state; whole Joint snapshot explicitly fails. Persistent position/incumbent/host/source/distribution owners and succession remain open. |
| Selected inert record / [transfer owner](../../../python/simulation/neutral_record_transfer.md) | Actual current native World + independently admitted record/resource owner; known shared scheduler/binding/model owners rejected before capture/retirement. | Existing selected default World/text continuation is real but does not establish general Policy or organization closure. Historical restore never revives the original live member epoch. |

### Resource consumers, lifecycle and migration

| Family / actual consumer | Current disposition | Availability, replacement and unresolved work |
| --- | --- | --- |
| Scenario/prefab → Experiment/Training [input lock](../../../python/training/input_lock.py) | **Corrected normal path:** compile-time root/import/resource facts and occurrence roles feed the lock instead of reopening paths as evidence of old consumption. In-memory diagnostic paths mint no file facts. | Preserve historical semantic-JSON vs raw-other digest profiles, existence-only OOB prerequisites and accepted timestamp cache. Same-mtime edits may retain old compiled content/facts; no filesystem lease or whole-run execution receipt is claimed. |
| Environment/bundle → ordinary Scenario/native setup | **Added strict selection:** same independently pinned immutable bundle can feed separate scenarios; actual setup follows existing ingestion/native owner. Source/derived lineage is retained. | Missing/incompatible payloads fail without substituting a version or hot-reloading old instances. Flat local selection only; generic recursive composition, frozen raster/catalog adoption and all State transfer remain separate work. |
| Executing Air configuration resource | **Migrated default:** independent descriptor/body selection reaches existing `from_checkpoint_resource` and actual owner loader. | Explicit `legacy_body_only=True` retains the supported body-pin path. Remove it only after supported callers/artifacts are dispositioned. SB3 ZIP/sidecar, other trained models and executable trust require distinct owner selection; input adapter has no scripted checkpoint claim. |
| Presentation registry → HTTP retained bytes → shipped GLTFLoader | **Migrated shipped registry:** six explicit strict selections, embedded-only supported GLB-2 closure and retained immutable responses. [Contract](../../../python/content/presentation_resource.md) separates independent selection from trusted-descriptor preflight. | Failed replacement leaves prior snapshot; already returned responses/meshes are not revoked. Old custom registry developer preview/discovery and preflight remain justified distinct non-strict paths. No geometry-to-simulation authority. Existing incomplete CC-BY version evidence is not repaired by hashing. |
| Research → semantic platform/catalog → native definitions | **Retained distinct:** research evidence is not admission; approved bounded assembly owner and normal native database loading remain separate. | Strict independently selected ordinary native catalog manifest, duplicate precedence and Python loadout overlap need owner decisions. Loaded external catalog branches remain rejected, not silently reconstructed from mutable directories. No full #236 cutover or new research promotion. |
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

### Original objective trace and next owner decisions

The following is **partial implementation**, not objective-level completion:

| Work package | Actual disposition / remaining owner work |
| --- | --- |
| W-A0 | Owner/closure map above; broader per-scope native State and domain inventory remains open. |
| W-A1 / W-A2 | Actual room Entity and Environment elevation Field share scoped source/revision facts. Exact row/column storage permutation changes representation revision, not logical state, and existing ground consumers retain values. General typed relations, partitions, recursive refinement, semantic frame/coverage compatibility, other owner adoption and derived-index invalidation remain open. |
| W-A3 | Cadence no longer implies `stateful=True`; delayed feedback still requires retained source state. Frozen v1 identities preserved. Broader Dynamics binding/config/time/outcome and non-reference publication adoption remain open. |
| W-A4 / W-A5 | Real selected Environment + prefab resource compiler, historical reads, incremental reuse and Scenario/Experiment/native setup path. Full operators, recursive definitions and independently admitted second resource domain remain open. |
| W-A6 | Known-alias record fix and link-only closure implemented. Full controller/scheduler/inbox/native/resource closure requires owner-qualified capture/restore; current unsupported owners still fail. |
| W-A7 | Exact elevation storage permutation and room source projection retain selected semantics across independent State owners. Broader fidelity compatibility/validity remains open; no numerical equivalence, reconstruction, AMR, multi-rate solver or camera-driven physical fidelity is inferred. |
| AG-0 / AG-1 | Actual mapping above; independent subject/position/assignment/host/endpoint/source references, cardinalities and chosen organization lifetime owner remain open. |
| AG-2 / AG-3 | Independent direct topology, current callback at issue/inbox/native submission seam, edge failure/recovery and deterministic transport continuation. No grant issuer/delegation/conflict engine, relay or independent endpoint migration is claimed. |
| AG-4 / AG-5 | Existing Track/DataLink/owner observation semantics retained. Causal subordinate execution→report→role projection and persistent position/incumbent/rehosting/succession remain open. |
| AG-6 / AG-7 | Link-only closure; real host-input/automated Air share observation/action admission and native trajectory. Human identity/input event recording, policy handoff and general private-state continuation remain owner decisions. |
| AG-8 | Original ten organization outcomes are not yet one qualified end-to-end run; all eight architecture outputs retain pending identity/taxonomy/graph/lifecycle/migration decisions. No umbrella acceptance inferred from targeted tests. |
| UA0 / UA1 / UA2a | Family map plus existing exact-reference reuse; normal compiler-to-lock defect corrected without changing historical profile/cache policy. Family-complete compatibility remains open. |
| UA2b / UA3 / UA4 | Actual Environment, executing Air and strict ordinary Viz adopters; strict native catalog and trained multi-payload checkpoints remain open. |
| UA5 / UA6 | Environment lineage, exact resource retention/replacement and selected private receiver ownership; general research publication/rights and unsupported resource/model lifecycle remain owner-specific open work. |
| UA7 / UA8 | Concrete internal U4 alternatives evaluated above; optional provider implementation conditional, final cross-owner objective/migration acceptance pending. |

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
| 1 Authorized issue | Graph command relation plus optional current owner callback; independent live incumbent-issued grant still missing. |
| 2 Declared delivery | Explicit direct topology, deterministic queue/order/loss/TTL/edge failure; no relay inference. |
| 3 Subordinate execution/report | Existing actual command submission and independent Air/Naval behavior; causal execution→owner-emitted report is not established by the test-built report. |
| 4 Information provenance | Existing native Track/report owners retain their contracts; no single causal source→transport→entitled role proof yet. |
| 5 Embodiment movement | Existing physics/link range is not independent role rehosting; current host/source/endpoint rebinding remains missing. |
| 6 Failure without organization deletion | Direct edge/endpoint cancellation/recovery preserves graph and unrelated traffic. |
| 7 Prior valid task continues | Held decision cadence exists; complete independent subordinate task/current-scope continuation still missing. |
| 8 Succession | Fresh roster replacement is not authorized incumbent succession of a persistent command position; missing. |
| 9 Human/automated parity | Real Air host-input adapter shares admitted observations/actions and native trajectory; no UI or handoff claim. |
| 10 Rights-limited views | Existing field/owner admission plus negative extra-field test; broader actual organization distribution/source proof remains open. |

The eight §10 outputs map respectively to (1) this partial implementation map,
(2) unresolved independent identity/cardinality selection, (3) existing distinct
relation vocabularies but incomplete eight-family typed taxonomy, (4) unresolved
Agency-view versus independent organization lifetime owner choice, (5) existing
v1 contracts but incomplete combined identity/validity/provenance specification,
(6) unresolved incumbent/host/succession lifecycle, (7) the partial deterministic
test plan above, and (8) the retain/migrate/retire rows above. No focused sub-issue
or remote issue action is implied by maintaining this lookup.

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
