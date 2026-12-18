# 空中任务域（Air）

语言：[English](README.md) | 简体中文（`README.zh.md`）

空中飞行执行、协同编队、空战与电子战的现行状态见 [多域成熟度与路线图](../status_and_roadmap.md)。

## 技术标准与参考

- [空中任务命令与 Tasking 合同](standards/mission_command_and_tasking_contract.zh.md)（[English](standards/mission_command_and_tasking_contract.md)）
- [飞行员动作合同](standards/pilot_action_contract.zh.md)（[English](standards/pilot_action_contract.md)）
- [飞行员观测合同](standards/pilot_observation_contract.zh.md)（[English](standards/pilot_observation_contract.md)）
- [飞行员汇报合同](standards/pilot_reporting_contract.zh.md)（[English](standards/pilot_reporting_contract.md)）
- [着陆任务参考说明](reference/landing_task.zh.md)（[English](reference/landing_task.md)）

## 保留测试工件

- `work/active/ew_completion/artifacts/ew_named_terminal_acceptance_20261007.json` — 由 `tests/runtime/air_combat/test_air_ew_terminal_acceptance.py` 读取。

根据资源 owner 与分发维护者共同裁决，该工件是**仅限源码仓库使用的验证工件
（repository-only verification fixture）**。保持原始字节、源码 Git 来源断言和现有
源码验证义务不变。祖先关系验证须使用包含所需历史的 checkout；浅克隆或 Wheel/sdist
中缺席均不授权跳过源码测试或改写凭证。安装后支持契约不承诺再分发该工件。
