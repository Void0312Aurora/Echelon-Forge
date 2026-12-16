# ADR: versioned platform blueprints and capability assembly

Language:
- English canonical: `platform_blueprint_assembly_adr.md`
- Chinese companion: [platform_blueprint_assembly_adr.zh.md](platform_blueprint_assembly_adr.zh.md)

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/platform_blueprint_assembly_adr.md`
Owner: `architecture/content-contracts`
Last verified: `2026-12-07` (bounded RFC #458 evidence update)

**Status:** proposed qualification design; legacy unit JSON and native
materialization remain authoritative.
The bounded RFC #458 native reference exception uses the same typed request and
factory, not a database cutover. Its `2026-12-07` `p3d` direct verification and
recorded formal cost evidence complete bounded P3-P6 engineering delivery,
recorded [separately](../work/issues/rfc458_native_reference_implementation.md).
Aggregate validation is **not all green**; inherited cross-owner guard debt and
the original partial summary remain ledger limitations, separate from broader
production owner signoff and this proposed ADR's lifecycle.

## Decision

Add an opt-in authoring projection for reusable platform blueprints and
assemblies. Compile it to the existing `UnitDefinition`,
`CapabilityBundle` and `ResolvedPlatformSpawnPlan` contracts; the bounded
`platform_blueprint_adapter` may project a resolved qualification plan into the maintained
`TypedPlatformSpawnRequest` shape only when it is bound to an unchanged legacy
`UnitDefinition` snapshot. A plan that changes module bindings or overrides must
first use the existing legacy lowering and loader path. Do not replace the unit database or
`DefaultUnitFactory`. The native factory remains the only owner allowed to
materialize ECS entities.

The logical artifacts are deliberately separate:

- research/equipment evidence, which never becomes spawnable automatically;
- versioned module definitions with stable IDs, units and capability family;
- a platform blueprint with typed slots and structural constraints;
- an assembly containing explicit module selections and allowlisted overrides;
- a scenario instance; and
- a canonical resolved spawn plan consumed by native admission/materialization.

## Validation and identity

Validation is layered and fail-closed before publication: shape and schema
version, stable reference kind/version, existence and dependency closure, slot
cardinality, unit/physical bounds, capability compatibility, evidence status,
and native plan validation. Diagnostics use stable `code + path + reference`
fields. Unknown required references, duplicate slots, unsupported required
capabilities and illegal overrides reject without mutation.

Assembly identity is canonicalized from logical IDs, schema versions,
resolved references and typed override values. File paths and traversal order
are never semantic identity. Existing legacy content is handled by an explicit
adapter; missing optional defaults are recorded in evidence rather than
silently invented.

## Bounded proof

The qualification prototype should lower one existing Air platform and one
Naval or Ground platform, compare the generated native plan with current
content, and exercise unknown reference, wrong family, duplicate slot, unit
and schema-version failures. The bounded typed adapter now covers an Air
assembly: slot cardinality, module digest/native-reference identity and native
capability-family checks happen before DTO publication; the existing native
validator also rejects source, bundle and resolved-capability drift. The
request is then materialized by `RuntimeFacade` and the existing factory, with
observation parity against `WorldSpawnRequest`. It must preserve
`load_database` and `spawn_unit` behavior and remain outside the production
profile until reviewed.

This ADR does not define arbitrary plugins, a new behavior engine, or a mass
rewrite of existing JSON. Mechanism behavior remains governed by RFC #229, the bounded RFC #458 follow-up and
the existing provider/model contracts.

## Option comparison and implementation checkpoint

| Option | Disposition in this proposed ADR |
| --- | --- |
| Add all blueprint fields to UnitDefinition | keeps the loader owner but widens a legacy flat record |
| Explicit typed authoring projection to existing content | proposed bounded route; native factory still materializes entities |
| Load research/template documents directly | rejected; draft evidence is not admitted executable content |

The prototype records module parameter digests and native references, applies finite numeric bounds, and explicitly maps selections to existing UnitDefinition fields. Bounded mass, power-budget and slot-mount checks reject incompatible assemblies before publication. Explicit hardpoint contracts and loadout selections validate mount class, allowed module kind, quantity, capacity, physical metadata and native identity; these values are included in the canonical plan identity. Legacy lowering requires a declared loadout path and matching evidence, so a selected loadout cannot disappear during projection. `UnitDefinition::default_loadout` retains the legacy one-string form and also accepts an ordered string array for multiple stores on a station. Native factory admission checks each reference and missile type and rejects empty arrays, invalid station capacity, invalid store mass, and summed store mass above the hardpoint capacity. Materialization preserves deterministic order, assigns stable child names to extra stores, and resolves each released store back to its indexed weapon definition. F-16's two AIM-120C-7 stores now use 300 kg stations 2 and 8; the two AIM-9X stores remain on 150 kg wingtip rails. The post-stack content reconciliation adds the public Tier C R-73 record (105 kg) and moves Su-35S R-73 stores to 150 kg rails 1/10 and R-77-1 stores (190 kg) to 300 kg pylons 2/9; the existing loader/factory admits and spawns the corrected unit. The typed bridge preserves selection quantity in the native projection and request identity, binds the full legacy definition digest into its IDs, and rejects a plan whose lowering would change that snapshot. It also uses a versioned qualification mapping from authored capability keys to the native capability-family vocabulary, records that mapping digest in the typed request identity, and rejects unknown keys before DTO publication. It compares the shared source type and capability semantics with a plan returned by the native factory; family, capability type, implementation reference, and required/supported flags must match. `WorldBatchRuntime` now exposes that factory-resolved plan through a read-only query for qualification diagnostics; the factory remains the only materialization owner. The database-backed F-16 factory plan is explicitly queried, and a partial authored mapping is rejected before typed DTO publication. Policy admission binds the maintained observation view identity/version before model context publication. F-16 and Ground infantry loader/factory observation parity is exercised at setup and after four steps. The post-stack gate below adds Naval parity, explicit mapping evidence, rejection controls and a reversible rollback procedure. Owner signoff and production activation remain review decisions.

Historical qualification checkpoint notes (`docs/architecture/work/issues/rfc_qualified_composition_implementation.md`, retired to Git history in PRs `#355`–`#358`) remain recoverable via `git log`. Lifecycle remains proposed; this checkpoint does not establish owner approval or production admission.

