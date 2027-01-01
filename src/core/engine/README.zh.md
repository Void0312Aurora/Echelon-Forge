# `src/core/engine` 边界

`core/engine` 负责单世界仿真内核和批量世界所有者。它是 CPU 精确世界步进语义的主线位置，也是下层 ECS 系统的调度者。

## 允许

- `SimulationKernel` 的生命周期、reset、step、spawn 和 query API。
- `WorldBatchRuntime` 的多世界持有、批量 reset/step、批量 command/observation 操作。
- ECS component 和 system registration 的编排。
- 与 `content/` 和 `models/` 的组合逻辑。

## 禁止

- Python 绑定。
- mission-command JSON 编解码、episode 转移、reward breakdown。
- GPU kernel 实现。
- facade request/result 类型定义。

## 当前结构

`SimulationKernel` 的 public API 保持在 `simulation_kernel.h`。实现按职责拆分：

- `simulation_kernel_systems.cpp`
  kernel entry point，将 ECS component/system 安装委托给 owner-derived contribution registry。
- `system_contribution_registry.cpp` 与 `../../systems/system_contribution_registry.h`
  准入 component/system descriptor、kernel-owned pre-update entry 与默认 stage-order
  registration seam。
- `simulation_kernel_command_api.cpp`
  legacy movement/action command、command link、digital pilot/tasking setters/getters、message command。
- [simulation_kernel_relations.cpp](simulation_kernel_relations.cpp)
  按实际层级关系和实体序号校验只读 ChildOf 子树索引，不序列化索引。
  在同一世界内校验舰船站位关系，按保留的源舰集合提交更新。
- `simulation_kernel_command_surface.*`
  非 owning 的窄命令/读取 surface，供 batch/facade-facing 代码使用，避免新的调用点直接依赖完整 `SimulationKernel` public API。
- `simulation_kernel_observation_api.cpp`
  unit/agent observation、detections、health/fuel/messages 和 observation diagnostics。
- `simulation_kernel_visual_api.cpp`
  ARB visual scene collection 和 visual tensor rendering API。
- `simulation_kernel_weapon_api.cpp`
  missile launch API 和发射时 missile/sensor 调优。
- `exact_stage_inventory.cpp`
  exact-stage inventory、contract inventory 和 manual trace frame 辅助逻辑。
- `simulation_kernel.cpp`
  constructor/destructor、model injection、reset/step、unit spawn、database/environment configuration。

`SimulationKernel` 为了兼容 Python 绑定和现有测试仍保留较宽 public API。新的 C++ 调用点如果只需要 command/tasking 写入或读取，应优先使用窄命令 surface。

## 地形设置写入权

`WorldBatchRuntime::bind_terrain_resource_writer` 为当前 World 的整个有效高程场保留写入权。
读取凭据只是前置条件，不授予权限。副本共享同一份写入权，最后一份释放时解除保留。
输入被拒绝后仍可重试，`commit_terrain_resource` 成功后消耗写入权。World、提供方或布局
失效后不能复用。普通地形模式、夹具和坐标系设置遵守保留权。获准的破坏性设置只在
被替换的 World 上、配置锁内退役地形和风场写入权。

显式原生地形恢复属于状态替换，不是普通设置写入。成功替换会发布新来源并使目标 World 的
旧地形写入权失效。拒绝恢复或无资源的空操作保留原来源和写入权。其他 World 的保留权不变。

## 原生场景及资源迁移

`NativeWorldStateCodec::capture_scenario_transfer` 在内核操作锁内将设置与选定的 Eastern
地形配对。独立设置不接受已加载的资源，独立场景配对和仅地形路径不接受叠加层。
原生分支和检查点入口仍使用独立设置路径，不会通过丢弃已加载的地形来生成子实例。

## 依赖方向

本层可以依赖 `systems/`、`models/`、`components/`、`content/` 和 `core/interfaces`。它不依赖 `runtime/facade` 或 `interfaces/python`。

Executable graph 与实际 topology identity 直接消费中立的
`echelon_forge/kernel/hash.h` 字节散列叶子。Payload 选择与编码仍由 engine 所有；此依赖
不授予直接使用 kernel lifecycle 或结构 JSON 的职责。
