# `src/models/environment` Boundary

`models/environment` stores default implementations of environment models and environment snapshots.

Terrain and maritime/environment snapshots here are query models used by the
engine and systems. They do not constitute land-domain terrain control,
movement, sensing, fires, or damage runtime.

## Allowed

- Model implementations such as wind, terrain, environment snapshot, etc.
- Pure computation helpers required for environment queries.

## Prohibited

- ECS system registration.
- Runtime owner or batch runtime.
- Python binding.
- Land-domain terrain ownership or ground movement/sensing/fires/damage behavior.

## Migration Notes

Environment state components belong to `components/basic` or a more specific directory; environment computation models belong to this directory.

## Effective elevation source and storage layout

The default provider issues an optional `terrain_elevation_source_reference()`
for its existing **effective scalar elevation**. The fixed semantic label is
`environment.terrain.elevation`; a weak provider epoch distinguishes actual
instances, and logical publication and storage-representation revisions are
separate. The native readout additionally scopes this source to the kernel's
current World epoch. The same small source-fact contract is consumed by the
ordinary-room entity reader; comparison of detached facts alone is not a live
owner check, access grant, content digest, or persistent identity service.

An already admitted metric raster supports exact row-major/column-major
permutation through `set_terrain_raster_layout`. All three cell arrays move
together; geometry, cell sizes, pins, feature overlays and numerical queries are
unchanged. A successful layout change advances only the representation revision.
Returning to an old layout does not revive an old revision. A complete successful
raster replacement is a new logical publication, even for equal input; switching
the effective analytic profile or geodetic frame also retires old logical facts.
Wind, surface-only zones and companion field overlays do not change elevation.
Failed input validation changes neither revision nor active data. This operation
does not admit another source population, resample a grid, change numerical
resolution, implement AMR, or define independently owned partitions.

Existing height, slope and ground-query consumers use the permuted storage;
snapshot surface codes retain their row-major contract. Raw paired terrain-point
queries retain their existing explicit coverage/source semantics. The effective
scalar readout retains the historical off-raster analytic fallback and makes no
datum-aware paired-surface, passability or richer `query_terrain` claim. Rich
optional query seams remain unavailable. Standalone settings export still rejects
loaded raster/overlay state; complete selected native transfer is a separate pair.

### Admission and evidence boundary

The ordinary `RuntimeFacade::admit_terrain_resource(request, expected)` setup
operation admits the exact existing `eastern_plain.metric_terrain` version `1`
population. The typed request selects the raw descriptor byte pin, horizontal
frame, vertical datum, metre unit, fixed tile coverage and a resource-root locator.
The Environment owner checks these selections and independently verifies the
complete frozen file closure before decoding into a private candidate. Relocation
does not select another population. No descriptor fields choose geometry, files
or parsers. An optional exact `field_overlay_pin` requires the frozen Eastern
`field_overlay.json` alongside that raster. Both decode privately before a single
publication. Missing or incompatible bytes leave the old raster, companion and
revisions intact. Omitting the pin replaces with raster only, clearing any old layer.

The CPU backend validates the owner-issued elevation readout precondition under
the same kernel operation lock as resource reads and publication. Stale logical
or representation revisions, another World/owner, reset and retired slots fail
without publication. Unsupported selections and invalid bytes preserve the
active instance, revisions and mutation flag. Successful replacement retires
earlier logical readouts even for equal input; layout conversion still changes
only representation. Analytic setup remains supported and its layout selector
still returns `false` without altering source facts.