## Issue #293: bridge retirement, compatibility and measured cost

### Ownership and retirement record

The maintained route is `authored assembly -> resolve_platform_assembly ->
bind_native_platform_definition -> to_expanded_typed_platform_request(native_definition=...)
-> bindings_adapter -> RuntimeFacade.apply_world_setup -> DefaultUnitFactory`.
The native factory remains the only owner allowed to materialize ECS entities.
`UnitDefinitionLoader` must load the exact bound definition into each world.

`LegacyUnitProjection` is now explicitly the versioned legacy JSON import/export
converter (`echelon_forge.legacy_unit_projection.v1`). Its version describes the
converter contract; published unit JSON is not rewritten or given a new schema.
The import boundary checks all explicit slot/override/loadout paths, native
references, evidence, physical metadata and source name/type once.
`bind_native_platform_definition` accepts an unchanged snapshot and returns a
recursively frozen `NativePlatformDefinition` bound to that exact resolved
assembly. The maintained native parity and binding consumers reuse this object;
legacy field paths do not survive in the canonical typed input. Changed
assemblies still require explicit `lower_to_legacy_unit_definition` export and
native loader admission before spawning.

| Work / boundary | Disposition |
| --- | --- |
| Full legacy lowering, thaw/equality and whole-definition serialization on each canonical bridge call | Retired. The canonical `native_definition` route uses the imported snapshot digest and binding seal. |
| Repeating legacy slot/override/loadout field walks on canonical calls | Retired after F-16C and Ground parity. These walks remain solely in the explicit legacy converter/import boundary and compatibility regression route. |
| Second assembly resolution for resolver-owned plans | Retired. Every bridge call recomputes the seal over all public plan fields, the complete current blueprint and selected module records, including physical values, capabilities and evidence. |
| Adapter's second module kind/digest/native-ref, hardpoint kind/mount and aggregate capability checks | Retired; resolver validation plus the current seal own those constraints. Native evidence presence, vocabulary/ID checks, source binding and native admission remain. |
| Unsealed/external/copied plans | Retained full resolution, public-plan comparison and exact serialized seal comparison. The latter also rejects equal Python values with different JSON types, such as boolean physical metadata. |
| Unsealed/copied/replaced native definitions, stale plans/blueprints/modules | Fail closed. Only the binding function can issue the process-local binding; direct construction and `dataclasses.replace` clear it. Replacing the frozen snapshot rejects its identity. |
| Legacy JSON import/export | Retained explicitly at v1, including string stores and ordered store arrays. Unsupported converter versions reject on construction and use. |
| Native materialization | Unchanged authority: `UnitDefinitionLoader`, `DefaultUnitFactory` and `RuntimeFacade`; no second native factory or production database route. |

