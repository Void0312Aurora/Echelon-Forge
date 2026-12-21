# Runtime Composition Baseline

Status: `2026-08-23` maintained architecture standard promoted from the accepted
bounded Cordis simulation-composition program.

Language:

- English canonical: `runtime_composition_baseline.md`
- Chinese companion: [runtime_composition_baseline.zh.md](runtime_composition_baseline.zh.md)

Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/architecture/standards/runtime_composition_baseline.md`
Owner: `architecture/runtime-composition`
Last verified: `2026-12-07` (bounded RFC #458 evidence update; original baseline scope retained)

Related authority:

- [Simulation system architecture design](simulation_system_architecture_design.md)
- [Runtime workflow and contract baseline](runtime_workflow_and_contract_baseline.md)
- Archived Cordis composition program (`docs/architecture/work/archive/cordis_simulation_composition_kernel/README.md`, retired to Git history in PRs `#355`–`#358`)

## Accepted Boundary

The maintained baseline is the repository-owned `builtin.default_compatibility`
profile on the `cpu_exact.reference` backend, retaining its frozen 94 component,
37 resolved-system and 3 kernel-system contributions. Experiment intent is lowered by
the repository stdlib Python Runtime producer, joined to owner admission, emitted as canonical
requested/resolved artifacts, revalidated by native C++, and executed only by
the native runtime. Python is an admitted caller of that native runtime; it is
not a second simulation owner.

The bounded RFC #458 implementation adds an explicitly selected
`builtin.mechanism_reference.v1` reference profile (currently 101/43/3), not a
replacement maintained default or broader production admission. Its exact
generated closed plan reuses the same native owners and backend; see the
[native reference implementation record](../work/issues/rfc458_native_reference_implementation.md).
The `2026-12-07` `p3d` checkpoint records fresh direct native/binding verification
and formal cost evidence, completing the bounded P3-P6 engineering
delivery. Aggregate validation is **not all green**: inherited cross-owner
binding-quarantine guard debt and the original partial summary remain explicit
ledger limitations, not broader production admission.
Outside this bounded exception, additional profiles/providers, CUDA parity, a
Node host, external plugin distribution and state-complete replay remain held.

## Authority Chain

The maintained direction is singular:

1. The Experiment Face owns experiment intent.
2. [`python/simulation/composition/`](../../../python/simulation/composition/) owns
   the admitted high-level default-profile lowering and repository package,
   provenance and contract value semantics.
3. Category owners admit descriptors into the versioned catalog lock. The producer
   cannot invent or privately admit model, system, backend, domain, evidence,
   or security implementations.
4. The requested and resolved low-level manifests are the producer/native
   interchange. Native code reparses and revalidates their identities and
   owner joins.
5. `build_default_simulation_composition` is the single maintained production
   entry and `build_default_simulation_composition_impl` is the single native
   model/service realization function. The documented test-only publication-
   failure wrapper delegates to that realizer. `materialize_default_world_batch_backend`
   is the maintained backend-provider materializer. The bounded reference profile
   also delegates to these same functions after exact native owner admission; it
   adds neither a service builder nor a system/implementation registry.
6. `SimulationKernel::step` and the native stage/runtime owners remain the only
   deterministic execution authority. The producer and bindings never execute a
   semantic stage callback.

## Construction And Compatibility Rules

- `SimulationKernel(std::string resolved_manifest_json)` retains the explicit
  native manifest bridge and also accepts a validated closed execution plan.
  Closed-plan hosts pin the complete generated built-in artifact for both
  profiles. The existing direct native manifest/additional-provider-factory seam
  retains its prior service-extension admission; it is not broader facade admission.
- `SimulationKernel()` is retained for established C++/Python diagnostics and
  compatibility callers, but explicitly supplies the generated default closed
  execution plan to the same construction path as an explicit default-plan caller.
  `RuntimeFacade` and `WorldBatchRuntime` default constructors do likewise.
  Empty input must never mean
  "select a hidden default."
- Complete registration uses `register_selected_contributions`. Reference
  bootstrap preserves the default 94-component/40-system prefix, then registers
  common state-transfer reflection and the existing `SimObject` cleanup tag
  before the seven reference component types. The tag is not a new manifest
  contribution; default registration order and 94/37/3 identity stay unchanged.
  Raw reference fixtures use this same bootstrap, and default-world operations
  must not implicitly register reference types through an unguarded `has<T>`.
- `WorldBatchRuntime` is an internal native-backend wrapper. Maintained host
  code enters through `RuntimeFacade`, whose concrete backend is selected only
  by the admitted backend-provider catalog.
- A constructor, setter, binding, package, or environment variable must not
  become another model/service/system/backend composition truth source.
