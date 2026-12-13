# `src/interfaces/python` Boundary

`interfaces/python` is the nanobind exposure layer for `RuntimeFacade` and its data types, with raw engine bindings available in source/diagnostics builds. It should not implement domain behavior here.

## Build Modes and Owners

- Source CMake defaults to `EF_PRODUCTION_FACADE_ONLY=OFF`: `ef_py` includes raw `SimulationKernel` and `WorldBatchRuntime` bindings.
- Wheel defaults are `EF_PRODUCTION_FACADE_ONLY=ON` and `EF_BUILD_DIAGNOSTICS_BINDINGS=OFF`: production `ef_py` exposes the facade, DTOs, and maintained helper subset, not raw engine owners.
- `EF_BUILD_DIAGNOSTICS_BINDINGS=ON` explicitly builds the separate full/raw `ef_py_diagnostics` module, installed under `diagnostics/`; it is not a production fallback.

Build selection belongs to [CMakeLists.txt](../../../CMakeLists.txt) and [pyproject.toml](../../../pyproject.toml). Runtime registration order belongs to the shared [runtime registration spine](bindings_runtime_detail.h); see the [binding registration contract](../../../docs/specifications/python/binding_registration_order.md).

## Allowed

- `NB_MODULE` aggregation and binding functions.
- Python exposure of C++ enums, structs, and classes.
- Lightweight conversion from Python arguments into C++ requests/results.
- Binding-layer view adapters such as DLPack.

## Forbidden

- Task JSON interpretation, episode transitions, or reward breakdown.
- Physics, sensors, weapons, or control-law implementations.
- New long-lived mainline APIs that bypass `RuntimeFacade`.
- Training configuration governance or scenario directory governance.

## Current Structure

`python_module.cpp` keeps only `NB_MODULE`, `set_log_level`, and the calls that register partitioned bindings. Each binding unit is maintained by responsibility:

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
