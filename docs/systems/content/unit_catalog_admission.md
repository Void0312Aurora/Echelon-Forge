# Selected native unit catalog admission

## Owner and consumer

The CPU `RuntimeFacade.admit_unit_catalog(UnitCatalogRequest)` selects one complete
content population before any target World has mutated. The actual consumer is
the existing native `DefaultUnitFactory`, reached through the existing backend
content operation and `WorldBatchRuntime`. The no-RL
`FacadeBatchBackend(catalog_request=..., setup_factory=...)` can select this route
instead of `database_path`.

`content::read_unit_catalog` reads an explicit local inventory. It returns an
immutable `UnitCatalogSnapshot` containing the exact input bytes and the parsed
unit definitions. It does not load a World or change the legacy directory loader.
Both routes use the same unit and evidence document parsers. Kernel supplies
structural JSON, file/hash, declaration binding and finite DAG mechanics.

## Exact local selection

`runtime::content::UnitCatalogRequest` contains `manifest_path` (locator), independent `catalog_id`,
`exact_version`, and a Kernel `ContentPin` with profile `raw-file-sha256.v1` and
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

The legacy mapper does not interpret top-level `rcs` and `rcs_profile_ref`; strict
v1 rejects them instead of claiming semantic admission. Broad F-16/catalog
migration is therefore still open. Domain defaults, optional capability support
and evidence calibration/authority stay with the existing parser/factory.
Integrity pins confer neither scientific validity, rights nor action authority.

## Factory publication

`DefaultUnitFactory::prepare_unit_catalog` builds a separate table and checks
native hardpoints and loadout stores against that table. Only a pristine,
non-reference factory accepts this selection. Failed preparation leaves the
existing definitions intact. The caller serializes preparation and publication,
keeps the factory alive and commits before any other mutation or spawn.

The no-throw commit replaces the built-ins and retains the immutable snapshot.
Separate factories can share the snapshot but own separate definition tables.
A selected factory rejects legacy overlays.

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

## Selected catalog in native World history

The internal same-build CPU codec binds the actual factory snapshot to the
captured World, RNG, clock, execution, scenario and event history. A fresh
receiver prepares its own factory table before applying the scenario, commits
it only after scenario acceptance and then resolves the World against that
factory. Re-export must reproduce the source. A subsequent installation fault
requires discarding the unpublished receiver. Neither capture nor restore
reopens a locator.

The standalone `scenario-settings.v1` wire payload is unchanged and carries no
catalog. Its ordinary unbound export remains built-in-only. Composite native
capture must explicitly supply the very same owner-issued retained snapshot;
an independently parsed equal snapshot does not stand in for that binding.
There is no public catalog snapshot constructor, serialization/retrieval service,
cross-process checkpoint or restore-by-path. Legacy file/directory-loaded tables
still fail branch/expectation admission, as do unsupported native components,
profiles or Environment closures. Reopening mutable paths is not restore.

Default CPU facade expectations bind the catalog ID, version and manifest pin.
Forks and nested checkpoints retain the immutable selection and use independent
factory tables. Mutating or deleting the original files does not change a
captured selection. This does not admit legacy mutable tables or add a public
catalog serialization API.

## Shipped adopter and verification

[The airbase manifest](../../../examples/config/native_airbase_catalog.v1.json)
selects only the existing
[Generic_Airbase definition](../../../examples/config/database/facilities/generic_airbase.json).
The [binding tests](../../../tests/runtime/bindings/test_unit_catalog_admission.py)
exercise that manifest, failure isolation, source removal, reset, growth and
the neutral batch provider.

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
