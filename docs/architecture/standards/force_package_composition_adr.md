# ADR: force-package and group composition

Language:
- English canonical: `force_package_composition_adr.md`
- Chinese companion: [force_package_composition_adr.zh.md](force_package_composition_adr.zh.md)

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/force_package_composition_adr.md`
Owner: `architecture/joint-contracts`
Last verified: `2026-12-03`

**Status:** proposed qualification design; existing scenario expansion and
Joint/tasking contracts remain authoritative.

## Decision

Define a reusable versioned force-package authoring projection for unit
assemblies, roles, containment, command relationships and layout. Compile it
to the existing scenario entities and Joint/tasking contracts. Do not make the
generic compiler a second ECS, command or domain-tactics authority.

Package members may reference platform assemblies from the platform blueprint
contract or finite nested packages. Expansion must be a deterministic DAG:
cycles, duplicate scoped IDs, unresolved imports and contradictory side/role
constraints fail before entity creation.

## Separate relationships

Membership/containment, task authority, communications links and dynamic orders
are distinct. Nesting does not grant command authority, radio reachability or
information rights. A shared package schema owns stable IDs, roles, provenance
and generic anchor/layout references; Air, Naval and Ground adapters own
formation, embarked inventory and domain geometry rules.

The existing CSG compiler is retained through an explicit adapter and remains
covered by its regression suite. Generic roles cannot silently absorb
Naval-specific roles such as carrier or escort semantics.

## Bounded proof and gates

The qualification proof should compile one Air formation, one Naval group and
one Ground squad, plus a nested package. Negative fixtures cover cycle,
duplicate ID, missing member, wrong side/role capability, invalid frame and
invalid placement. Compare normalized expansion with existing CSG behavior and
assert no mutation on rejection.

Production activation requires reviewed schema/version ownership, deterministic
identity, native Joint/tasking admission and domain-owner approval. Runtime
orders remain the authority for dynamic group changes.

## Option comparison and implementation checkpoint

| Option | Disposition in this proposed ADR |
| --- | --- |
| Generalize CSG in place | retains geometry/inventory owners but mixes organization into a domain-specific format |
| Organization frontend lowering through scenario/CSG owners | proposed bounded route; placement and commands keep existing owners |
| Separate runtime per force/package family | rejected; creates competing world and placement authorities |

Compiled relationships now survive identity calculation with instance-scoped endpoints. Nested role capabilities and reused package instances are validated; frame, anchor and provenance are retained. The qualification CSG adapter binds explicit entity and assembly maps to each existing compiled group, checks group/entity/inventory metadata, and delegates a fresh fully qualified snapshot to the existing loader. Full named and mirror S0 fixtures preserve native entity positions and replay frames. CSG placement, geodesy and native materialization remain its owners. Executable command/inventory migration remains open; relationships are evidence, not granted authority.

Historical qualification checkpoint notes (`docs/architecture/work/issues/rfc_qualified_composition_implementation.md`, retired to Git history in PRs `#355`–`#358`) remain recoverable via `git log`. Lifecycle remains proposed; this checkpoint does not establish owner approval or production admission.

## Qualification snapshot and digest ownership (Issue #294)

### Mutable pair versus owner-issued seal

| Boundary | Mutable pair (baseline `3fe2bddd7`) | Sealed snapshot (selected) |
| --- | --- | --- |
| Qualified scenario | Mutable `CompiledScenario` plus a frozen evidence record | One opaque `CsgScenarioSnapshot` shared by all qualified groups of the issuing compiler instance |
| Stored payload | Compiler dictionaries remain writable | Owner holds an immutable canonical JSON string; the handle has no writable state |
| Read/export surface | Mutable compiler dictionaries | `merged_scenario_data` decodes a deeply frozen view using `freeze_json_mapping`; `instantiate()` returns detached ordinary dictionaries/lists |
| Evidence admission | Rebuild binding projections and re-hash subset evidence during load | Compare every public evidence field with an owner-issued immutable receipt, bound to the seal and complete package identity |
| Publication | Load the validated mutable input | Decode the sealed payload into an ordinary `CompiledScenario`, retain the existing compiler runtime DTOs/dependencies, replace its CSG metadata from the decoded payload, then call the existing loader once |
| Source/dependency drift | Revalidate current inputs | Still revalidate current inputs; a seal never substitutes for `CompiledScenario.is_fresh()` |

