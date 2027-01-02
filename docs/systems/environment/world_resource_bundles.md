# Selected World resource bundles

Language: English | [简体中文](world_resource_bundles.zh.md)

## Owner and supported population

`python.scenario.world_resources` packages reusable authoring products, not live
World state. It reuses the existing Environment Substrate generator, catalog,
manifest, projection and derived-product owners; `ScenarioCompiler` and native
`RuntimeFacade` still own instance setup and admission. This is a bounded
implementation toward #545/#564, not completion of the World/State/Dynamics
objectives, a universal World compiler, or a change to #558's frozen migration.

The current population is explicitly selected local-ENU/metre/degree Environment
manifests or the existing `deterministic_fixture_generator@g0-k.20260606`, exact
catalogs and projection profiles, source/evidence byte references, plus optional
ordinary scenario prefabs (`entities`, `zones` and/or existing CSG `groups`), and an optional exact
native unit-catalog manifest/member closure. There is no implicit
catalog discovery, executable resource code, generalized generator dispatch or
automatic promotion from research. Prefab interpretation stays in the existing
Scenario compiler. The room-temperature compiled mechanism remains a distinct
mechanism resource; including its bytes as an unused bundle member would not
establish a second World domain adopter.

Selected `groups` stay unchanged in the retained prefab. The same merge owner
collects root/import/World-prefab occurrences before the existing CSG owner
expands their entities, station geometry and embarked inventory. Group/member
identity, frame/anchor, referenced order-of-battle existence, generated entity
collisions and transit constraints retain that owner's checks; none is silently
overlaid. The ordinary compiler records CSG source references as existence-only
prerequisites, not exact research-content evidence. Environment projection and
CSG expansion remain independent owners; the native transit controller separately
admits actual station Relations after spawn/command delivery. A group declaration
is not a command, active relation or Agency grant. Prefab `imports`, environment
overrides and arbitrary metadata are still rejected by the strict bundle consumer;
ordinary file imports retain their existing recursive occurrence/read facts.

Environment surface zones reach the maintained native setup path. Metadata-only
buildings and nonauthoritative derived indexes retain their existing limits:
no new building collision, LOS, cover, arbitrary raster import or mutable topology
is admitted. Optional selected Eastern metric terrain now reaches its existing
native exact-population owner as described below. The bundle does not expand
native snapshot/transfer support.

## Build and independently selected reads

Construct `WorldResourceInput(declaration, snapshot)` from an existing
`Declaration` and immutable `RawFileSnapshot`. Every input needs an exact raw
SHA-256 pin. `WorldDefinition` has an exact key/version, typed `ExplicitReference`
slots and explicit units/frame and projection selection. Slots are:

| Slot | Selected kind / purpose |
| --- | --- |
| `environment` | `environment.manifest` or `environment.generator_request` |
| `catalog:<catalog-id>` | `environment.catalog`; every referenced catalog must be present |
| `profile:<profile-id>` | `environment.projection_profile` |
| `source:<source-or-evidence-label>` | `world.source_evidence`; exact inventory of declared generation evidence |
| `prefab:<owner-label>` | `scenario.prefab`; selected bytes retained without re-encoding |
| `assembly:<id>` | `scenario.prefab_assembly.v1`; optional pinned assembly operation, with one `assembly:root` |
| `unit_catalog` | `content.unit_catalog_manifest`; at most one exact catalog/version |
| `terrain_overlay` | `environment.held_field_overlay`; optional `native.environment` selection `eastern_plain.field_overlay@1`, requires `terrain` |
| `ground_acceptance` | Optional `ground.field_acceptance`, owner `ground.fixture`, `eastern_plain.field_acceptance@1`. Requires the selected terrain and overlay. |
| `terrain` | `environment.metric_terrain_descriptor`; only `eastern_plain.metric_terrain@1` |
| `terrain_member:<relative-path>` | `environment.metric_terrain_member`; exact native terrain file closure |
| `unit_member:<relative-path>` | `content.unit_definitions` or `content.vulnerability_evidence`; exact complete manifest member inventory |

