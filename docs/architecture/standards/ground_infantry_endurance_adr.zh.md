# Ground 单兵体能与运动耦合 ADR

- **状态：** Phase 3 进行中
- **负责人：** architecture/ground-endurance
- **核验日期：** 2026-12-05

Phase 3 当前仅准入 Ground scripted adapter 中由 Tasking 持有的节奏策略。
它把显式任务节奏与情势标签解析为有界的请求速度倍率；体能、损伤、地形和运动
仍分别由 native 系统作为能力约束与执行权威。

## 决策

Phase 1 为显式编写 profile 的单兵 Ground 实体引入确定性、范围受限的
体能模型。Native ECS kernel 持有 profile、可变 state、每 tick 工作样本、
运动约束、消耗和恢复。Ground 类型本身不自动启用体能。

准入时序为：

```text
GroundDamageStateUpdate
  -> GroundInfantryEndurancePrepare
  -> GroundInfantryMovement
  -> GroundInfantryEnduranceCommit
```

运动系统继续拥有位置、速度、通行性、地形速度、姿态速度和实际移动距离。
体能系统约束有效运动速度，并按实际移动距离与姿态工作量消耗 reserve。
运动被阻断时不产生距离工作量。没有 authored profile 的实体保持既有运动行为。

首个模型是归一化工作预算，而非经过标定的人体生理模型：

- 体能 reserve 与容量；
- 每米运动工作量；
- 每秒姿态工作量；
- 恢复速率与恢复延迟；
- 由既有地形查询派生的地形工作倍率；
- 耗竭时的运动速度下限。

输入校验位于 unit JSON 边界。内部系统只消费已准入的 native 组件，并保持确定性。
Profile 与 state 纳入 native state transfer reflection；不建立 Python-only 镜像。

## 明确排除

本阶段不宣称人体代谢标定、医疗状态、士气、压制、路线规划、编队行为、
后勤/持续保障、RGB/depth 识别、Ground 专用 runtime 或 WorldBatch/RL 生产准入。
Phase 3 的 Tasking 可以选择显式节奏 profile 与情势标签，但不读取 native state，
也不根据接触、地形、损伤或体能推断节奏。有效能力与执行仍由 native 系统负责。

## 分阶段计划

1. **Phase 0 — 合同：** 维护本 ADR 及中文伴随文档。
2. **Phase 1 — native 切片：** 接受一个 authored infantry profile，装配 native
   profile/state/work 组件，接通运动约束、消耗、恢复和 state transfer round-trip。
3. **Phase 2 — 窄观察与损伤耦合：** 先提供准入的 native 状态视图，再加入损伤到机动
   的耦合和回归证据；默认不扩展面向 Air 的通用 observation DTO。
4. **Phase 3 — 任务节奏策略：** 在能力与观察边界稳定后，准入 Ground scripted
   adapter 中有界、由 Tasking 持有的节奏策略。本切片接受 `deliberate`、`normal`、
   `urgent` 任务节奏和 `routine`、`contact`、`threatened` 情势标签，仅输出有界的
   请求速度倍率；策略不读取 native state、不修改体能，也不扩展通用 observation、
   batch 或 RL 表面。
5. **Phase 4 — WorldBatch/RL：** 依据 native 与 batch 的维护级证据评估生产准入，
   不能仅凭组件存在作出结论。

## Phase 1 验收证据

测试限定在实际变更面：显式 profile 加载与 spawn、reserve 消耗、延迟后的恢复、
地形/姿态分离、阻断运动、耗竭速度下限、native state reflection/transfer，以及
未配置体能的 Ground 保持原行为。全域、CUDA 和推测性防御门禁不属于本变更。
