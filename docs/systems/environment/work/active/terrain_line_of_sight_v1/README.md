# Terrain Line Of Sight v1

- Document kind: active work package
- Owner: `systems/environment` (query); `domains/ground` (bounded rifle consumer)
- Status: terrain LOS query and Ground rifle gate absorbed and test-backed
- Scope: bare-earth elevation geometry only

## Authorized surface

The shared `IEnvironmentModel` surface provides a terrain line-of-sight
observation between two terrain-anchored endpoints. The result is one of
`visible`, `blocked`, or `unknown`, with sampling provenance, endpoint heights,
distance, and the first blocking sample when available.

The query is domain-neutral. It does not own Ground stance, weapon, fire
control, hit probability, cover, concealment, or sensor semantics. The Ground
consumer selects authored infantry posture heights and applies the result before
weapon release.

## Sampling and failure boundary

- A measured Arnis elevation raster is required for a visible/blocked answer.
- Sampling follows the loaded raster metric cell step and the provider's
  nearest-cell elevation contract.
- Non-finite or negative inputs, missing measured terrain, and endpoints or
  interior samples outside the measured raster return `unknown`.
- `unknown` is not treated as visible.
- Procedural and `flat` profiles do not silently become measured terrain for
  this query.

The default provider may prove the original samples clear with its private
recursive logical-cell min/max index. The bound is exact for its source cells;
an inconclusive bound falls back to the original sampled first-blocker path.
The index is disposable, independent of raster storage order and never a coarse
elevation reconstruction or separate truth/commit owner. `sample_count` denotes
logical samples decided, not memory loads. See the
[Environment owner contract](../../../../../../src/models/environment/README.md#recursive-elevation-query-partitions)
for coverage, lifetime, replacement and transfer rules.

The raster-edge contract is explicit:

- line-of-sight reads raster cells only;
- slope windows stay within the measured raster and clamp at its edge;
- off-raster slope is unavailable, including a single-cell axis;
- off-raster terrain cells remain obstacles for Ground transitions.

## Ground rifle consumer

The bounded Ground rifle gate evaluates terrain LOS from the shooter's authored
eye height to the target's authored centre-of-mass height, selected by the
commanded stance. Blocked terrain, unknown terrain, or unauthored posture
geometry rejects the shot before ammunition, cooldown, launch recording, or hit
randomness is consumed. Visible shots retain the existing deterministic draw
path.

The current posture heights are labelled `engineering_proxy`; they are not
calibrated anthropometry. This package does not admit cover, concealment,
suppression, ballistics, authored hitboxes, target selection, or a maintained
Ground WorldBatch observation path.

## Evidence

Native evidence:

- `src/tests/test_terrain_line_of_sight.cpp`
- `src/tests/test_ground_direct_fire_line_of_sight.cpp`
- `src/tests/test_environment_raster_boundary.cpp`

Runtime evidence:

- `tests/runtime/ground/test_ground_infantry_native_unit.py`
- `tests/training/test_ground_infantry_native_probe.py`
- `examples/config/training/active/ground/eastern_plain_infantry_single_v1.contract.json`

The native `ef_test` terrain and Ground LOS suites, including raster boundary
coverage, are the acceptance lane for this package. The Python probe remains
`native_probe_only`; its trace explicitly requires `terrain_line_of_sight` and
does not claim concealment.

## Held follow-ups

- posture-height calibration;
- cover and concealment masking;
- sensor-model use of terrain LOS;
- authored infantry hitboxes;
- suppression, ballistics, and full fire control;
- route planning, route catalogs, and WorldBatch Ground integration.
