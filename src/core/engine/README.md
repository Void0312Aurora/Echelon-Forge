# `src/core/engine` Boundary

`core/engine` owns the single-world simulation kernel and the batch world owner. It is the mainline home of CPU exact world-step semantics and the scheduler for the lower-level ECS systems.

## Allowed

- `SimulationKernel` lifecycle, reset, step, spawn, and query APIs.
- `WorldBatchRuntime` multi-world ownership, batched reset/step, and batched command/observation operations.
- Orchestration of ECS component and system registration.
- Composition logic with `content/` and `models/`.

## Forbidden

- Python bindings.
- Mission-command JSON codecs, episode transitions, and reward breakdown logic.
- GPU kernel implementations.
- Facade request/result type definitions.

## Current Structure

The `SimulationKernel` public API stays in `simulation_kernel.h`. The implementation is split by responsibility:

- `simulation_kernel_systems.cpp`
  Kernel entry point that delegates ECS component/system installation to the
  owner-derived contribution registry.
- `system_contribution_registry.cpp` and `../../systems/system_contribution_registry.h`
  Admitted component/system descriptors, kernel-owned pre-update entries, and
  the default stage-order registration seam.
- `simulation_kernel_command_api.cpp`
  Legacy movement/action commands, command links, digital pilot/tasking setters/getters, and message commands.
- [simulation_kernel_relations.cpp](simulation_kernel_relations.cpp)
  Read-only, owner-checked index of an existing top-level SimObject ChildOf
  subtree. Derived indexes are disposable, revalidated against native storage
  and never used as hierarchy-write authority or state-transfer data.
  It also checks and commits station relations for reserved source ships.
- `simulation_kernel_command_surface.*`
  Narrow non-owning command/read surfaces used by batch/facade-facing code so new
  call sites do not need to depend directly on the full `SimulationKernel`
  public API.
- `simulation_kernel_observation_api.cpp`
   Unit/agent observation, detections, health/fuel/messages, and observation diagnostics.
   Missing or deleted agent samples retain the current World clock and requested
   entity id, with empty position/contacts and zero health. This is an empty
   native observation, not a live host or an Agency lifecycle decision.
- `simulation_kernel_visual_api.cpp`
  ARB visual scene collection and visual tensor rendering APIs.
- `simulation_kernel_weapon_api.cpp`
  Missile launch APIs and launch-time missile/sensor tuning.
- `exact_stage_inventory.cpp`
  Exact-stage inventory, contract inventory, and manual trace frame helpers.
- `simulation_kernel.cpp`
  Constructor/destructor, model injection, reset/step, unit spawning, and database/environment configuration.

`SimulationKernel` keeps its broad public API for compatibility with Python
bindings and existing tests. New C++ call sites should prefer the narrow command
surface when they only need command/tasking writes or command/tasking reads.

## Scoped terrain setup publication

`WorldBatchRuntime::bind_terrain_resource_writer` is a trusted native setup-owner
operation, separate from readout/reference issuance. It selects the whole
effective elevation Field in one current World/provider/revision, not a numerical
tile or an independently owned grid partition. The internal
[`TerrainResourceWriter`](../../runtime/contracts/environment/terrain_resource_writer.h)
is non-forgeable through its public constructors and retains only an ephemeral
authority value. Copies share that one authority; dropping its last copy releases
the reservation. The native kernel remains the final commit owner.

Overlapping writer binding is rejected, not chosen by participant order or a
last-writer rule. `commit_terrain_resource` checks that exact current authority
and source under the existing operation lock, then calls the existing bounded
Environment decoder/publisher. Rejected selections/bytes publish nothing and
retain the writer for correction; a successful commit consumes it. Another
World/provider, reset, representation/source change and retired owners cannot
reuse an old writer. Sibling scopes remain independent. Ordinary profile, fixture
and frame setters respect the reservation. Destructive setup retires terrain
and wind reservations under the configuration lock only in the replaced Worlds. The ordinary facade's
existing synchronous admission now selects the same binding internally and
cannot bypass an already selected writer.

This is an internal selected-resource setup adopter, not a generic State ACL,
Policy decision permission, truth-read lease, arbitrary raster edit, independent
spatial partition owner or global transaction. Raw kernel setup/diagnostic
configuration remains a trusted compatibility surface; it can replace the source
and thereby retire a writer, not silently keep that writer current. No new
facade/Python/public ABI for retaining writers is introduced. Existing exact
terrain/height/slope consumers and failure-atomic Environment publication remain
the actual resource semantics.

An explicit native terrain restore replaces state rather than competing for a
setup write. Success publishes a new source and retires that World's previous
terrain writer. Rejection or an absent-resource no-op preserves the source and
writer. Neither operation replaces a sibling World's reservation.

## Selected native scenario transfer

