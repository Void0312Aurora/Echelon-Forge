# `src/tools/experimental/gpu_probes` 边界

`gpu_probes` 保存独立 GPU helper 对齐与性能诊断入口。这些 executable 是显式调用的手工工具，不是默认 runtime backend，也未注册为 CTest 测试。interaction-broadphase 探针同时供[基准矩阵](../../../../tools/diagnostics/benchmarks/interaction_broadphase.py)调用。

## 探针入口

- `ef_gpu_visual_probe`（[源码](gpu_visual_probe.cpp)）：物体/地形光栅输出对齐、CPU/GPU 吞吐与视觉张量/显存估算；通过 `--terrain off|cpu|gpu` 选择既有渲染路径。
- `ef_gpu_execution_observation_probe`（[源码](gpu_execution_observation_probe.cpp)）：execution-observation packet 对齐与吞吐，可配置 contact/RWR padding 和包括编队观测在内的 mission mode。
- `ef_gpu_flight_shaping_probe`（[源码](gpu_flight_shaping_probe.cpp)）：使用合成跑道/空中输入核对 flight-shaping packet 对齐与吞吐。
- `ef_gpu_interaction_broadphase_probe`（[源码](gpu_interaction_broadphase_probe.cpp)）：通用距离查询候选超集与 host-readback/device-resident 计时，支持基准矩阵的 entity/query/range 扫描。
- `ef_gpu_sensor_candidate_probe`（[源码](gpu_sensor_candidate_probe.cpp)）：sensor range 到 query 的打包和候选超集诊断，保留独立 sensor/target 数量与 target radius 控制。检查的是保守距离候选，不是完整传感器探测 truth path。
- `ef_gpu_comm_candidate_probe`（[源码](gpu_comm_candidate_probe.cpp)）：以网络分区、自链排除、链路距离与光滑地球无线电视距为 CPU reference 的通信候选检查。
- `ef_gpu_visual_candidate_probe`（[源码](gpu_visual_candidate_probe.cpp)）：以相机 FOV/far-range CPU reference 检查保守候选，与 visual 探针的图像光栅化用途不同。

领域候选探针共用 broadphase helper，但各自保留输入生成、reference 语义与手工 CLI 控制。各 executable 的 `--help` 列出完整选项。

## 显式构建与运行

```bash
cmake -S . -B build-gpu -DEF_ENABLE_CUDA_EXPERIMENTS=ON
cmake --build build-gpu --target ef_gpu_interaction_broadphase_probe
./build-gpu/ef_gpu_interaction_broadphase_probe --worlds 1 --entities 32 --queries 8
python tools/diagnostics/benchmarks/interaction_broadphase.py --output broadphase.json
```

七个 target 均保留 `EXCLUDE_FROM_ALL`，按需显式构建。基准默认查找 `build-gpu/ef_gpu_interaction_broadphase_probe`，也可用 `--probe` 指向其他构建位置。多配置生成器可能把 executable 放入配置子目录；Windows 另带 `.exe` 后缀。运行时依据 CUDA availability 输出区分 GPU 执行与 CPU fallback。

## 允许

- 独立 probe executable。
- 与 GPU helper parity 或性能相关的临时验证。
- 只读或受控调用 runtime packet API 的实验代码。

## 禁止

- 默认 runtime backend。
- 被 Python binding、facade 或 core runtime 依赖。
- 在未冻结的情况下改变 CPU truth path。

## 迁移备注

可维护的 GPU helper 属于 `src/gpu`，这些 executable 只作为开发期 API 调用者。独立诊断用途退休或已有等价覆盖时再删除/合并探针，而不是仅以缺少自动调用者为由淘汰。
