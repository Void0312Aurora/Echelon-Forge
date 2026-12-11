# `src/tools/experimental/gpu_probes` Boundaries

`gpu_probes` holds standalone GPU helper parity and performance diagnostics. These executables are explicit manual tools, not default runtime backends or CTest tests. The interaction-broadphase probe also supplies the [benchmark matrix](../../../../tools/diagnostics/benchmarks/interaction_broadphase.py).

## Probe Entry Points

- `ef_gpu_visual_probe` ([source](gpu_visual_probe.cpp)): object/terrain raster output agreement, CPU/GPU throughput, and visual tensor/VRAM footprint; use `--terrain off|cpu|gpu` to select the existing rendering path.
- `ef_gpu_execution_observation_probe` ([source](gpu_execution_observation_probe.cpp)): packed execution-observation parity and throughput with configurable contact/RWR padding and mission modes, including formation observations.
- `ef_gpu_flight_shaping_probe` ([source](gpu_flight_shaping_probe.cpp)): flight-shaping packet parity and throughput over synthetic runway and airborne inputs.
- `ef_gpu_interaction_broadphase_probe` ([source](gpu_interaction_broadphase_probe.cpp)): generic range-query candidate superset and host-readback/device-resident timings; supports the benchmark matrix's entity/query/range sweeps.
- `ef_gpu_sensor_candidate_probe` ([source](gpu_sensor_candidate_probe.cpp)): sensor-range query packing and candidate superset diagnostics with independent sensor/target counts and target-radius controls. This checks conservative range candidates, not the complete sensor detection truth path.
- `ef_gpu_comm_candidate_probe` ([source](gpu_comm_candidate_probe.cpp)): communication candidates against a CPU reference with network partitions, self-link exclusion, link ranges, and the smooth-earth radio horizon.
- `ef_gpu_visual_candidate_probe` ([source](gpu_visual_candidate_probe.cpp)): conservative candidates against a CPU camera FOV/far-range reference; this is distinct from image rasterization in the visual probe.

The domain-specific candidate probes share the broadphase helper but retain their own input generation, reference semantics, and manual CLI controls. Run any executable with `--help` for its options.

## Explicit Build and Run

```bash
cmake -S . -B build-gpu -DEF_ENABLE_CUDA_EXPERIMENTS=ON
cmake --build build-gpu --target ef_gpu_interaction_broadphase_probe
./build-gpu/ef_gpu_interaction_broadphase_probe --worlds 1 --entities 32 --queries 8
python tools/diagnostics/benchmarks/interaction_broadphase.py --output broadphase.json
```

All seven targets remain `EXCLUDE_FROM_ALL`; build each desired target explicitly. The benchmark defaults to `build-gpu/ef_gpu_interaction_broadphase_probe` and accepts `--probe` for another build location. Multi-configuration generators may place executables in a configuration subdirectory; Windows also adds `.exe`. Inspect the reported CUDA availability to distinguish GPU execution from CPU fallback.

## Allowed

- Standalone probe executables.
- Temporary validation related to GPU helper parity or performance.
- Experimental code that makes read-only or controlled calls to the runtime packet API.

## Prohibited

- Default runtime backend.
- Being depended upon by Python bindings, facade, or core runtime.
- Altering the CPU truth path without freezing.

## Migration Notes

Maintainable GPU helpers belong in `src/gpu`; these executables remain development-time consumers of those APIs. Remove or consolidate a probe when its independent diagnostic use is retired or covered elsewhere, not merely because it has no automated caller.
