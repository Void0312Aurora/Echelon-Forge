# `src/runtime` 边界

`runtime/` 保存维护中的应用层 C++ runtime contract。它把 `core/` 中较低层的 owner 和 API 组织成前端、训练环境和绑定层可长期依赖的接口。

当前 runtime 文档应使用 multi-domain/common-first 口径：air execution 是成熟路径，naval tasking/engagement evidence 通过维护中的 contract 与 facade packet 暴露，ground 仅 setup/evidence-aware。在下层 owner 与 schema 存在前，不应在这里描述 full ground runtime。

## 允许

- 稳定 request/result 类型。
- step path 外的 host-neutral composition ingestion、validation、scoped lifecycle ownership
  与 deterministic rollback/teardown。
- facade、capability query、批量 runtime 操作入口。
- 对 `core/engine` 与 `core/mission` 的组合调用。
- common command/tasking contract、air/naval maintained slice、ground-bootstrap setup evidence 和 engagement evidence export。

## 禁止

- ECS system 实现。
- Python/nanobind 绑定。
- 训练脚本、场景加载脚本或 CLI。
- GPU exact-step 语义替换。
- ground movement、sensing、fires、damage 或 full ground-domain runtime 行为。

## 子目录约定

- `contracts/`：facade、engine、composition 与 binding 共享的稳定 DTO 及权威契约校验器，不能反向包含 engine 或 facade 头文件。
- 字节哈希归独立的 [native kernel](../../native/kernel/README.md) 所有
  （`echelon_forge/kernel/hash.h`）；Runtime 继续持有规范化与身份策略。
- `composition/`：真实 kernel catalog/session 上的 Runtime 准入、factory identity 和生命周期计划 lowering，不再另设 transaction/handle owner。
- `providers/`：将已准入的原生实现与 `ef_core` 对接的原生 provider catalog 与组合根适配器。
- `facade/`：当前维护中的 typed runtime facade（`ef_facade` / `ef_facade_backend`），以及位于 `facade/internal/cuda_resident/` 的隔离实验性 CUDA-resident 后端源码。
- `compatibility/`：供生产 facade-only 绑定切片使用的窄范围视觉观测兼容辅助（`runtime_facade_visual_observation.*`）。

（此前的非生产 dark/shadow host 目录 `src/runtime/host/` 已于 PR `#356` 退役，仅存于 Git 历史中。）

## 当前阅读入口

- [contracts/README.md](contracts/README.md)
- [独立 native kernel](../../native/kernel/README.md)
- [composition/README.zh.md](composition/README.zh.md)
- [providers/README.zh.md](providers/README.zh.md)
- [facade/README.md](facade/README.md)

## 当前文件落点

- `contracts/`
  - `world_batch_contracts.h`, `engagement_contracts.h`, `platform_capability_contracts.h`, `authority/runtime_authority_contract.h`
  - `composition/composition_json.h`, `composition/composition_identity.h`：基于 kernel 可选结构 reader 的只读 Runtime ingestion/identity；authority 链接合同目标而非生命周期适配器。
- `../../native/kernel/`
  - `include/echelon_forge/kernel/hash.h`, `src/hash.cpp`
- `composition/`
  - `runtime_factory.h`, `lifecycle_adapter.h`, `composition_validation.cpp`
- `providers/`
  - `default_simulation_provider_catalog.h`, `default_simulation_provider_catalog.cpp`
- `facade/`
  - `runtime_facade.h`, `runtime_facade.cpp`, `runtime_facade_types.h`
- `compatibility/`
  - `runtime_facade_visual_observation.h`, `runtime_facade_visual_observation.cpp`

## 迁移备注

