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

## Selected native scenario transfer

`NativeWorldStateCodec::capture_scenario_transfer` pairs settings with the existing
selected Eastern terrain transfer under the snapshot operation lock. Its paired
restore decodes both and validates missile tuning before Environment prepares and
publishes the complete receiver state; tuning then moves without allocation.
Standalone settings still reject loaded resources. The standalone scenario
pair and terrain codec exclude overlays. The branch and checkpoint entry points still use the
settings-only path; they do not drop loaded terrain to manufacture a child.

## Dependency Direction

This layer may depend on `systems/`, `models/`, `components/`, `content/`, and `core/interfaces`. It does not depend on `runtime/facade` or `interfaces/python`.

Executable graph and observed topology identity use the neutral
`echelon_forge/kernel/hash.h` byte-hash leaf directly. Their payload selection and
encoding remain engine-owned; this edge does not grant direct kernel lifecycle
or structural JSON ownership.