`compile_world_resources(definition, resources, previous=None)` resolves these
references with the existing Composition declaration/binding operations. Owner
validation rejects incompatible frame, units, catalogs, profiles, held derived
capabilities and empty setup projections. It publishes immutable environment
manifest, zone projection and static derived products, passthrough prefabs, a
pinned bundle manifest with build record, and a separate per-build reuse receipt.
`ef.world-build-record.v2` pins the selected producer inventory. Each generated
recipe includes its own modules and shared identity/compiler code. A generator
change rebuilds the generated manifest; identical output bytes permit reuse of
projection and index products. An index implementation edit does not rebuild
zones or prefabs. Historical v1 records retain the old whole-inventory recipe;
they are readable but cannot count as v2 cache hits. The reader never hashes
present-day producer files to validate a historical selection.

The record captures generator/seed/source identities and actual producer-source
hashes; it is not a whole toolchain/environment lock or proof of physical fidelity.
Source and license evidence is passive author-supplied content, not rights
clearance. Publication and redistribution remain the caller/release owner's
explicit decisions under existing repository licensing rules.

Incremental recipes bind exact typed selections (key/kind/owner/role and pin),
options and producer-source closure. Relabelled bytes do not reuse another kind's
recipe. Historical readers require the complete per-product typed input inventory
and reconstruct recipe evidence from the retained producer record, not current
mutable source files. Stored generation source inventory must agree with retained
object-level source/evidence and producer identities; hashing a malformed manifest
does not admit omitted edges or inconsistent provenance.
Catalog closure is checked independently from the retained manifest's top-level
catalog inventory and every object's `catalog_ref`/`provenance.catalog_id` pair.
Coordinated removal from definition/source/product-input records still fails
when the retained product requires that catalog; missing or contradictory object
lineage also fails. Historical verification does not reopen a catalog source or
run its generator to reconstruct this structural evidence.
Unchanged products retain their immutable objects. A prefab-only edit leaves
environment products reusable; changing a generated input invalidates downstream
manifest/projection/index products. Profiles used by generation are manifest
inputs because the generator validates profile references before publication.
Clean and incremental bundles have the same selected semantic product manifest;
the reuse receipt intentionally differs. No cache files or global store exist.

`read_compiled_world_bundle(manifest_snapshot, payload_snapshots,
expected=selected_declaration)` requires the independently selected exact bundle
key/kind/owner/pin, checks required payload bytes, roles and dependency facts, and
retains those bytes. It supports historical published products without current
source regeneration. This proves selected product identity, not the author's
claim that a transformation was honestly performed. Native setup still performs
its own interpretation and admission. Resource absence or incompatibility fails
explicitly; no substitute version, download, silent regeneration or partial
bundle is returned.

## Publish and inspect a local selection

Use the [maintenance command](../../../tools/maintenance/world_resource_bundle.py)
from the checkout. `ROOT` is the project root the Scenario reader will use.
`REQUEST_SHA256` must be the independently selected raw digest of the request,
not a digest discovered by scanning a directory.

```sh
python -B -m tools.maintenance.world_resource_bundle build \
  --root "$ROOT" --file authoring/build.json --sha256 "$REQUEST_SHA256" --output published
python -B -m tools.maintenance.world_resource_bundle inspect \
  --root "$ROOT" --file "$SELECTION_FILE" --sha256 "$SELECTION_SHA256"
```

For a selection with `terrain`, the separate [native elevation preview](../../../tools/diagnostics/terrain_elevation_preview.py)
uses the same selection file and independent pin. It admits only the terrain in
a private CPU World; it does not spawn entities or advance a Scenario. Color
shows the maximum per half-open block of original cells. Hover for both extrema.
Changing the display grid changes the partition, not the simulation resolution,
observation rights or underlying field. Metadata separates provider, source file
encoding, signed sampling steps, storage layout and display size. Native elevation
resolution is unknown (the 10 m figure belongs to landcover), the vertical datum
is unspecified and uncertainty is not reported.