#558 K2 基础可脱离 Runtime 独立消费。字节哈希 leaf 与全部维护中的原生调用方
已迁移到该唯一 owner，原 `runtime/crypto` 实现退役。静态和共享 backend 的 Runtime
生产路径将领域 DTO 降低为 prepared kernel plan，使用真实 catalog、borrowed service
和 lifecycle session；旧混合 `ef_composition` 及内部旧 include 路径退役。
`ef_runtime_composition_contracts` 位于 authority 下层，`ef_runtime_composition_adapter`
在 kernel 上方持有领域准入和 replacement policy。完整迁移验收仍须对应 native、fault、
authority 和新安装包验证。增加通用设施不引入新的
执行权，也不改变 Runtime v1 规范字节、有符号 int64 解析及持久化 reader 策略。

新增主线能力应先形成 facade request/result，再由 Python 或其他接口层绑定。不要让外部调用者继续扩大对 `WorldBatchRuntime` 或 `SimulationKernel` 的直接依赖。

## WorldBatchRuntime 故障隔离边界（#429）

- **批量入口保持 fail-closed 事务围栏**：任一 world 进入不健康状态后，维护中的批量入口（`step_batch`、`step_worlds`、批量命令/观测查询、`composition_diagnostics` 等）保持 fail-closed，绝不隐式继续部分批次。
- **显式单 world 检查、隔离步进与定点恢复（仅限局部故障）**：仅当故障可明确归因于特定 world（无未定位全局故障且无终态原生管线异常）时，调用方可通过 `world_healthy(i)` / `world_failure_reason(i)` 检查受影响 world，通过 `step_world_isolated(i)` 显式推进健康兄弟 world，并通过 `reset_world(i, seed)` 单独重置故障 world（全部恢复后整批恢复健康）。
- **未定位全局故障围栏**：当批次级或工作线程调度操作抛错导致单 world 健康状态不可判定（`global_batch_failure_`）时，`world_healthy(i)` 统一报告不健康，`step_world_isolated(i)` 与 `reset_world(i, seed)` 均 fail-closed，必须通过完整 `reset_batch()` 恢复整批状态。
- **并发故障确定性归并**：多线程 worker 步进异常先写入各自独立的 per-world 槽位，待全部 worker 线程 join 后在调用线程按 world 索引升序串行归并；除全局调度错误外，`batch_failure_reason()` 确定性选取最小索引故障 world。
- **未完成原生管线宿主重建围栏**：任一 world 存在未完成的 Flecs 回调/原生管线（`has_unfinished_native_pipeline()`）即触发全宿主不可恢复状态（`batch_requires_host_recreate() == true`）；对全部兄弟 world 的 `step_world_isolated()`、`reset_world()` 与 `reset_batch()` 均 fail-closed，必须重建宿主进程。

## 兼容壳日落清单（#429）

当前仍在追踪分阶段退场的运行时兼容壳如下：

| 兼容面 | 文件落点 | 维护中替代接口 | 退场门槛 |
| --- | --- | --- | --- |
| 视觉观测 Facade 兼容层 | `src/runtime/compatibility/runtime_facade_visual_observation.*` | 维护中的 Facade packet / GPU 视觉渲染管线 | 所有仅 Facade 视觉消费者迁出兼容渲染后退场 |
| 视觉绑定场景兼容类型 | `src/core/engine/world_batch_visual_binding_compatibility_*` | 基于候选 ID 的场景收集入口 | 移除已废弃的 `environment` 裸指针字段及裸世界逃生口 |
| 任务/命令兼容壳转换 | `src/runtime/contracts/world_batch_contracts.h` 中的 `*_compatibility_shell*` 转换（`mission_command`、`task_order`、`leader_intent`、`pilot_report`） | 维护中的批量契约（`*_maintained_batch_contract`） | Python 与遗留绑定测试不再直接调用 shell 转换钩子后退场 |
| 冻结默认兼容清单块 | `src/runtime/contracts/composition/default_compatibility_manifest.v1.generated.h` | 按域模块清单（`system_contribution_registry`，#392） | 仅保留供认证发布资格基线校验，不再为新开发域继续膨胀 |
