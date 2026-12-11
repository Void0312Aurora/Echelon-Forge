# Historical host-parity and migration-closure evidence

These four artifacts were moved byte-for-byte from the former composition
fixture directory during RFC #495's breaking interface migration on 2026-12-11.
They retain their original measurements, identifiers, canonical JSON, digests,
and historical caller inventory. They are not current fixtures, supported input
formats, or newly executed validation.

- [Windows native/Python parity measurement](default_runtime_host_batch_parity.windows_msvc.v1.json)
- [Original measurement budget](default_runtime_host_batch_parity_budget.v1.json)
- [Original semantic reference](default_runtime_host_batch_semantic_reference.v1.json)
- [Original sealed migration closure](default_runtime_composition_migration_closure.v1.json)

Commit `a99609e8b` (#356) retired the aggregate parity generator, closure
generator, and their verification consumers. The retained closure's caller
inventory describes that historical state, not today's tree. The unconsumed
schemas were removed from the current contract surface rather than revived with
new names. Git history retains their definitions and retired generators.

The current composition test emits the independently executed native-only
`echelon_forge.runtime_host_batch_native_probe.v2` report through
`EF_COMPOSITION_PARITY_REPORT_PATH`. It does not translate these historical
artifacts, re-sign their measurements, or recreate the retired aggregate gate.