The compiler itself is unchanged. Qualification and publication both call
`is_fresh()` and check runtime CSG metadata against merged CSG metadata. The
current whole-scenario digest must match the issuing owner's snapshot digest;
legacy compiler output with an empty semantic digest still gets an explicit
canonical hash. Publication requires the exact issuing compiler instance, all
groups exactly once, and the exact independently supplied compiled-package scope.

The handle has no payload slots or instance dictionary: even
`object.__setattr__` cannot replace its digest. Its nested read surface consists
of mapping proxies and tuples; direct geometry, inventory, binding or environment
writes raise `TypeError`. Editing an exported dictionary does not change the
seal or source. A new handle has no owner receipt and cannot be published.
Owner state is private, with weak handle/cache entries; immutable receipt values
do not retain their handle, avoiding a source/snapshot retention cycle.

All existing public digest encodings and evidence fields are retained; the
`snapshot` handle is additive. Published data uses ordinary dict/list shapes,
preserving existing native CSG consumers and `CompiledScenario.is_fresh()`.
Receipts are process-local admission records, not portable authentication:
persisted evidence or a recompiled replacement must be qualified again. This is
a synchronous between-phase guard; concurrent mutation of compiler/runtime DTOs
during validation/loading is outside this contract.

| Qualification digest | Owner and covered content | Publication check |
| --- | --- | --- |
| `package_identity_digest` | Generic compiler: schema, package reference, entities/roles/sides/assemblies/provenance, relationships, package instances/frame/anchor/provenance, native-type bindings | Independently supplied package reference and digest must match; recompute its complete v1 identity with `CompiledForcePackage.is_fresh()`. This independent change detection remains necessary. |
| `entity_bindings_digest` | Adapter: sorted scoped-ID/native-name pairs | Retain the original digest and exact binding/projection values in the owner's receipt. Any altered field, including a correlated binding/projection/digest permutation, rejects. |
| `scenario_digest` | Scenario compiler: complete merged scenario, including positions, membership, inventories, metadata and environment | Revalidate the source and compare the complete current digest with the seal and qualification. Reuse `semantic_digest` only after successful freshness validation; explicitly hash legacy output. |
| `embarked_inventory_digest` | CSG owner: selected group's complete inventory | Retained partial domain audit evidence. Compute at qualification and compare the published field with the immutable receipt; whole-scenario freshness protects its underlying content. |
| `geometry_digest` | CSG owner: complete `meta.csg.geometry` | Retained partial domain audit evidence. Compute once per seal, shared by groups and `evidence_refs`; receipt comparison protects the public field. |
| `compiled_relationships_digest` | Generic package relationships, including package ownership | Retained partial relationship audit evidence. Receipt comparison protects both this digest and `relationship_edges`; complete independent package freshness protects current relationship content. |

`evidence_refs` remains a descriptive index of package, relationship, scenario
and geometry identities. `entity_binding_projection` and `relationship_edges`
remain explicit evidence. All are included in receipt admission; none grants
command authority. `CompiledForcePackage.as_dict()` continues to export
detached record dictionaries with the unchanged v1 identity encoding.

### Removed recomputation and retained guards

Qualification still validates the DAG, side/capability constraints, frame/anchor,
group/ship membership, inventory hosts/counts and explicit type/role/side/member
bindings. Publication no longer rebuilds `sorted_bindings`,
`expected_projection`, compiled entity/type lookups, native entity lookups or
projection membership sets, nor re-hashes binding/inventory/geometry/relationship
subsets. Those values are already fixed by the owner receipt and sealed payload.
Every public digest still has a negative tamper test.

Whole-source freshness (including source/import mtimes and OOB existence),
runtime CSG metadata coherence, independent complete package freshness, exact
source ownership, complete group coverage and package scope remain mandatory.
No domain validation or independently useful/public digest is removed.

Negative fixtures reject source geometry/guide/inventory/type/host/role/side/
member/group/environment drift, including legacy empty digests and fresh
recompiled replacements, before a recording loader is invoked. Real temporary
source/import mtime changes and provenance deletion also reject before loading.
Named and mirror S0 tests use seeds 3 and 19, compare the entire scenario and CSG
inventory metadata, all native spawn names/positions and 241 native replay frames.
Nested packages retain native metadata/replay parity.

### Measured qualification plus native load

Measured locally on 2026-12-03 with the mandated Python/build directory, comparing
baseline `3fe2bddd7` and the selected implementation in one process. Each version
has two warmups and 60 timed samples per full scenario, alternating version order
and seeds 3/19. Timing includes both group qualifications, fresh loader creation
and real native load. Compilation, independent caller package construction and
database loading are outside the interval. No recording/mock loader is timed.

