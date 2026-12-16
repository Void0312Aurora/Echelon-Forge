# `src/` 分层边界

状态：`2026-06-01` 多域分层护栏。
本文档定义 `src/` 下各目录的职责与依赖方向。它不描述一次性迁移目标，而是为后续拆分、重命名和新增代码提供边界。

## 当前领域状态

`src/` 当前维护面已经是多域口径。air/execution 仍是最成熟路径；
common DTO/contract 用于承载 air、naval 和早期 ground-aware setup flow 的共享数据。

- Air：command、tasking、mission/episode、physics、observation 和 RL-facing execution 路径最成熟。
- Naval：已有维护中的平台组件、command/tasking owner slice、舰艇/潜艇/舰载航空 token runtime，以及 tasking/engagement evidence surface；这不等价于完整 naval mission runtime 已存在。
- Ground：除静态 tasking 与平台能力外，已有受限原生 `GroundInfantryMovement`、显式 Arnis 地形采样、要求敌方跟踪目标的步枪直射和共享毁伤探针。这不代表完整寻路、感知、压制、编队、后勤或生产级陆战 runtime。详见 `docs/domains/ground/standards/specialization_baseline.md`。

## 依赖方向

主线依赖方向应保持为：

```text
interfaces/python
  -> runtime/facade
    -> core/engine and core/mission
      -> systems
        -> models / components / content

gpu
  -> core/runtime data packets or systems-visible packets
  -> no ownership of canonical world-step truth
```

下层可以定义数据、模型和系统逻辑；上层负责组合、批量运行、facade 和语言绑定。任何反向依赖都需要先写入冻结计划。

独立的 [native 基础](../native/kernel/README.md) 位于领域层下方，持有通用声明、绑定、
依赖排序与生命周期机制、字节哈希以及可选的结构化 JSON reader。它不导出 `src/`
include root，也不反向包含这些领域组。Runtime 保留领域契约及准入，K3 负责生产
生命周期采用。

## 目录职责

- `components/`：ECS 组件和稳定的类似 DTO 的数据结构，包括 common command/tasking foundation、air/naval slices，以及 ground-bootstrap-aware setup 边界。
- `systems/`：Flecs system 注册与每轮更新的状态变更逻辑，包括 air/physics system、naval token runtime 和 ground-contact primitive。
- `models/`：可替换的领域模型实现和 unit-factory capability evidence。
- `content/`：面向 air、naval 与早期 ground-aware setup 数据的内容 schema、单位定义和加载器。
- `core/`：C++ 运行时编排、单 world kernel、batch runtime，以及 mission/episode runtime。
- `runtime/`：维护中的应用层 C++ 运行时契约，尤其是 facade 与共享 DTO contracts。
- `interfaces/`：语言绑定和外部接口适配。
- `gpu/`：GPU 辅助工具、packet runtime 和显式实验探针。
- `tools/`：开发期工具和实验工具，不进入主线运行时契约。

## 推荐阅读

- [components/README.md](components/README.md)
- [components/domains/README.md](components/domains/README.md)
- [components/command/README.md](components/command/README.md)
- [components/command/common/README.md](components/command/common/README.md)
- [components/domains/air/command/README.md](components/domains/air/command/README.md)
- [components/domains/naval/command/README.md](components/domains/naval/command/README.md)
- [components/domains/naval/platform/README.md](components/domains/naval/platform/README.md)
- [components/tasking/README.md](components/tasking/README.md)
- [components/tasking/common/README.md](components/tasking/common/README.md)
- [components/domains/air/tasking/README.md](components/domains/air/tasking/README.md)
- [components/domains/naval/tasking/README.md](components/domains/naval/tasking/README.md)
- [content/README.md](content/README.md)
- [core/README.md](core/README.md)
- [core/engine/README.md](core/engine/README.md)
- [core/mission/README.md](core/mission/README.md)
- [core/mission/runtime/README.md](core/mission/runtime/README.md)
- [core/mission/episode/README.md](core/mission/episode/README.md)
- [core/mission/episode/detail/README.md](core/mission/episode/detail/README.md)
- [runtime/README.md](runtime/README.md)
- [runtime/composition/README.zh.md](runtime/composition/README.zh.md)
- [runtime/contracts/README.md](runtime/contracts/README.md)
- [native kernel](../native/kernel/README.md)
- [runtime/facade/README.md](runtime/facade/README.md)
- [runtime/providers/README.zh.md](runtime/providers/README.zh.md)
- [models/README.md](models/README.md)
- [models/domains/README.md](models/domains/README.md)
- [models/core/README.md](models/core/README.md)
- [models/systems/README.md](models/systems/README.md)
- [systems/README.md](systems/README.md)
- [systems/domains/README.md](systems/domains/README.md)
- [systems/domains/air/README.md](systems/domains/air/README.md)
- [systems/domains/naval/README.md](systems/domains/naval/README.md)
- [interfaces/README.md](interfaces/README.md)
- [interfaces/python/README.md](interfaces/python/README.md)
- [gpu/README.md](gpu/README.md)

