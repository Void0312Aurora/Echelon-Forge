# 架构文档

语言：[English](README.md) | 简体中文（`README.zh.md`）

请先阅读单页现行文档 **[架构总览](overview.md)**，了解 2026-12 当前的 C++/Python 运行时拓扑、CMake 目标边界、纯状态序列化编解码器及保留的核心工程门禁。

## 目录内容

- **[架构总览](overview.md)** — 当前分层架构、双入口路线（`facade_batch` 与 `world_batch`）及自动化架构守卫。
- **[跨领域语义身份、所有权与生命周期](../decisions/cross_domain_ownership_adr.zh.md)** — World、Agency 和资源治理的共同决策。
- **[专业契约与提案](standards/README.md)** — owner 本地仿真、领域与展示契约，proposed ADR 保留原状态。通用工程见[类型化导航](../README.zh.md)；已接受的 [Policy 决策（#238）](../decisions/policy_observation_action_contract_adr.zh.md)独立维护。
- **[World 状态所有权与迁移边界](reference/world_state_ownership.zh.md)** — 可执行组件核验、其他持久状态所有者、拒绝路径与证据。
- **[信息状态真值泄漏清单](reference/information_state_truth_leak_inventory.zh.md)**（[English](reference/information_state_truth_leak_inventory.md)）— 参考清单文档，而非活跃门禁；仅针对代码的观测视图导出检查位于 `tests/architecture/information_state/test_observation_view_exports.py`。
- **[受限原生参考实现与证据记录](work/issues/rfc458_native_reference_implementation.zh.md)**（[English](work/issues/rfc458_native_reference_implementation.md)、[manifest](work/issues/rfc458_native_reference_evidence_manifest.json)）— 受保护专业边界、`#490` Ground 耐力 `native_probe_only` 裁决及发布包 `rfc458-hei-evidence-20261207` 的冻结证据。#498 保留路径与 manifest；后续拆分须单独 owner 决策，而非通用目录搬迁。

## 信息状态 Owner 后续事项

**Open — owner：`architecture/information-state`**（#498 后续路由，非本次通用迁移已修复）。
核对清单中当前 I60/I87 facade export 与 typed opt-in 描述，对照
[`typed_observation_view.py`](../../python/rl/runtime/world_batch/typed_observation_view.py)
和 [`RuntimeFacadeAdapter._admit_typed_observation_view`](../../python/rl/runtime/world_batch/adapter.py)。
当前实现使用 Python 静态声明，其注释明确 C++ mirror 已退休。owner 应区分历史基线与当前
producer/consumer 事实，同步现有中文配套，并检查现有信息状态测试。除非另行评审，保留
专业分类、TL verdict 及必要 parity provenance。这是文档事实冲突，不等于已证明仿真行为故障。

更早的历史架构过程记录、日期评审包（`reviews/`）以及影子宿主/账本壳层已于 2026-12 清理（PR `#355`–`#358`），需要追溯时可通过 `git log` 查看。