| Full S0 scenario | `perf_counter` median ms, pair → seal | Process CPU mean ms, pair → seal | SHA payload computations, pair → seal |
| --- | --- | --- | --- |
| named Ford vs Fujian | 28.726 → 29.434 | 27.604 → 28.385 | 22 → 14 |
| Ford mirror | 26.230 → 26.531 | 25.521 → 26.042 | 22 → 14 |

Per full qualification/load, adapter hashes fall from 15 to 7; complete scenario
hashes remain 3 and package hashes remain 4. Publication alone removes all 7
adapter subset re-hashes. Snapshot issuance adds one canonical JSON encoding,
without another SHA computation. Existing digests retain identical bytes/values.

| Allocation/code measure | Mutable pair | Seal |
| --- | ---: | ---: |
| named: positive net retained traced blocks | 553 | 1611 |
| named: traced peak bytes | 65238 | 145990 |
| mirror: positive net retained traced blocks | 546 | 1627 |
| mirror: traced peak bytes | 66316 | 148278 |
| publication function physical lines (AST span) | 84 | 52 |
| complete adapter physical lines | 340 | 386 |

Allocation tracing is a separate untimed native load after collection; counts are
positive net retained Python blocks, not cumulative allocations, and exclude the
native heap. The seal intentionally retains detached published JSON, increasing
allocations. Publication code shrinks 38.1%, while owner/seal support grows the
whole adapter by 46 lines. This measurement shows fewer hashes and simpler
publication, **not a CPU or whole-module size reduction**: observed wall time is
2.5% higher for named and 1.1% higher for mirror. CPU timing on Windows is coarse;
these local samples are not a throughput guarantee.

Reproduce with `CMO_BUILD_DIR=D:\\workshop\\Research\\Echelon-Forge\\build-project-delivery-20261123`,
`PYTHONPATH=.` and the mandated interpreter:

```powershell
& 'D:\workshop\Research\Echelon-Forge\.venv\Scripts\python.exe' -c "from tests.scenario.test_force_package_csg_adapter import benchmark_csg_qualification; import json; print(json.dumps(benchmark_csg_qualification('3fe2bddd7', samples=60), indent=2))"
```

## Common authored ForcePackage migration and bridge retirement

1. **Own the common authored contract.** Review/version the serializable
   `ForcePackage` DAG, assembly references, scoped IDs, roles, side/capabilities,
   provenance, relationships and frame/anchor references across Air/Naval/Ground.
   Keep CSG station/geodesy and embarked-inventory parameters in a typed Naval
   extension; generic membership does not infer domain tactics or task authority.
2. **Lower common authoring through existing owners.** Introduce explicit
   authored ForcePackage fixtures alongside legacy CSG groups. Compile generic
   organization once, pass Naval layout references to the existing CSG geometry
   compiler, and emit the existing scenario entities/CSG metadata. Maintain an
   explicit legacy importer; do not recover assembly identity from naming rules.
3. **Shadow and gate the migration.** Compare legacy and common-authored paths
   for full named/mirror S0 and nested packages at seeds 3/19: normalized entities,
   native types/spawn names/coordinates, inventory, geodesy and replay. Retain
   malformed-input, sealed-write and source/package/disk-drift rejection gates.
   Require schema/domain-owner review and existing native Joint/tasking admission.
4. **Move consumers and snapshot ownership.** Switch callers to the common
   authored package and a shared compiler-owned sealed-snapshot admission API.
   Preserve independent complete scenario/package freshness and existing public
   audit digests. Reissue process-local receipts after reload/recompile rather
   than trusting serialized qualification records. Migrate executable command
   relationships only through the existing Joint/tasking contract.
5. **Retire only CSG bridge machinery.** Once all maintained callers/fixtures use
   common authoring and the legacy importer has no remaining consumers, remove
   CSG-derived package reconstruction, caller-maintained entity binding tables,
   the CSG-only qualification entry points/projection checks and their local
   receipt registry in favor of the shared admission owner. Remove legacy
   authoring compatibility after its reviewed deprecation window. Keep the CSG
   geometry/station/geodesy compiler, Naval inventory semantics, native loader
   and regression fixtures throughout; this migration does not replace them.

Lifecycle remains proposed. These steps define the exit gates; they do not claim
that a common production authoring format, owner approval or bridge retirement
has already shipped.

## RFC #237 post-stack convergence gate (2026-12-03)