The positive ordinary-facade all-cell raster conversion case and separate held
raster/overlay conversion case in
[`test_environment_fixture_transactions.cpp`](../../tests/test_environment_fixture_transactions.cpp)
use public typed admission and quarantined fixture setup respectively; the all-cell,
slope and row-major snapshot case in
[`test_environment_terrain_point.cpp`](../../tests/test_environment_terrain_point.cpp)
uses Environment's source-test access. Binding tests additionally qualify typed
selection, bytes/failure atomicity, scoped currentness and layout round trips.
Diagnostics inspect existing held height/slope/ground/snapshot consumers after
public admission without creating new public Ground queries. The existing
[Ground/Arnis promotion boundary](../../../docs/architecture/work/issues/rfc458_native_reference_implementation.md#490-follow-up-decision-the-complete-query-loop-is-native-probe-only)
is unchanged: this metric Field setup is not Ground runtime promotion, arbitrary
raster ingestion or permission to apply overlay effects.

### Complete selected native transfer

The native codec captures settings and the exact selected Eastern terrain closure
under one kernel operation lock. Resource-backed settings bind the companion's
digest and are not accepted by the standalone settings reader. Environment
prepares the full raster/layout, zones, frame, weather and maritime settings in a
private instance before one nonthrowing publication. Terrain reconstruction
rechecks fixed geometry, original raster byte pins and literal river/bridge
geometry; a caller-recomputed digest does not select arbitrary data. Failure
preserves target data, source revisions and mutation state. Success advances the
receiver's own revisions, never copies a source epoch or writer authority.

Native snapshot expectations, guarded forks and checkpoints use this pair and
independently re-export the restored child before returning it. If setup or the existing
fixture operation has already selected the Eastern field overlay, **complete
World history only** also retains the exact bytes that produced its metadata.
The Environment owner distinguishes that payload from the plain raster,
checks the companion's fixed length and original file pin, and runs the same
held-evidence and geometry decoder against the privately restored raster.
The source directory need not exist. The restored layers are independent:
replacing one raster clears only its companion. Loading a companion changes
history, not elevation identity or layout.

Standalone settings, terrain and scenario-pair exports still refuse to omit an
active overlay. A standalone restore cannot install the extended history or
silently replace a held layer. Other populations and unretained legacy content
remain unsupported. The selected overlay remains metadata
only, with no movement, passability, visibility, cover or fire-control authority.
See the [fixture tests](../../tests/test_environment_fixture_transactions.cpp)
and [catalog rejection and retry](../../tests/test_unit_catalog_admission.cpp).

An empty terrain-only payload means no selected resource. It succeeds without
mutation only when the receiver also has no external terrain and can export
settings alone. It cannot clear or silently retain a loaded raster or overlay.

### Recursive elevation query partitions

Exact subregion queries use an owner-private
[`ElevationPartitionIndex`](elevation_partition_index.h). Its binary refinement
tree partitions half-open logical cell rectangles down to bounded leaves.
Children exactly cover their parent, and each summary retains the exact minimum
and maximum of its descendant source cells (metres, original raster frame/datum).
These extrema are a **lossy derived view**, not a second elevation Field or an
invertible coarse surface. Partial-leaf queries read the original cells; invalid
coverage returns no range. Signed/anisotropic grid steps and row/column storage
layouts map through the original raster owner, not an inferred new frame.

Raster validation records the whole-grid extrema in the same pass. Short rays
use the ordered sample walk. For rays of at least 32 intervals with both endpoints
at or above the grid maximum, LOS checks coverage and finite heights at the
actual rounded first and last interior samples. Monotonicity makes the whole
raster a sufficient covering region if neither is below that maximum. Otherwise
the original walk starts at the first sample. This preserves the first blocker,
coverage failures, spacing and logical `sample_count`. LOS never builds the tree
or scans partial leaves, even when an exact index is already available.

Only exact subregion reads build the immutable index on demand. It is disposable
and not serialized. Exact storage permutation retains it because cell correspondence
is unchanged. New raster publication discards it; failed replacement, wind and
surface-only changes retain it. Independent Environment owners build independent
caches. Access follows the existing caller-serialized provider/kernel operation
scope. These are query partitions under one Environment authority, not independent
commit/lifetime owners, a generic recursive representation/permission API,
cross-World correspondence or AMR.

### Measured elevation region relations

The actual provider now issues an immutable
[`TerrainElevationRegion`](../../runtime/contracts/environment/terrain_elevation_region.h)
for a nonempty half-open source-cell rectangle only when a measured raster is
active and its frame/datum are declared. The receipt retains the source instance,
logical and representation revisions, grid geometry, coverage and exact metre
extrema. Analytic fallback and missing frame/datum labels do not become region authority.
This is a lossy range view, not reconstructed heights, new Field identity, a
numerical-resolution change, task visibility or movement/write permission.

The owner validates currentness and strict contained refinement. Nested regions
and a common subregion of overlapping parents are supported without inventing
ChildOf or dependency-DAG edges. Refinement strictly reduces coverage; the reverse
direction is containment, not a legal refinement cycle. Overlap is symmetric and
has no build/execution ordering semantics. Region comparison requires the same
current source and geometry. An explicit owner correspondence can replace an old
receipt after an exact storage permutation, preserving logical cells and extrema;
it never reactivates the old representation receipt. A new logical publication,
frame/datum, provider or lifetime does not correspond, even with equal bytes.

An empty frame or datum label does not qualify. The pinned Eastern Plain label
`source_provider_native_unspecified` explicitly leaves the physical vertical datum
unspecified. It supports comparisons of native metre values within that source,
not a known physical datum, a conversion or cross-source matching.

Range facts and indexes are disposable, unserialized
and receiver-local; the selected native terrain resource reconstructs a new view.
They add neither cross-World authority nor independent spatial commit owners.

The trusted kernel's old terrain-profile, fixture-load and frame setters now
honor an active terrain setup writer before mutation. Frame mutation also honors
the wind writer since both logical Fields depend on the frame. Layout changes
remain representation operations that retire an old writer precondition; they do
not publish a new logical terrain value. Surface-only and unrelated Field updates
retain their existing independent behavior. Raw provider access remains a trusted
compatibility seam, not proof of arbitrary concurrent mutation isolation.

[`test_terrain_elevation_regions.cpp`](../../tests/test_terrain_elevation_regions.cpp)
exercises the actual provider, range/LOS consumer, storage correspondence, writer
compatibility setters and independent selected-resource receiver. Range validity
is static-source publication validity, not an interval prediction or physical
error calibration. Exact extrema preserve admitted binary32 source cells in
binary64; no interpolated surface or inverse from the two extrema is offered.
Detached comparisons/proofs remain facts about their receipts: a retained user
must call the owner to establish present currentness before consuming them live.

### Independent analytic wind Field

The existing `get_atmosphere_at` wind-to vector now has its own optional
`wind_field_source_reference`: logical Field `environment.atmosphere.wind`, an
independent provider lifetime and publication revision, scoped again to the
native World by `WindFieldReadout`. Its representation is the existing binary64
NAV-from horizontal wind plus linear altitude shear. Values are world-frame
metres/second, with Transform altitude in metres clamped below zero and resulting
negative speed clamped to zero. This is not a datum conversion, a new temperature
Field, rich weather-layer admission or physical weather calibration.

The ordinary CPU facade reads this exact Air-consumed source and binds an explicit
whole-wind setup writer. Overlap, foreign/stale source and old reset/removed World
scopes fail. Copies share one reservation; dropping its last copy releases it.
Finite parameters are checked before legacy speed/direction normalization; invalid
parameters publish nothing and retain the writer. The provider performs the sole
scalar publication; success consumes the writer and retires old wind receipts.
The legacy kernel wind setter respects a current reservation. A readout or label
never grants Policy decision/action rights, and this scope is not a spatial tile.

Ordinary wind and frame changes respect an active reservation. Destructive
setup replaces all Worlds; layout replaces only the selected World. After
request preflight, each affected kernel retires its outgoing wind reservation
before configuration and holds its operation lock through rebuild. Even identical
wind and frame values do not carry a writer into the new World. Rejected inputs
at preflight preserve existing readings and writers. Execution faults still
fence the batch. Providers without a wind source make no freshness claim.

Wind and elevation are distinct logical Fields even in the same provider: terrain
admission/layout and surface changes preserve wind facts and reservations; wind
changes preserve elevation facts and its derived elevation index. Changed geodetic frame
retires both. Settings-only restore retires wind readouts only when wind or
frame changes. Restoring a terrain-backed scenario pair replaces the receiving
Environment publication, including wind, even with identical parameters and
frame. Its previous wind writer is stale; sibling Worlds keep their writers.
Existing settings carry all three future-relevant parameters, not live writers or
read receipts. Native branch continuation therefore reuses the existing codec.
Query samples are disposable, while parameters are persistent future state.

The [native owner/actual Air consumer tests](../../tests/test_environment_fixture_transactions.cpp)
and [ordinary binding tests](../../../tests/runtime/bindings/test_wind_field.py)
cover independent sources, competing writers, unrelated Field commits, legacy
bypass, invalid inputs, lifetime/reset/restore and native branch futures. Operations
remain caller-serialized; finite parameter admission does not certify finite
results at every arbitrarily large coordinate, and nonfinite read results are
unavailable. No generic permissions service, arbitrary weather importer, spatial
partition ownership or all-owner Dynamics transaction is introduced.
