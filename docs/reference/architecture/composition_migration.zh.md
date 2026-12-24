# 组合实现参考

语言：[英文主文档](composition_migration.md) | 简体中文配套

Document kind: `reference`
Lifecycle: `maintained`
Canonical: `docs/reference/architecture/composition_migration.md`
Owner: `architecture/composition`

## 用途与权威性

本页用于定位现行组合实现及其 owner 边界，不构成第二套规范或验收门禁。
[Runtime 组合基线](../../architecture/standards/runtime_composition_baseline.zh.md)及
[#558](https://github.com/Void0312Aurora/Echelon-Forge/issues/558) 中已接受的决定仍在各自范围内具有权威性；
当前源码与执行证据描述实际实现。发生不一致时按[权威性规则](../../README.zh.md#权威顺序)处理。

## 实现与验证 owner

| 职责 | 维护中的实现或入口 |
| --- | --- |
| 共享结构机制与身份 | [Python composition](../../../echelon_forge_sdk/composition/README.md) 和 [Native kernel](../../../native/kernel/README.md) |
| Runtime 语义所有权、authoring 与 producer | [Runtime composition owner](../../../python/simulation/composition/README.zh.md)、[Runtime value contracts](../../../python/runtime_contracts/README.zh.md)、[producer](../../../python/simulation/composition/producer.py)与[产物图 CLI](../../../tools/maintenance/runtime_composition_artifacts.py) |
| 正常消费者所有权 | [Experiment](../../../python/experiment/)（包括其 [InputLock owner](../../../python/experiment/resolved_input_lock.py)）、[Scenario compiler](../../../python/scenario/compiler/)与[Scenario runtime](../../../python/scenario/runtime/) |
| 生产准入验证（测试而非准入权威 owner） | [生产 Authority 测试](../../../src/tests/test_runtime_authority_production.cpp)、[Authority 合同测试](../../../src/tests/test_runtime_authority_contract.cpp)与[独立 JS oracle](../../../tests/composition/authority_oracle.test.mjs) |
| 通用开发导航及验证 | [代码导航](code_navigation.zh.md)与[测试与 CI](../../guides/engineering/testing_and_ci.md) |

保留共享通用机制、owner 准入与独立验证在现行文档中的区分；复用不授予生产准入权。
各具名持久化身份仍遵循分别定义的合同，不得静默重封存产物。保留真实的 owner 特有语义及独立准入
oracle，而非重复的通用实现。原生产 Cordis package 已退役，独立 JS oracle 仅用于测试。
变更必须遵循现有[迁移闭合政策](../../../CONTRIBUTING.md#architecture-conformance-ownership-reuse-first-and-migration-closure)，
同步受影响的消费者、导出、产物、打包、测试及现行文档。任何拟议范围调整由已接受的
[范围冻结决定](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7704666608)
及 owner 合同约束，而非由本页授权。

## 迁移裁决

**K0–K7 已接受；#558 已按完成关闭。**
[维护者最终裁决](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7909900645)
于 2026-12-21 在精确集成版本
[`2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94`](https://github.com/Void0312Aurora/Echelon-Forge/commit/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94)
接受了原始冻结的完整 Kernel 范围及明确限定的残余代价裁决。该版本指定的
[smoke](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781690434)、
[coverage](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781690427)
和 [CUDA 编译／链接](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781773337)
任务分别通过 10/10、1/1、1/1。这些是该版本的历史凭据，不代表后续 CI 状态或 CUDA 运行时通过；
记录中的跳过项不计为通过。相较 pre-K3，实测热态空负载的 native 初始化／fork 代价和 C++ allocation-event
计数仍然不利；最终裁决只接受有界的实测结果，并非针对通用稳态性能的结论。
该裁决不代表普遍性能提升，也不批准新的领域能力、性能 SLA 或产品发布。
后续优化或能力建设需要独立的范围与审阅。

原实现 TODO、详尽的中间凭据及已被取代的检查点从现行参考中退役，不重写其历史：
[验收前英文快照](https://github.com/Void0312Aurora/Echelon-Forge/blob/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94/docs/reference/architecture/composition_migration.md)、
[中文快照](https://github.com/Void0312Aurora/Echelon-Forge/blob/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94/docs/reference/architecture/composition_migration.zh.md)
及[不可变 K7 证据](https://github.com/Void0312Aurora/Echelon-Forge/tree/31e9636f9e07e680842aa47f00544b58017eac23)
保留详尽记录与链接。最终裁决取代快照当时的开放状态，早期观测仍保留其原版本、结果及证据局限。
