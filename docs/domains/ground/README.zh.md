# 地面任务域（Ground）

语言：[English](README.md) | 简体中文（`README.zh.md`）

陆战基础能力与 Arnis 地形的现行状态及后续研发重点见 [多域成熟度与路线图](../status_and_roadmap.md)。

## 技术标准

- [Ground 特化基线](standards/specialization_baseline.zh.md)（[English](standards/specialization_baseline.md)）
- [Ground 最小任务结构](standards/minimal_task_structure.zh.md)（[English](standards/minimal_task_structure.md)）

## 当前跨域工作包

- [Terrain Line Of Sight v1](../../systems/environment/work/active/terrain_line_of_sight_v1/README.md)：
  共享的裸地地形视线查询，由有界 Ground 步枪闸门消费；它不准入掩体、隐蔽、传感器
  或 WorldBatch Ground observation export。
- [Ground 移动姿态契约](standards/ground_pose_contract.zh.md)（[English](standards/ground_pose_contract.md)）