The earlier unconditional “never thaws” claim is narrowed: a validated canonical
`native_definition` bridge call does not thaw, lower, serialize or walk legacy
fields. Initial import/export and per-world loader serialization can do so. The
`projection=` compatibility route can also lower a full snapshot when numerically
equal int/float overrides have different JSON encodings. Binding normalizes that
case once and preserves the exact legacy-lowered definition digest and DTO IDs.
The public platform assembly v1 identity algorithm remains unchanged.

Hardpoint `quantity == 1` remains mandatory for typed admission at this #236
post-stack gate. Booleans, floats and other quantities reject before DTO
publication, even on a mutated plan. Legacy JSON array compatibility does not
widen this typed admission boundary. This supersedes the earlier checkpoint's
unqualified typed multi-store statement.

### Complete repository call-site inventory

Census command (tracked files, repeated after retirement):

```text
git grep -n -E 'LegacyUnitProjection|lower_to_legacy_unit_definition|ExpandedCapabilityBundle|ExpandedResolvedSpawnPlan|to_expanded_typed_platform_request'
```

All 12 matching files are accounted for below. `Legacy` means the projection and
lowering symbols; `Expanded` means both bundle/plan DTOs. Re-exports, annotations
and documentation are distinguished from executable callers.

| File | Referenced symbols / caller and disposition |
| --- | --- |
| `python/content/platform_blueprint.py` | `Legacy`: converter definitions, `lower_to_legacy_unit_definition`, `validate_legacy_unit_projection`, import binding and shared projection helper; retained only at the explicit compatibility/import boundary. |
| `python/content/platform_blueprint_adapter.py` | `Legacy`, `Expanded`, `to_expanded_typed_platform_request`: bridge definition and factory comparison; maintained `native_definition=` route replaces per-call projection coupling. `projection=` remains an explicit compatibility input. |
| `python/content/capability_bundles/registry.py` | `ExpandedCapabilityBundle`, `ExpandedResolvedSpawnPlan` definitions and `ExpandedTypedPlatformRequest` field annotations; retained canonical content DTO ownership. |
| `python/content/capability_bundles/__init__.py` | Both `Expanded` re-exports; retained public DTO API. |
| `python/content/capability_bundles/bindings_adapter.py` | `_to_capability_bundle`, `_to_resolved_spawn_plan` consume both `Expanded` DTOs; retained sole content-to-native DTO constructor. |
| `python/content/capability_bundles/submarine.py` | Constructs both `Expanded` DTOs for submarine authoring; retained independent maintained typed caller, no legacy blueprint field coupling to retire. |
| `tests/content/test_platform_blueprint.py` | `Legacy` converter/physical/loadout/snapshot and version regressions; retained compatibility coverage. |
| `tests/content/test_platform_blueprint_adapter.py` | `Legacy` compatibility fixtures and negative cases; `to_expanded_typed_platform_request` via `_expand` and `_database_expand`; database canonical/parity/benchmark paths use bound native definitions. Unsealed/full-lowering fixtures remain the executable reference. |
| `tests/runtime/bindings/test_typed_platform_spawn_bindings.py` | `Legacy` only during initial import; `test_platform_adapter_compares_against_actual_native_factory_plan` now calls the typed bridge with a bound native definition. |
| `tests/architecture/composition/test_rfc_qualified_composition.py` | `_legacy_projection`, `_f16_native_expanded_request` and converter/loader/hardpoint/override parity and rejection tests; retained explicit legacy qualification regression callers. This file is outside the authorized write scope. |
| `docs/architecture/standards/platform_blueprint_assembly_adr.md` | Descriptive references and this inventory; no executable caller. |
| `docs/architecture/standards/platform_blueprint_assembly_adr.zh.md` | Chinese companion inventory and compatibility record; no executable caller. |

No production blueprint spawn caller was found. `python/content/unit_loadout.py`
is a related authored JSON reader but references none of the five census symbols.
The shared `Expanded` DTO owners and submarine consumers are not duplicate bridge
implementations and need no retirement.