- Explicit facade selection validates the closed plan and its owner joins, then
  admits its resolved manifest before materializing worlds. The same validated
  immutable selected contribution view governs registration and executable-graph
  hashing; facade evidence checks those realized identities against its admitted
  plan anchors. A profile name or self-consistent caller hash is not admission.
- The test-only publication-failure seam must use the generated default
  artifact and the shared native realizer. It may inject only the named staged
  publication failure and must not become a runtime configuration surface.
- The retired model replacement setters must remain absent. A future
  replacement protocol requires an owner-approved lifecycle/rebuild contract;
  reintroducing an ad hoc setter is forbidden.

## Graph, Lifecycle, And Evidence Rules

- Owner-derived contribution registries and the admitted catalog lock own
  component/system/provider membership; file or package discovery does not grant
  admission. The Engine [declaration rows](../../../src/core/engine/system_contribution_registry_rows.inc)
  supply both actual native registration and generated Python structural
  metadata, while native admission remains independent.
- Realization is deterministic, transactional, generation-checked, and
  reverse-disposed. Failed construction cannot publish partial services.
- Truth-affecting rebuild is allowed only at its declared barrier and is closed
  after raw-world exposure or world mutation according to the native lifecycle
  contract.
- Maintained evidence binds request, catalog lock, profile projection,
  requested/resolved manifests, provider versions, executable graph, backend,
  worlds/scopes, and the native execution owner. Replay/comparison fails closed
  on unexplained mismatch.
- Host parity compares native-direct and local Python callers with frozen
  semantics and separately approved performance budgets. Caller language does
  not alter execution ownership.

## Security And Extension Rule

The accepted security boundary is repository-built and owner-admitted code with
sealed package provenance. External native artifacts are not admitted by this
baseline. Signing, distribution, ABI trust, sandboxing, remote catalogs, and
marketplace policy require a separately approved security program.

## Held Residuals

| Residual | Owner | Activation gate |
| --- | --- | --- |
| Node host adapter | `interfaces/node` | explicit approved host use case and dispatch admission |
| broader profiles/providers | `architecture/runtime-composition` plus category owners | owner admission and profile/provider parity evidence |
| CUDA backend parity | `runtime/backend` | separate exact-runtime CUDA admission and parity gate |
| external plugin distribution/signing | `owner.security` | authenticity, ABI, distribution, and trust policy |
| complete state replay | `runtime/evidence` | state-complete replay contract beyond composition compatibility |

Held residuals cannot weaken the default producer/native path and are not
implicitly accepted by future use of the word "plugin" or "Cordis."

## Current Verification And Historical Evidence

The maintained stdlib CLI is [runtime_composition_artifacts.py](../../../tools/maintenance/runtime_composition_artifacts.py).
From the repository root, `python -S -B -m tools.maintenance.runtime_composition_artifacts generate`
refreshes the dependency-ordered checked-in graph; use `check` to verify exact
product bytes and the actual package handoff, or `produce` with an explicit
package descriptor and output directory for the ten-file native handoff. See the
[maintenance instructions](../../../tools/maintenance/README.md). The first
seven interchange artifacts retain their existing contract bytes/values; the
three package provenance/diagnostics/producer-metadata outputs identify the
actual Python sources/interpreter and use `dependency_lock: null`, not npm
provenance. The production Node/Cordis package is retired; the independent
Node authority oracle remains test-only, and native Authority qualification
cannot replace production admission. Serialized historical host tokens and
fixture values remain unchanged where required by existing contracts.

These implementation locations do not by themselves grant new production
admission. The [implementation reference](../../reference/architecture/composition_migration.md)
links the accepted migration disposition in #558 separately from the current owner contracts.

The aggregate host-parity and migration-closure generators retired in #356.
Their former Windows measurements, budget, semantic reference, and sealed closure
remain byte-for-byte in Git history at commit
`4960c26978f5084ec7aa3f08e1677f1df3bb7413`:

