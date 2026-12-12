# 架构文档

语言：[English](README.md) | 简体中文（`README.zh.md`）

请先阅读单页现行文档 **[架构总览](overview.md)**，了解 2026-12 当前的 C++/Python 运行时拓扑、CMake 目标边界、纯状态序列化编解码器及保留的核心工程门禁。

## 目录内容

- **[架构总览](overview.md)** — 当前分层架构、双入口路线（`facade_batch` 与 `world_batch`）及自动化架构守卫。
- **[技术标准与 ADR 索引](standards/README.md)** — 现行技术契约与架构决策记录（`#229`、`#236`、`#237`、`#238`、`#239`、`#251`、`#492`）。
- **[信息状态真值泄漏清单](reference/information_state_truth_leak_inventory.zh.md)**（[English](reference/information_state_truth_leak_inventory.md)）— 参考清单文档，而非活跃门禁；仅针对代码的观测视图导出检查位于 `tests/architecture/information_state/test_observation_view_exports.py`。
- **[受限原生参考实现与证据记录](work/issues/rfc458_native_reference_implementation.zh.md)**（[English](work/issues/rfc458_native_reference_implementation.md)、[manifest](work/issues/rfc458_native_reference_evidence_manifest.json)）— 保留的混合记录，包含受限 `builtin.mechanism_reference.v1` 原生边界、`#490` Ground 耐力 `native_probe_only` 裁决以及指向发布包 `rfc458-hei-evidence-20261207` 的可移植证据清单（最终按文档类型落位由 `#498` 完成）。

更早的历史架构过程记录、日期评审包（`reviews/`）以及影子宿主/账本壳层已于 2026-12 清理（PR `#355`–`#358`），需要追溯时可通过 `git log` 查看。