## CMake 分组

`native/kernel/` 可独立构建 `ef_kernel`（`EchelonForge::kernel`）及可选的
`ef_kernel_json`（`EchelonForge::kernel_json`），只有后者私有依赖固定版本的 JSON
后端。共享 pin 与 warning 声明归 `cmake/kernel_dependencies.cmake` 和
`cmake/project_warnings.cmake` 所有。

`ef_core` 已不再是唯一的维护链接单元：`content/` 编译进 `ef_content`，只读的
`runtime/contracts/composition/` 编译进 `ef_runtime_composition_contracts`，而
`runtime/composition/` 的 Runtime 准入与降阶编译进基于 native kernel 的
`ef_runtime_composition_adapter`。`include/echelon_forge/runtime_contracts/` 与
`src/runtime/contracts/public/` 编译进 `ef_runtime_contracts`，
`src/runtime/contracts/authority/` 编译进 `ef_runtime_authority_contracts`，
`runtime/facade/` 编译进 `ef_facade` / `ef_facade_backend`（纯标准库 producer 位于
[`python/simulation/composition/`](../python/simulation/composition/)）。Authority 仅链接只读 composition
目标，两条原生生产宿主路径均采用 adapter；原混合 `ef_composition` 目标已退役。
`CMakeLists.txt` 中的源码按显式目标边界分组：

- `EF_CORE_ENGINE_SOURCES`
- `EF_CORE_GEOMETRY_SOURCES`
- `EF_CORE_MISSION_RUNTIME_SOURCES`
- `EF_CORE_MISSION_EPISODE_SOURCES`
- `EF_CORE_MISSION_EPISODE_DETAIL_SOURCES`
- `EF_CORE_MISSION_SOURCES`
- `EF_CORE_SOURCES`
- `EF_RUNTIME_CONTRACTS_SOURCES`
- `EF_RUNTIME_COMPOSITION_CONTRACT_SOURCES`
- `EF_RUNTIME_COMPOSITION_ADAPTER_SOURCES`
- `EF_RUNTIME_FACADE_SOURCES`
- `EF_MODEL_DEFAULT_SOURCES`
- `EF_CONTENT_SOURCES`
- `EF_PYTHON_BINDING_SOURCES`
- `EF_PYTHON_DIAGNOSTICS_BINDING_SOURCES`
- `EF_GPU_MAINTAINED_HELPER_SOURCES`
- `EF_GPU_EXPERIMENT_SOURCES`
- `EF_CUDA_RESIDENT_BACKEND_SOURCES`
- `EF_TEST_SOURCES`

新增源码应先归入明确的源码分组；不要直接把 `src/...` 文件追加到 `add_library(ef_core)`、`add_library(ef_content)`、`add_library(ef_facade)` 或 `nanobind_add_module(ef_py)`。

## 禁止事项

- 不要因为 include 路径方便，就把 command、tasking、mission、runtime 或 binding 逻辑塞进已有的宽口径目录。
- 不要在 `interfaces/` 中实现领域逻辑；应先落到 `core/` 或 `runtime/facade`。
- 不要让 `gpu/` 成为 CPU truth path 的替代实现，除非另行编写精确后端的冻结文档。
- 不要新增没有 README 的主目录，也不要新增跨层聚合目录。

## 迁移原则

- 遵循[兼容生命周期](../CONTRIBUTING.md#compatibility-lifecycle)：协同迁移内部调用方并删除过时路径，而非默认添加兼容 umbrella header。
- 拆分实现文件时，保留受支持的 public/Python contract，以及具体的外部或持久化数据兼容义务。
- 先缩小大文件职责，再考虑拆分 CMake 构建目标。
- 确需有界兼容桥时，在既有 issue、PR 或接口 owner 文档中写明消费者、原因、目标路径和退役条件。
