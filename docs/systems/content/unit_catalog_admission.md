# Selected native unit catalog admission

## Owner and consumer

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
A selected factory rejects legacy overlays. This operation does not select a
catalog through the runtime facade or change World restore behavior.