### Exact native parity gate

`f16c_block50.json` and `ground_infantry_soldier_mvp.json` are compared across three
real native worlds: legacy `WorldSpawnRequest`, unsealed legacy-lowered typed
setup, and sealed bound typed setup. Each world loads the database; typed worlds
load their exact exported snapshot via the existing loader. The test first
compares complete capability semantics to the actual factory-resolved plan.
At setup and after each of four steps it requires exact equality of all public
`AgentObservation` and `InstrumentState` fields and native snapshot facts
(`state_digest` of the serialized ECS world, RNG digest, step, cursor and seed).
Exact default loadout/station assignments and missile counts are also checked.
Ignored qualification owner metadata is unchanged and stripping it leaves the
authored definition byte-value equivalent. These fixtures establish bounded
native parity, not production admission or owner approval of every mapping.

Negative tests cover stale blueprint/module/evidence/physical/capability owners,
mutated and invalid unsealed plans, unsealed/copied/replaced bindings, unknown
module references, converter version errors, quantity restrictions, and exact
int/float definition digest semantics. Canonical call-count guards prohibit
resolution, lowering, thawing and even the legacy field checker after binding.

### Real latency and memory benchmark (2026-12-03)

Host: Windows 11 build 26200, CPython 3.12.4, 16 logical CPUs, one-world native
facade, `build-project-delivery-20261123/ef_py.cp312-win_amd64.pyd`.
`test_blueprint_bridge_latency_and_memory_benchmark` records real `perf_counter`
latency with tracing disabled, then separately measures `tracemalloc` current
(retained result alive) and peak allocation. Three warmups precede each stage;
latency sample counts are startup 25, DTO 100, world 15, spawn 50; memory uses
five independent traced operations per row. All numbers are medians.

`U` is the executable unsealed/full-legacy reference: full resolver validation,
lowering, thaw/equality and whole-definition JSON hashing on each bridge call.
`S` imports/binds once and reuses the sealed typed route. Startup reads authored
JSON, constructs module/blueprint selections and resolves the plan; S also binds.
DTO includes Python-to-native binding construction. World constructs a real
facade and loads the database plus exact unit snapshot. Spawn includes DTO
conversion and seeded `apply_world_setup`/factory materialization in a preloaded
world; it includes world reset, excludes simulation steps. Snapshot file writing,
imports/process launch and cold OS-cache cost are outside these measurements.
Stages overlap (spawn includes DTO); do not add these rows as independent costs.

| Unit | Route | Stage | Median ms | Retained KiB | Peak KiB |
| --- | --- | --- | ---: | ---: | ---: |
| F-16C | U | Startup author/resolve | 8.9097 | 107.58 | 169.16 |
| F-16C | S | Startup author/resolve/bind | 11.0261 | 116.57 | 169.16 |
| F-16C | U | Bridge to native DTO | 7.6107 | 33.30 | 98.46 |
| F-16C | S | Bridge to native DTO | 1.1106 | 11.72 | 37.38 |
| F-16C | U | Per-world factory load | 421.3740 | 0.09 | 0.15 |
| F-16C | S | Per-world factory load | 410.7137 | 0.09 | 0.15 |
| F-16C | U | Per-spawn bridge + factory | 8.3876 | 33.38 | 98.46 |
| F-16C | S | Per-spawn bridge + factory | 3.0983 | 11.79 | 37.38 |
| Ground | U | Startup author/resolve | 1.8404 | 18.87 | 31.97 |
| Ground | S | Startup author/resolve/bind | 2.3401 | 21.13 | 33.81 |
| Ground | U | Bridge to native DTO | 1.4967 | 14.54 | 25.94 |
| Ground | S | Bridge to native DTO | 0.5108 | 8.37 | 18.18 |
| Ground | U | Per-world factory load | 383.0993 | 0.09 | 0.15 |
| Ground | S | Per-world factory load | 407.7525 | 0.09 | 0.15 |
| Ground | U | Per-spawn bridge + factory | 1.7102 | 14.61 | 25.94 |
| Ground | S | Per-spawn bridge + factory | 1.1057 | 8.44 | 18.18 |

Memory covers Python traced allocations only; native C++ heap/RSS is not measured.
In particular, 0.15 KiB for world loading is only Python wrapper allocation, not
the native world's footprint. S increases one-time binding latency and retained
Python memory while reducing repeated bridge/spawn cost. Per-world database load
is unchanged code and dominates latency; its variation here is not an attributed
speedup. No timing threshold or universal speedup claim is inferred from this run.