`NativeWorldStateCodec::capture_scenario_transfer` pairs settings with the existing
selected Eastern terrain transfer under the snapshot operation lock. Its paired
restore decodes both and validates missile tuning before Environment prepares and
publishes the complete receiver state; tuning then moves without allocation.
Standalone settings still reject loaded resources. The standalone scenario
pair and terrain codec exclude overlays. Only `capture_transfer` selects
`WorldHistory` for the already loaded, pinned [Eastern companion](../../models/environment/README.md#complete-selected-native-transfer).
Its evidence stays metadata only. The factory prepares a selected catalog
without committing. If Environment rejects the companion, the catalog, World
epoch, RNG and clock remain untouched and the receiver can retry. After
scenario acceptance the factory commits before entity references are decoded.
A later failure discards the unpublished child; this is not general rollback.
The facade independently re-exports the full closure before publication.
Source epochs, writer reservations and mutable locators do not transfer.

### Local entity identity during native cloning

`NativeWorldStateCodec::capture_world` returns the ordinary canonical payload,
its episode seed and the one-to-one index already checked while encoding the
SimObject rows. Only the payload crosses the restore boundary. The source and
private receiver each resolve full local ids, including live generations. The
facade joins their indexes by logical key after matching the actual exports.
A key need not be a Flecs path: a unique child can keep its short name even
under a nested parent, while repeated station names require qualification.
The index is local to the capture operation, not a persisted id or a writer.

The [World codec](native_world_state_codec.cpp) checks the same episode serial
invariant at capture and before replacing a receiver, including the reference
physics profile. Each `KeyEntity` needs its `StableEntitySerial`. Each serial
present in the transfer must be unique and in `[1, next_serial)`. Gaps left
by retired entities are legal, and inert, unkeyed rows need no new identity.
A local handle, a logical row key and an episode serial are not interchangeable.
[Station relations](simulation_kernel_relations.cpp) use stable source membership
for the label but resolve and reserve receiver-local handles for writes.

The transfer population is **all owned `SimObject` rows**, not merely the
rows a normal Flecs query sees. Before temporarily detaching hierarchy edges,
capture compares the ordinary population with the full tag count. A disabled
or prefab `SimObject` is unsupported and rejects capture with
`native_state_transfer.hidden_sim_object`. The table export must account for
every visible row. Restore rejects either hiding tag by resolved id during
preflight, before replacing the receiver. Local non-`SimObject` rows, including
systems and metadata, do not join the transfer just because they carry either
tag. These checks add no dormant-entity or prefab lifecycle semantics.

Full native expectations and transfers also require a quiescent pipeline, the
actual admitted scheduler topology, the [registered state population and live
provider bindings](../../../docs/architecture/reference/world_state_ownership.md).
A receiver must match the resolved composition, executable graph, domain set,
phase policy and realized scheduler before catalog or World installation. The
standalone component codec does not certify those other owners.
Fixed-step admission requires unit World time scale and rejects system tick
sources, timers and rate filters. The topology digest alone does not capture
these conditions.

### Bounded event history

The [native transfer](native_engagement_history.cpp) copies the recorder's
14 typed lists in insertion order, the next id, the pending association and
both rewind markers. A sorted export would change eviction and reverse lookup.
The transfer uses the existing DTO field lists to visit nested values for
identity and rebinding. Live references become slots keyed by the same
logical rows as the World capture. As for component references, a retired
local handle in range is cleared only in the copy. A foreign World slot,
a live row outside the population or an unresolved id rejects capture.

Before installation the receiver must have no `SimObject` rows and an unused
recorder. Inspecting the World through a lease is fine; creating a row is not.
The codec binds the World, RNG, clock, episode seed, step, execution selection,
catalog, scenario settings, terrain companion and immutable event history in one capture.
Even identical event lists from a separate capture cannot replace that history.
The new recorder gets independent lists with slots resolved against restored rows.
A complete re-export must match before publication. This same-build value is
not a durable log, an extension of the standalone ECS payload or a grant.
See the [codec tests](../../tests/test_native_world_state_codec.cpp).

### Reference Physics publication

The native world codec selects `native_reference_physics_transfer.cpp` only for
`MechanismReferenceV1`, including an empty World. `reference_physics.publication.v1`
is an internal same-build encoding. The model owner re-admits the exact graph,
binding and original parameter bytes on both sides. The optional compiled room
selection resolves only to the independently pinned, byte-identical built-in
package. No resource path is reopened. Capture also compares the running
coefficients with the lowered values and checks the full body population.

Thermal feedback carries kelvin, publication index and the previous interval;
motion carries its index and uses the checked, equal native ENU projections.
Restore stages these facts before replacing the World, installs fresh scratch,
and restores the publication high-water time, cumulative Flecs frames and next
step together. The separate clock payload must match. Episode reset clears the
time, not the cumulative frame counter. An open window, failed owner, incomplete
body, competing writer or foreign profile fails admission. This does not admit
arbitrary component graphs, manual replay-clock writes or cross-build imports.

## Dependency Direction

This layer may depend on `systems/`, `models/`, `components/`, `content/`, and `core/interfaces`. It does not depend on `runtime/facade` or `interfaces/python`.

Executable graph and observed topology identity use the neutral
`echelon_forge/kernel/hash.h` byte-hash leaf directly. Their payload selection and
encoding remain engine-owned; this edge does not grant direct kernel lifecycle
or structural JSON ownership.
