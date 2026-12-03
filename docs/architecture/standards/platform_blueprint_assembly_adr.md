# ADR: versioned platform blueprints and capability assembly

Language:
- English canonical: `platform_blueprint_assembly_adr.md`
- Chinese companion: [platform_blueprint_assembly_adr.zh.md](platform_blueprint_assembly_adr.zh.md)

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/platform_blueprint_assembly_adr.md`
Owner: `architecture/content-contracts`
Last verified: `2026-12-03`

**Status:** proposed qualification design; legacy unit JSON and native
materialization remain authoritative.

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
rewrite of existing JSON. Mechanism behavior remains governed by RFC #229 and
the existing provider/model contracts.

## Option comparison and implementation checkpoint

| Option | Disposition in this proposed ADR |
| --- | --- |
| Add all blueprint fields to UnitDefinition | keeps the loader owner but widens a legacy flat record |
| Explicit typed authoring projection to existing content | proposed bounded route; native factory still materializes entities |
| Load research/template documents directly | rejected; draft evidence is not admitted executable content |

The prototype records module parameter digests and native references, applies finite numeric bounds, and explicitly maps selections to existing UnitDefinition fields. Bounded mass, power-budget and slot-mount checks reject incompatible assemblies before publication. Explicit hardpoint contracts and loadout selections validate mount class, allowed module kind, quantity, capacity, physical metadata and native identity; these values are included in the canonical plan identity. Legacy lowering requires a declared loadout path and matching evidence, so a selected loadout cannot disappear during projection. `UnitDefinition::default_loadout` retains the legacy one-string form and also accepts an ordered string array for multiple stores on a station. Native factory admission checks each reference and missile type and rejects empty arrays, invalid station capacity, invalid store mass, and summed store mass above the hardpoint capacity. Materialization preserves deterministic order, assigns stable child names to extra stores, and resolves each released store back to its indexed weapon definition. F-16's two AIM-120C-7 stores now use 300 kg stations 2 and 8; the two AIM-9X stores remain on 150 kg wingtip rails. The authored-content census leaves Su-35 unresolved because two R-73 references do not resolve and its 190 kg R-77-1 stores exceed the 150 kg wingtip capacities. The typed bridge preserves selection quantity in the native projection and request identity, binds the full legacy definition digest into its IDs, and rejects a plan whose lowering would change that snapshot. It also uses a versioned qualification mapping from authored capability keys to the native capability-family vocabulary, records that mapping digest in the typed request identity, and rejects unknown keys before DTO publication. It compares the shared source type and capability semantics with a plan returned by the native factory; family, capability type, implementation reference, and required/supported flags must match. `WorldBatchRuntime` now exposes that factory-resolved plan through a read-only query for qualification diagnostics; the factory remains the only materialization owner. The database-backed F-16 factory plan is explicitly queried, and a partial authored mapping is rejected before typed DTO publication. Policy admission binds the maintained observation view identity/version before model context publication. F-16 and Ground infantry loader/factory observation parity is exercised at setup and after four steps. Owner-approved mapping, rollback behavior, broader native unit compatibility and production review remain open.

See [qualification evidence and remaining gates](../work/issues/rfc_qualified_composition_implementation.md). Lifecycle remains proposed; this checkpoint does not establish owner approval or production admission.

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

Hardpoint `quantity == 1` remains mandatory for typed admission until #236's native
multi-store bridge. Booleans, floats and other quantities reject before DTO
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