```sh
python -B -m tools.diagnostics.terrain_elevation_preview \
  --root "$ROOT" --file "$SELECTION_FILE" --sha256 "$SELECTION_SHA256" \
  --columns 128 --rows 100 --output terrain.svg
```


The request is a closed JSON object. `definition` is `WorldDefinition.to_metadata()`;
`inputs` maps **every** reference slot to exactly `{"path": "authoring/lead.json",
"owner_ref": "my.scenario"}` (example for one prefab). Each path is a portable,
root-relative file. The reference supplies the key, kind and raw pin, not the
current file contents. The only optional field, `previous`, takes a complete
four-field `world_bundle` selection from a prior build. It is verified before
reuse. A missing or corrupt previous product never means “try a clean build”.
Omit `previous` explicitly for a clean build. No read command invokes a build.

`build` returns `world_bundle` for the ordinary Scenario directive below,
`selection_file` and `selection_sha256` for the second command, and `receipt_file`
and `receipt_sha256` for build diagnostics. The receipt is not a runtime input.
The default publication includes all **consumed products**, not the authoring
sources or permission to redistribute them. With `--reference-inputs`, passthrough
prefabs, assembly instructions and selected native catalog/terrain files instead
remain external at their selected locations. Generated products are always
written locally. The two forms can have different locator lists but the same
manifest pin. Preserve the root-relative layout when relocating a selection.

The [staged publisher](../../../tools/maintenance/artifact_publication.py)
installs digest-named payloads, manifest and receipt before the selection. An
identical file is neither staged again nor replaced. A different file at that
name aborts the operation. Serialize writers and keep inputs stable. Synchronous
installation errors trigger rollback, not crash recovery or a filesystem lease.
There is no mutable “latest” pointer. New consumers choose an exact selection.

`inspect` consumes the same confined reader as Scenario. It checks retained zone
order, geometry, surface mapping and provenance against manifest objects, then
checks the complete static surface and/or occlusion candidate index including
version and capability flags. Reissuing both a wrong zone and a matching index
cannot override the retained object. This is a read-only view, **not** native
terrain admission, line of sight or cover. A pin is not a claim of authorship.
See [publication and native consumer tests](../../../tests/scenario/test_world_resource_publication.py).

## Deriving and running Ground cases from the same historical World

Publish the pinned `field_acceptance.json` separately as `ground_acceptance`.
It is not a twelfth native terrain member, collision geometry, or authorization
for movement or fires. An older terrain-only bundle never gains a report by
fallback. The [Ground reader](../../../python/rl/ground/fixture_resources.py)
uses an independent selection-file digest and retained product bytes; neither
the authoring directory nor the default test fixture is required.

```python
from python.rl.ground import GroundFieldProxy, SelectedGroundFixture
from python.rl.ground.fixture_cases import ArnisInfantryFixture
from python.rl.ground.curriculum import run_stage

selected = SelectedGroundFixture.read(root, selection_file, sha256=selection_sha256)
fixture = ArnisInfantryFixture(selected)
proxy = GroundFieldProxy.from_fixture(selected)
report = run_stage("S1_flat_waypoint", seed=42, fixture=fixture)
```

Case derivation, preflight, horizon selection, native execution, replay and
optional PPO smoke use the same selection. Each native probe reset re-admits
the terrain and overlay from a private directory. Ground alone reads the
acceptance report. Caches and replay distinguish World manifest pins even when
raster and trace bytes match. An explicit legacy fixture directory also follows
preflight and execution. The probe stays `native_probe_only`; this neither
replaces production WorldBatch nor selects the unit database or PPO config.

## Selected metric terrain consumer

The optional `terrain`/`terrain_member:` selections retain the original descriptor,
two opaque raster files and seven required evidence files (ten files in total).
`environment_substrate.terrain_resource.SelectedTerrainResource` checks the fixed
Environment owner table, not descriptor-selected geometry, file names or parsers.
Only `terrain_overlay` adds an eleventh file, `field_overlay.json`, using a
separate pinned transport profile. No preview/report or implicit layer is read. Missing/extra/aliased
members, another version/pin or changed bytes fail both build and historical read.
The `read(root)` helper reads only the explicit root, once. Historical bundles need
none of those original locators. Adding this selection leaves unaffected
Environment products reusable, with clean/incremental manifest parity.