Reproduce in PowerShell from the worktree:

```powershell
$env:CMO_BUILD_DIR='D:\workshop\Research\Echelon-Forge\build-project-delivery-20261123'
$env:PYTHONPATH='.'
$env:PYTEST_ADDOPTS='--basetemp=.pytest_cache/issue293-benchmark'
$env:BLUEPRINT_BRIDGE_BENCHMARK='1'
& 'D:\workshop\Research\Echelon-Forge\.venv\Scripts\python.exe' -m pytest -q -s tests/content/test_platform_blueprint_adapter.py -k 'latency_and_memory_benchmark or native_factory_state_and_loadout_parity'
```

Recorded result: **4 passed, 44 deselected in 52.45 s** (two three-way native parity
cases plus two real benchmark cases). The ordinary mandatory suite leaves the
benchmark opt-in; skipping it is not benchmark evidence.


## RFC #236 post-stack gates (2026-12-03)

### Module to native capability mapping

The following is the executable qualification mapping in
`tests/content/test_platform_blueprint_adapter.py::_database_assembly`, checked
against `DefaultUnitFactory::build_platform_capability_bundle_template`.
Each module key is also its native `capability_type`; the versioned capability
key vocabulary maps the right-hand family keys to the same native families.
Implementation references remain `platform.definition.<normalized unit name>`;
`DefaultUnitFactory` owns materialization. Matching family alone is
insufficient: type, implementation and required/supported flags must also match.

| Platform / fixture | Module keys -> native capability families |
| --- | --- |
| Air / F-16C | `sensor_ref` -> sensing; `airframe`, `landing_gear` -> mobility; `default_loadout` -> launching; `data_link` -> communication; `health_and_damage_model`, `aircraft_vulnerability_synthetic_profile` -> survivability |
| Ground / infantry | `ground_mobility_flat_deferred` -> mobility; `land_tactics` -> doctrine; `command_link` -> command; `health_and_damage_model` -> survivability |
| Naval / DDG-51 Flight I | `sensor_ref`, `sensor_refs` -> sensing; `ship_platform_mobility` -> mobility; `ship_platform_survivability`, `naval_stores`, `health_and_damage_model` -> survivability; `naval_weapon_system` -> launching; `command_link` -> command; `data_link` -> communication; `naval_platform_doctrine` -> doctrine |

These bounded mappings are compared with actual factory plans in native tests;
Ground mobility's deferred label does not assert an implemented maneuver model.
The import fixture stores native owner references in ignored
`_qualification_native_owners` metadata. Removing that metadata produces the
exact authored JSON value; module declarations do not manufacture native fields.
Physical data remain in the bound native snapshot and are checked by ECS parity;
no ship module mass/power decomposition is inferred from displacement.

### Hardpoints, multiple stores and Su-35S reconciliation

A `HardpointContract` names the station, mount class, allowed module kinds and
optional capacity in kg. A `LoadoutSelection` names one module and a positive
integer quantity. The resolver checks existence, kind, mount compatibility and
`mass_kg * quantity <= capacity_kg`, plus declared assembly mass/power limits.
Legacy lowering writes a single store as a string and repeated identical stores
as an ordered string array. Native legacy JSON may contain heterogeneous arrays;
a single blueprint selection cannot express a heterogeneous rack. Duplicate
station selections reject. Native admission checks each store and total mass.
The typed bridge rejects quantities other than integer one before publication;
legacy array support does not establish typed multiple-store parity.

All 12 Su-35S stations were inspected: capacities for 1..12 are
`150, 300, 500, 1000, 800, 800, 1000, 500, 300, 150, 150, 150` kg.
Stations 1/10/11/12 are rails; 2/3/4/7/8/9 are pylons; 5/6 are fuselage mounts.
The corrected four-store default places R-73 on rails 1/10 (105 <= 150 kg)
and R-77-1 on pylons 2/9 (190 <= 300 kg). No station capacity is relaxed.
`test_unit_loadout.py` verifies all station capacities, Python lookup, native
factory admission, exact unit reloading and successful materialization.
`unit_loadout.py` is a reader; admission remains the native owner's job.

