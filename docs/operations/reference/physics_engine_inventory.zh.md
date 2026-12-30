# 物理引擎基础清单（已实现）

> 已实现的物理与飞行动力学部分及其代码位置，已于 2026-12-24 对照源码复核。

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
  质量，用 frozen-force kick-drift-kick 形式同时推进 `Transform` 和 `Velocity`。
- 两次 half-kick 使用相同加速度；常加速度下精确，但它不是通用 Velocity-Verlet，
  对 state-dependent force、阻尼和接触没有通用二阶、辛性质或能量界保证。这是
  `SimulationKernel` 当前注册的积分阶段，源码合同不声明普遍更低的漂移。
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
- `MassProperties`：空重与总重、`base_drag_index`、`current_drag_index`、参考面积、翼展和弦长，
  由内容数据加载，缺省时使用默认值。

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

- ControlSystem 将实体交给可替换的控制模型，模型读取当前的 PilotAction/MissionCommand 状态。

入口：
- `src/systems/domains/air/control_system.h`

### 4.2 DefaultControlModel：控制路径及责任系统

默认控制模型有杆舵和自动驾驶目标两条路径，物理状态随后由气动、推进和积分系统推进。

入口：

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

### 6.1 源码绑定与 RuntimeFacade

消费端使用强类型 [RuntimeFacade](../../../src/runtime/facade/README.md)。
`SimulationKernel.set_action`、`set_stick_command` 与 `set_command`
（`src/interfaces/python/bindings_core_kernel_maintained.cpp`）只存在于源码构建，
不在生产 wheel 中，见[绑定构建模式](../../../src/interfaces/python/README.zh.md)。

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

## 7) 模型局限

- [Air 系统](../../../src/systems/domains/air/README.md)包含气动状态、力、力矩与推进，
  由[气动测试](../../../src/tests/test_aero_physics_common.cpp)检查。
- [后勤系统](../../../src/systems/systems/logistics_system.h)根据推进读数计算燃油消耗，
  由[推进与后勤测试](../../../src/tests/test_propulsion_logistics.cpp)检查。
- 这些测试只覆盖部分案例，不能证明飞行模型与真实飞机一致。后续方向见
  [领域路线图](../../domains/status_and_roadmap.md)。

## 8) 实际 Dynamics adopter 合同对照

