# World 状态所有权与迁移边界

[English](world_state_ownership.md) · [引擎](../../../src/core/engine/README.zh.md) · [门面](../../../src/runtime/facade/README.zh.md) · [资源族](uaa_resource_family_ledger.zh.md)

本页描述固定步长 CPU 路径，不是注册输入，也不定义新存档格式。**已执行**指对应所有者实际执行这项操作；**有条件**指仅支持所列选择；**拒绝**指有明确准入检查，不代表已支持迁移；**未闭合**表示能力未得到证明，不能据此断言所有调用方均已拒绝。

## 可执行的状态集合核验

[引擎注册行](../../../src/core/engine/system_contribution_registry_rows.inc)同时供原生注册器和现有随包结构投影使用。`all_domain_contribution_manifests()` 将每项默认组件分给一个注册域。注册域不授予写权限。`SimulationKernel::require_transfer_population` 在[注册器所在翻译单元](../../../src/core/engine/system_contribution_registry.cpp)复用同一组类型，不按字符串查找，不建第二张执行注册表。它检查实际有记录的 Flecs 表，包括系统不查询 `SimObject` 就会使用的组件。域子集可不安装未选择的项目；已注册且有值的列若位于错误范围，则不能当作缓存丢弃。

[原生清单测试](../../../src/tests/test_native_world_state_codec.cpp)遍历真实选定视图，逐项核对默认注册域、物理 ID 和反射元数据，再分别将**每一列**置于错误范围并验证诊断。用同一构建的可执行文件在仓库根目录运行 `ef_test --test-case="transfer execution*"` 和 `ef_composition_evidence_test --test-case="transfer execution*"`。[投影测试](../../../tests/architecture/composition/test_engine_registration_metadata.py)核对随包清单。有序列化器不等于已证明全部字段覆盖或数值有效性。

| 存储集合 | 状态所有者与范围 | 读写与延续 |
|---|---|---|
| 81 个默认普通值列 | 各域系统操作单个内核中 `SimObject` 的记录；引擎负责发布可迁移值。 | [反射](../../../src/core/engine/state_transfer_component_reflection.cpp)给出传输表示。队列、跟踪器、执行机构和恢复历史不是临时值。[队列测试](../../../src/tests/test_queue_reflection_offsets.cpp)覆盖继承字段、槽位与实际出队晋升。 |
| 4 个默认专用列 | `Missile`、`SystemHealth`、`ComponentDamageState`、`HitboxConfig` 属于实体记录。 | [原生编解码器](../../../src/core/engine/native_world_state_codec.cpp)校验具名载荷并重新映射局部引用。仅接受明确支持的历史结构及默认值，包括既有旧版迁移。未知空列拒绝。 |
| 1 个身份单例 | `StableIdentityState` 持有回合种子和下一个序号，实体序号保存在实体记录上。 | 捕获和恢复均要求带键实体有序号，现有序号必须非零、唯一且小于下一分配值。新接收端自行分配 Flecs ID；数值相等不证明归属。[身份测试](../../../src/tests/test_stable_entity_identity.cpp)。 |
| 8 个服务单例 | [提供方目录](../../../src/runtime/providers/default_simulation_provider_catalog.cpp)发布环境、效果、传感、声学、控制、制导、事件记录和释放服务引用。 | 每种类型恰有一份本地发布，必须匹配当前有效服务。地址不复制，缺失或误绑其他 World 时拒绝。指针匹配不能证明服务私有状态已迁移。 |
| 7 个参考模型扩展 | 热和运动分别有已准入模型、持久反馈及重新采样的工作区。`ReferenceFailureState` 属于单个 World。 | [参考模型迁移](../../../src/core/engine/native_reference_physics_transfer.cpp)核验绑定、时钟、实体集合和已提交投影。工作区重建，反馈保留。失败或未关闭的窗口拒绝。[原生准入](../../../src/tests/test_reference_physics_admission.cpp)。 |
| 3 个额外实体列 | 反射还预留 `HitboxConfigRef`、`AircraftVulnerabilityProfile`、`AircraftVulnerabilityProfileRef`，不增加清单注册行。 | 明确内联值或重新准入的精确目录引用，不复制源指针。[目录测试](../../../src/tests/test_unit_catalog_admission.cpp)。 |