The executable proof is
`tests/scenario/test_force_package_csg_adapter.py::test_independent_authored_blueprint_package_converges_through_native_facade`.
`_FORD_AUTHORED` is an independently authored two-tier task group/screen: seven
fixed hull instances, organization IDs unrelated to CSG entity names, and explicit
Naval placement bindings. It is not reconstructed from compiled CSG metadata.
Each distinct hull uses #236 `resolve_platform_assembly` and
`bind_native_platform_definition` against an unchanged maintained database record.
Assembly IDs include the source definition digest; members reference those IDs,
not native type names. This is a bounded unchanged-hull import, not evidence that
arbitrary Naval module substitutions or typed capability mappings are admitted.

The package is compiled first; explicit assembly/type and organization/placement
bindings lower its hull content into the maintained named Ford vs Fujian S0 layout.
`ScenarioCompiler` owns expansion and geodesy; the sealed qualification adapter
then calls the existing scenario loader backed by native `RuntimeFacade`.
Reversing both root and screen members preserves the entire compiled package and
qualification identity. At seeds 3 and 19, the authored and historical inputs
produce identical complete scenario data and semantic digests, native hull names
and positions, CSG inventory/geometry metadata and spectator replay frames.
The existing named/mirror tests retain full 241-frame regression coverage; the
independent-authoring test checks setup and two native steps.

Membership survives only as scoped organization evidence. `task_order`,
`mission_command`, the scenario payload and runtime metadata remain identical to
the maintained fixture. No organization graph or qualification snapshot is added
to an agent observation. Replay and full scenario snapshots are privileged test
and spectator evidence, not authorized agent truth views. Existing observation
and Joint admission owners retain information/command rights; this proof grants
no new rights and does not claim policy-view or executable-command migration.

### Complete rejection controls

`test_force_package_negative_controls_reject_before_publication` asserts the
exact diagnostic component (stable code and path), no recording-loader calls,
and unchanged compiler freshness. Multiple independent errors remain sorted.

| Control | Stable code | Path form |
| --- | --- | --- |
| Duplicate scoped member ID | `force.member_id_duplicate` | `packages.<package@version>.members.<id>.member_id` |
| Missing assembly | `force.assembly_unknown` | `members.<scoped.member>` |
| Missing subpackage | `force.package_unknown` | `members.<scoped.member>` |
| Membership cycle | `force.membership_cycle` | `packages.<package@version>` |
| Conflicting side | `force.side_conflict` | `members.<scoped.member>` |
| Incompatible child frame/anchor | `force.frame_anchor_conflict` | `members.<scoped.member>` |
| Missing role capability | `force.role_capability_missing` | `members.<scoped.member>` |
| Unauthorized command/authority claim | `force.command_authority_unauthorized` | `relationships.<scoped/source>-><scoped/target>` |

The generic compiler may retain a `task_authority` declaration as identity-bound
evidence. The CSG publication bridge has no Joint authorization receipt and
rejects every such declaration before issuing a seal. Membership cannot satisfy
that authorization. The positive membership-only native proof and negative
explicit-authority fixture exercise the distinction. Existing stale-source,
receipt, inventory-host/count, binding/type/role and snapshot-tamper tests remain
required pre-publication controls.

### Tracked historical entry inventory

Inventory scope is all tracked files under `scenarios/`, `python/scenario/` and
`tests/scenario/`, checked using `git ls-files` and `git grep` on 2026-12-03.
All literal `groups` authoring/metadata touchpoints in that scope are listed below.
There is no second historical group expander in these directories.

| Tracked path(s), relative to repository root | Role and disposition |
| --- | --- |
| `scenarios/naval/csg/csg_s0_ford_vs_fujian_named_v1.json`, `csg_s0_ford_mirror_v1.json` | Historical static `groups` shorthand; maintained parity fixtures. |
| `scenarios/naval/csg/csg_s1_ford_vs_fujian_named_v1.json`, `csg_s1_ford_mirror_v1.json` | Historical shorthand plus transit extension; retain existing CSG transit owner and tests. |
| `python/scenario/compiler/group_composition.py` | Sole group validation/expansion, stations, inventory and geodesy owner. Retain. |
| `python/scenario/compiler/service.py` | `compile_path`, `compile_data`, `_expand_scenario_groups`; consumes shorthand once, records OOB existence dependencies, publishes `meta.csg`. Retain compiler entry points. |
| `python/scenario/compiler/validation.py` | Raw/merged/import shape gate, including `groups`. Retain. |
| `python/scenario/force_package_csg_adapter.py` | Temporary explicit bindings, qualification and sealed publication. Retire mapping-only ownership under the criteria below. |
| `python/scenario/runtime/csg_replay.py`, `csg_transit.py` | Existing privileged replay/inventory projection and S1 transit consumers of `meta.csg`; no organization authority. Retain domain behavior. |
| `tests/scenario/test_csg_group_composition.py`, `test_csg_surface_transit.py`, `test_force_package_csg_adapter.py` | Historical shorthand/schema, native geodesy/inventory, transit and bridge regression coverage. Retain parity assertions through migration. |

