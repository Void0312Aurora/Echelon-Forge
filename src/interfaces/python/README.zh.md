# `src/interfaces/python` 边界

`interfaces/python` 是 `RuntimeFacade` 及其数据类型的 nanobind 暴露层；源码/诊断构建另有 raw engine 绑定。不应在这里实现领域行为。

## 构建模式与 owner

- 源码 CMake 默认 `EF_PRODUCTION_FACADE_ONLY=OFF`：`ef_py` 包含 raw `SimulationKernel` 和 `WorldBatchRuntime` 绑定。
- Wheel 默认设置 `EF_PRODUCTION_FACADE_ONLY=ON`、`EF_BUILD_DIAGNOSTICS_BINDINGS=OFF`：production `ef_py` 暴露 facade、DTO 和维护中的 helper 子集，不暴露 raw engine owner。
- 显式开启 `EF_BUILD_DIAGNOSTICS_BINDINGS=ON` 才构建独立的 full/raw `ef_py_diagnostics` 模块，安装在 `diagnostics/` 下；它不是 production fallback。

构建选择由 [CMakeLists.txt](../../../CMakeLists.txt) 和 [pyproject.toml](../../../pyproject.toml) 负责；runtime 注册顺序由共享的 [runtime 注册骨架](bindings_runtime_detail.h) 负责，参见[绑定注册契约](../../../docs/specifications/python/binding_registration_order.md)。

## 允许

- `NB_MODULE` 聚合和 binding 函数。
- C++ enum、struct、class 的 Python 暴露。
- Python 参数到 C++ request/result 的轻量转换。
- DLPack 等绑定层视图适配。

## 禁止

- 任务 JSON 解释、episode transition、reward breakdown。
- 物理、传感器、武器、控制律实现。
- 新增绕过 `RuntimeFacade` 的长期主线 API。
- 训练配置治理或 scenario 目录治理。

## 当前结构

`python_module.cpp` 只保留 `NB_MODULE`、`set_log_level` 和分区 binding 注册调用。各绑定单元按职责维护：

- `bindings_core.cpp`
  低层兼容类型、`SimulationKernel` 和历史诊断入口。
- `bindings_command.cpp`
  command/tasking enum、`PilotAction`、`MissionCommand`、`TaskOrder`、`LeaderIntent`、`PilotReport`、`CommPacket`。
- `bindings_episode.cpp`
  mission/runtime/reward/termination/episode controller 相关数据结构和纯运行时函数。
- `bindings_runtime.cpp`
  Full/raw runtime 注册；`bindings_runtime_facade_only.cpp` 复用相同的有序 DTO/facade 骨架，但不注册 `WorldBatchRuntime`。
- `bindings_gpu.cpp`
  完整 GPU helper、batch observation/visual helper、DLPack / `GpuTensorView` 适配；`bindings_gpu_facade_only.cpp` 负责 production helper 子集。
- `binding_utils.h`
  nanobind 公共 include、分区注册声明和 numpy owner helper。

新增绑定时优先放入对应分区；只有跨分区通用的 nanobind 小工具才放入 `binding_utils.h`。

## 迁移备注

新增主线能力绑定经设计的 `RuntimeFacade` request/result API。源码/诊断中的 raw 绑定不扩展 production API，也不构成内部路径的无限期兼容承诺；遵循[兼容生命周期](../../../CONTRIBUTING.md#compatibility-lifecycle)。