`r73.json` uses only the local research leaf's Tier C public source facts:
105 kg launch mass, about 2.90 m length, 0.17 m diameter, Mach 2.5 class,
8.0 kg within the 7.4-8.0 kg warhead interval, IR guidance, and radar proximity
with impact backup. Geometry and the source interval are provenance metadata;
850 m/s is explicitly a constant-speed engineering proxy (Mach 2.5 x 340 m/s),
not calibrated atmospheric performance. Unauthored maneuver/seeker/fuze/effects
coefficients inherit engine defaults and are labeled uncalibrated proxies.
Impact backup is recorded as source evidence, not a new combined native fuze
model. No lethal radius, seeker discrimination or hit probability is invented.

### Canonical Naval migration evidence and authoring size

`DDG-51_Flight_I_USS_Arleigh_Burke` now joins the Air/Ground parity matrix.
The unchanged ship resolves through `resolve_platform_assembly`, exports via
`lower_to_legacy_unit_definition`, binds via `bind_native_platform_definition`,
and uses the existing adapter, binding DTO constructor, loader and factory.
Three seeded native worlds (legacy, unsealed typed, canonical bound typed)
require identical serialized ECS state/RNG digests, all public observations
and instrument fields at setup and after four steps. Exact `ship_platform`,
primary/additional sensor refs, abstract stores and all four native weapon
mounts are preserved. Burke has no aircraft `default_loadout`; its Naval mount
inventory stays in `naval_weapon_system`, and blueprint station loadout is empty.
Canonical bridge call guards also prove no repeated resolver/legacy lowering.

`test_naval_blueprint_identity_and_authoring_measurement` reverses module-map
insertion, blueprint-slot and selection traversal, then requires identical
public plan content, digest and typed request. Compact UTF-8 JSON with sorted
keys and separators `(',', ':')` measures **7,211 bytes** for the legacy ship
and **773 bytes** for its explicit assembly selections: **10 selections,
0 overrides, 4 preserved mounts**. The selection document is 89.3% smaller;
this measures repeated assembly authoring only. Reusable module/blueprint
contracts, evidence and the required native snapshot still exist. There is no
claim of total storage reduction, editing-time reduction or standalone runtime
loading of that selection document. Existing latency figures above remain
measurements of their original Air/Ground fixtures, not Naval timing evidence.

### Negative-case matrix before publication

| Control | Rejection owner / diagnostic |
| --- | --- |
| Unknown required module ref | resolver / `platform.module_unknown` |
| Ref with wrong module kind | resolver / `platform.module_kind_mismatch` |
| 190 kg store on 150 kg boundary probe | resolver / `platform.loadout_capacity_exceeded` |
| Two 105 kg stores on 150 kg boundary probe | resolver / `platform.loadout_capacity_exceeded` |
| Two 105 kg stores within a 300 kg probe | typed adapter / `platform.native_loadout_quantity_unsupported` |
| Missing required capability | resolver / `platform.required_capability_missing` |
| Selected but unsupported required capability key | typed adapter / `platform.native_capability_key_unknown` |
| Stale blueprint/module/evidence or changed native snapshot | seal/import checks / identity or projection mismatch (existing regressions) |
| Native capability semantics drift | factory-plan comparison / `platform.factory_plan_capability_semantics_mismatch` |

The seven Naval-specific controls run in
`test_naval_blueprint_rejects_before_typed_publication`. Hardpoint probes are
explicit synthetic qualification contracts; they do not add fictional rails to
the authored Burke. Every control raises before returning a typed request.

### Verification and reversible rollback

With the specified CPython and native build, the required five-file suite plus
`tests/content/test_unit_loadout.py` reports **117 passed, 3 skipped in 15.26 s**.
The three skips are explicitly opt-in latency benchmarks (one per parity unit).
The authoring measurement reports **1 passed, 58 deselected in 0.22 s**.
The first run encountered seven `WinError 5` temp-directory errors; setting
`PYTEST_ADDOPTS=--basetemp=.pytest_cache/rfc236-gates` resolved them.
`ruff check` passes for both touched Python files. Dependency policy reports
`transition_count=1`, `states=allowed:3165, compatibility:37, transitional:1`,
`findings=0`. Internal governance against `origin/main` reports
`files_checked: 5`, `lines_checked: 306`, `errors: 0`, `warnings: 0` for its governed
code surface; this is not a count of all changed tests/content/docs.
No architecture test is added, so suite-authority registration is unchanged.