Other historical/special entry surfaces in the same tracked scope are:

| Surface | Inventory and convergence disposition |
| --- | --- |
| Public compiler aliases | `python/scenario/__init__.py`, `compiler/__init__.py` expose the same `ScenarioCompiler`; no independent loader. |
| Prefab imports and expanded replay input | `compiler/merge.py` consumes `imports[].file` into entities/zones; `service.py` accepts expanded input without expanding twice. Preserve explicit dependency tracking. `test_scenario_compiler.py` covers imports/cache/expanded input. |
| Generated scenarios | `compiler/generation_request.py`, `generation_runtime.py`; `test_scenario_generation_contracts.py`. Existing versioned generation requests feed the compiler; they do not authorize package commands. |
| Environment projection ingestion | `environment_substrate/scenario_ingestion.py`, `projection_setup.py`; `test_environment_projection_contracts.py`, `test_environment_substrate_contracts.py`, `test_environment_substrate_arnis_bundle.py`, `test_eastern_plain_infantry_fixture.py`. Retain the existing environment owner. |
| Native materialization variants | `runtime/kernel_apply.py`, `batch_apply.py`, `world_setup.py`, `models.py`, `roster.py`, `randomization.py`, `geometry.py`, `red_scripted_agent.py` and runtime exports. Existing layout/roster/seed application serves kernel compatibility and facade paths; introduce no new package loader. Tests: `test_batch_maritime_setup.py`, `test_batch_seed_contract.py`, `test_scenario_timestep_setup.py`, `test_scenario_side_validation.py`, `test_scenario_surface_validation.py`. |
| Ground compatibility entries | `scenarios/ground/ground_platoon_tasking_smoke_v1.json`, `ground_platoon_static_occupy_v1.json`, `ground_platoon_support_relationship_v1.json` retain G0/G1 tasking or Aircraft-shell compatibility; `ground_platoon_native_static_occupy_v1.json` is the native static schema fixture. They use explicit entities/tasking, not `groups`; do not infer recursive organization from platoon names. |
| Air and other scenarios | Remaining tracked Air/combined/cruise/landing/takeoff/stable-flight/test/template JSONs use ordinary entities, prefab imports and existing scenario parameters. Cooperative roster/formation/tasking fields remain owned by existing contracts. `scenarios/README.md` and `.zh.md` index canonical entries; no directory-name or scenario-name dispatch becomes a package importer. |

### Bounded old-format importer and mapping retirement

The compatibility boundary is versioned here as
`force.csg_legacy_import.v1`: the four enumerated historical CSG JSON fixtures,
explicit group/member IDs, counts/branch switches, OOB references, station/guide
parameters, embarked hosts and the existing transit extension. Its maintained
implementation remains `ScenarioCompiler` -> `expand_group_composition`, whose
output schema is `csg.group_composition.v2`; no new serialized importer API is
claimed. Future serialization must carry an explicit converter version and
reject unknown versions. Do not guess assemblies from type-name spelling,
scenario names, OOB prose or directory layout. Explicit #236 assembly mappings
must bind accepted unchanged definitions, or pass changed definitions through
the existing content lowering and native admission first. Expanded `meta.csg`
input is replay input, not authority to synthesize authored organization.

Retire `_full_package`/`_nested_package` CSG-derived reconstruction and caller
binding tables only when independently authored versioned fixtures cover all
four CSG entries (including S1 branch/transit variants), assembly identity is
resolved through #236, and shared compiler-owned admission replaces the local
CSG receipt registry. Require named/mirror inventory, geodesy, spawn and replay
parity, the complete negative matrix, dependency-drift rejection, unchanged
observation rights, and Joint receipts for any executable authority. Remove
old-format authoring after its reviewed deprecation window and zero maintained
callers. Keep CSG geometry, inventory, native materialization and their regression
coverage. The current independent proof closes the bounded post-stack test gate;
production activation, common serialized authoring, broader importer migration
and bridge retirement remain proposed.
