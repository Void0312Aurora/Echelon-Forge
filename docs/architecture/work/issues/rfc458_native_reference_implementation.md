# RFC #458: bounded native reference implementation

Language:
- English canonical: `rfc458_native_reference_implementation.md`
- Chinese companion: [rfc458_native_reference_implementation.zh.md](rfc458_native_reference_implementation.zh.md)

Document kind: `implementation-checkpoint`
Lifecycle: `implementation-complete`
Canonical: `docs/architecture/work/issues/rfc458_native_reference_implementation.md`
Owner: `architecture/runtime-composition` with mechanism/content/runtime owners
Source review and bounded HEI evidence: `2026-12-07`; built source identity is pinned below

## Status and authority

The bounded P3-P6 engineering delivery for
[RFC #458](https://github.com/Void0312Aurora/Echelon-Forge/issues/458) is complete:
the explicitly admitted reference package now has fresh native/binding execution,
maintained default-path regression evidence and recorded construction, step,
memory and throughput observations. This is **not broader production admission or
owner signoff**, nor an all-green aggregate qualification claim. The original
`p3d` runner finished with exit 1: 119 of 120 stages returned zero, while guard 52
retained two inherited Ground binding failures. Its header selector also requested
one nonexistent object; read-only supplemental evidence documents the correct TU.
Both findings remain visible below and in the unmodified raw archive.

The [portable evidence manifest](rfc458_native_reference_evidence_manifest.json)
retains frozen identities, command/log hashes, stage observations and all 38 cost
rows. The native build is source `4401e4941f99b762629b4968d821cc20b9327d80`, not a
later documentation-only commit. A closed RFC issue, static validator or agent
report never substitutes for the still-separate broader-production owner decision.

Historical attempts remain separate: `p3b` failed; `p3c` recorded 77 staged checks
(70 green, 7 red) before a `BrokenPipe` interruption. Its cost smoke also failed
and produced no accepted formal metrics. These partial records do not verify the
current source or close a phase. `57067f8c2` remains a historical build target;
only the separately identified `p3d` evidence supports the bounded disposition here.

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
still reports no realized worlds. These boundaries passed in the fresh reference
facade and full composition-evidence runs recorded below.
There is no new interpreter, mechanism dispatcher, scheduler, provider scope,
schema/implementation registry, or second execution owner. Python only authors
data and invokes the maintained native facade; a raw-world binding/callback is
not the mechanism business execution path.

Default `RuntimeFacade`, `WorldBatchRuntime` and `SimulationKernel` constructors
explicitly delegate to the generated default closed execution plan and the same
path as an explicit default-plan caller. This is shared-path construction, not
default physics retuning, database migration or Runtime production-profile cutover.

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
`has<T>` lookup, avoiding implicit reference-type registration. These regressions
passed in both normal and randomized full composition-evidence runs; the separate
inherited architecture failure is not converted into a native pass or hidden.

P6 source cleanup removes five unused default registry helpers
(`default_component_contributions`, `default_system_contributions`,
`kernel_system_contributions`, `validate_default_contribution_graph`, and
`register_default_system_contributions`) and the unused provider-side
`validate_default_simulation_composition_manifest` validator. Partial registration
helpers are implementation-internal. The still-used
`register_default_component_contributions` keeps its name for 13 native fixture
files and delegates to the selected default component helper, not a duplicate
registration loop. This cleanup does not retune algorithms. Shared-entry parity,
fresh maintained normal/randomized regressions and same-build cost records jointly
support bounded P6 consolidation; no old-binary differential or production cutover
is claimed.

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
parent graph. The binding test and [benchmark](../../../../tools/benchmarks/benchmark_reference_physics.py)
read both the selected catalog and each World's realized order from the same
stepped `RuntimeFacade`. The projector checks the read shards, same-window
paths, delayed feedback, barriers, latency and failure evidence for each bound
graph. Outside the timed loop the benchmark records the authored and projected
identities separately. Empty Worlds qualify no graph by registration alone.
The raw zero-world catalog only tests the metadata boundary.

Source tests compare 16 fixed steps with changing wind after seed-42 reset,
reversed entity allocation and fresh-kernel construction, keyed by binding rather
than numeric entity ID. They compare published thermal/motion state, publication
indices and pose/velocity projections exactly. A separate selected-kernel test
joins the resolved six-node owner mapping to unique installed nodes and filtered
candidate/active pipeline order. Raw execution tests mutate the environment in
`PostUpdate` and inspect ready candidates before publish while prior state remains
visible. These oracles passed in the frozen build's native suites. They are bounded
same-build deterministic evidence, not cross-platform floating-point replay proof
or an assertion that every architecture stage is green.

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
  default algorithm retuning or broader Runtime profile/provider admission.

## Verification and cost evidence ledger

### Frozen build and artifact identity

The [tracked manifest](rfc458_native_reference_evidence_manifest.json) is the portable
record. The original raw logs and the allowlisted post-run supplement are retained
as [checksum-pinned release assets](https://github.com/Void0312Aurora/Echelon-Forge/releases/tag/rfc458-hei-evidence-20261207),
not committed bulk data. This retrieval location does not change their historical
build identity or turn partial qualification into a pass.

| Anchor | Recorded value |
| --- | --- |
| Built source / tree | `4401e4941f99b762629b4968d821cc20b9327d80` / `99d640f3b019408c2a79597aad40a44713459e3f` |
| Source manifest | 3,302 tracked files; recomputed SHA-256 `fe5303a09e231d3f645e2ac40d3d4f27e4c7318a2e3c4da1bd315c077a21c16b`; before/after identical |
| Source/main checkout integrity | Before/after source status empty; main-checkout status unchanged (not a claim the unrelated main checkout was clean) |
| Build | Linux x86-64, GNU C++ 15.2.0, CMake 4.2.3, Ninja, Release; all 12 requested targets built with `--clean-first` |
| Native module | `/home/void0312/Workshop/CMO/.worktrees/458-p3-p6/build-hei-p3-p6/ef_py.cpython-313-x86_64-linux-gnu.so` |
| Native module SHA-256 | `83ec3f4053cb71b6a875d27afacbd585cf3ebc704b91db57f3d66c5cfd3d58c6`; identical in provenance and all formal cost reports |
| Original run archive SHA-256 | `4a8d09a011409486f5a4b772d5aaf9f96c71745e3d518688e119bf77e7686f19` |
| Original run outcome | 120 stages, 119 return-code zero, 1 nonzero, completion exit 1, no fatal exception; strict qualification summary **partial**, independent formal-cost summary **complete** |

The post-run host record reports two Xeon E5-2696 v4 sockets, 44 physical cores /
88 logical CPUs. It is a later metadata snapshot, not a timing-period load,
frequency or affinity measurement. Later doc-only revisions do not change which
source/module was built and measured.

### Durable retrieval and independent integrity checks

The evidence release tag points to documentation commit `5e9e917dc`, which contains
the frozen manifest; the native build remains `4401e4941`, not that tag's commit.
Assets were downloaded again from their public URLs and byte/digest checked:

| Asset | Bytes | SHA-256 |
| --- | ---: | --- |
| `ef458-hei-p3d-logs-20261207.tar.gz` | 459,818 | `4a8d09a011409486f5a4b772d5aaf9f96c71745e3d518688e119bf77e7686f19` |
| `ef458-hei-p3d-postrun-supplement-20261207.zip` | 83,458 | `2b06f32625887be32061c61fd6b1e287b9ae396be0a306bcaff186ce5926fcba` |
| `SHA256SUMS.txt` | 215 | `16851becb445d707fcd2cec43bf0f248f6ddc851e6ed5fcb2813c7db9706be03` |

The unchanged original archive contains all 20 formal raw cost reports (19 shared
and 19 isolated case rows), the isolated index, smoke report, stage logs, source
manifest and actual run script. The separate 15-file supplement contains the four
strict summaries, their checker, Guard 52 comparison/replay logs, post-run header
proof and host/compiler metadata. No native binaries, expanded source bundles or
pytest temporary trees are distributed; module paths/hashes are identity records,
not a promise of a downloadable binary. Synthetic checker fixtures are unnecessary
for readback and are not included. The original manifest and archived bytes are
not rewritten by later review fixes or diagnostic-tool metadata additions.

From a checkout containing this manifest, use an initially empty scratch directory:

```bash
set -euo pipefail
repo="$PWD"
scratch="$(mktemp -d)"
cd "$scratch"
base=https://github.com/Void0312Aurora/Echelon-Forge/releases/download/rfc458-hei-evidence-20261207
for asset in ef458-hei-p3d-logs-20261207.tar.gz ef458-hei-p3d-postrun-supplement-20261207.zip SHA256SUMS.txt; do
  curl --fail --location --output "$asset" "$base/$asset"
done
echo '16851becb445d707fcd2cec43bf0f248f6ddc851e6ed5fcb2813c7db9706be03  SHA256SUMS.txt' | sha256sum --check -
sha256sum --check SHA256SUMS.txt
mkdir -p artifacts/hei-preflight
cp ef458-hei-p3d-logs-20261207.tar.gz artifacts/hei-preflight/
tar -xzf ef458-hei-p3d-logs-20261207.tar.gz -C artifacts/hei-preflight
python -m zipfile -e ef458-hei-p3d-postrun-supplement-20261207.zip .
python - "$repo/docs/architecture/work/issues/rfc458_native_reference_evidence_manifest.json" <<'PY'
import hashlib, json, pathlib, sys
m = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
rows = m["artifacts"] + m["cost"]["raw_report_files"]
for row in rows:
    data = pathlib.Path(row["path"]).read_bytes()
    assert len(data) == row["bytes"] and hashlib.sha256(data).hexdigest() == row["sha256"], row["path"]
for row in m["qualification"]["stage_observations"]:
    data = (pathlib.Path("artifacts/hei-preflight/hei-p3d") / row["log"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == row["log_sha256"], row["log"]
print(len(rows), "artifact/report references and", len(m["qualification"]["stage_observations"]), "stage logs verified")
PY
```

This reconstructs all **39** artifact/report size-and-digest references and **120**
stage logs without executing the archive's scripts or importing a native module.
For strict summary recomputation, run `summarize_p3d.py` only in a disposable copy
of the extracted tree: its CLI writes summaries and intentionally returns exit 1
for the preserved four qualification findings; cost validation remains complete.

Retention is repository-owner controlled: retain the original and supplement under
these names, mirror checksum-pinned bytes if needed, and use a separately named
asset for later additions rather than replacing this evidence. GitHub platform
immutability is not asserted. This release is evidence retention, not runtime
artifact distribution, an admission token or broader owner acceptance.

### Observed execution, with overlaps explicit

| Stage | Observed result |
| --- | --- |
| Native reference admission | 11 test cases / 1,350 assertions passed |
| Native reference execution | 11 / 141 passed |
| Native reference facade | 7 / 263 passed |
| Full composition evidence, normal and randomized | Each 22 / 1,043 passed |
| Whole native suite, normal and seed-458 randomized | Each 527 / 237,025 passed, with 1 skipped test case |
| Native world batch | 36 / 697 passed |
| CTest fast / qualification / release | 3 / 8 / 8 passed; release executable preflight complete |
| Reference Python binding / typed bindings | 6 / 22 passed |
| Qualified composition / typed platform parity / blueprint / facade evidence | 22 / 4 / 58 / 5 passed; blueprint had 3 opt-in skips |
| Generators and architecture guards | Both freshness commands returned zero; 63 of 64 guard stages returned zero, including reference authoring and native manifest qualification |
| Suite/CI/test-system regression and audits | Three runner-test stages and three audits returned zero |

These are **overlapping stage observations, not unique test totals**. Repeated
normal/random, filtered/full, standalone/CTest and pytest selections intentionally
overlap; native assertion counts also vary by fixture repetitions. The raw stage
commands and parsed counts remain in the manifest, not a manufactured aggregate
coverage score.

### Preserved failure and supplemental audit evidence

Guard 52 reported **2 failed, 7 passed**: the maintained binding surface contains
`get_ground_infantry_endurance_state`, `get_ground_infantry_work_sample` and
`has_ground_infantry_endurance`, and the broad-surface count is correspondingly
three above its pinned value. This debt originates in Ground change
`b4eb9a1cc90b1f6c03630aa76505dc58b7f9fd7e`, not this reference slice.
The isolated baseline replay (`artifacts/hei-preflight/guard52-baseline/comparison.json`
in the `rfc458-hei-evidence-20261207` supplement archive)
uses source-only bundles at `b84d717c1737ce06543b2b88b6ac3c080695774c` and the frozen
`4401e4941…` source under the same Python 3.12.4 / pytest 7.4.3 environment. Both
reproduce the same 2 failures / 7 passes; the guard, helper and parsed binding
source are byte-identical. The maintained binding TU also has no diff for this
slice. Ground-owner boundary/allowlist review is tracked in
[issue #490](https://github.com/Void0312Aurora/Echelon-Forge/issues/490). At this
historical checkpoint it remained **pending**; no guard was disabled or declared
accepted. The later classification below does not rewrite these frozen failures.

### #490 follow-up decision: the complete query loop is native-probe-only

On 2026-12-10, the three Ground Endurance queries were classified together as
**quarantined `native_probe_only`**, not maintained API:

| Query | Bounded role |
| --- | --- |
| `has_ground_infantry_endurance` | Capability admission check; Ground type or default-valued query results do not imply admission. |
| `get_ground_infantry_endurance_state` | Read-only value snapshot of the native Endurance state. |
| `get_ground_infantry_work_sample` | Read-only value snapshot of the latest native movement/work sample. |

The existing consumers are native/binding tests and RFC458 evidence, not
production callers. The three queries form one capability/state/work-sample
loop, so partial promotion would leave an incoherent half-maintained surface.
Their registrations belong only in
`bind_simulation_kernel_diagnostics_ground_native_probe_surface`, on its exact
allowlist and registered exactly once. The C++ `SimulationKernel` implementation
and native Endurance execution remain intact; moving the bindings preserves
probe functionality without promising public API stability. It does not add the
queries to `RuntimeFacade` or `WorldBatchRuntime`.

The no-Ground/Arnis-on-maintained guard stays in force without skips, xfails or a
replacement numeric count. Validation must exercise the exact allowlist,
single-registration boundary, actual compiled query loop (capability, state and
work sample, including unconfigured entities and read-only copies), and Ground
native movement/endurance behavior at a recorded candidate SHA. A new passing
candidate run is separate evidence; the original guard-52 failures and archive
remain unchanged. **Native-probe availability is not approval of a maintained
Ground facade**: promotion still requires a reviewed Ground owner package with
an explicit facade/contract and its own admission evidence.

The original header selector asked for nonexistent
`bindings_runtime_contracts_platform.cpp.o`; 12 actual selected object dependency
records were present, and both critical world-batch/runtime-engine
`stage_node_manifest_registry.h` proofs passed. The read-only supplement
(`artifacts/hei-preflight/hei-p3d-supplement/objects-existing.json` in the
`rfc458-hei-evidence-20261207` supplement archive)
at `2026-12-07T08:27:50Z` checks the real `bindings_runtime_platform.cpp.o`, whose
dependency on `platform_capability_contracts.h` is present (`ninja -t deps` rc 0).
It does not directly include the reference admission header. No other platform TU
is claimed as additionally inspected. Source remained clean at the frozen SHA and
the module hash was unchanged; there was no rebuild, benchmark rerun or raw-archive
rewrite. The strict summary preserves its original missing-object finding.

### RFC §5 acceptance matrix and bounded phase disposition

| §5 item | Bounded evidence and disposition |
| --- | --- |
| 1 — Same-world heterogeneity and independent instances | Thermal room, parameter variants, heated room and drag execute together; native numerical/isolation and facade tests passed. **Delivered.** |
| 2 — Recursive boundary/state/effect/clock contracts | Exact child/hash closure, one publisher, package sampling epoch and existing manifest qualification passed. Advisory clock remains advisory. **Delivered.** |
| 3 — Pre-publication admission and fault lifecycle | Binding/closure/ownership negatives, no reservation/serial mutation on expected rejection, validate-all commit and fault/reset tests passed. **Delivered.** |
| 4 — Default behavior/provenance and identity | Frozen default artifacts/prefix, same-build implicit/explicit entry parity and full maintained normal/randomized regressions passed. No old-binary differential claimed. **Delivered within supported fixtures.** |
| 5 — Authored versus realized evidence | Six-node installed/candidate/active order, native DTO qualification, 16-step reset/reordered-allocation/fresh-kernel determinism and pre-publish state/epoch probes passed. Python graph validity alone is not native proof. **Delivered.** |
| 6 — Construction/step/memory/throughput | 19 shared-process plus 19 fresh-case-process measurements, preserved identities/settings and untimed memory observations. **Recorded**, diagnostic with no thresholds. |
| 7 — Single authority/factory and retirement | Existing factory/kernel/catalog remain owners, shared default path and unused-API retirement verified; live fixture delegates retained. **Delivered.** |
| 8 — Broader production admission | Exact bounded profile only; no general graph dispatch, third-party replacement, replay/snapshot, database/Runtime-profile cutover or CUDA parity promotion. **Owner signoff remains pending.** |

| Phase | Engineering disposition from this evidence |
| --- | --- |
| P3 | **Complete, bounded**: native lowering/admission, installed/active order, publication and fault behavior executed. |
| P4 | **Complete, bounded**: thermal and drag are two distinct benign models/domains, with same-world heterogeneity, independent variants and one composite; no extra same-port solver requirement is invented. |
| P5 | **Complete, bounded**: explicit fresh environment dependency, package sampling epoch and configuration/state ownership executed and documented. |
| P6 | **Complete, bounded**: shared admitted default construction, unchanged frozen identity/prefix, maintained normal/randomized regressions, retired redundant helpers and recorded cost baseline. |

This engineering disposition does not turn the original exit-1 run into all-green
qualification or sign for production owners. Broader admission, Ground debt
disposition and any formal performance acceptance remain separate owner decisions.

### Recorded diagnostic costs

All 38 rows use one world, one requested/effective worker thread,
`cpu_exact.reference` / `builtin.backend.flecs_cpu`, seed 458 and `dt=0.05 s`.
Each case has three repeats, each with 20 warmups and 200 timed `step_batch` calls
(600 timed calls/case). Five memory-only steps run separately after timing.
The 19 pairs per mode cover two empty profiles, Facility/room/room-variants/drag/
heated-room at 1/32/256 entities per world, and mixed room/drag at 32/256.

Numbers below are medians of existing repeat statistics, not pooled quantiles;
construction/setup/step columns are microseconds. Full settings, repeat anchors,
per-report SHA-256 and all rows are in the [tracked manifest](rfc458_native_reference_evidence_manifest.json).

| Process | Case | Entities/world | Construct µs | Typed setup µs | Step p50 µs | Step p95 µs | World steps/s | Entity steps/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| shared | default.empty | 0 | 134710.452 | 10.657 | 1.002 | 1.026 | 992851.469 | — |
| shared | reference.empty | 0 | 149035.943 | 9.556 | 15.444 | 16.646 | 62260.046 | — |
| shared | default.facility | 256 | 132887.419 | 14142.571 | 372.747 | 390.587 | 2064.598 | 528537.058 |
| shared | reference.room | 256 | 148914.303 | 8843.093 | 150.158 | 156.749 | 6593.418 | 1687914.944 |
| shared | reference.room_variants | 256 | 148611.134 | 10182.744 | 150.506 | 157.710 | 6570.542 | 1682058.764 |
| shared | reference.drag | 256 | 148816.979 | 8718.126 | 194.071 | 200.658 | 5108.688 | 1307824.021 |
| shared | reference.mixed | 256 | 148896.792 | 8985.445 | 174.816 | 181.857 | 5671.043 | 1451786.936 |
| shared | reference.heated_room | 256 | 149062.441 | 8464.002 | 149.553 | 156.133 | 6636.289 | 1698889.941 |
| fresh case | default.empty | 0 | 134591.365 | 10.469 | 1.012 | 1.081 | 976266.950 | — |
| fresh case | reference.empty | 0 | 151045.213 | 9.495 | 15.381 | 15.616 | 64648.366 | — |
| fresh case | reference.mixed | 256 | 162010.963 | 9919.541 | 176.844 | 195.437 | 5560.932 | 1423598.684 |

Facility has existing sensor/data-link/health components unlike ReferencePhysicsBody;
these are same-build construction/system-overhead baselines, not equal-physics
workloads, an old/new binary comparison or algorithm speedup. No threshold is applied.

Memory passes are untimed and include allocator/page/cache effects; fresh case
means one invocation per case/count, not a cold process per repeat/memory pass.
For 256 entities the recorded shared and isolated typed-setup RSS delta is 0 B;
that **does not mean zero native allocation or zero entity memory**. Python-traced
setup delta is 29,043 B for room/drag/mixed/heated-room, versus 875 B for Facility;
room-variants is 29,955 B shared / 29,896 B isolated. Isolated heated-room/mixed
construction RSS deltas are 286,720 / 344,064 B. Tracemalloc describes Python only;
RSS is inclusive process memory, and `ru_maxrss` is process-cumulative. These
observations do not isolate exact native model/workspace allocation sizes.

All cost reports declare `diagnostic_non_authoritative`, `thresholds=null`, the
same frozen source/module/plan/source-file digests and healthy timed repeats.
The pinned benchmark also checks health during its untimed memory path; that
health check is implied by successful report/stage completion, not fabricated as
a separately logged Boolean. Historical Air/Ground/blueprint and `p3b`/`p3c`
records retain their original scope and are not overwritten by this ledger.