- [Windows native/Python parity measurement](https://github.com/Void0312Aurora/Echelon-Forge/blob/4960c26978f5084ec7aa3f08e1677f1df3bb7413/tests/architecture/composition/fixtures/default_runtime_host_batch_parity.windows_msvc.v1.json)
- [Original measurement budget](https://github.com/Void0312Aurora/Echelon-Forge/blob/4960c26978f5084ec7aa3f08e1677f1df3bb7413/tests/architecture/composition/fixtures/default_runtime_host_batch_parity_budget.v1.json)
- [Original semantic reference](https://github.com/Void0312Aurora/Echelon-Forge/blob/4960c26978f5084ec7aa3f08e1677f1df3bb7413/tests/architecture/composition/fixtures/default_runtime_host_batch_semantic_reference.v1.json)
- [Original sealed migration closure](https://github.com/Void0312Aurora/Echelon-Forge/blob/4960c26978f5084ec7aa3f08e1677f1df3bb7413/tests/architecture/composition/fixtures/default_runtime_composition_migration_closure.v1.json)

These are historical records, not current fixtures or supported report formats.
The unused aggregate schemas retired with those assets; old measurements are not
re-sealed as new validation. The maintained tree keeps no dated archive copies.

The maintained native composition test emits
`echelon_forge.runtime_host_batch_native_probe.v3` when
`EF_COMPOSITION_PARITY_REPORT_PATH` selects an output path. This native-only
report retains the two-world action/window witness separately from
`measurement_semantic`, the actual 32-world measurement workload: the same seeds,
setup, single worker, three warmup steps, 20 measured steps without explicit pilot
actions, and five reset cycles. A discarded preflight precedes the measured run;
both must match all 32 projected kinematic/health observations at setup, after
warmup and stepping, and before/after each reset. Only reset comparisons omit
entity IDs because reset changes incarnations. Observation capture stays outside
timed regions. Cross-revision comparisons must compare these full values before
drawing cost conclusions; the smaller witness alone does not establish parity
for the measured workload. Prior v2 reports retain that limitation unchanged.
This is not a full-state/sensor equivalence proof, newly measured Python/native
aggregate, or a budget verdict.

Changes to this baseline require the relevant owner, current producer-generated
composition evidence, Runtime producer/native vertical conformance, focused native/Python
tests, and documentation/link validation.

## RFC #458: Entity-level mechanism composition (bounded implementation checkpoint)

[RFC #458](https://github.com/Void0312Aurora/Echelon-Forge/issues/458) adopts
entity-level heterogeneous mechanism selection as the target architecture. This
section retains the migration direction and records the bounded reference
exception above. It does not activate a broader production profile, retune
existing algorithms, cut over the unit database, or extend production profile admission.
Bounded P3-P6 engineering delivery is complete on fresh direct verification and
recorded cost evidence, not issue closure. The
[bilingual implementation/evidence record](../work/issues/rfc458_native_reference_implementation.md)
owns detailed results and the inherited aggregate guard disposition;
broader production admission remains a separate owner decision.

- Runtime Composition admits versioned implementations and shared resources;
  entity materialization selects a resolved mechanism plan from that admitted
  set. A profile is a preset, not an exhaustive enumeration of legal plans.
- Keep provider/service lifetime distinct from entity binding and mutable state.
  Share immutable implementation resources and structurally identical resolved
  plans where their execution contract permits. Do not add an entity provider
  scope without a concrete resource-lifetime requirement.
- Resolve and bind before publication. Native owners validate implementation,
  parameter, dependency and backend compatibility; the requested/resolved
  identity must bind actual selections and dependencies. The producer cannot admit
  descriptors on behalf of their owners.
- Keep the native runtime and realized Flecs topology authoritative. Preserve
  frozen default-profile evidence and generation/rollback rules; no replacement
  setter, second scheduler or interpretation of unadmitted graphs is introduced.

Entity materialization follows the [platform blueprint ADR](platform_blueprint_assembly_adr.md).
Port, state and clock semantics follow the [mechanism ports ADR](typed_mechanism_ports_adr.md).
Coordinate contribution-manifest changes with #392; derive structural invariants
from the admitted registry without removing frozen-profile identity checks.

### Typed materialization preflight (historical P3 prerequisite, retained)

Both typed facade setup surfaces and direct native typed setup carry the supplied
resolved plan to the existing factory. Serialized `admitted` flags and content
digests are claims, not native execution authority. The factory compares the
complete capability semantics with its actual selected definition and issues an
owner-local immutable snapshot; preflight and consumption remain inside one
kernel composition operation. Content definition references retain their P2
provenance meaning: this capability comparison does not attest that a content
digest identifies the currently loaded native definition.

Expected typed preflight rejection occurs before entity reservation or stable
serial allocation and leaves the batch healthy. Once materialization begins,
factory, observer and callback failures retain the existing batch fault fence,
including an admission-error type thrown in that later phase. Facade setup may
already have reset or populated the world before checking each typed request;
this is not an all-or-nothing world setup guarantee.

At that preflight checkpoint, nonempty mechanism bindings remained fail-closed.
That remains the default/generic validator boundary; only the exact selected
reference owner now lowers its closed package as described below. The historical
preflight evidence is not native mechanism execution or P3 completion evidence.

### Bounded reference delivery (2026-12-07; p3d direct verification recorded)

- The explicit `builtin.mechanism_reference.v1` closed plan selects the unchanged
  default contribution prefix plus seven reference components and six systems;
  the three kernel systems and `cpu_exact.reference` backend are shared. Native
  admission pins the complete reference resolved artifact, not merely its name,
  contribution count or resealed caller identity.
- The existing `StageNodeManifest` catalog has a profile-selected maintained
  view: no-argument/default remains three entries, reference appends six for
  nine. The admitted profile is retained even in a zero-world batch. The bounded
  owner projector reuses the existing non-executing qualification adapter with
  native DTO snapshots and an explicit realized-order mapping; it grants no
  execution admission. Scratch flows are packets/reset obligations, and only
  the terminal reference publisher declares persistent business-state writes.
  Clock metadata remains advisory, not a second scheduler.
- The existing factory owns admission and materialization of `ReferencePhysicsBody`.
  Exactly one room, heated-room or drag binding owns each entity footprint;
  heterogeneous entities coexist in one world with independent parameters/state.
  No raw-world Python binding or callback executes the mechanism business logic.
- Static recursive heated-room lowering pins the complete child/parent graph
  identity and yields one terminal publication. Six native systems are serially
  phase-chained after `PostUpdate`; fresh environment inputs come from
  `IEnvironmentModel`. Thermal explicit Euler and drag semi-implicit Euler have
  explicit finite/positive timestep and bounded stability guards.
- All reference candidates validate before existing scalar/vector fields commit.
  This transaction covers the reference package, not earlier default systems,
  later callbacks or all-world setup rollback. `FailureState` records faults inside
  Flecs callbacks; the kernel reports them after `progress`, preserving the
  existing batch fault fence and reset contract.
- Batch reset advances its episode/batch generation without recreating world
  composition/provider scopes; unchanged composition evidence and world-instance
  records are expected. Shrink/destruction and regrowth create new scope instances.
- Source cleanup retires five unused default registry APIs and the unused
  provider-side `validate_default_simulation_composition_manifest` validator.
  Partial registration stays internal; the component helper still consumed by
  13 native fixture files keeps its name and delegates to the selected default
  helper. This removes unused duplicate surfaces, not algorithms or maintained
  callers. Shared default construction alone is not a P6 parity/cost verdict.
- Manual exact trace/direct-stage/replay-clock paths and native snapshot/fork have
  no reference admission and remain fail-closed. Model/state hot replacement is
  not admitted. Default compatibility behavior and its historical evidence remain
  frozen; the fresh native, binding, bounded default-path parity and cost records
  retain their own build/workload scope in the implementation ledger.

The `2026-12-07` `p3d` build verified immutable code revision
`4401e4941f99b762629b4968d821cc20b9327d80`, source tree
`99d640f3b019408c2a79597aad40a44713459e3f`. RFC #458 direct gates passed:
native normal/randomized regressions, composition/admission/execution/facade and
binding checks, realized topology/qualification, and the selected CTest gates.
Formal shared-process and fresh-process cost runs completed successfully;
construction, step, memory and throughput records compare same-build baselines,
not equivalent-physics speedups or arbitrary acceptance thresholds. Strict
cost-summary checks completed with zero errors; detailed inputs/results belong in the
[implementation ledger](../work/issues/rfc458_native_reference_implementation.md#verification-and-cost-evidence-ledger).

This completes bounded P3-P6 engineering delivery, not an all-green aggregate
pipeline. Isolated pre-implementation and frozen-source runs reproduced the same
binding-quarantine failures against byte-identical relevant files; they are
inherited cross-owner contract/guard debt, not repaired by weakening a guard,
allowlist or expected count. The original `p3d` summary remains partial, including
an obsolete nonexistent header-selector input rather than a native build failure;
follow-up proof and exact dispositions belong in the ledger, not a global pass claim.
Default parity combines the frozen 94/37/3 identities and registration prefix,
same-build implicit/explicit entry-point checks, and maintained regressions;
no old-binary differential, cross-platform replay, third-party replacement or
broad physical calibration was performed or implied. Subsequent documentation-only
edits do not constitute a fresh native build. Earlier `p3b` failure, `p3c` partial
checks/interruption and the failed cost smoke remain historical attempts, not
results for this code revision. Broader production signoff is still separate.

### Migration and admission sequence

1. Review these three coordinated standards (P0).
2. Admit one bounded alternative CPU reference composition and define entity
   bindings through the existing materialization path (P1/P2).
3. Lower selected typed contracts into the native execution graph (P3), proving
   realized order, publication and failure semantics.
4. Qualify heterogeneous entities, parameter/state isolation, recursive
   composition and environment input with generic non-combat synthetic fixtures
   (P4/P5). Establish a second benign consumer before generalizing. Measure
   construction cost, step cost, memory and throughput against the baseline.
5. Migrate the default path only with parity evidence and retire superseded
   adapters after their consumers have migrated (P6).

Broader production admission remains a separate owner decision. Neither the
static frontend nor this direction changes CUDA, external artifact trust,
run-time hot replacement or existing production model behavior. If a second
consumer does not justify the abstraction, retain the bounded proof instead of
adding a general execution framework.