ScenarioCompiler retains canonical base64 transport for opaque bytes and an
immutable `CompiledScenario.terrain_resource`. Ordinary bundle occurrence/read
facts include binary payloads: actual JSON retains the existing JSON profile;
non-JSON payloads use raw-byte facts even when a locator ends in `.json`.
This transport encoding is not raster conversion, refinement or a new source.
Explicit non-flat terrain, a geodetic anchor or world-yaw randomization conflicts
with this fixed local frame and fails before setup. No reprojection is inferred.

The explicitly admitting `FacadeBatchBackend` first performs ordinary native
setup, then materializes retained terrain bytes in an operation-private directory
and calls `RuntimeFacade.admit_terrain_resource` with each World's fresh owner-issued
elevation precondition. Native Environment independently checks the complete
frozen closure and remains the sole decoder/publisher. Temporary locators are
removed after success or failure; reset re-admits the retained selection and
independent backends retain separate mutable Worlds. A failed admission leaves
that reset unready, not a claimed batch transaction/rollback. Native Environment
owns the admitted in-memory raster after these files vanish. The complete native
snapshot/fork/checkpoint owner pairs settings with that selected terrain closure,
binds its digest, privately prepares the receiver and independently re-exports the
restored child before publication. The selected catalog may coexist in this
closure. Standalone settings still reject loaded rasters. A pinned Eastern metadata layer follows complete native history only. Alternate populations remain explicit failures. Receiver epochs and
writer authority remain independent, and no temporary locator is reopened.
Detached layouts, injected setup appliers and targets without explicit terrain
admission fail rather than dropping the Field.

`WorldBatchVecEnv` and `CooperativeWorldBatchVecEnv` consume the same compiled
selection admitted by the training lock. A selected unit catalog conflicts with
an explicit `database_path` and suppresses default database discovery. Without
a catalog the existing database path remains in use. The native factory admits
the selected catalog before spawn. Batch, individual and automatic resets use
retained terrain and optional metadata. Resetting one World does not republish
its siblings' terrain. Full reset checks all rotation overrides before mutating
any World. A native failure after setup starts still fences reset, not a
cross-World rollback. Detached layouts acquire no resource authority.

This establishes an actual metric-resource World/Scenario/native consumer. It is
not another logical metric Field, general raster import, a Ground runtime, AMR,
cross-domain reconstruction or full UAA family reconciliation.

## Independent native content domain

The optional `unit_catalog` and `unit_member:<relative-path>` products retain the
original bytes, declarations and passthrough input pins. The selected manifest's
`catalog_id`/`exact_version` must agree with its declaration, and every listed
member must have the selected kind/path/raw pin. Missing, extra, duplicate,
case-aliasing or file/directory-conflicting members fail. Member paths must be
portable normalized children. This transport validates the manifest envelope,
not native unit semantics: `SelectedUnitCatalog` never parses unit definitions,
supplies ambient definitions, interprets research or grants rights.

Catalog-only edits leave Environment products identical; clean/incremental
bundles agree. Historical reads retain the selected catalog and members without
reopening source paths. `ScenarioCompiler` carries their exact UTF-8 bytes in
`unit_catalog_resource` and as an immutable `CompiledScenario.unit_catalog`,
including recompilation of detached Scenario data. File-backed bundle reads
remain ordinary `resource` dependencies for Experiment input locks.

`FacadeBatchBackend(scenario_path=...)` or
`FacadeBatchBackend(compiled_scenario=...)` selects this catalog instead of an
explicit `database_path`/`catalog_request`; conflicting selections fail. Before
any native setup, it materializes the retained bytes into a unique private,
operation-scoped directory and invokes the existing native
`RuntimeFacade.admit_unit_catalog`. The native Content/factory owners independently
validate and prepare the entire population. Temporary locators are removed after
admission, also on failure; native retained snapshots outlive them. Reset and
independent instances use separate mutable Worlds/factory caches, and native
growth retains the selected snapshot. There is no new global cache or locator
service, hot replacement, implicit download, or second definition interpreter.

