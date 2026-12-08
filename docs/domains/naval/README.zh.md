# 海军任务域（Naval）

语言：[English](README.md) | 简体中文（`README.zh.md`）

海军与航母打击群（CSG）的现行状态及后续研发重点见 [多域成熟度与路线图](../status_and_roadmap.md)。

## 技术标准与参考

- [海军最小任务结构](standards/minimal_task_structure.zh.md)（[English](standards/minimal_task_structure.md)）
- [海军观测合同](standards/observation_contract.zh.md)（[English](standards/observation_contract.md)）
- [CSG 阶段与证据标准](standards/csg_stage_and_evidence.zh.md)（[English](standards/csg_stage_and_evidence.md)）
- [CSG-S3 迭代工作规划](standards/csg_s3_roadmap.zh.md)（[English](standards/csg_s3_roadmap.md)）
- [舰艇单位参考基准](reference/ship_unit_references.zh.md)（[English](reference/ship_unit_references.md)）
- [海上批处理初始化设计](design/batch_maritime_setup.md)

## 保留场景与回放工件

- `reviews/csg_order_of_battle_20260928/csg_order_of_battle_ford_20260928.md` 与 `csg_order_of_battle_fujian_20260928.md` — 由 `scenarios/naval/csg/*.json` 及 CSG 编成测试引用。
- `work/active/carrier_strike_group_engagement/artifacts/csg_s0_ford_mirror_v1.replay.json` 与 `csg_s0_ford_vs_fujian_named_v1.replay.json` — 由 `tests/smoke/ci_contract_suite.json` 校验。
