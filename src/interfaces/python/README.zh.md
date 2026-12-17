# `src/interfaces/python` 边界

`interfaces/python` 是 `RuntimeFacade` 及其数据类型的 nanobind 暴露层；源码/诊断构建另有 raw engine 绑定。不应在这里实现领域行为。

## 构建模式与 owner

- 源码 CMake 默认 `EF_PRODUCTION_FACADE_ONLY=OFF`：`ef_py` 包含 raw `SimulationKernel` 和 `WorldBatchRuntime` 绑定。
- Wheel 默认设置 `EF_PRODUCTION_FACADE_ONLY=ON`、`EF_BUILD_DIAGNOSTICS_BINDINGS=OFF`：production `ef_py` 暴露 facade、DTO 和维护中的 helper 子集，不暴露 raw engine owner。
- 显式开启 `EF_BUILD_DIAGNOSTICS_BINDINGS=ON` 才构建独立的 full/raw `ef_py_diagnostics` 模块，安装在 `diagnostics/` 下；它不是 production fallback。

构建选择由 [CMakeLists.txt](../../../CMakeLists.txt) 和 [pyproject.toml](../../../pyproject.toml) 负责；runtime 注册顺序由共享的 [runtime 注册骨架](bindings_runtime_detail.h) 负责，参见[绑定注册契约](../../../docs/specifications/python/binding_registration_order.md)。

## 模块生命周期

所选 Native 模块（源码或 production 的 `ef_py`，或显式构建的
`ef_py_diagnostics`）支持在主 CPython 解释器中首次导入，以及正常重复导入同一个缓存模块。
其 C++ 与 nanobind 状态不支持重复初始化隔离。将模块从 `sys.modules` 移除后强制重新导入不受支持：
CPython 多阶段初始化的执行 slot 在再次初始化 nanobind 或注册绑定之前，以 `ImportError` 拒绝该操作。
首次注册失败后也不能在该进程内重试；新的初始化必须使用新的进程。

该约束按已加载的扩展二进制生效，不是跨多个复制库的全进程 registry。子解释器、解释器终止后重新初始化、
切换构建产物、同一进程同时加载不同绑定变体均不属于受支持的生命周期操作。请在第一次导入前确定构建模式。
该生命周期契约不覆盖 free-threaded CPython。入口保持固定 nanobind 1.9.2 实现的注册行为和错误映射；更改该版本 pin 时必须重新审查此处。

作为 Python 默认参数被持有的 native 值可能参与 module/type 引用环。固定库版本中的普通实例不会向 Python GC
报告其持有的 heap type 引用。受影响的标量值绑定通过专用 type traversal slot 让 GC 能够看到这条引用边。
默认参数、binding 签名与 C++ 值均不变；不添加特殊的退出回调，也不恢复已删除的模块缓存条目。

源码回归测试
[`test_lazy_binding_resolution.py`](../../../tests/runtime/bindings/test_lazy_binding_resolution.py)
使用全新的子进程解释器。独立
[`binding_lifecycle_probe.py`](../../../tests/runtime/bindings/binding_lifecycle_probe.py)
还验证直接导入已安装 wheel（`--installed`）与显式构建的诊断模块
（`--repo-build --module ef_py_diagnostics`）。独立的 `--removal-only` 对照验证了仅删除模块缓存条目不会遗留
原模块；强制重新导入对照验证拒绝操作及自然退出，不手动清理引用。两者均检查真实子进程退出状态及退出期间完整未过滤的 stderr。
[组合 registry 资格检查](../../../tests/runtime/bindings/registry_lifecycle_qualification.py)
保留 registry 测试的单进程执行顺序；即使 pytest 成功退出，也将 nanobind 退出诊断视为失败。

## 允许

- Native 模块初始化、binding 聚合和注册函数。
- C++ enum、struct、class 的 Python 暴露。
- Python 参数到 C++ request/result 的轻量转换。
- DLPack 等绑定层视图适配。

## 禁止

- 任务 JSON 解释、episode transition、reward breakdown。
- 物理、传感器、武器、控制律实现。
- 新增绕过 `RuntimeFacade` 的长期主线 API。
- 训练配置治理或 scenario 目录治理。

## 当前结构

`python_module.cpp` 管理 CPython 模块入口、`set_log_level` 和分区 binding 注册调用。各绑定单元按职责维护：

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
