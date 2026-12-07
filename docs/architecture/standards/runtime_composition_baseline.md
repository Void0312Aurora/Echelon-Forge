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
Last verified: `2026-08-23`

Related authority:

- [Simulation system architecture design](simulation_system_architecture_design.md)
- [Runtime workflow and contract baseline](runtime_workflow_and_contract_baseline.md)
- [Archived Cordis composition program](../work/archive/cordis_simulation_composition_kernel/README.md)

## Accepted Boundary

The maintained baseline is the repository-owned `builtin.default_compatibility`
profile on the `cpu_exact.reference` backend. Experiment intent is lowered by
the repository Cordis producer, joined to owner admission, emitted as canonical
requested/resolved artifacts, revalidated by native C++, and executed only by
the native runtime. Python is an admitted caller of that native runtime; it is
not a second simulation owner.

This standard does not admit additional profiles, providers, CUDA parity, a
Node host, external plugin distribution, or state-complete replay.

## Authority Chain

The maintained direction is singular:

1. The Experiment Face owns experiment intent.
2. `@echelon-forge/cordis-runtime` owns the admitted high-level default-profile
   lowering and repository package/provenance layer.
3. Category owners admit descriptors into the versioned catalog lock. Cordis
   cannot invent or privately admit model, system, backend, domain, evidence,
   or security implementations.
4. The requested and resolved low-level manifests are the producer/native
   interchange. Native code reparses and revalidates their identities and
   owner joins.
5. `build_default_simulation_composition` is the single admitted production
   entry and `build_default_simulation_composition_impl` is the single native
   model/service realization function. The documented test-only publication-
   failure wrapper delegates to that realizer. `materialize_default_world_batch_backend`
   is the maintained backend-provider materializer.
6. `SimulationKernel::step` and the native stage/runtime owners remain the only
   deterministic execution authority. Cordis and bindings never execute a
   semantic stage callback.

## Construction And Compatibility Rules

- `SimulationKernel(std::string resolved_manifest_json)` is the explicit native
  manifest bridge.
- `SimulationKernel()` is retained for established C++/Python diagnostics and
  compatibility callers, but it must explicitly supply the generated default
  resolved artifact to the same native builder. Empty input must never mean
  "select a hidden default."
- `WorldBatchRuntime` is an internal native-backend wrapper. Maintained host
  code enters through `RuntimeFacade`, whose concrete backend is selected only
  by the admitted backend-provider catalog.
- A constructor, setter, binding, package, or environment variable must not
  become another model/service/system/backend composition truth source.
- The test-only publication-failure seam must use the generated default
  artifact and the shared native realizer. It may inject only the named staged
  publication failure and must not become a runtime configuration surface.
- The retired model replacement setters must remain absent. A future
  replacement protocol requires an owner-approved lifecycle/rebuild contract;
  reintroducing an ad hoc setter is forbidden.

## Graph, Lifecycle, And Evidence Rules

- Owner-derived contribution registries and the admitted catalog lock own
  component/system/provider membership; file discovery and Cordis package
  discovery do not grant admission.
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
| Node host adapter | `interfaces/node` | explicit approved host use case and P6-B dispatch |
| broader profiles/providers | `architecture/runtime-composition` plus category owners | owner admission and profile/provider parity evidence |
| CUDA backend parity | `runtime/backend` | separate exact-runtime CUDA admission and parity gate |
| external plugin distribution/signing | `owner.security` | authenticity, ABI, distribution, and trust policy |
| complete state replay | `runtime/evidence` | state-complete replay contract beyond composition compatibility |

Held residuals cannot weaken the default producer/native path and are not
implicitly accepted by future use of the word "plugin" or "Cordis."

## Executable Governance

The P8 closure record is
[`default_runtime_composition_migration_closure.v1.json`](../../../tests/architecture/composition/fixtures/default_runtime_composition_migration_closure.v1.json).
It is regenerated and validated by
[`runtime_composition_migration_closure.py`](../../../tools/maintenance/runtime_composition_migration_closure.py).
The guard inventories maintained callers, binds the accepted authority hashes,
proves the retired surfaces absent, and rejects re-sealed authority, caller,
setter, residual-owner, or Node-admission forgery.

Changes to this baseline require the relevant owner, regenerated closure
evidence, Cordis/native vertical conformance, focused native/Python tests, and
documentation/link validation.

## RFC #458: Entity-level mechanism composition (implementation direction)

[RFC #458](https://github.com/Void0312Aurora/Echelon-Forge/issues/458) adopts
entity-level heterogeneous mechanism selection as the target architecture. This
section specifies the migration boundary; it does not activate an alternative
production profile or change the accepted boundary above.

- Runtime Composition admits versioned implementations and shared resources;
  entity materialization selects a resolved mechanism plan from that admitted
  set. A profile is a preset, not an exhaustive enumeration of legal plans.
- Keep provider/service lifetime distinct from entity binding and mutable state.
  Share immutable implementation resources and structurally identical resolved
  plans where their execution contract permits. Do not add an entity provider
  scope without a concrete resource-lifetime requirement.
- Resolve and bind before publication. Native owners validate implementation,
  parameter, dependency and backend compatibility; the requested/resolved
  identity must bind actual selections and dependencies. Cordis cannot admit
  descriptors on behalf of their owners.
- Keep the native runtime and realized Flecs topology authoritative. Preserve
  frozen default-profile evidence and generation/rollback rules; no replacement
  setter, second scheduler or interpretation of unadmitted graphs is introduced.

Entity materialization follows the [platform blueprint ADR](platform_blueprint_assembly_adr.md).
Port, state and clock semantics follow the [mechanism ports ADR](typed_mechanism_ports_adr.md).
Coordinate contribution-manifest changes with #392; derive structural invariants
from the admitted registry without removing frozen-profile identity checks.

### Typed materialization preflight (P3 prerequisite)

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

Nonempty mechanism bindings remain fail-closed until their implementations,
parameters, dependencies, scheduler lowering and publication are owner-admitted.
This prerequisite is not evidence of native mechanism execution or P3 completion.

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