Rollback is explicit and reversible:

1. For an opt-in blueprint consumer, stop publishing typed setup requests and
   restore the existing `WorldSpawnRequest(type_name=...)` caller. Retain the
   original unit JSON and seeded setup as the comparison baseline.
2. Reset/recreate affected worlds through the existing facade, reload the known
   unit snapshot with `UnitDefinitionLoader`, and replay the same seed/setup.
   Never attempt to mutate already materialized ECS entities from Python.
3. Require the same ECS/RNG and observation/instrument comparisons before
   restoring traffic. The three-world parity test executes both fallback and
   canonical routes, providing a bounded executable rollback check.
4. Roll back this gate's tests/docs as one reviewable change if needed. Keep
   `r73.json` and the corrected Su-35S assignments together as an independent
   content repair; removing R-73 while retaining its references reintroduces
   invalid content. A full content revert restores that known prior defect and
   requires quarantining Su-35S scenarios until a valid snapshot is restored.
5. Re-enable typed publication only after the required suite and owner review.
   This gate introduces no production switch, schema replacement, migration of
   stored worlds, or second factory. Lifecycle remains proposed pending signoff.

## RFC #458: entity mechanism binding

The [Runtime Composition baseline](runtime_composition_baseline.md) defines
implementation admission; the [mechanism ports ADR](typed_mechanism_ports_adr.md)
defines typed dependencies and state semantics. This follow-up to #236 extends
the target of the existing resolved spawn plan, rather than introducing a new
entity factory or a second content authority.

An entity assembly may select different admitted mechanism implementations
from another entity in the same world. Resolve each selection, version,
parameter set, and dependency closure before native publication. Mechanism
configuration belongs to the chosen implementation; do not require every
implementation to populate a universal tuning record. Distinct parameter values
may share structural execution plans, but resolved binding identity must retain
those values. Mutable state is independently owned by each entity unless an
explicit shared-state contract declares otherwise.

The existing typed spawn/materialization contract is the extension point;
DefaultUnitFactory remains the materialization owner. Do not widen the legacy
JSON converter into another production mechanism resolver, or treat a static
blueprint seal as evidence of executable admission. The bounded proof must
exercise two benign heterogeneous selections in one world, separate state,
configuration binding, and failure before partial publication. Maintain the
legacy default path until parity and caller migration justify retirement.

### ReferencePhysicsBody owner admission (p3d bounded delivery evidence recorded)

The current bounded native path explicitly selects the exact generated
`builtin.mechanism_reference.v1` closed plan (101 component / 43 resolved-system /
3 kernel-system contributions). The maintained `builtin.default_compatibility`
path stays 94/37/3 with unchanged algorithms, database and default behavior.
Default facade/batch/kernel constructors delegate to the explicit generated
default closed-plan path. The same validated selected contribution view owns
registration, executable-graph hashing and the realized identities checked by
facade evidence; no second content resolver, factory, service builder or registry
is introduced.

Mixed-profile materialization uses the unified selected registry bootstrap:
unchanged default components/systems, common state-transfer reflection, then the
existing `SimObject` cleanup tag precede reference-only types. `SimObject` is not
an extra component contribution. Both construction orders and real motion
spawn/step passed the fresh direct regressions; default worlds avoid implicit
reference-type registration during kinematics checks. Episode reset preserves composition and
provider scopes even as batch generation advances; destruction/regrowth, not
reset alone, creates a fresh scope instance.

`ResolvedPlatformSpawnPlan.mechanism_bindings` remains authoring data. Structural
validation, a static blueprint seal, wire `admitted=true` and correct hashes do
not grant execution. Under the selected reference profile only,
[`DefaultUnitFactory::admit_spawn_plan`](../../../src/models/core/default_unit_factory.h)
checks the actual factory capability semantics and lowers one complete supported
binding into an immutable owner-local `AdmittedSpawnPlan`. Kernel preflight occurs
before reservation or stable-serial allocation; the factory consumes the token
during materialization under that same composition operation, rather than resolving
the supplied request back to a type-name default. Generic/default validation
continues to fail closed on nonempty mechanism bindings.

