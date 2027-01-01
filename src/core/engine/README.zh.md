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

## 选择单位目录

`WorldBatchRuntime::admit_unit_catalog` 先准备所有工厂，再统一提交。每个 World 都必须
处于活动状态、尚未修改且没有 `SimObject`，包括经租约添加的行。扩容先使用保留的
[单位目录](../../../docs/systems/content/unit_catalog_admission.md)准备新 World，再加入批次。
重置不会重读文件或改回内置定义。

原生 World 历史绑定源工厂实际持有的不可变目录。新工厂先准备该目录，场景通过后提交，
再解码实体引用。未绑定目录的场景设置仍只支持内置定义；旧式可变定义不能随历史迁移。

## 原生场景及资源迁移

`NativeWorldStateCodec::capture_scenario_transfer` 在内核操作锁内将设置与选定的 Eastern
地形配对。独立设置不接受已加载的资源，独立场景配对和仅地形路径不接受叠加层。
原生分支使用 `WorldHistory` 迁移选定的地形及可选的 Eastern Plain 伴随层。

## 分支复制中的本地实体身份

`NativeWorldStateCodec::capture_world` 一次给出规范载荷、回合种子和编码 SimObject
行时已核验的一一对应索引。只有载荷用于恢复。源和私有接收端分别解析含当前代次的
本地 ID。逻辑键未必是 Flecs 路径：
嵌套的唯一子实体可保留短名，不同父实体下的同名挂点则按需限定父级。索引仅在此次
捕获操作中有效，不是持久实体标识或写权限。

[World 编解码器](native_world_state_codec.cpp)在捕获和替换接收端之前检查同一套回合序号约束。
每个 `KeyEntity` 必须携带 `StableEntitySerial`；迁移集合中的每个序号必须
唯一且位于 `[1, next_serial)`。允许实体退役留下空号；不要求为未带键的惰性行增加身份。
本地句柄、逻辑行键和回合序号不能互相替代。[站位关系](simulation_kernel_relations.cpp)用稳定的
源集合标识逻辑选择，但写入前要解析并保留接收端的本地句柄。

迁移范围是直接持有 `SimObject` 的全部记录，不能只按普通 Flecs 查询返回的记录计算。
捕获在临时拆除层级边之前对比普通查询数量和完整标签计数。如果 `SimObject` 被禁用
或标记为 prefab，就以 `native_state_transfer.hidden_sim_object` 拒绝捕获。导出表还必须
覆盖全部可见记录。恢复在替换接收端之前按解析后的 ID 拒绝这两种隐藏标签。系统、
元数据等不持有 `SimObject` 的本地记录不会因为带有这些标签而加入迁移。此检查不定义
休眠实体或 prefab 生命周期。

`NativeWorldStateCodec::capture_execution` 在操作边界核对实际 CPU 流水线。调度拓扑必须
与内核安装时一致，不能采信后续裸访问的修改；活动集合变化不等于拓扑变化。检查复用
现有组件注册表，单例服务必须指向当前所有者，有数据的值列必须属于 `SimObject` 表。
核验不会序列化服务指针，也不为其他执行配置开放快照。
固定步进要求 World 时间倍率为 1，系统不得使用外部或自身的 tick 源、计时器或分频器。
仅比较拓扑摘要不能证明这些条件成立。

`capture_transfer` 和 `restore_transfer` 在默认 CPU 配置下支持内置定义或已选择的目录，将上述检查与
World、随机流、时钟、场景及事件历史一起处理。接收方必须是尚未发布的新内核，且组合、
执行图、域、阶段策略与实际调度匹配。安装失败时丢弃该接收方。门面在捕获预期和创建分支时使用该路径，
不承诺原地导入失败时回滚。

## 有界事件历史

[原生迁移](native_engagement_history.cpp)按写入顺序复制记录器的 14 个类型化列表、下一个
编号、待关联项和时间与帧号两个回退标记。改用排序后的导出会改变淘汰和反向查找顺序。
身份计算与引用重绑都沿用现有 DTO 字段清单，包含嵌套值。存活引用按同一次 World 捕获的
逻辑行键转成槽位。与组件引用一样，范围内已退役的本地句柄只在副本中清零。外部 World
槽位、集合外的存活行或无法解析的编号都会使捕获失败。

安装前，接收端必须没有 `SimObject` 行，且记录器未被使用。允许通过租约查看 World，
但不能覆盖经租约创建的实体。一次捕获绑定 World、随机流、时钟、回合种子、步号、执行选择、
目录、场景设置、地形伴随数据及不可变事件历史。即使事件列表内容相同，也不能换用另一次捕获的历史。
恢复时按接收端的行解析槽位，新记录器独立持有列表。完整重导出一致后才能发布。
这个同构建值不是持久日志，不扩充独立 ECS 载荷，也不授予权限。见[编解码测试](../../tests/test_native_world_state_codec.cpp)。

## Reference Physics 发布状态的延续

`native_reference_physics_transfer.cpp` 是原生 World codec 在 `MechanismReferenceV1`
下使用的内部扩展，空世界也区分 profile。`reference_physics.publication.v1` 仅用于
同一构建。模型 owner 在两端重新准入图、绑定和参数原始字节；已选择的编译房间产物
只对应独立固定且逐字节相同的内建包，不重开资源路径。捕获还核对实际运行系数和完整实体集合。

热模型保留开尔文温度、发布序号和上次时间间隔；运动模型保留发布序号，复用经核对
与发布状态相同的 ENU 位置和速度。接收端在替换 World 前校验，重建空工作区，同时
恢复最近发布时间、Flecs 累计帧数和下一步步长；配套时钟必须一致。重置清零时间，
保留累计帧数。未发布窗口、故障、不完整实体、竞争写入者和异构 profile 均在准入时
报错。任意组件图、手工重放时钟写入和跨构建导入仍各有独立边界。

## 依赖方向

本层可以依赖 `systems/`、`models/`、`components/`、`content/` 和 `core/interfaces`。它不依赖 `runtime/facade` 或 `interfaces/python`。

Executable graph 与实际 topology identity 直接消费中立的
`echelon_forge/kernel/hash.h` 字节散列叶子。Payload 选择与编码仍由 engine 所有；此依赖
不授予直接使用 kernel lifecycle 或结构 JSON 的职责。
