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
- `composition/`：隔离的原生 host-neutral composition ingestion、provider catalog、transaction、scope generation、typed handle 与 teardown owner。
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
- `../../native/kernel/`
  - `include/echelon_forge/kernel/hash.h`, `src/hash.cpp`
- `composition/`
  - `composition_json.h`, `provider_catalog.h`, `composition_runtime.h`
- `providers/`
  - `default_simulation_provider_catalog.h`, `default_simulation_provider_catalog.cpp`
- `facade/`
  - `runtime_facade.h`, `runtime_facade.cpp`, `runtime_facade_types.h`
- `compatibility/`
  - `runtime_facade_visual_observation.h`, `runtime_facade_visual_observation.cpp`

## 迁移备注

#558 K2 基础可脱离 Runtime 独立消费。字节哈希 leaf 与全部维护中的原生调用方
已迁移到该唯一 owner，原 `runtime/crypto` 实现退役。composition 生命周期、领域
DTO lowering 及其生产路径采用仍由独立的 K3 gate 验收。增加通用设施不引入新的
执行权，也不改变 Runtime v1 规范字节、有符号 int64 解析及持久化 reader 策略。

新增主线能力应先形成 facade request/result，再由 Python 或其他接口层绑定。不要让外部调用者继续扩大对 `WorldBatchRuntime` 或 `SimulationKernel` 的直接依赖。
