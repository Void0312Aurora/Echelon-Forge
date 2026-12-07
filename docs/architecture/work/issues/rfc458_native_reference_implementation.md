# RFC #458: bounded native reference implementation

Language:
- English canonical: `rfc458_native_reference_implementation.md`
- Chinese companion: [rfc458_native_reference_implementation.zh.md](rfc458_native_reference_implementation.zh.md)

Document kind: `implementation-checkpoint`
Lifecycle: `in-progress`
Canonical: `docs/architecture/work/issues/rfc458_native_reference_implementation.md`
Owner: `architecture/runtime-composition` with mechanism/content/runtime owners
Source review: `2026-12-07`, current worktree; not a fresh-build verification date

## Status and authority

This record describes the current source boundary for
[RFC #458](https://github.com/Void0312Aurora/Echelon-Forge/issues/458), not completed
P3-P6 admission or measured results. The next reviewed source freeze and HEI
checkpoint (`p3d`) are pending; `57067f8c2` is a historical build target, not the
current verification identity. Native execution, bindings, compatibility and costs below are
**pending**. A closed RFC issue is not implementation completion or owner signoff.
Do not promote source tests, old binaries or historical qualification measurements
to evidence for this implementation.

Historical attempts remain separate: `p3b` failed; `p3c` recorded 77 staged checks
(70 green, 7 red) before a `BrokenPipe` interruption. Its cost smoke also failed
and produced no accepted formal metrics. These partial records do not verify the
current source or close a phase. The next source/build identity and final
native/binding/cost records must be recorded before changing the pending gates.

The coordinated standards remain authoritative:
[runtime composition baseline](../../standards/runtime_composition_baseline.md),
[typed mechanism ports ADR](../../standards/typed_mechanism_ports_adr.md), and
[platform blueprint assembly ADR](../../standards/platform_blueprint_assembly_adr.md).
Their prior checkpoints, test results and costs retain their original scope.
The general authoring projections remain qualification-only and the ADRs remain
proposed; only the explicitly bounded native reference package is described here.

## Explicit profile and one native authority chain

Counts below mean component / resolved-system / kernel-system contributions;
they are not a claim that every contribution installs exactly one Flecs node.

| Selection | Current source boundary |
| --- | --- |
| `builtin.default_compatibility` | Maintained default, frozen **94/37/3**; default algorithms and behavior unchanged. |
| `builtin.mechanism_reference.v1` | Explicit bounded reference profile, currently **101/43/3**, preserving the default prefix and adding seven components/six systems. |
| Backend | Both use the maintained `cpu_exact.reference` backend and existing backend provider. No CUDA parity claim. |

The reference
[generated closed execution plan](../../../../src/runtime/contracts/composition/mechanism_reference_execution_plan.v1.generated.h)
is selected explicitly through the
[facade constructor](../../../../src/runtime/facade/runtime_facade.cpp).
The [authority validator](../../../../src/runtime/contracts/authority/runtime_authority_contract.cpp)
checks the closed-plan shape, canonical wrapper, hashes and owner joins. Native
[profile admission](../../../../src/runtime/providers/default_simulation_provider_catalog.cpp)
then compares the **complete** parsed reference resolved artifact with its
generated owner artifact, including provider configuration and graph metadata.
A profile string, count, resealed hash or caller `admitted` flag is not admission.
The [core closed-plan bridge](../../../../src/core/engine/default_executable_composition_graph.cpp)
pins the complete generated built-in owner artifact for **both** facade-selected
profiles. The existing legacy native provider-extension seam retains its own
admission behavior; it does not become broader facade closed-plan admission.

The admitted plan follows the existing facade → backend provider →
`WorldBatchRuntime` → `SimulationKernel` path. It uses
`build_default_simulation_composition` / `build_default_simulation_composition_impl`,
the existing service catalog, `IUnitFactory` / `DefaultUnitFactory`, and native
Flecs functions. The immutable
[selected contribution view](../../../../src/core/engine/system_contribution_registry.cpp)
is validated against native function mappings and the resolved graph; that same
selection drives registration and
[executable-graph hashing/topology diagnostics](../../../../src/core/engine/simulation_kernel_systems.cpp).
[Facade evidence](../../../../src/runtime/facade/runtime_facade_composition_evidence.cpp)
compares realized world identities with the admitted closed-plan anchors rather
than silently substituting default-profile constants.

The reference selection remains attached when a batch is resized from zero,
shrunk and recreated, or reset. `reset_batch` advances the batch generation but
retains each world's composition/provider scope: equal composition evidence
hashes and `world_instances` before/after reset are expected. Shrink/destruction
and regrowth instead create new provider-scope instance IDs. Zero-world evidence
still reports no realized worlds. The source includes coverage for these
boundaries; fresh execution is pending.
There is no new interpreter, mechanism dispatcher, scheduler, provider scope,
schema/implementation registry, or second execution owner. Python only authors
data and invokes the maintained native facade; a raw-world binding/callback is
not the mechanism business execution path.

Default `RuntimeFacade`, `WorldBatchRuntime` and `SimulationKernel` constructors
explicitly delegate to the generated default closed execution plan and the same
path as an explicit default-plan caller. This is shared-path construction, not
default physics retuning, database migration or Cordis production-profile cutover.

Flecs caches C++ component IDs across worlds. The unified
[`register_selected_contributions`](../../../../src/core/engine/system_contribution_registry.cpp)
bootstrap installs the unchanged 94-component/40-system default prefix, its
common state-transfer reflection schema, then `ecs.component<SimObject>()`,
before appending seven reference types and six systems. `SimObject` is the
existing lifecycle cleanup tag, not a new manifest contribution or a change to
default registration order. Claiming its shared ID first prevents a spawned
motion entity's cleanup tag from aliasing `ThermalModel` in a later world.
The raw execution fixture uses the same complete bootstrap and disables unrelated
installed tasks, retaining the real phase chain. Mixed-profile tests exercise both
construction orders, destruction/recreation and real typed motion spawn/step.
Default-world kinematics checks guard by admitted profile before any reference
`has<T>` lookup, avoiding implicit reference-type registration. These source
regressions still require fresh aggregate HEI verification.

P6 source cleanup removes five unused default registry helpers
(`default_component_contributions`, `default_system_contributions`,
`kernel_system_contributions`, `validate_default_contribution_graph`, and
`register_default_system_contributions`) and the unused provider-side
`validate_default_simulation_composition_manifest` validator. Partial registration
helpers are implementation-internal. The still-used
`register_default_component_contributions` keeps its name for 13 native fixture
files and delegates to the selected default component helper, not a duplicate
registration loop. This cleanup and shared default construction do not retune
algorithms or establish P6 parity, cost acceptance or phase completion.

This remains exact-artifact native lowering. The bounded six-node qualification
bridge described below does not admit arbitrary authored graphs, arbitrary
sampling epochs, query-cache sharing, or third-party model substitution.

## Entity admission and the unique footprint

The [Python author](../../../../python/mechanisms/reference_physics.py) defines
three closed, benign graphs:

| Graph ID | Entity-local state | Allowed parameter overrides |
| --- | --- | --- |
| `reference_physics.room_temperature.v1` | Thermal model/state/workspace | `wall_heat_flow.conductance_w_per_k`; `thermal_integrate.thermal_capacity_j_per_k`, `initial_temperature_k`. |
| `reference_physics.heated_room.v1` | One thermal model/state/workspace after static recursive lowering | Only `heater_source.power_w`; exact room-child defaults stay graph-bound. |
| `reference_physics.linear_drag.v1` | Motion model/state/workspace, with existing pose/velocity publication projections | `linear_drag_force.drag_coefficient_kg_per_s`; `motion_integrate.mass_kg`. Initial pose/velocity come from spawn placement. |

The only admitted native footprint is owner-provided `ReferencePhysicsBody` with
**exactly one** of those complete bindings per entity. Room, heated-room and drag
entities may coexist in the same world; different parameters may share structure
but not mutable state, step scratch or binding identity. A single entity does not
combine thermal and motion footprints, and binding reference motion to a legacy
aircraft does not acquire its force/pose ownership.

[Structural DTO validation](../../../../src/runtime/contracts/platform_capability_contracts.h)
does not itself grant execution. Default/generic validation retains its rejection
of nonempty mechanism bindings. Under the explicit reference selection,
[`DefaultUnitFactory::admit_spawn_plan`](../../../../src/models/core/default_unit_factory.h)
checks current factory capability semantics and invokes the
[reference admission owner](../../../../src/models/physics/reference_physics_admission.h).
The existing factory mints an immutable owner-local
[`AdmittedSpawnPlan`](../../../../src/core/interfaces/unit_factory.h), including
lowered model parameters and the supplied resolved-plan evidence. The
[kernel](../../../../src/core/engine/simulation_kernel.cpp) performs preflight before
entity reservation/stable-serial allocation, then consumes that token during
factory materialization within the same composition operation. The binding is not discarded by
re-resolving a type-name-only default.

Expected preflight errors leave the batch healthy and publish no requested entity.
After reservation/materialization begins, factory, observer and callback failures
retain the existing batch fault fence, even if they use an admission-error type.
Facade setup may already have reset a world or created earlier entities; it is
not an all-or-nothing setup transaction.

Type-name-only spawn of `ReferencePhysicsBody` fails. Loading definitions may not
overwrite this owner-provided definition. Legacy
[`try_set_entity_kinematics`](../../../../src/core/engine/world_batch_runtime.cpp)
returns false before mutation for reference model entities: otherwise a new
environment-query pose could coexist with stale motion state and be overwritten
at publication. No model/state/factory-definition hot replacement is admitted.

## Parameter bytes, graph closure and recursive lowering

[`MechanismBindingReference`](../../../../python/mechanisms/ports.py) uses the
Python author's sorted, compact UTF-8 JSON encoder with finite values and no
insignificant whitespace. The native owner hashes the **supplied parameter bytes**
before numeric conversion; it does not hash a double-roundtripped reserialization.
Native parsing accepts compact ordered-unique JSON objects with allowed finite
numeric fields. That is not certification of the Python encoder's exact lexical
canonical form: integer `750`, float `750.0` and finite exponent `7.5e+02` may
produce the same effective model value and **different** parameter/binding digests.
Booleans, unknown model parameters and out-of-range/nonfinite values fail admission.
This bounded parameter surface does not change the integer-only composition-v1
configuration canonicalization contract.

The native owner pins the complete generated graph SHA-256 closure, not only
implementation IDs. The closure includes node/edge structure, ports, schema,
units/frames, freshness, prior-state feedback, state ownership, clocks, defaults
and composite boundary bindings. The
[generated graph artifact](../../../../src/runtime/contracts/mechanisms/reference_physics.v1.generated.h)
alone grants no execution rights. Changes require deliberate native owner pins
and review; regeneration is not automatic native admission.

Heated-room verifies the exact room child, derived composite reference, public
input/output bindings and native stage mapping. Its immutable heater source is
folded into thermal parameters and its room child lowers statically to existing
native thermal stages. There is **one terminal publish**, not nested runtime graph
interpretation or publication twice. The parent binding identity retains heater
power; the child graph digest retains its defaults and dependencies.

## Realized order, environment and numerical boundary

The [six native reference systems](../../../../src/systems/physics/reference_physics_systems.cpp)
are chained with explicit Flecs phase dependencies:

`PostUpdate → EFReferenceSampleEnvironment → EFReferenceThermalFlow →
EFReferenceThermalIntegrate → EFReferenceMotionForce →
EFReferenceMotionIntegrate → EFReferencePublish`.

Contribution ordinals bind native factories; actual phase dependencies govern
normal `progress`. This is serial fixed-step execution, not multirate scheduling
inferred from advisory clock metadata.

The existing [StageNodeManifest catalog](../../../../src/runtime/contracts/stage_node_manifest_registry.h)
now has an owner-selected profile view: no-argument/default enumeration retains
the same three maintained entries; reference appends six, giving nine maintained
entries. `WorldBatchRuntime` retains the admitted profile and exports its catalog
even with zero worlds; that metadata is not realized-world evidence. The Python
closed-plan constructor overload on this internal wrapper permits metadata
inspection, not a replacement for the maintained facade business path.

The [owner-specific Python projector](../../../../python/mechanisms/reference_physics.py)
reuses `project_stage_manifest_qualification` with native manifest DTO snapshots
and an explicit, separately supplied native-system pipeline order. It pins the
closed graph and checks owner/packet/publication contracts; its result remains
`qualification_only=true, executable=false`. Only `reference.publish.v1` declares
persistent business-state/projection writes. The five non-publishers describe
scratch through typed packets/read snapshots; sampling resets entity-local
workspace at `reference_step_reset`. The failure latch is diagnostic control
state, not another business publisher. Heated-room projects its exact pinned room
child after static heater folding, not a seventh runtime system or an executed
parent graph. The binding test obtains detached native catalog DTOs from a
zero-world batch and realized order from a separately executing facade with the
same admitted profile; it does not claim that both share one world instance.
Native catalog freshness and realized order still need the new checkpoint's
runtime tests; advisory clock declarations alone prove neither.

Source tests compare 16 fixed steps with changing wind after seed-42 reset,
reversed entity allocation and fresh-kernel construction, keyed by binding rather
than numeric entity ID. They compare published thermal/motion state, publication
indices and pose/velocity projections exactly. A separate selected-kernel test
joins the resolved six-node owner mapping to unique installed nodes and filtered
candidate/active pipeline order. Raw execution tests mutate the environment in
`PostUpdate` and inspect ready candidates before publish while prior state remains
visible. These are executable source oracles, not claims that the next aggregate
HEI run has passed them or that cross-platform floating-point replay is proven.

Sampling epoch is `reference_package_step_start_after_post_update`: the sampling
phase makes fresh `IEnvironmentModel::get_atmosphere_at` queries at each entity's
current local-ENU placement. Temperature is Kelvin and wind is local-ENU m/s.
These are inputs from the existing environment service, not configuration values,
a global pre-update environment snapshot, or a new environment owner. The API has
no separate time argument; sampling uses the service state visible in that phase.

For `h = dt_seconds`, previous committed temperature `T`, fresh ambient `Ta`,
conductance `G`, capacity `C` and heater power `P`, thermal explicit Euler is
`Q = G*(Ta-T)` and `T_next = T + h*(Q+P)/C`.
For drag coefficient `b`, mass `m`, velocity `v`, wind `w` and position `x`,
`F = -b*(v-w)`, `v_next = v + h*F/m`, `x_next = x + h*v_next`;
the position update is semi-implicit, not old-velocity explicit Euler.

Guards require finite positive `h`, positive capacity/mass, nonnegative
conductance/drag/heater, valid finite prior/input/candidate values, and an
unexhausted publication index. Thermal requires finite `h*G/C <= 1`; drag requires
finite `h*b/m <= 1`, the package's bounded passive/nonoscillating contract.
Admission checks model parameters; runtime checks `dt` against the selected
model. These checks are not physical calibration or timestep-invariance evidence.

## Publication and failure scope

Only entity-local workspace changes during sample/compute/integrate. The final
publisher validates **all thermal and motion candidates** and prepares existing
state/projection pointers before committing any reference entity. Its commit
tail only assigns existing scalar/Vec3 fields and increments publication indices;
there are no child calls, allocations, queries or structural ECS writes in that tail.
An invalid later entity therefore leaves every reference published state/index
unchanged, although uncommitted scratch may have changed.

This is a **reference-package** publication transaction. Earlier default systems
may already have committed work; later callbacks/OnStore work and complete facade
setup are outside it. It is not default-world, batch-wide or arbitrary callback
rollback.

Native callbacks fence child exceptions as well as query/iteration errors within
Flecs. Persistent world `FailureState` latches the first fault without propagating
a C++ exception through Flecs callbacks; the scalar latch remains authoritative
even if diagnostic text allocation fails. `SimulationKernel::step` checks it
before retry and after `progress`, then raises into the existing
`WorldBatchRuntime` batch fault/poison fence. Retry does not silently advance a
latched kernel. Existing reset removes simulation entities, clears the latch and
restarts episode clock/serial identity; it does not claim rollback of failed work.

## Explicitly excluded paths

- [Manual exact trace, direct-stage execution and replay clock restoration](../../../../src/core/engine/exact_stage_inventory.cpp)
  remain admitted only for default compatibility and fail closed for reference.
- [Native world snapshot export/restore](../../../../src/core/engine/native_world_state_codec.cpp)
  has an explicit reference-profile gate before lazy reflection/query/state
  writes; restore returns false early. Empty reference worlds do not bypass it.
  Native snapshot facts/fork are not reference admission: snapshot facts throw,
  while the valid-horizon facade fork path catches clone failure and returns an
  empty branch (`nullptr`). Separately,
  [scenario serialization](../../../../src/core/engine/native_scenario_settings_codec.cpp)
  checks `factory->has_only_builtin_definitions()`; the reference-enabled
  `DefaultUnitFactory` returns false. `restore_scenario_settings` has no matching
  explicit profile gate: it decodes and applies environment settings/tuning.
  That narrower restore function is not a reference state-complete world codec
  or fork/replay proof.
- No raw binding business execution, live graph interpreter, external artifact
  distribution, new registry, model/state hot replacement, database cutover,
  default algorithm retuning or broader Cordis profile/provider admission.

## Verification and cost evidence ledger

Source implementation is not a completed phase gate:

| Phase | Source-implemented bounded slice | Fresh HEI evidence / phase decision |
| --- | --- | --- |
| P3 | Exact profile/closed-plan admission, factory-owned entity lowering, six Flecs systems and reference publication/fault fence. | **pending** — build, realized topology, equations and fault tests; no P3 completion claim. |
| P4 | Heterogeneous reference entities in one world, independent parameters/state and spawn placement. | **pending** — native/facade execution and owner review. |
| P5 | Static recursive heated-room lowering with one publisher; second benign drag consumer; fresh environment input and runtime guards. | **pending** — recursive/consumer qualification, native behavior, costs and owner review. |
| P6 | Default constructors use the explicit generated default closed-plan path and selected-view registration/hash/evidence. No algorithm retuning or database/Cordis cutover. | **pending** — fresh default-path parity, maintained callers, cost comparison and retirement decision. |

Update this table only from a fresh build of the reviewed source, keeping old
checkpoint records intact. At this source review every row is **pending**;
no pass count, speedup, cost or P3-P6 completion is inferred.

| Evidence item | Required record / source coverage | Current status |
| --- | --- | --- |
| Source/build identity | Commit plus dirty diff/artifact digests, host/compiler/options, fresh build directory and build log. | **pending — next source freeze / HEI checkpoint `p3d` not yet recorded** |
| Generated freshness/identity | Graph, reference composition/closed-plan freshness checks; default artifact diff; complete native graph pins. | **pending** |
| P3 exact selection/topology | [Composition tests](../../../../src/tests/test_mechanism_reference_composition.cpp): default prefix, 94/37/3 vs 101/43/3, exact manifest rejection, graph hash and installed topology. | **pending — tests present, execution unverified** |
| P3 owner preflight/materialization | [Admission tests](../../../../src/tests/test_reference_physics_admission.cpp): binding/parameter/hash faults, unique footprint, no serial/entity mutation on expected failure, replacement guards. | **pending — tests present, execution unverified** |
| P3/P4/P5 runtime semantics | [Execution tests](../../../../src/tests/test_reference_physics_execution.cpp): fresh environment, independent state/parameters, equations, guards, validate-all publication and child faults. | **pending — tests present, execution unverified** |
| P4/P5 facade/native fault fence | [Facade tests](../../../../src/tests/test_reference_physics_facade.cpp): explicit closed-plan selection, resize/reset/evidence, default rejection, snapshot gates and batch failure. | **pending — tests present, execution unverified** |
| Python author → native facade | [Binding tests](../../../../tests/runtime/bindings/test_reference_physics_facade_bindings.py), native module absolute path/source-build identity and load freshness. | **pending — tests present, fresh module unverified** |
| P1/P2 authoring qualification | [Reference authoring tests](../../../../tests/architecture/mechanisms/test_reference_physics.py), including complete graph/composite/parameter identity. | **pending for this source checkpoint** |
| P6 default common-path parity | Default ctor versus explicit generated default closed plan; unchanged identity, behavior, publication/fault contract and maintained caller regressions. | **pending** |
| Construction cost | Same-build default/reference, worlds/entities/parameter variants, warmup/repetitions, distribution and absolute times. | **pending — no measurements** |
| Step cost and throughput | Fixed scenario/dt/entity/world counts, backend/thread policy, distributions, absolute per-step and entity/world throughput. | **pending — no measurements** |
| Memory | Same workload/build, measurement method, baseline/reference and incremental model/workspace/plan overhead. | **pending — no measurements** |
| Owner/phase disposition | Reviewed evidence links and individual P3/P4/P5/P6 gate decisions by the relevant owners; neither issue status nor an agent report substitutes for signoff. | **pending — no completion claim** |

Evidence update fields: `source_revision = pending (next reviewed freeze / p3d)`, `dirty_diff_digest = pending`,
`HEI_build_identity = pending`, `native_module_path = pending`,
`commands_and_logs = pending`, `test_counts = pending`, `cost_artifacts = pending`,
`owner_decisions = pending`. Replace only the corresponding fields/rows after
verification and synchronize the Chinese companion; do not erase historical
Air/Ground/blueprint or preflight evidence.
