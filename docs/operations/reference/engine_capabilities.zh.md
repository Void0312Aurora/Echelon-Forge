# 当前引擎能力说明

已于 2026-12-24 对照源码复核。

Echelon Forge 当前拥有一个基于 **ECS（flecs）** 的仿真内核。Air/execution 是最成熟的领域，
各领域支持的内容见[领域成熟度矩阵](../../domains/status_and_roadmap.md)。

## 1) 核心能力（现在能做什么）

### A. 固定步长仿真循环 + 可复现性
- 固定 `dt` 推进世界（默认 60Hz），支持显式 reset seed 复现实验。
  参见[原生内核](../../../src/core/engine/simulation_kernel.h)及
  [seed 契约检查](../../../tests/scenario/test_batch_seed_contract.py)。
- 系统管线有明确顺序：指令链/动作映射/滞后/控制/运动积分/传感器/伤害/EW/后勤等。

### B. 单位装配（数据库 -> 组件）
- 支持从 `examples/config/database` 的 JSON 装配 platform/content definitions，
  包括 aircraft、ships、weapons、damage inputs、facilities、modules 和早期
  ground unit schema fixtures。
- 关键组件包括：`Transform/Velocity/FlightModel/LandingGear/Mass/Propulsion/FuelSystem/...`

### C. 运动与控制（关键）
- **LeapfrogIntegrationSystem**：这是当前内核实际使用的平移积分器。它基于
  累计力与质量推进位置和速度，是 `SimulationKernel` 现役的主运动积分路径。
- **MovementSystem**：仍保留为更简单的 legacy `Velocity -> Transform`
  积分器，但在当前内核主链路中已禁用。
- **ControlModel（DefaultControlModel）**：
  - 支持两类控制输入：  
    1) **autopilot 目标控制**：目标航向/速度/高度（RL 巡航/航路点任务使用）  
    2) **stick 直接控制**：roll/pitch/throttle/gear（RL 起飞任务使用）
  - 包含 aircraft runway/taxiway ground-contact 逻辑：限速、非铺装/水面检测、
    滚阻/制动等。它支撑 air/execution 的跑道阶段和 crash 判定，不代表
    ground-domain movement/sensing/fires runtime 已实现。

### D. 环境（基础版）
- 大气：温度/气压/密度/风（ISA 简化）
- 地形/地表：跑道/滑行道/软土/水域等 SurfaceType，提供摩擦与跑道航向信息。
- [地形接口](../../../src/core/interfaces/environment_model.h) 还具有有界的实测地形查询，
  参见[裸地通视责任包](../../systems/environment/work/active/terrain_line_of_sight_v1/README.md)。
  目前没有通用的地形导入器。

### E. 感知/交战（基础版）
- 传感器系统：扫描与 track 记忆、接入 `SensorModel`
- 武器/制导/伤害/EW/数据链：存在基础系统、组件与 engagement evidence export，
  适合在有边界的前提下扩展战术层训练。
- Naval 已有若干可运行的纵向切片，但没有完整的海上仿真运行时。
- Ground 仍是早期基础，没有生产级 `WorldBatch`、通用感知或路径规划。

## 2) 关键局限

- [Air 运行时](../../../src/systems/domains/air/README.md)包含气动状态、力、力矩与推进，平动积分与
  [转动积分](../../../src/systems/physics/rotational_system.h)相互独立；尚未对照真实飞机验证。
- [后勤系统](../../../src/systems/systems/logistics_system.h)根据推进读数计算燃油消耗并更新质量，
  [测试](../../../src/tests/test_propulsion_logistics.cpp)只覆盖部分案例。
- 默认环境是简化模型，实测地形仅限保留的 fixture。

## 3) 维护中的消费端路径与原始源码接口

无论是否使用 RL，消费端都通过强类型 [RuntimeFacade](../../../src/runtime/facade/README.md) 调用。
`ef_py.SimulationKernel.set_action(...)` 和 `set_stick_command(...)` 只存在于源码构建，
不在生产 wheel 中，见[绑定构建模式](../../../src/interfaces/python/README.zh.md)。

物理组件和运行时实现清单参见
[物理引擎基础清单](physics_engine_inventory.zh.md)。
