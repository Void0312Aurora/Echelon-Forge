# Selected native unit catalog admission

## Owner and consumer

The CPU `RuntimeFacade.admit_unit_catalog(UnitCatalogRequest)` selects one complete
content population before any target World has mutated. The actual consumer is
the existing native `DefaultUnitFactory`, reached through the existing backend
content operation and `WorldBatchRuntime`. The no-RL
`FacadeBatchBackend(catalog_request=..., setup_factory=...)` can select this route
instead of `database_path`. A selected [World bundle](../environment/world_resource_bundles.md#independent-native-content-domain)
can retain the exact manifest/member closure through ScenarioCompiler; the
compiled-Scenario provider then admits those bytes through the same native owner
before setup, without an additional database/catalog selection. Other setup
targets explicitly reject this content handoff until they admit it. This is not an Asset manager,
second UnitDefinition interpreter, Research admission or new Ground behavior.

Content retains input bytes and maps definitions. Factory owns materialization
and its combat-profile caches. Kernel supplies existing structural JSON,
file/hash, declaration binding and finite DAG mechanics. Python does not parse
definitions or resolve their names on this path.

## Exact local selection

`UnitCatalogRequest` contains `manifest_path` (locator), independent `catalog_id`,
`exact_version`, and a `ResourceContentPin` with profile `raw-file-sha256.v1` and
64 lowercase hexadecimal digest characters. Select the expected digest from an
independently trusted release/input; hashing the candidate and immediately
trusting it proves no prior identity.

The manifest has exactly these fields:

```json
{
  "schema_version": "echelon_forge.unit_catalog.v1",
  "catalog_id": "example.catalog",
  "exact_version": "1",
  "members": [
    {
      "path": "definitions/platform.json",
      "kind": "unit_definitions",
      "content_pin": {"profile": "raw-file-sha256.v1", "digest": "<independent raw SHA256>"}
    }
  ]
}
```

The other member kind is `vulnerability_evidence`, consumed by the existing
evidence mapper, not as a unit. Members are local regular files under the resolved
manifest directory. Absolute/parent/dot/backslash/drive/ADS/NUL paths,
outside-root symlinks and manifest self-selection fail. V1 admits 1–4096 members,
each nonempty and at most 16 MiB; the manifest has the same byte-size limit.
This is caller-serialized local admission, not an atomic filesystem transaction
or lease against concurrent source edits. Successful inputs are retained as
bytes; hashing, structural checks and domain interpretation use those bytes
without reopening source paths. Unselected files have no effect.

Kernel checks UTF-8, syntax and decoded duplicate JSON keys. Manifest/member/pin
objects have exact fields. Unit records reuse native domain parsing with explicit
nonempty names and supported types. Duplicate paths, unit names and evidence
dataset identities fail instead of gaining precedence. Required sensor, engine,
EW, loadout-store and active embarked-air references must resolve with the actual
required kind inside the selected population. No ambient built-in or earlier
catalog completes the closure. Vulnerability dataset refs require a selected
descriptor with matching target. Only recursively materialized embarked children
need acyclic expansion; ordinary name relations are not causal graph edges.
Existing native hardpoint/store validation also runs before publication.

The legacy mapper does not interpret top-level `rcs` and `rcs_profile_ref`; strict
v1 rejects them instead of claiming semantic admission. Broad F-16/catalog
migration is therefore still open. Domain defaults, optional capability support
and evidence calibration/authority stay with the existing parser/factory.
Integrity pins confer neither scientific validity, rights nor action authority.

## Publication and lifetime

Admission requires a nonempty healthy batch, pristine unmutated World owners,
the supported default factory, no previous external/selected catalog, and no
reference-physics profile. All input/semantic closure and all per-World factory
tables are prepared before any table changes. Final publication uses no-throw
table swaps and owner snapshot retention. Input/admission failures retain all
original Worlds/factories and permit a corrected attempt; unexpected allocation
or implementation failures remain observable rather than becoming success.

The population replaces the lookup table, including built-ins; it is not an
overlay. One immutable snapshot can supply separate factory tables in multiple
Worlds. Resets retain resources; growth uses the retained snapshot, without
reopening the manifest. Mutable World state and factory caches remain separately
owned. Runtime destruction releases its references. The detached result reports
identity/count/status, not currentness or a read grant.

V1 has no hot replacement/revocation protocol. Re-admission, admission after
reset/step/setup and legacy loading into a selected factory fail. Select a fresh
pristine runtime for a new catalog. Legacy file/directory loading retains its
previous semantics when strict selection has not been chosen.

Strict selected catalogs now have a bounded **process-local** branch closure.
The actual Content-issued immutable snapshot survives source removal and source
runtime destruction. Native branch preparation supplies that snapshot to a fresh
factory through its existing prepare/commit admission before restoring reflected
World state, including factory-backed combat profiles. Each factory table/cache,
World, RNG, clock and identity remains independent. Nested checkpoint/fork retains
the same immutable resource, not source callbacks or World handles. The complete
child is re-exported/compared before publication; a failed clone exposes no child.

Snapshot expectations bind the catalog ID/version/manifest pin in addition to
the existing World/clock/settings/terrain/composition identity. Identical current
Entity values with different catalog selection are not continuation-equivalent.
The same complete expectation supports owner-issued observation publication for
otherwise supported selected populations; no read/action rights follow from it.

The standalone `scenario-settings.v1` wire payload is unchanged and carries no
catalog. Its ordinary unbound export remains built-in-only. Composite native
capture must explicitly supply the very same owner-issued retained snapshot;
an independently parsed equal snapshot does not stand in for that binding.
There is no public catalog snapshot constructor, serialization/retrieval service,
cross-process checkpoint or restore-by-path. Legacy file/directory-loaded tables
still fail branch/expectation admission, as do unsupported native components,
profiles or Environment closures. Reopening mutable paths is not restore.

## Shipped adopter and verification

[The airbase manifest](../../../examples/config/native_airbase_catalog.v1.json)
selects only the existing
[Generic_Airbase definition](../../../examples/config/database/facilities/generic_airbase.json).
Git attributes preserve their raw bytes. No new platform data or calibrated
behavior is introduced. The manifest belongs to the already installed config
root; exact Git/sdist/wheel inventory checks cover it. Existing database install
scope and K6 exclusions remain unchanged.

Native `unit_catalog_admission` doctests cover retained mapping, selected pins,
duplicate/role/reference errors, sibling preflight, actual spawn, growth and
legacy refusal. [Light authoring tests](../../../tests/runtime/bindings/test_unit_catalog_admission.py)
exercise the actual facade and neutral provider. The separate
[installed consumer](../../../tests/runtime/bindings/unit_catalog_install_probe.py)
runs outside source with `-I -B`: verifies shipped manifest/definition bytes
against the actual wheel, executes native spawn/step, relocates/replaces inputs,
checks failed admission isolation, retained growth and process-local selected
catalog branch/checkpoint, while retaining legacy mutable-transfer refusal.
Both platform wheel jobs select it; selection is not a hosted-run claim.

## Same-owner loadout configuration query

`RuntimeFacade.resolve_default_loadout_station(world_index, platform, store)`
reads the executing World's factory table, including retained selected bytes.
The same normalized `UnitDefinition.default_loadout` supplies spawn; the query
does not parse JSON or reopen the source. It returns the lowest matching station
for an exact store name, whether authored as a single string or inside an ordered
list. Empty/unknown names and absent stores raise; existing World, batch health,
owner-lifetime and unsupported-backend fences apply. Reads do not mutate the
World or consume pristine admission. The returned integer is detached authored
configuration, not remaining inventory, a freshness receipt or release authority.

The four combat/cooperative-combat scripted diagnostics, including EW variants,
use this operation on their own executing facade instead of ambient-file
`station_for`. Behavioral tests vary the actual execution database independently
of shipped JSON and run the real decision/release route. Native and binding tests
cover strict retained catalogs, source replacement, multi-store selection and
independent owners. This is not broad strict F-16/RCS admission. Offline authored
queries and their tests keep `unit_loadout`.

Remaining work includes broader catalog/family dispositions, durable/cross-process
resource-backed State transfer, broader recursive World operators, rights/availability decisions and the
original #545/#549/#564 integrated obligations.
