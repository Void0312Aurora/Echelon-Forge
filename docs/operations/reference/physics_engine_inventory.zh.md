# 物理引擎基础清单（已实现）

> 目标：按责任模块梳理物理/飞行动力学已有实现和代码入口。下文有关控制、
> 燃油消耗及接口的源码修订于 2026-12-24 基于
> [main@94dd716](https://github.com/Void0312Aurora/Echelon-Forge/tree/94dd7161944e4fb8db97bee4327f31d643148d95)
> 复核。本页描述实现，不代表有新的运行时或保真度资格验证结果。

---

## 1) 仿真循环与管线（ECS）

### 1.1 SimulationKernel：注册组件、系统与更新顺序

- `SimulationKernel::step()` 以固定步长 `dt` 执行 `ecs.progress(dt)`。
- 当前实际生效的飞行动力学主链路按如下顺序注册：
  `CommandLink -> ActionMapping -> CommandLag -> Control -> ForceClear -> AeroState -> Propulsion -> Force -> Aerodynamics -> GroundContact -> RotationalIntegration -> Guidance -> LeapfrogIntegration -> Navigation -> Sensor -> Track/DataLink -> Instruments -> Damage -> EW -> Logistics`
- `MovementSystem` 仍然保留在仓库里，作为一个简单的 legacy
  `Velocity -> Transform` 积分器存在；但它已经不在当前内核里注册，现役
  主路径已由 Leapfrog 平移积分器替代。

入口：
- `src/core/engine/simulation_kernel.cpp`

### 1.2 运动积分：Leapfrog 主线 + legacy MovementSystem

- 当前实际使用的平移积分器是 `LeapfrogIntegrationSystem`，它依据累计力与
  质量，用 kick-drift-kick 形式同时推进 `Transform` 和 `Velocity`。
- 这条现役路径相比旧的直接 `Velocity * dt` 平移更能抑制漂移，也是
  `SimulationKernel` 当前真正注册的积分阶段。
- `MovementSystem` 仍可作为 legacy/简化积分器参考：它执行
  `Transform += Velocity * dt`，并根据水平速度反推航向；但它在当前内核主
  路径中处于禁用状态。

入口：
- `src/systems/physics/leapfrog_system.h`
- `src/systems/physics/movement_system.h`（legacy，当前未注册）

---

## 2) 物理/控制相关组件（Components）

### 2.1 基础状态

- `Transform {x,y,z, heading,pitch,roll}`：局部 ENU 坐标 + 欧拉角
- `Velocity {vx,vy,vz}`：线速度（m/s）

入口：
- `src/components/basic/common.h`

### 2.2 指令链（用于把 RL / 上层指令落到控制模型）

- `ActionCommand`：RL 的归一化动作（`turn_rate_cmd/accel_cmd/climb_rate_cmd`）+ 武器/EW/通信触发字段
- `ActionSpaceConfig`：把归一化动作映射到物理量的尺度与边界（`max_turn_rate/max_accel/max_climb_rate`，速度/高度上下限）
- `MovementCommand`：
  - 自动驾驶目标：`target_heading/target_speed/target_altitude`
  - 直接杆舵覆盖：`use_stick_control + stick_roll/stick_pitch/throttle_cmd/gear_handle`
  - `active`：是否生效
- `CommandLag / LaggedCommand`：一阶滞后（避免“瞬时改变目标”）
- `CommandLink / Pending*`：指令链延迟与丢包（用于“长机/僚机/数据链”类场景）

入口：
- `src/components/physics/action.h`
- `src/systems/core/operation_system.h`
- `src/systems/systems/command_link_system.h`

### 2.3 平台性能/包线

- `FlightModel`：速度包线与机动能力（`max_speed/min_speed/max_turn_rate/max_accel/max_climb_rate/max_g/min_g`）  
  + 地面操作参数：`takeoff_speed/landing_speed/taxi_turn_rate`
- `LandingGear`：跑道/非铺装能力、滚阻、结构极限、收放状态

入口：
- `src/components/physics/performance.h`

### 2.4 动力/质量/后勤（与能量模型强相关）

- `Mass`：`empty/fuel/stores` 与 `get_total_kg()`（控制模型可读取总重）
- `Propulsion`：`mil/AB thrust` + 状态
- `FuelSystem`：燃油量、流量、AB 状态（由 LogisticsSystem 更新）
- `MassProperties`：空重及总重镜像读数、`base_drag_index`、
  `current_drag_index`，及配置的参考面积、翼展和弦长字段。
  工厂根据已接纳内容进行初始化（存在默认回退值）；字段存在不代表参数已经校准。

入口：
- `src/components/physics/dynamics.h`
- `src/components/systems/logistics.h`
- `src/systems/systems/logistics_system.h`

---

## 3) 环境模型（大气/地形/地表）

### 3.1 大气（密度/风）

- `IEnvironmentModel::get_atmosphere_at(x,y,z)` 返回 `AtmosphericData`：`air_density/pressure/temperature/wind_velocity/...`

入口：
- `src/core/interfaces/environment_model.h`
- `src/components/basic/environment_data.h`
- `src/models/environment/default_environment_model.cpp`

### 3.2 地形与地表类型（跑道/滑行道/软土/水域）

- `IEnvironmentModel::get_terrain_at(x,y)` 返回 `TerrainCell`：`SurfaceType + friction_mult + roughness + runway_heading ...`
- 默认实现中包含：
  - 规则化跑道/停机坪“覆盖层”
  - 低分辨率栅格底图（HardPacked/SoftDirt）

入口：
- `src/core/interfaces/environment_model.h`
- `src/models/environment/default_environment_model.cpp`

---

## 4) 控制模型（ControlModel）与“物理”落点

### 4.1 ControlSystem：把命令喂给 ControlModel

- 维护中的 ControlSystem 将已接纳的实体交给可替换控制模型；
  模型消费当前 PilotAction/MissionCommand 控制状态。
  仅有旧命令值并不代表当前有效责任方契约。

入口：
- `src/systems/domains/air/control_system.h`

### 4.2 DefaultControlModel：控制路径及责任系统

默认控制模型有手动/杆舵及自动驾驶目标两条路径。原生气动状态、
气动力与力矩、推进和共享积分系统承担物理状态演进；
不应把整个运行时描述成早期直接写速度的控制模型。
实现路径存在不代表模型普遍经过校准。

责任方：

- `src/models/domains/air/default_control_model.cpp`
- `src/systems/domains/air/README.md`
- `src/systems/physics/rotational_system.h`
- `src/systems/physics/leapfrog_system.h`

---

## 5) 数据来源（数据库）

### 5.1 飞机/发动机/气动参数

- 飞机单位（质量、参考面积/阻力系数、FlightModel 包线、起落架等）：  
  `examples/config/database/aircraft/units/*.json`
- 发动机模块（推力、SFC 等）：  
  `examples/config/database/aircraft/modules/engines/*.json`

### 5.2 工厂装配（把 JSON 变成 ECS 组件）

- `load_unit_definitions_json()` 解析 JSON 到 `UnitDefinition`
- `DefaultUnitFactory::spawn()` 将 `UnitDefinition` 装配成实体（写入 `FlightModel/Mass/Propulsion/FuelSystem/MassProperties/...`）

入口：
- `src/content/unit_definition_loader.cpp`
- `src/models/core/default_unit_factory.h`

---

## 6) Python / RL 对接入口

### 6.1 源码绑定与维护的消费端路径

`src/interfaces/python/bindings_core_kernel_maintained.cpp` 中原始
`SimulationKernel` 源码绑定暴露 `set_action`、`set_stick_command`
及 `set_command`。这些方法不是生产 wheel API。维护中的非 RL
和 RL 消费端通过其场景/batch adapter 使用类型化
[RuntimeFacade](../../../src/runtime/facade/README.md)。
[Python 绑定边界](../../../src/interfaces/python/README.zh.md)
定义源码、生产和诊断构建模式。

### 6.2 训练环境（当前用法）

当前维护入口已经收敛到通用 env 与 batch runtime，而不是早期每个任务一个
`f16_*_env.py` 文件：

- `gym_envs/universal_env_parts/`：供维护中 batch runtime 复用的执行层观测、动作、空间与 step-info 共享辅助模块（已退役的 `gym_envs/universal_env.py` 兼容壳已移除）。
- `gym_envs/leader_env.py`：显式接收 execution provider 的长机基础环境。维护中的 RL 入口为 `python.rl.runtime.leader_env.LeaderTrainingEnv`。
- `python/rl/runtime/world_batch/vec_env.py`：维护中的 execution-layer batch
  rollout 入口（`WorldBatchVecEnv`）。
- `python/rl/runtime/cooperative_world_batch_vec_env.py`：多机协同 execution
  rollout 入口。

历史备注：早期文档和实验曾使用 `gym_envs/f16_takeoff_env.py`、
`gym_envs/f16_cruise_waypoint_env.py`、`gym_envs/f16_departure_waypoint_env.py`
和 `gym_envs/f16_landing_waypoint_env.py` 这类专用文件名。当前仓库中这些
不再是维护入口；如果旧报告提到它们，应按 legacy 线索理解。

入口：
- `gym_envs/universal_env_parts/`
- `gym_envs/leader_env.py`（基础环境）
- `python/rl/runtime/leader_env.py`（RL Provider 装配）
- `python/rl/runtime/world_batch/vec_env.py`
- `python/rl/runtime/cooperative_world_batch_vec_env.py`

---

## 7) 模型局限及证据

早期“杆舵模型没有显式气动状态、燃油消耗直接取自动驾驶动作值”的描述
已不符合当前实现：

- [Air 系统责任方](../../../src/systems/domains/air/README.md)包含气动状态、
  力和力矩及推进更新。
- [后勤责任方](../../../src/systems/systems/logistics_system.h)从推进读数计算燃油
  消耗并更新质量。
- [气动计算](../../../src/tests/test_aero_physics_common.cpp)及
  [推进/后勤](../../../src/tests/test_propulsion_logistics.cpp)测试提供有界证据入口。

模型覆盖范围、参数来源、校准后的保真度和训练泛化能力是相互独立的问题；
原有在学习中验证物理一致性及模型约束的目标仍保留。
这些源码和特定测试本身无法证明完整现实保真度。
[领域成熟度与路线图](../../domains/status_and_roadmap.md)维护未来领域方向。
本次修订纠正过时的当前行为声明，不代表此前保真度目标已经完成。