Only the owner-provided `ReferencePhysicsBody` footprint is admitted: exactly one
room, heated-room or drag binding per entity, with independent immutable
parameters, scratch and published state. Different entities may select different
models in the same world. Aircraft/legacy force ownership is not widened.
Type-name-only spawning of this body fails; loaded definitions may not overwrite
its owner definition. Legacy `try_set_entity_kinematics` returns false before
mutation for reference model entities so environment sampling placement cannot
diverge from model-owned motion state. Model/state/factory-definition hot
replacement is not admitted.

The recursive heated-room child is statically lowered into the fixed native room
stages and one terminal publication; only parent heater power is overridable.
Parameter hashes preserve author-supplied bytes, including integer/float lexical
distinctions; native compact ordered-unique JSON acceptance is not certification
of the Python author's stricter canonical encoder. Complete graph SHA-256 owner
pins cover ports, dependencies, state, clock and defaults, not just names/counts.

The same owner-selected stage catalog keeps three maintained default entries and
adds six for reference, including zero-world metadata. Its bounded Python
qualification bridge uses the existing projector, native DTO snapshots and
explicit native-system order; only the terminal publisher declares persistent
business-state writes, while non-publisher scratch uses packets/reset barriers.
Heated-room projects its pinned room child, not an additional runtime heater
system. This projection remains non-executing; blueprint seals and stage
qualification still do not mint `AdmittedSpawnPlan` tokens.

The six native reference phase nodes run serially after `PostUpdate`, using fresh
`IEnvironmentModel` queries in their own sampling phase (not a global pre-update
snapshot), explicit-Euler thermal and semi-implicit drag updates with timestep/
stability guards. All reference candidates validate before scalar/vector commit.
This is a reference-package publication transaction, not rollback of earlier
default systems or an all-or-nothing facade setup. Flecs callbacks record
`FailureState`; kernel-after-`progress` reporting enters the existing batch fault
fence and reset path. Expected preflight rejections leave the batch healthy;
post-reservation factory/observer/callback faults keep their existing fence.
No raw binding executes mechanism business logic. Manual exact trace/direct-stage/
clock restore and native snapshot/fork have no reference admission and fail closed.
Native world export/restore has an explicit profile gate. Scenario serialization
instead checks `factory->has_only_builtin_definitions()` (false for the
reference-enabled default factory); `restore_scenario_settings` has no equivalent
profile gate and only restores its environment/tuning payload. None of these
narrower surfaces establishes reference state-complete replay.

Shared default construction and retirement of unused registry/provider validation
helpers support bounded P6 consolidation without algorithm retuning. Parity rests
on frozen identities/registration, same-build implicit/explicit entry-point checks
and maintained regressions, not common construction alone or an old-binary
differential.
The still-consumed default component fixture helper retains its delegating name;
partial registration helpers are internal rather than a parallel factory path.

The `2026-12-07` `p3d` build verified immutable code revision
`4401e4941f99b762629b4968d821cc20b9327d80`, source tree
`99d640f3b019408c2a79597aad40a44713459e3f`. RFC #458 direct native, Python-binding,
owner preflight/materialization, heterogeneous/recursive/environment, publication/
fault and bounded default-path regressions passed. Formal shared-process and
fresh-process construction/step/memory/throughput runs completed successfully.
Together these complete bounded P3-P6 engineering delivery;
the [implementation/evidence ledger](../work/issues/rfc458_native_reference_implementation.md#verification-and-cost-evidence-ledger)
records strict cost-summary checks completed with zero errors. Same-build overhead
comparisons are not equivalent-physics speedups or arbitrary acceptance thresholds.

Aggregate validation is **not all green**. Isolated pre-implementation and frozen-source
runs reproduced the same binding-quarantine failures with byte-identical relevant
files; this is inherited cross-owner contract/guard debt. No guard, allowlist or
expected count was weakened to force a pass. The original `p3d` summary also stays
partial: its header selector includes an obsolete nonexistent input rather than a
native build failure. Follow-up proof and exact dispositions remain in the ledger.
Broader production admission and explicit owner signoff are separate, and these
ADRs remain `proposed`.
No old-binary differential, cross-platform replay, third-party replacement or broad
physical calibration is claimed. Documentation-only changes after the frozen code
revision do not represent a rebuilt native artifact. Earlier failed/interrupted HEI
attempts and the failed cost smoke remain historical records, not new `p3d` metrics.
The #293/#236 benchmarks above likewise retain their original build/fixture scope.
No default algorithm retuning, production database cutover or broader Runtime profile
admission follows from this engineering delivery or from RFC issue closure.