94 个默认注册行、7 个扩展和 3 个额外列不是整个 World。`SimObject` 标记、层级关系、提供方内容和宿主状态另有规则。以下检查各自对应具体消费者；单独导出 ECS 不等于完整检查点。

## 组件表之外的职责

| 族与权威 | 提交、读取及依赖约束 | 结果与证据 |
|---|---|---|
| 实体层级与域关联 | 原生 World 持有 `ChildOf` 边，恢复先解析逻辑键再连接。海军站位按源序号的数值顺序标识选择，按本地源实体独占写入，修改使相交派生索引失效。 | **已执行**：重新解析本地 ID，重建索引，不传递写权限。**拒绝**：悬空父级、任意关系对、隐藏的 `SimObject`。[层级](../../../src/tests/test_child_of_partition.cpp)、[站位](../../../src/tests/test_ship_motion_publication.cpp)。 |
| 大气、区域与高程 | [环境所有者](../../../src/models/environment/README.md)持有解析参数、参考系、天气、区域及已准入地形。Air 读取风；运动与视线读取所有者投影。改变布局不等于改变地形值。 | **已执行**：设置与独立检查时效的场读数。**有条件**：精确 Eastern metric 栅格、配套设置与布局；仅完整 World 历史还保留单独加载且固定摘要的元数据叠加层。视线及区域索引重建。**拒绝**：仅凭已加载栅格的独立设置、单独迁移叠加层或迁移其他栅格集合。[接收端测试](../../../src/tests/test_environment_fixture_transactions.cpp)。[区域测试](../../../src/tests/test_terrain_elevation_regions.cpp)。 |
| CPU 调度与 Dynamics | `SimulationKernel` 确定域集合、阶段、已安装节点与流水线依赖。每段保留本域提交和失败规则；活动表随实体集合变化。 | **已执行**：独立于注册身份，按初始化完成时的选择校验[实际调度拓扑](../../../src/core/engine/simulation_kernel_systems.cpp)。**拒绝**：拓扑变化、延迟或只读流水线、未结束的精确跟踪帧。[调度测试](../../../src/tests/test_composition_evidence.cpp)。这不认证任意回调代码。 |
| 窗口发布与参考物理 | [窗口协调器](../../../src/runtime/facade/runtime_window_coordinator.h) 在注入前核对 P7、P9、P10 的唯一写入者。参考采样和中间计算仅写暂存；持久反馈归原生 publish 阶段。 | **有条件**：[图投影](../../../python/mechanisms/reference_physics.py) 以同一门面的所选阶段和逐 World 调度顺序核对已绑定的图。加热房间只投影折叠后的子图。**拒绝**：缺失、额外写入、错误延迟或屏障。资格不等于执行授权。[实例测试](../../../tests/runtime/bindings/test_reference_physics_facade_bindings.py)。 |
| 时钟、随机流与待办 | 内核时间和随机抽取状态使用专用编解码器。命令链、收件箱、跟踪及待执行运动、动作和任务保留在各自记录上。继续前核对精确不可变输入。 | **有条件**：同构建[私有子实例](../../../src/runtime/facade/runtime_facade_native_owner.cpp)，通过规范重导出复核。World 世代、句柄、临时工作区和授权不随迁移传递。[快照测试](../../../src/tests/test_native_snapshot_expectation.cpp)。 |
| 交互事件历史 | [事件存储](../../../src/core/engine/simulation_kernel_engagement_event_store.cpp)持有有界事件列表、下一个编号、待关联项和时钟回退边界；后续记录可能依赖先前记录。 | **有条件**：[同一构建的原生迁移](../../../src/core/engine/native_engagement_history.cpp)按记录顺序复制列表与游标，按逻辑键重绑存活引用并核对接收端重导出。门面的步号游标和排序后的数据包均不能替代检查点。[延续测试](../../../src/tests/test_native_snapshot_expectation.cpp)。 |
| World 资源与装载 | [World 编译器](../../../python/scenario/world_resources.py)选择类型化摘要和静态产品。Scenario 消费，原生 Environment 和 Content 独立准入。[Experiment](../../../python/experiment/resolved_input_lock.py)记录实际读取。 | **有条件**：历史产品读取和新版本显式选择。可复用已准入的不可变内容，不共享可变 World 状态。不自动重建、选择最新版本或从外部获取。[生命周期测试](../../../tests/scenario/test_world_resource_publication.py)。 |
| 策略、组织与消息 | [Air/Joint 协调器](../../../python/rl/runtime/air_joint_continuation.py)核对源与接收端边界。[Joint](../../../python/tasking_contracts/joint/continuation.py)管理排队消息、收件箱、节拍、选定私有状态和新回调。 | **有条件**：独立准入兼容选择并实际继续执行。**未闭合**：任意策略图、外部操作员、训练器或进程状态、通用回滚。[联合延续](../../../tests/runtime/tasking/test_air_joint_continuation.py)、[组织重放](../../../tests/runtime/simulation/test_joint_organization_replay.py)。 |
| 批次、分支与后端 | [WorldBatchRuntime](../../../src/core/engine/world_batch_runtime.cpp)管理各 World 寿命及批次失败。CPU 分支和[整批检查点](../../../src/runtime/facade/README.zh.md#整批原生检查点)支持的计划与动作不同。没有选定槽位的 World 也保留完整历史。 | **已执行**：受保护的源校验、私有重建和新归属。**拒绝**：接收端安装前发现计划、阶段、域或调度不匹配。输出相等不构成跨后端迁移或事务。[失败契约](../standards/world_batch_failure_contract.zh.md)。 |

## 原始决策对应关系

| 决策 | 检查位置与须区分的边界 |
|---|---|
| I1、I5 | 区分 World 定义、精确声明及摘要、选定资源与活动实例。复用[组合引用](../../../python/composition/references.py)，运行时有效性由所有者核验。 |
| I2、I3、I4 | [状态来源引用](../../../src/runtime/contracts/state_source_reference.h)限定实例、逻辑和表示修订。区域转换、演化、重置及创建子实例影响不同，不是跨所有域的可移植标识。 |
| O1、O2 | 注册域不是最终提交权。贡献者、最终写入及失败见[力发布](../../../src/tests/test_force_publication.cpp)和[传感发布](../../../src/tests/test_sensor_publication.cpp)。 |
| O3、O4、O5 | 站位写入者和场读数分离作用范围、访问与提交。表布局和分块不赋权。空间索引可重算，队列与控制器历史须保留。 |
| C1、C6 | 复用 #558 声明、[图](../../../native/kernel/include/echelon_forge/kernel/graph.h)、[生命周期](../../../native/kernel/include/echelon_forge/kernel/lifecycle.h)和提供方实例化。单位、几何、行为及能力仍由域所有者校验。 |
| C2、C4、C5 | [World 组合](../../../tests/scenario/test_world_prefab_assembly.py)校验递归构建顺序和显式冲突操作。共享依赖和合法站位关联不是展开环。 |
| C3、M1、M2 | 范围投影不能重建样本。布局等价和实际接收端行为需要证据。注册 ID 或模型接口相同不足以证明演化等价。 |
| L1、L2、L3 | 实际所有者核对世代、绑定与依赖寿命；失去依赖不自动任命接任者。[Agency 生命周期](../../../tests/runtime/tasking/test_joint_agency_lifecycle.py)区别于物理成员关系。 |
| L4、L5、L6 | 新选择不是热替换，不发布无效接收端。预检失败、部分执行与重置结果不同。保留有界记录不能找回已淘汰的事件，也不等于支持任意重放。 |
| L7、M3 | 积分时间、跟踪窗口、保持动作、决策和消息传递具有不同时间语义。[Joint 测试](../../../tests/runtime/tasking/test_joint_continuation.py)不意味着有新自适应积分器。 |
| M4、M5 | 保留唯一权威所有者。[保真度门禁](../../../tests/architecture/runtime_profiles/test_runtime_profile_contracts.py)要求适用范围和证据；未证明自适应切换或一般模型精度。 |
| M6、M7 | Experiment、资源构建、Dynamics、原生运行时、Kernel 与展示各负其责。观测权限和决策权独立于保真度。[视图检查](../../../tests/architecture/information_state/test_observation_view_exports.py)不授予权限。 |
