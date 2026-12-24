# 环境系统

语言：[English](README.md) | 简体中文（`README.zh.md`）

保留的历史工件证据（非实时生成器）见 [冻结的 Arnis 工件证据](frozen_arnis_fixture_evidence.zh.md)，Python 环境基底契约位于 `python/scenario/environment_substrate/` 与 `tests/scenario/test_environment_substrate_contracts.py`。

历史环境基底评审包已于 2026-12 清理，可通过 `git log` 追溯。

维护中的[选定 World 资源包](world_resource_bundles.zh.md)路径复用这些 producer，
生成精确可复用产品并进入普通 Scenario 输入；不扩展冻结 raster population 或 native state-transfer 支持。

## 进行中的工作

- [Terrain Line Of Sight v1](work/active/terrain_line_of_sight_v1/README.md)（英文工作面）：
  `IEnvironmentModel` 上的领域中立地形视线查询，按已加载 Arnis 栅格的网格尺寸采样；
  没有实测高程面时 fail closed（`unknown`）。有界 Ground 步枪闸门是其第一个消费者。
  它只是裸地几何答案，不是掩体、隐蔽或传感器模型。
