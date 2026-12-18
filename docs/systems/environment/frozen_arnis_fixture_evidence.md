# Retained Arnis fixture diagnostics

The historical Arnis source preparation, live exporter, build lock, patch and
prepare/export/verify CLI, and field-overlay source producer have been retired. The original tracked fixtures and
their independent source-test verification obligations remain unchanged; the
retired producer is not a supported distribution or regeneration workflow.
No external source checkout, build directory, cache or installation is removed.

Historical provenance: Arnis `v3.0.0`, upstream commit
`af521c99124b5e07ecba018ea54f2ac47b6441d5`, continuous exporter patch
`0001-cmo-continuous-bundle-export-v1`, SHA-256
`26536836d46aa7bc3e03da3449b4c52391f096527ab58f365d5dd4b96b9052ee`.
The former lock and patch remain recoverable from repository history.

The two retained seven-member checksum envelopes, all 31 original file pins and
semantic assertions are verified by source tests under `tests/scenario/` and
`tests/tools/`. The retained field-overlay bytes and their metadata-only assertions
remain independently checked without invoking a producer.
The retired field-acceptance command has no production entry point; its existing
report comparison and rejection assertions remain source-test evidence. The
normal Viz profile now selects its existing fixed display snapshot under
`examples/viz/assets/scene_geometry/`. The historical Python importer is no longer exported or shipped as a production
reader; the former general test importer and synthetic bundle writers are also
retired. Named Chicago/Eastern evidence verifies the same owned byte snapshots;
literal grids and independent float64 math retain the historical assertions
without restoring arbitrary descriptor-selected payloads or format admission.

Native Environment now admits only the exact Eastern population through
`load_eastern_plain_terrain_fixture(fixture_root)` and the separate
`load_eastern_plain_field_overlay(fixture_root)` operation. Relocated roots
select the same pinned bytes, never a new bundle. The Environment-owned literal
table supplies geometry, grids and source metadata; unchanged raw rasters retain
their original pins and interpolation. Ground consumes its literal mirror and
owned byte snapshots while keeping its predictor independent of native math.
The test-only compiled table probe checks cross-language parity against the
originals. Fresh native/runtime/distribution qualification and independent K6
acceptance remain separate from this implementation status.

The old tools-side preview command, plotting implementation, reader and geometry
derivation modules have no production entry point. Their controlled in-memory
math and historical assertions are retained only in source-test evidence.
Its historical output contracts are:

- `continuous_field_overlay.png` and `continuous_field_metrics.json`;
- `static_scene_geometry.json`, contract `cmo.static_scene_geometry.v1`;
- `static_scene_preview.png`, rendered at true metre Z scale.

Resolved buildings become rigid prisms without changing their source XY
footprints. Resolved zero-layer roads become width-bearing DEM-draped
corridors; derived boundary polygons are clipped to the DEM extent while source
centerlines remain unchanged. Bridges (`bridge=true`, positive layer, linear
centerline) resolve to `abutment_interpolated_deck` corridors: the two
centerline endpoints are sampled from the DEM as abutment anchors and the deck
elevation is interpolated linearly along the arc length. No measured deck
elevation is claimed; `deck_profile.deck_elevation_measured` stays `false` and
decks whose abutments fall outside the finite DEM remain held. Roofs,
non-bridge elevated passages, and subsurface roads without metric profiles
remain explicit held objects rather than receiving guessed heights.

The frozen inputs and checked-in bundles remain byte-verifiable. Their
historical provenance is not a promise of live regeneration.