本页将 #545 W-T05/W-T06/W-T11 与 M1–M7 对应到真实 adopter population；这是描述性
inventory，不新增统一 Dynamics runtime、descriptor/permission schema，也不把全部 owner
视为已具备相同准入/发布协议。测试链接是维护中的证据入口，不表示本次文档修订运行了全部测试。
完整逐模块展开见[英文同页](physics_engine_inventory.md#8-actual-dynamics-adopter-contract-crosswalk)。

### Identity、选择和 authority

- 原生选择起点为 engine-owned
  [registration rows](../../../src/core/engine/system_contribution_registry_rows.inc) 与
  [closed contribution graph](../../../src/core/engine/system_contribution_registry.cpp)。
  Contribution/factory/profile 选择 implementation 和 binding prerequisite，不证明不同 law
  数值等价；typed component/config 与 service refs 才在实际 World incarnation 中组成 binding。
- [Stage manifest](../../../src/runtime/contracts/stage_node_manifest_registry.h) 只声明选定 packet/
  shard/clock，clock domain 明确 advisory，不是全系统 typed State-reference/permission inventory，
  也不调度任意时钟。默认 registration order 与可选 semantic causal phases 是不同 policy。
- [Policy](../../../python/tasking_contracts/policy.py) 拥有 observation/action compatibility 和
  current authorization；[Mechanism declaration](../../../python/mechanisms/ports.py) 不授予 action
  right。Host invocation、observation、model output、domain admission 与最终物理写入分别成立。

### Process/config/binding/persistence/outcome population

| 实际 process / implementation | Typed input、配置/binding → output | Future-affecting state / disposable work | 时间、发布及证据边界 |
| --- | --- | --- | --- |
| [CommandLink](../../../src/systems/systems/command_link_system.h)、[mapping/lag](../../../src/systems/core/operation_system.h) | Link/QoS、pending typed command、action scale → control state 与显式 legacy mirror；queued label 不授 command right | Queue/delivery timestamp、active/lagged target 保留，局部算术可丢弃 | Native invocation 与 delivery time/lag interval 分开；后续失败不撤回早前 ingress。[Timestep](../../../src/tests/test_timestep_contract.cpp)、[codec](../../../src/tests/test_native_world_state_codec.cpp) |
| [Air control](../../../src/systems/domains/air/control_system.h)、[actuator](../../../src/systems/domains/air/actuator_system.h) | ControlModelRef、FlightModel/AeroTuning、pilot/mission/damage → command 与 realized surface，二者不同 | Controller filter/integrator、actual position 保留；service pointer 不是 portable closure | 固定integration interval及显式direct-system fallback，不是第二kernel clock；in-place，不具ship population atomicity。[Damage coupling](../../../src/tests/test_control_surface_damage_coupling.cpp)、[Air continuation](../../../tests/runtime/tasking/test_air_policy_continuation.py) |
| [Aero/propulsion](../../../src/systems/domains/air/README.md)、[force](../../../src/systems/physics/force_system.h)、[clear](../../../src/systems/physics/force_clear_system.h) | Atmosphere、kinematics、mass、thrust/tuning/damage → AeroState/Propulsion、world force/body torque；兼容force addition不是通用State merge | Spool、stall/AoA memory及fuel关联state影响未来；AeroState并非全cache；force workspace按pipeline再生 | 固定stage order不表示迭代force solve，晚失败前可能已有写入。[Aero](../../../src/tests/test_aero_physics_common.cpp)、[propulsion/logistics](../../../src/tests/test_propulsion_logistics.cpp)、[force](../../../src/tests/test_force_system.cpp) |
| [Translation](../../../src/systems/physics/leapfrog_system.h)、[rotation](../../../src/systems/physics/rotational_system.h)、[contact](../../../src/systems/physics/ground_contact_system.h)、[navigation](../../../src/systems/systems/navigation_system.h) | Force/torque、mass/inertia、gear、Environment、当前pose → kinematics/navigation；law不自动互换 | Pose/linear/angular velocity和相关history保留，force/projection不是第二truth | Frozen-force、diagonal inertia、bounded rotational/contact各有假设；无whole-step rollback。[Contact](../../../src/tests/test_ground_contact_solver.cpp)、[navigation](../../../src/tests/test_navigation_system.cpp) |
| [ShipMotion](../../../src/systems/domains/naval/README.md#surface-ship-publication-boundary) | ShipPlatform、prior population、naval/pilot/damage/maritime → selected Nomoto/resistance/station law 的scalar物理字段 | Physical/config保留，candidate invocation-local，healthy无hidden solver history，fault latch待proper reset | 全部ship准备/验证后唯一scalar publication；child fault本次不发ship，但不回滚整step。[Publication](../../../src/tests/test_ship_motion_publication.cpp)、[maneuvering](../../../src/tests/test_ship_maneuvering.cpp) |
| [SubmarineMotion](../../../src/systems/domains/naval/submarine_motion_system.cpp) | SubmarinePlatform、intent/damage及可选显式bathymetry policy → bounded speed/heading/depth/status；frame/datum/source/full segment需匹配 | Kinematics/policy/status保留，population/query candidate可丢弃；callback health不是serialized solver state | Entity interval；全潜艇prepare后physical/diagnostic publication，child fault latch且当前owner不partial publish。Unknown/invalid-policy/trajectory仍为conservative outcome；kernel retry/reset/transfer fence不等于整step ship/submarine atomicity或seabed collision。[行为/lifecycle](../../../src/tests/test_submarine_bathymetry.cpp) |
| [Ground movement](../../../src/systems/domains/ground/movement_system.h)、[endurance](../../../src/systems/domains/ground/endurance_system.h) | Static task/stance/capability、damage、Environment surface/slope/transition和optional profile → anchor/velocity、work/stamina | Pose/stamina/recovery/command保留，work sample连接movement→commit，不是新scheduler | 原prepare→movement→commit；unknown停止选定primitive，无全Ground事务或已校准生理学声明。[Movement](../../../src/tests/test_ground_movement.cpp)、[raster boundary](../../../src/tests/test_environment_raster_boundary.cpp) |
| [Sensor](../../../src/systems/systems/sensor_system.h)、[sonar](../../../src/systems/systems/sonar_system.h)、[track](../../../src/systems/systems/track_manager_system.cpp)、[data link](../../../src/systems/systems/data_link_system.cpp) | Sensor/acoustic service、mounted/inline config、position/detection/message → contact/track/transport，不是target physical truth | Scan clock、memory/filter history、message与相关RNG保留；局部collection可丢弃，track不是任意丢弃cache | Invocation与scan period不同，held scan不暂停integration；in-place owner非通用snapshot事务。[Scan](../../../src/tests/test_sensor_scan_boundaries.cpp)、[track](../../../src/tests/test_track_manager_system.cpp)、[link](../../../src/tests/test_data_link_c2_ew.cpp) |
| [Release/guidance/effects/damage](../../../src/systems/combat/README.md)、[naval release](../../../src/systems/domains/naval/naval_mission_weapon_release_system.h) | Typed command/target/store及selected services → launch/missile/damage；request/admission/event/final damage不同 | Stores/cooldown、seeker history、damage与RNG保留，event projection不是grant | Event time与step共存，不证明跨stage rollback。[Effects](../../../src/tests/test_default_effects_model.cpp)、[fuze](../../../src/tests/test_fuze_stage.cpp)、[damage](../../../src/tests/test_naval_damage_response.cpp)、[Ground LOS](../../../src/tests/test_ground_direct_fire_line_of_sight.cpp) |
| [EW](../../../src/systems/systems/ew_system.h)、[kernel pre-tick](../../../src/core/engine/system_contribution_registry.cpp)、[instrument](../../../src/systems/physics/instrument_system.h) | Command/budget、emitter/missile/physical state → emission/decoy/warning/readout；pre-tick clearing后有明确producer | Budget/timestamp/physical decoy保留，warning/projection有owner lifetime非generic portability | Native stage与emission/cooldown clock不同，display不授release right。[RF](../../../src/tests/test_air_ew_rf_contract.cpp)、[decoy](../../../src/tests/test_air_ew_decoy.cpp)、[ESM](../../../src/tests/test_air_ew_esm.cpp) |
| [Logistics](../../../src/systems/systems/logistics_system.h)、[naval resupply](../../../src/systems/domains/naval/naval_logistics_system.h)、[embarked token](../../../src/systems/domains/naval/embarked_air_ops_system.h) | Actual propulsion/fuel/stores/service link和host/helo intent → fuel/mass/resupply/sortie/relay；不覆盖throttle intent | Fuel/service/token/sortie clock/stores保留，discovery workspace可丢弃 | 固定invocation与duration分开，token aviation不是full-air fidelity，无multi-owner resupply/World事务。[Fuel](../../../src/tests/test_propulsion_logistics.cpp)、[embarked](../../../src/tests/test_embarked_air_ops_system.cpp) |
| [Room thermal/drag reference](../../../src/systems/physics/reference_physics_systems.cpp) | Closed graph/model/parameters、Environment sample → typed candidate → EFReferencePublish | Temperature/motion/index/interval/delayed feedback保留，sample/algebra/candidate可丢弃；cadence不等于stateful | Fixed step/explicit delay，全部candidate验证后terminal write，不是generic step rollback。[Execution](../../../src/tests/test_reference_physics_execution.cpp)、[admission](../../../src/tests/test_reference_physics_admission.cpp) |
| [Environment elevation/LOS](../../../src/models/environment/README.zh.md)、[observation publication](../../../src/runtime/facade/README.zh.md) | Exact terrain/settings/current owner、ordered observation selection →只读value/publication fact | Terrain/settings/native future state保留，min/max index可丢弃、layout-compatible、receiver重建；historical不是current access | Setup/query/export与integration/scan cadence不同；exact pair branch支持，overlay/其他raster及unsupported component仍失败。[Transactions](../../../src/tests/test_environment_fixture_transactions.cpp)、[snapshot](../../../src/tests/test_native_snapshot_expectation.cpp) |
| [Decision runtime](../../../python/tasking_contracts/common/decision_runtime.py)、[Joint](../../../python/tasking_contracts/joint/runtime.py)、[Policy](../../../python/tasking_contracts/policy.py) | Registry/model definition、descriptor/field/action admission、actual assignment/current grant分开；observation→proposal→domain gate | Private controller、clock/held、queue/inbox/RNG/selected accepted task保留；callback/grant/member handle不transfer | Decision/force与native step不同，held重新授权；selected Air/builtin Joint独立receiver，任意model/resource仍未支持。[Cadence](../../../tests/runtime/tasking/test_decision_runtime_cross_domain.py)、[continuation](../../../tests/runtime/tasking/test_air_joint_continuation.py) |

### M1–M7：兼容证据与保留目标

上方grouped row的当前owner增量：

- [Reference publication](../../../src/systems/physics/README.zh.md#普通房间温度发布与时间事实)
  在依赖 stage 和最终发布处核验 thermal/motion 采样 model/binding、已提交源值、projection
  及实际 native window。同 timestamp 重复发布和竞争 motion contribution 锁存失败，
  不提交本 owner candidate，但不撤销可信外部写入。保持 closed v1 graph identity，沿用
  既有 clock policy 区分数值单位、workspace 与 delayed committed feedback；qualification
  projection 核验精确 native clock、read snapshot、commit 与 projection policy，仍不授执行权。
  Reference state transfer 保持未接纳。
- [Admitted DecisionRuntime](../../decisions/policy_observation_action_contract_adr.zh.md#已接纳调度器的生命周期及持久状态边界)
  核验 Policy identity/已声明 cadence，拦下同 owner step 重入。静态输入失败在 owner entry
  之前；进入不透明 owner 后失败表示无新 decision 发布、private effect unknown，因此入口
  assignment/held cache 失效直到 reset。Callback 中已完成的新 reset 保留；普通 held poll
  期间 native physical time 继续推进。Cache hit 不等于新 action right 或暂停 physics，
  也不建立通用 none/partial/complete/unknown transaction API。

- [ComputeAeroState](../../../src/systems/domains/air/aero_state_system.cpp)现先snapshot完整
  matched population、private sample、clipping前验证finite consumed value、重查source/target
  closure后唯一scalar发布。Late atmosphere fault不发布本owner candidate，kernel retry/transfer/
  direct/trace fence与episode reset明确；不套用到Propulsion/ComputeAerodynamics/force sum，
  更非whole-step rollback。Low-speed angle history仍在原AeroState/codec；
  [publication/lifecycle/future测试](../../../src/tests/test_aero_state_publication.cpp)区分persistent
  state与disposable candidate。
- [Joint resource/state continuation](../../decisions/policy_observation_action_contract_adr.zh.md#显式-joint-resource-与-state-owner-continuation)
  不再仅built-in：显式non-built-in same-contract resource/model owner可独立重新准入、restore，
  exact descriptor/body pin、immutable state及fresh held-output right均需满足，实际native/Air
  透传该选择。未声明external state、更广task/embodiment/trainer closure与generic codec仍未支持。
- [ComputePropulsion](../../../src/systems/domains/air/README.zh.md#推进发布与生命周期)现先准备
  完整matched engine再唯一scalar发布，保留既有spool/AB/damage/fuel law。Provider exception或
  consumed-input变化锁存失败且本owner不发布candidate；native retry/transfer/direct/trace/reset
  共用边界。Propulsion history仍在原codec，private candidate不是持久状态；fuel owner publication、
  force accumulation及其他Air/sensor/damage路径独立。
- [ComputeForces](../../../src/systems/physics/README.md#gravitythrust-contribution-publication)
  对完整matched body先准备gravity/thrust additive result再scalar发布。Invalid mass仍skip、
  missing control仍保留gravity；consumed thrust/orientation、prior force非法或candidate overflow
  锁存失败且本owner不发布任何candidate。无external callback/transferable solver；ClearForces与
  aerodynamic/contact contributor仍独立，不是完整force-sum transaction。
- [ComputeAerodynamics](../../../src/systems/domains/air/README.zh.md#气动效果发布与生命周期)完整
  matched force/coefficient/stall-history population先私下准备，重查provider/optional wind/elevation
  source及consumed input后scalar发布，保留原law、low-pressure/invalid-area skip与optional stall。
  Late fault/invalid input/source变化锁存且无partial candidate；native lifetime/reset共用门禁，
   不把较早force contributor或随后contact组成一个transaction。
- [SensorSystem](../../../src/systems/systems/README.zh.md#传感器扫描发布)先准备完整matched
  inline/mounted scan-clock及ContactList population，再无分配scalar/vector-swap发布。
  保留cadence/memory/merge precedence；callback fault、nonfinite consumed value或局部
  input/target过期锁存失败，共用native retry/transfer/reset fence。既有native component
  history延续至独立receiver；任意model state、environment/target input及RWR/ESM副作用
  不在该事务内，sonar/fusion/contact physics/damage仍独立。Manual SensorSystem exact-trace
  admission保持原状。

| 原目标 | 实际选择/证据 | 剩余义务 |
| --- | --- | --- |
| M1 conversion/projection/aggregation/reconstruction | Celsius/Kelvin保留source、raster精确layout、min/max有损summary回原cell；[State inventory](../../../docs/reference/architecture/composition_migration.zh.md) | Aggregate无隐含inverse；任意resampling/datum conversion/general reconstruction/error budget API仍开放，其他owner conversion需明确validity。 |
| M2 process与implementation分开 | Contribution/profile/factory、model ref/config、Policy definition/admission/instance分别选择 | 同port/label不证明trajectory等价，replacement需实际owner compatibility/evidence而非global executor。 |
| M3 resolution维度独立 | Layout不改cell resolution，LOS summary不改sampling；sensor period、decision cadence、fixed step、export不同 | General coarsening、多速率integration/adaptive coupling和cross-level boundary/error合同仍未实现，camera不驱动物理resolution。 |
| M4 authority/lifecycle/continuation | Room/ship final publisher、terrain/station writer、selected native/Policy/Joint receiver各保留边界 | 无universal atomic commit/任意mixed-fidelity切换/live authority transfer；更广model/resource/task需完整receiver closure。 |
| M5 applicability/validity | Frozen-force/diagonal-inertia/proxy局限与bathymetry/LOS metadata、bounded calculation/failure tests；[Fidelity admission](../../../src/runtime/contracts/fidelity_profile_contracts.h)显式拦下未支持request | Parity不是calibration；parameter provenance、stability/convergence/error envelope、实验验证仍归domain owner，profile label不替代。 |
| M6 owner与external consumer | Scenario/Content编译、Dynamics消费typed state/service、Experiment记input、Native执行、Kernel generic composition；facade/SDK消费合同 | 不推导shared store/new scheduler/#636前置；缺失实际consumer应在owner实现，不只等待外部需求。 |
| M7 simulation/information/render/rights独立 | Sensor belief、Policy fields、[visual projection](../../../src/systems/visual/visual_system.h)、presentation asset与physical truth分开 | LOD/visibility/zoom不授observation/action right或改变physical fidelity；无generic render-to-physics switch。 |

此对照暴露而非结清全owner typed State-reference/read-decision-commit/outcome/validity缺口。
尤其不把reference/ShipMotion/SubmarineMotion/ComputeAeroState/ComputePropulsion/ComputeForces/ComputeAerodynamics
或SensorSystem clock/contact atomicity套到model RWR/ESM副作用或其余sonar/fusion/contact/damage
的in-place路径。替换需保留
各owner已支持兼容性，后续实现及证据应更新对应row。
