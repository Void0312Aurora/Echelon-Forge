# 当前引擎能力说明

状态：于 2026-12-24 基于
[main@94dd716](https://github.com/Void0312Aurora/Echelon-Forge/tree/94dd7161944e4fb8db97bee4327f31d643148d95)
复核源码，更新 2026-06-01 的概要。本页描述实现并提供责任方和证据入口，
不代表有新一轮运行验证结果或已发行产品。

Echelon Forge 当前拥有一个基于 **ECS（flecs）** 的仿真内核。Air/execution
为最成熟领域；其他领域已有有界实现。各领域现有实现范围和后续目标由
[领域成熟度矩阵](../../domains/status_and_roadmap.md) 维护。
平台、产物和接口的声明范围参见
[架构可用性与支持边界](../../architecture/overview.md#5-availability-and-support-boundaries)。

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
  保留的地形 fixture 证据不意味着已有通用可用的地形导入器或更广泛的消费端支持。

### E. 感知/交战（基础版）
- 传感器系统：扫描与 track 记忆、接入 `SensorModel`
- 武器/制导/伤害/EW/数据链：存在基础系统、组件与 engagement evidence export，
  适合在有边界的前提下扩展战术层训练。
- Naval 已有超出早期 pre-fire/tasking/contact hook 的有界运行能力与纵向切片。
  范围参见[领域成熟度矩阵](../../domains/status_and_roadmap.md)；不能由此推断完整海上仿真运行时已经实现。
- Ground 也接纳上述有界裸地查询；现有 Ground 实现仍是受限基础，
  不代表生产级 Ground `WorldBatch`、通用感知、路径规划或完整领域运行时。

## 2) 关键局限

仿真保真度取决于具体模型和配置。
[Air 运行时责任方](../../../src/systems/domains/air/README.md)已有气动状态、
力和力矩与推进系统；共享的平动积分和
[转动积分](../../../src/systems/physics/rotational_system.h)为独立系统。
早期“没有显式气动状态”的描述已经过时。系统存在且部分行为具有检查入口，
并不等于飞行模型经过校准或普遍验证。

现役[后勤责任方](../../../src/systems/systems/logistics_system.h)从推进读数计算燃油消耗，
并维护质量状态；[责任方测试](../../../src/tests/test_propulsion_logistics.cpp)覆盖有界案例。
这不代表通用后勤保真度保证。默认环境简化和保留的有界实测地形也不意味着
已具备完整现实环境保真度。

## 3) 维护中的消费端路径与原始源码接口

维护中的非 RL 及 RL 消费端使用类型化
[RuntimeFacade](../../../src/runtime/facade/README.md) 操作。
[Python 绑定构建模式](../../../src/interfaces/python/README.zh.md)
区分原始源码/诊断构建与生产 wheel。
直接的 `ef_py.SimulationKernel.set_action(...)` 和
`ef_py.SimulationKernel.set_stick_command(...)` 属于原始源码绑定，
而非生产 wheel 或跨发行版稳定公共 API。

物理组件和运行时实现清单参见
[物理引擎基础清单](physics_engine_inventory.zh.md)。
