# Selected static Environment projection inspection (Consumer SDK #636)

[中文](consumer_environment.zh.md)

`ef.environment_substrate.world_zone_projection_inspection` version `1` is
an exact `environment` family Embedded selected-read service. It reads one
already-authored neutral Environment manifest's *static surface-only zone
setup proposal*, not a live map/environment provider, actual World state,
map/World generation, terrain/weather query, navigation or materialization.
The [portable contract](consumer_environment.py) imports no EF owner. The
[actual adapter](../../python/scenario/environment_substrate/consumer_environment.py)
lives with Environment substrate ownership, separate from ScenarioCompiler
and runtime setup. Trusted caller-serialized EF assembly chooses all
expectations and immutable source bytes before the Consumer attaches. No
consumer-supplied arbitrary paths, resource acquisition, rights, or provider
construction is exposed.

## Exact source and independently selected product

`StaticEnvironmentProjectionSelection` includes a logical source label,
manifest ID, exact profile ID and declared coordinate frame, plus independent
`PinnedByteSelection` raw SHA-256/size pins of:

- the **exact** serialized full owner `EnvironmentManifest.to_metadata()`;
  source whitespace, JSON key order and UTF-8 bytes are retained unchanged;
- the actual expected `EnvironmentProjectionSetupPayload.to_metadata()`
  encoded with the existing finite ASCII JSON encoder (also used by the
  Environment generator v2 encoding helper, but no generator is invoked).
  This raw byte profile for the detached setup product is the adapter's
  selected representation, **not** an owner semantic digest or proof of
  authoritative World admission.

The adapter requires the exact v1 static manifest contract and schema `1`,
`local_enu_m` frame, expected manifest/profile identity and bounded source /
product byte sizes selected by assembly. It uses the actual
[EnvironmentManifest constructor](../../python/scenario/environment_substrate/manifest.py)
and rejects duplicate or malformed JSON, nonfinite values, missing/defaulted
or differently normalized complete metadata via the owner's full metadata
roundtrip. The existing manifest admission also requires the declared
object-valued properties, provenance and component attributes, and opaque
relationship/validation-evidence records to have the correct collection
shape; this is not validation of those opaque records' semantics.
This does not replace the owner's projection semantics: the
existing permitted geometry conversion/defaults in the actual projection
remain unchanged and the resulting product must match the independent
expected bytes. Neither a matching source pin nor a valid constructor alone
establishes projection admission.

The actual [projection setup owner](../../python/scenario/environment_substrate/projection_setup.py)
reuses [manifest validation](../../python/scenario/environment_substrate/validation.py)
and [static projection](../../python/scenario/environment_substrate/projection.py)
for the selected profile. The existing surface-only setup gate requires
`world_zone_definition`, supported surface code, matching source evidence, no
dropped rich attributes and `no_held_capability_release`. Projection returns
its actual refusal/diagnostic on bad geometry, missing/unmapped components,
unaccepted target or other owner failure; the SDK does not implement its own
geometry, surface mapping, catalog, validation or setup. A successfully
computed product still refuses if its expected exact bytes do not match.

`StaticEnvironmentProjectionReading` retains both exact source and setup
bytes, selected identities, source schema/contract and setup contract,
declared source extent, immutable typed `StaticProjectedSurfaceZone` rows,
per-zone source evidence and overall actual projection evidence. A zone row
retains source object ID, name, projected rectangle coordinates/size/heading,
mapped surface and the actual owner's evidence metadata (source catalog,
branches, layers, component IDs and declared provenance). The declared source
frame is not transformed, and declared extent is not measured coverage.
An owner-validated empty projection yields an empty tuple of records, not a
claim of an empty actual World. No unsupported geometry is approximated by
the adapter to make a presentation complete.

Selected reads are revalidated on each call including Host attach preflight.
The source bytes are bound immutably at assembly, not rediscovered. A new
selection is required for any changed bytes or profile; no silent refresh,
fallback or re-pin. Closing the local route only revokes access; already
returned detached bytes and frozen metadata remain usable. Byte budgets
bound the selected input bytes and serialized returned product, not every
intermediate owner allocation or untrusted upload parsing.

## Actual evidence and remainder

[`tests/scenario/test_consumer_environment_projection.py`](../../tests/scenario/test_consumer_environment_projection.py)
constructs a neutral hand-authored garden rectangle with the real manifest
owner and independently produces its expected projection using the existing
projection setup owner. It exercises exact source/product pins and size,
actual immutable zone/evidence facts, known empty, owner refusals including
unsupported geometry/surface/rich-attribute drop, malformed/changed metadata,
profile mismatch, local byte budgets and actual selected Embedded Host route
and close. No actual World setup, execution or map generator is invoked.

WP3 general Environment coverage remains held: owner/provider layer catalog,
spatial/point/bulk/region/tile sampling and resolution, terrain/map geometry,
weather/water/illumination, valid time, actual source/quality/coverage and
absence, units/frame/datum transformation, rights, resource closure,
materialization and live coherent publication require their actual owners
and original acceptance evidence. This is neither a GIS implementation nor
a substitute for environment provider qualification. See the complete
[capability inventory](consumer_capabilities.md) and [held boundaries](consumer_services.md).
