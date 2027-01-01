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

`WorldBatchRuntime::bind_terrain_resource_writer` reserves one current World’s
entire effective elevation Field. A readout is a precondition, not permission.
Copies share the reservation. The last copy releases it. Rejected inputs leave
it usable, while a successful `commit_terrain_resource` consumes it. A stale
World, provider or layout cannot reuse it. Ordinary profile, fixture and frame
setters respect the reservation. An admitted destructive setup retires both
terrain and wind writers under the configuration lock, only for replaced Worlds.

An explicit native terrain restore replaces state rather than competing for a
setup write. Success publishes a new source and retires that World's previous
terrain writer. Rejection or an absent-resource no-op preserves the source and
writer. Neither operation replaces a sibling World's reservation.

## Selected unit catalog

`WorldBatchRuntime::admit_unit_catalog` prepares every factory before publishing
any of them. A World must be active, unmodified and free of `SimObject` rows,
including rows added through a lease. Growth prepares new Worlds from the
retained [catalog](../../../docs/systems/content/unit_catalog_admission.md)
before appending them. Reset does not reread files or restore built-ins.

Native World history binds the exact immutable catalog held by the source
factory. A fresh factory prepares the selection before scenario installation
and commits it before decoding entity references. Unbound scenario settings
remain built-in-only. Legacy mutable definitions have no transfer closure.

## Selected native scenario transfer

`NativeWorldStateCodec::capture_scenario_transfer` pairs settings with the existing
selected Eastern terrain transfer under the snapshot operation lock. Its paired
restore decodes both and validates missile tuning before Environment prepares and
publishes the complete receiver state; tuning then moves without allocation.
Standalone settings still reject loaded resources. The standalone scenario
pair and terrain codec exclude overlays. Native branches use `WorldHistory`
for the selected terrain and its optional held Eastern Plain companion.

### Local entity identity during native cloning

`NativeWorldStateCodec::capture_world` returns the ordinary canonical payload,
its episode seed and the one-to-one index already checked while encoding the
SimObject rows. Only the payload crosses the restore boundary. The source and
private receiver each resolve full local ids, including live generations.
A key need not be a Flecs path: a unique child can keep its short name even
under a nested parent, while repeated station names require qualification.
The index is local to the capture operation, not a persisted id or a writer.

The [World codec](native_world_state_codec.cpp) checks the same episode serial
invariant at capture and before replacing a receiver. Each `KeyEntity` needs its `StableEntitySerial`. Each serial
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

`NativeWorldStateCodec::capture_execution` checks the actual CPU pipeline at
an operation boundary. Its topology must match the scheduler installed by the
kernel, not a later raw edit. Activity can change without changing topology.
Fixed-step admission requires unit World time scale and rejects system tick
sources, timers and rate filters. The topology digest alone does not capture
these conditions.
The same component registration rows identify allowed populations. Singleton
services must refer to the live owner, and populated value columns must belong
to `SimObject` tables. This check does not serialize provider pointers or grant
snapshot support to a new execution profile.

`capture_transfer` and `restore_transfer` join those checks to the World, RNG,
clock, scenario and event history for the default CPU profile with built-in
definitions or a retained catalog. A receiver must be fresh and unpublished, with matching composition,
executable graph, domains, phase policy and realized scheduler. Discard it if
installation fails. The facade uses this path for expectations and forks.
It does not provide rollback for in-place imports.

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