Choose exactly one setup recipe: `scenario_path`, `compiled_scenario` or
`setup_factory`. A factory paired with either scenario input fails before file
reads or native construction, even for a scenario without a catalog. Callers
using a standalone factory can still select `database_path` or `catalog_request`.
A scenario reset uses the retained compilation rather than reopening its path.

Only the setup target that checks the compiled catalog may apply the spawns.
The legacy injected payload callback could route them to another factory, so
catalog setup fails before invoking it or changing either World. Detached layouts
and nonadmitting targets also fail before dropping the
selection. See the [native population tests](../../../tests/scenario/test_world_resource_bundle.py).
This is a second actual World bundle
resource-domain handoff, **not** generic recursive catalog operators, a second
metric Field or family-wide UAA completion. After admission, the bounded
[process-local native branch](../content/unit_catalog_admission.md#publication-and-lifetime)
can retain that same immutable catalog while preparing independent factory/World
receivers; it does not export a durable/cross-process catalog checkpoint.

## Recursive Environment composition

The internal authoring owner
[`environment_substrate.composition`](../../../python/scenario/environment_substrate/composition.py)
accepts exact `EnvironmentManifestSource` selections and finite typed
`EnvironmentCompositionNode` DAGs. It extends the existing Environment producer,
not Runtime/Kernel admission or a general graph interpreter:

- `reference` / `include` retain the selected immutable manifest bytes.
- `compose` combines disjoint object identities only, with identical frame,
  extent, generation/seed, registries, profiles and capability semantics.
- `overlay` replaces only the explicitly enumerated overlapping object IDs.
  Missing/stale/extra conflict targets fail; there is no load-order fallback.
- `patch` requires an exact existing object/property and expected value. The
  selected contract admits rectangle coordinates (`m`/`deg`) and the existing
  `surface_material.surface` attribute (`surface_code`), not arbitrary dictionary
  edits, identity rewriting, new behavior or provenance replacement.
- `derive` calls the existing static derived-product owner with an explicit
  profile and product kinds. Held capabilities remain rejected.

Inputs and previous products are immutable; all candidate preparation precedes
the returned publication. Per-node recipes include exact typed source selection,
input pins, producer-source closure and options. A changed branch invalidates
its downstream nodes while verified unrelated products remain identical objects;
clean/incremental output records agree. Duplicate node/source identities and
build cycles fail. Relationship payload is retained but **not** a validated
Relation owner, nor a build dependency. Reference/include do not create mutable
runtime shares. The result's manifest feeds `WorldResourceInput` and the existing
World bundle producer, ScenarioCompiler and native setup unchanged. The in-process
authoring plan is not a persisted graph format, external ABI or hot-reload API.

This slice is deliberately conservative: differing seeds/generators/extents need
an explicit reconciliation decision, not fabricated combined provenance. It does
not establish generic recursive operations across a second resource domain.

### Preserving a composed selection in a World publication

`publish_composed_environment(compiled, key=...)` explicitly issues two immutable
`WorldResourceInput` values. Bind both in the WorldDefinition: `environment`
(`environment.composed_manifest`) and `environment_lineage`
(`environment.composition_lineage`). The second key appends `/lineage` to the
first local ID in the same namespace and exact version. Both belong to the
Environment composition owner. This does not install files. Use the ordinary
`world_resource_bundle build` request with each selected path, owner and raw pin.
The pre-existing `environment.manifest` kind still means a stored manifest alone;
it does not imply that an authoring graph or its history was retained.

The `ef.environment-composition-lineage.v1` receipt retains the original
build record, selected source keys/owners/digests, ordered inputs and operations,
patch preconditions, generator code fingerprints, intermediate output digests
and normalized World manifest digest. Each recipe commits the common producer
inventory, stored once. World verification checks the exact publication pair,
recipe digests, required v1 producer names, patch paths, units and replacement
values, and the prerequisite-first closure of typed edges including shared
branches. It does not compare historical hashes with current source files or
recheck patch preconditions against unretained inputs. A changed recipe with equal output invalidates the World
manifest recipe, not consumers of identical verified manifest bytes. Process-local
cache reuse requires the original issued inventory, not a reconstructed dataclass.

`inspect` exposes `environment_lineage` only for this selection. The ordinary
file Scenario and Experiment lock consume its retained bytes. Historical reads
need neither the original inputs nor the current producer. They do **not**
recompute unretained intermediates, execute the receipt, prove source ownership
or confer distribution rights. Keep the exact source material separately when
reproduction, rather than reading, is required. The existing `--reference-inputs`
mode still requires any externally referenced lineage file to remain available.

## Composing pinned prefabs

Without assembly slots the compiler still merges every selected prefab. Otherwise
select a [recipe](../../../python/scenario/world_prefabs.py) for each step as a
`WorldResourceInput` and bind it with an exact `ExplicitReference` in the same
World definition. For example, with `prefab:lead` and `prefab:wing` already bound,
these are the **two separate JSON payloads** for `assembly:turn` and `assembly:root`:

```json
{"operation":"patch","inputs":["prefab:lead"],"entity":"Lead","property":"heading","expected":0,"replacement":75,"unit":"deg"}
```

```json
{"operation":"compose","inputs":["assembly:turn","prefab:wing"]}
```

Inputs name selected slots, never paths. Every leaf and operation must be reachable
from the root. Cycles, missing inputs, repeated operands and extra fields fail.
Shared leaves are decoded independently on each edge. Operations run in dependency
order, while each operation consumes its inputs in the declared order:

- `include` takes one input. `compose` appends two or more disjoint entity lists.
- `overlay` takes two inputs. `replace_entities` must name exactly the overlapping
  entities, once each. A replacement occupies its base row. Groups and zones are
  appended; the existing Scenario owners still check their constraints.
- `patch` requires one named entity and the exact JSON `expected` value. It can
  replace a three-number local `pos` in `m` or a numeric `heading` in `deg`.
- `derive` takes `entity`, `object_id`, `expected` (the local position) and
  `unit: "m"`. It takes x/y from one selected Environment `rect` and preserves z.
  This adds the retained manifest dependency; it is not a terrain height sample.

The [World producer](../../../python/scenario/world_resources.py) retains leaves,
operations and each `assembled:<id>` product. Only `assembled:root` enters the
ordinary merge; original leaf shapes are still checked. A historical read and an
incremental reuse check replay each pure v1 operation against retained inputs,
including intermediate rows, and compare exact encoded output bytes. Reissuing a
product pin alone does not establish consistency. The projection and derived
products must identify the selected manifest, profile and request. These checks
do not rerun external generators, prove arbitrary producer claims or grant native
admission. [Behavior tests](../../../tests/scenario/test_world_prefab_assembly.py)
cover incremental reuse, file-backed input locks and independent native Worlds.

## Ordinary Scenario and Experiment path

A file-backed scenario may select a published bundle as follows. All locators
are portable paths below the compiler's repository root; they do not resolve
against whichever current directory happens to be active.

```json
{
  "scenario_name": "region-instance",
  "world_bundle": {
    "manifest_file": "examples/world/region.bundle.json",
    "manifest_pin": {"profile": "raw-file-sha256.v1", "digest": "SELECTED_64_HEX_SHA256"},
    "key": {"namespace": "owner.world", "local_id": "region", "exact_version": "1"},
    "payload_files": ["examples/world/environment.json", "examples/world/projection.json", "examples/world/derived.json"]
  },
  "environment": {"time_step": 0.05},
  "entities": []
}
```

The paths above are illustrative, not shipped example artifacts. The existing
`ScenarioCompiler.compile_path` verifies this selection, merges selected prefab
bytes with the same prefab semantics, and passes the exact projection to the
existing ingestion owner before compiling native layout DTOs. Conflicting
entity/zone identities fail rather than acquiring new last-load-wins precedence.
The consumed directive becomes detached `meta.world_bundle` provenance. Two
scenarios can reuse one bundle with different instance seeds/initial conditions
without recompiling the geographic resource or sharing mutable native state.
Direct in-memory callers can use `python.scenario.compiler.compile_world_bundle_scenario` but diagnostic
`source_path` labels still do not manufacture file provenance. The shared seam
attaches identical selected key/manifest pin/product provenance for direct and
file callers, rejecting caller-populated conflicting `meta.world_bundle`.

The compiler records each actual manifest/payload read with role `resource`.
Existing Experiment dependency projection includes these facts and the root
scenario, preserving the historical semantic-JSON/raw-other lock profiles. The
bundle's raw-byte selection is separate and retained in scenario provenance;
the lock does not silently rename historical digest profiles. Resource facts
retain the original occurrence locator as well as the resolved read target.
Compiler freshness checks that binding and the captured semantic/raw digest;
same-mtime retargeting invalidates new admission without relabelling old facts.
For a new `compile_path` selection, even a cache hit requires the original raw
digest of every selected manifest and payload. A stale entry triggers ordinary
confined admission, with the same pin checks as a cold read. Failure leaves the
retained product intact. Training checks these exact resource facts again during
preflight and before native construction. JSON-only formatting changes can
remain equal under the historical semantic lock profile while failing all three
selection checks. No inode/filesystem lease or atomic read/check is claimed.

Explicitly loading a new bundle creates a new selection. Retained bundles and
admitted native instances do not hot-reload source edits. Failed new selections
do not mutate previous products. Source evidence need not remain available to
read an already published product; rebuilding needs exact selected inputs and
the supported current producer. No distributed acquisition/cache, ownership
lease, generic state codec or cross-owner rollback service is introduced.

### Compiled templates and instance isolation

A path-cache hit and an admitted training handoff check the derived runtime
template as well as the merged Scenario. A modified spawn or wind randomization,
route, reward or conditional objective invalidates that cached selection even
if every input file is unchanged. A fresh path selection can compile again;
a worker with an already admitted selection rejects drift instead of substituting
a new product. This in-process check is not part of the persisted input-lock
format. It neither reopens source files when instantiating retained data nor
makes an issued object a permanent lease.

The full runtime copy detaches all nested values, including resource metadata.
The batch context still omits the full layout and payloads but detaches the
fields it keeps. Loaders own their writable objective and shaping values;
changing one World’s route or rewards cannot change the template or a sibling.

## Evidence and remaining objectives

`tests/scenario/test_world_resource_bundle.py` covers exact selection, historical
relocation, corruption/absence/version failures, generator/profile/catalog
compatibility, clean/incremental parity, unaffected product reuse, ordinary
Scenario/Experiment facts and two actual native setup/observation/step owners.
The generator's old direct API remains supported with no profiles by default;
existing fixtures are unchanged. Its additive `projection_profiles` keyword
lets explicitly selected catalogs reference validated profiles during generation.

The selected Environment operators above are qualified by
`tests/scenario/test_environment_composition.py`, including ordinary native setup.
The catalog handoff is independently covered by the World bundle tests, including
actual native setup/step, separate instances, retained source removal, failed
new native admission, conflicts and temporary-file lifetime. These slices do not
implement arbitrary recursive World definitions, a second native raster family,
semantic retile/multi-parent State identities, generalized Dynamics scheduling,
or full managed-state transfer. The selected Eastern metric terrain now has a
bounded native Environment closure: exact descriptor/geometry/metadata facts and
the retained raster/vector bytes round-trip only through the Environment owner.
Overlay selection is explicit and metadata-only. Complete World history may
retain the one already loaded, held Eastern overlay without reopening the source.
Different populations and unpinned layers are rejected. Wider owner decisions
remain open, not implicitly N/A and not established by this bundle's tests.
#636's SDK and any new distribution route remain independent work.
