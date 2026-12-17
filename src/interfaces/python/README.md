# `src/interfaces/python` Boundary

`interfaces/python` is the nanobind exposure layer for `RuntimeFacade` and its data types, with raw engine bindings available in source/diagnostics builds. It should not implement domain behavior here.

## Build Modes and Owners

- Source CMake defaults to `EF_PRODUCTION_FACADE_ONLY=OFF`: `ef_py` includes raw `SimulationKernel` and `WorldBatchRuntime` bindings.
- Wheel defaults are `EF_PRODUCTION_FACADE_ONLY=ON` and `EF_BUILD_DIAGNOSTICS_BINDINGS=OFF`: production `ef_py` exposes the facade, DTOs, and maintained helper subset, not raw engine owners.
- `EF_BUILD_DIAGNOSTICS_BINDINGS=ON` explicitly builds the separate full/raw `ef_py_diagnostics` module, installed under `diagnostics/`; it is not a production fallback.

Build selection belongs to [CMakeLists.txt](../../../CMakeLists.txt) and [pyproject.toml](../../../pyproject.toml). Runtime registration order belongs to the shared [runtime registration spine](bindings_runtime_detail.h); see the [binding registration contract](../../../docs/specifications/python/binding_registration_order.md).

## Module lifecycle

The selected native module (source or production `ef_py`, or explicit
`ef_py_diagnostics`) supports a cold import in the main CPython interpreter and
normal repeated imports of the same cached module. Its C++ and nanobind state
is not isolated across repeated initialization. Removing the module from
`sys.modules` and importing it again is unsupported: a multi-phase CPython
execution slot rejects it with `ImportError` before initializing nanobind or
registering bindings a second time. A failed first registration attempt is not
retried in that process. Any new initialization must use a fresh process.

The guard is per loaded extension binary, not a process-wide registry across
copied libraries. Subinterpreters, interpreter finalization/reinitialization,
switching between builds, and co-loading different binding variants in one
process are not supported lifecycle operations. Select the desired build mode
before the first import. Free-threaded CPython is outside this lifecycle
contract. The entry point retains the registration and error
mapping of the pinned nanobind 1.9.2 implementation; re-review it when changing
that pin.

A bound native value retained as a Python default argument can participate in
a module/type cycle. Ordinary instances in the pinned library do not expose
their owned heap-type reference to Python GC. The affected scalar value
binding registers a type traversal slot so the collector can see that edge.
The default argument, binding signatures, and C++ value are unchanged; there
is no special shutdown callback or restoration of the deleted module entry.

The source regression in
[`test_lazy_binding_resolution.py`](../../../tests/runtime/bindings/test_lazy_binding_resolution.py)
uses a fresh child interpreter. The standalone
[`binding_lifecycle_probe.py`](../../../tests/runtime/bindings/binding_lifecycle_probe.py)
also verifies direct wheel imports (`--installed`) and an explicitly built
diagnostics module (`--repo-build --module ef_py_diagnostics`). The separate
`--removal-only` control verifies that dropping the cache entry alone does not
strand the original module; the forced-reimport control checks rejection and
natural shutdown without clearing references manually. Both inspect
the actual child exit status and unfiltered stderr through shutdown. The
[combined registry qualification](../../../tests/runtime/bindings/registry_lifecycle_qualification.py)
runs the retained registry sequence in a single process and treats nanobind
shutdown diagnostics as a failure, even when pytest exits successfully.

## Allowed

- Native module initialization, binding aggregation and registration functions.
- Python exposure of C++ enums, structs, and classes.
- Lightweight conversion from Python arguments into C++ requests/results.
- Binding-layer view adapters such as DLPack.

## Forbidden

- Task JSON interpretation, episode transitions, or reward breakdown.
- Physics, sensors, weapons, or control-law implementations.
- New long-lived mainline APIs that bypass `RuntimeFacade`.
- Training configuration governance or scenario directory governance.

## Current Structure

`python_module.cpp` owns the CPython module entry point, `set_log_level`, and the calls that register partitioned bindings. Each binding unit is maintained by responsibility:

- `bindings_core.cpp`
  Low-level compatibility types, `SimulationKernel`, and legacy diagnostics entry points.
- `bindings_command.cpp`
  Command/tasking enums plus `PilotAction`, `MissionCommand`, `TaskOrder`, `LeaderIntent`, `PilotReport`, and `CommPacket`.
- `bindings_episode.cpp`
  Mission/runtime/reward/termination/episode-controller data structures and pure runtime functions.
- `bindings_runtime.cpp`
  Full/raw runtime registration; `bindings_runtime_facade_only.cpp` uses the same ordered DTO/facade spine without `WorldBatchRuntime`.
- `bindings_gpu.cpp`
  Full GPU helpers, batch observation/visual helpers, and DLPack / `GpuTensorView` adapters; `bindings_gpu_facade_only.cpp` owns the production helper subset.
- `binding_utils.h`
  Shared nanobind includes, partition registration declarations, and numpy owner helpers.

When adding new bindings, place them in the matching partition first. Only cross-partition nanobind utilities should go into `binding_utils.h`.

## Migration Notes

New mainline capabilities bind designed `RuntimeFacade` request/result APIs. Raw source/diagnostics availability does not extend the production API or create an indefinite internal compatibility promise; follow the [compatibility lifecycle](../../../CONTRIBUTING.md#compatibility-lifecycle).
