# ADR：类型化机制端口与递归组合

语言：
- 英文规范页：[typed_mechanism_ports_adr.md](typed_mechanism_ports_adr.md)
- 中文配套页：`typed_mechanism_ports_adr.zh.md`

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/typed_mechanism_ports_adr.md`
Owner: `architecture/mechanism-contracts`
Last verified: `2026-12-07`（有界 RFC #458 证据更新）

**状态：** 通用资格验证设计仍待评审；不扩大生产启用。RFC #458 的有界原生 reference
例外独立于 qualification projection 实现，`2026-12-07` `p3d` 直接 native/binding 验证及
已记录正式成本证据完成有界 P3-P6 工程交付。aggregate 验证**并非全绿**；继承的跨 owner
guard 债务及原始 partial summary 见
[实现记录](../work/issues/rfc458_native_reference_implementation.zh.md)。更广生产 owner
签字与本 ADR 的 proposed 生命周期分别处理。

## 决策

采用独立的机制图描述层，并将其编译到现有 composition 与 stage 契约。不新增第二套运行时
执行引擎，也不引入无类型的 `execute(anything)` ABI。机制适配器声明带版本的输入/输出端口、
单位、坐标系、时钟语义、可见性、所需能力、状态所有权和效果义务。

编译器必须在 provider 或 world 发布前完成图验证，生成仅用于资格验证的规范化图产物，再通过
现有 composition requested/resolved 产物和 native execution graph 接纳。native runtime 仍是
唯一执行权威。

## 约束

连接必须检查 schema 版本、单位、坐标系、新鲜度和可见性；owner 提供 schema vocabulary 时，未知
schema 必须在发布前拒绝。vocabulary 是不可变且带版本的资格产物；每个 schema 条目都标明 owner
引用，vocabulary 摘要会参与图身份；需要转换或估计时必须显式插入节点，
不得凭空制造信息。禁止同一窗口内的瞬时环；延迟反馈必须声明正的边延迟，并将源节点作为状态所有者，且其状态窗口必须覆盖该边。组合
节点导出类型化公共端口及状态/效果契约后，才能作为父图中的节点重新验证。

首个证明应放在资格验证路径，包含兼容连接、单位/坐标系或 schema 冲突、禁止环、子机制故障和
递归组合；不得改变 `builtin.default_compatibility` 或 facade/Runtime producer 的既有行为。

最小语义表为：端口边检查物理单位和坐标系；每秒值由有状态 owner 模型积分，每 tick 值必须显式
标记；采样/新鲜度属于端口契约；状态写入只在 owner 的 publication/commit barrier 后可见；延迟
反馈必须声明正的边延迟和源节点状态 owner。这些检查不证明数值标定或 timestep 不变性。

Numerical cadence 与 retained state 独立：`per_second` sampler 或 algebraic transform
可声明 `stateful=False`，cadence 不再强制虚构 persistent-state 声明。Delayed feedback
仍要求 stateful source 及足够的显式 source-owned delay window；未引入自动积分或新 scheduler。
已有序列化 graph 不重新编码，native reference v1 graph 保持历史 `stateful=True` workspace
标注和精确 pin，以其 `clock_policy.state_scope` / `persistent_state_shards` 区分 scratch 与
publisher 的 future-affecting state。新 authored stateless variant 的身份不同，不继承旧 v1
pin 的 native admission。一般 lifecycle/State-owner mapping 仍是独立任务。

## 方案比较与实现检查点

方案比较以英文规范页的 Option comparison 为准。

原型已补齐递归输入闭包、能力与时钟继承、信息层、多生产者和 freshness 校验。资格适配器现在消费
owner 提供的 `StageNodeManifest` 快照，要求节点一一绑定，并在检查显式 native system
映射顺序前拒绝 adapter/diagnostic-only stage。native `WorldBatchRuntime` 还以只读副本
暴露维护中的 manifest registry 供资格诊断使用，不会安装或修改 scheduler node。不可变参数、backend 引用与 clock policy
参与图和组合身份。严格 stage admission 还要求 owner 契约字段并拒绝重复 state-shard writer；
默认资格模式仍兼容较小的证据 fixture。另有独立的静态 projection 为每个 authored node
记录 owner contract 快照，并绑定图、manifest registry 和 edge 的稳定摘要；它直接接受
native snapshot 的对象形状，若存在 realized-system 名称也只作为补充的顺序证据。该
projection 明确标记为不可执行，并拒绝无效、重复、adapter-only 和 diagnostics-only 绑定。
多个 owner vocabulary 现在可以合并为带版本的 qualification registry；只有 owner 相同的重复
schema 才会合并，owner 冲突会 fail closed。该 registry 只是显式 owner 证据的组合 seam，
不表示全仓库 canonical packet vocabulary 已经完整，也不提供可执行 dispatcher。

## 所有权与保留审计（#292）

Runtime admitted catalog lock 负责 descriptor 的准入、`owner_id`、category authority、capability、
实现及版本、来源与信任决定；其 lock 身份、版本、canonical bytes 与摘要仍由现有 native
composition 契约负责。它不定义 Air 试点的细粒度端口 schema、单位、坐标系或采样语义。
`StageNodeManifest` 负责 stage 的 packet 名称、状态分片及发布策略；packet 名称也不能代替类型化
端口兼容性。完整逐字段对应关系以[英文规范页的审计表](typed_mechanism_ports_adr.md#ownership-and-retention-audit-292)为准。

| 类型与字段 | 所有权与保留决定 |
| --- | --- |
| `MechanismSchemaVocabulary.vocabulary_id`、`version`、`entries`（`schema`、`owner_ref`） | owner 提供的编译输入；保留独立命名空间、版本和 schema 所有权。`schema_names` 与 `identity_digest` 为派生视图；`owner_ref` 不表示 Runtime 已准入或信任该实现。 |
| `MechanismSchemaVocabularyRegistry.registry_id`、`version`、`vocabularies` | 编译器输入视图，**不是单独持久化的产物或 catalog lock**。`vocabulary_id` 是 `registry_id` 的接口别名。 |
| Registry 的 `entries`、`schema_names`、`identity_digest` | 从排序后的 owner vocabulary 派生，移除单独存储的 merged entries。相同 owner 的重复 schema 合并，冲突在构造时拒绝；序列化内容和摘要保持兼容。 |
| `NativeStageContractProjection.node_id`、`authored_node` | 保留 authored 节点绑定及端口、时钟、状态、实现、capability、backend、clock policy 证据；parameters 由图摘要绑定。 |
| `NativeStageContractProjection.owner_contract` | 保留与源对象分离且冻结的 native 快照，禁止由 Python authored ports 推导 native manifest。 |
| `stage_node_id`、`owner_module`、`identity_digest` | 从冻结的 owner contract 与现有绑定 payload 派生，移除独立存储；保留原有序列化别名及摘要字节。 |
| `StageManifestQualificationProjection.graph_identity_digest`、`manifest_registry_digest` | 分别保留 authored 图身份与按图节点顺序绑定的 manifest 快照摘要。后者不是完整 runtime registry 或 Runtime catalog lock 的摘要。 |
| `node_contracts`、`edge_bindings`、`identity_digest`、`qualification_only`、`executable` | 保留 owner 绑定、含延迟窗口及状态 owner 的边、组合资格身份与显式不可执行标记。它们不授予 scheduler 准入权。 |

owner 快照保留 `node_id`、`semantic_stage`、`owner_module`、`input_packets`、`output_packets`、
`read_state_shards`、`write_state_shards`、`read_snapshot_policy`、`write_commit_policy`、
`clock_domain`、`latency_policy`、`sync_policy`、`allowed_same_window_edges`、`required_barriers`、
`event_families_emitted`、`diagnostic_trace_obligations`、`facade_visibility`、
`adapter_projection_allowed`；可选 legacy `native_system` 仅补充 realized order 证据。
验证与计算摘要使用同一份分离后的值。native validator 未经 Python binding 暴露，因此对外部 mapping
fixture 的字段形状、publish barrier、event 检查仍需保留；绑定闭包、节点身份、writer 冲突和顺序检查
属于 authored selection 的边界。端口 freshness、visibility 和数值时钟与 manifest 发布/读取、延迟、
facade 可见性各有语义，均不能相互代替。

native manifest 没有独立版本计数器，带版本的 `node_id` 和完整快照内容共同参与摘要。复用资格证据时可
提供 `expected_manifest_registry_digest`；快照不匹配会以 `mechanism.native_stage_manifest_stale`
拒绝，同一 node ID 下的策略变化也会触发。未指定预期摘要时仅验证传入快照，不声称它是当前 runtime
registry。回归测试固定既有 vocabulary、图、节点、manifest、projection 和 Air seeker composite 摘要；
native 集成测试把 Air launch-to-observation 图绑定到实际 `fire_control_launch.v1` 与
`observation_export.v1` 快照。三个 seeker helper 没有独立的 native scheduler manifest。
此次不变更 schema、实现、manifest 或 canonicalization 版本。

这仍是静态机制图契约试点。qualification/shadow 编译和生产接纳是分开的 gate；通过现有
manifest machinery 产出的 artifact 不会自动变成可执行机制。

受限 Air seeker 证明复用现有 native 视线转换、距离/世界坐标投影和有状态 CV 跟踪器，区分
窗口发布与每秒数值语义。固定测量时刻下，四种步长到达同一 4 秒终点，结果满足记录的容差。
测试路径在 tracker 更新后、外部 packet 发布前注入异常，并复用 #251 投影为未知状态；
该证据不证明回滚。当前 Air 资格路径在编译时强制六个 schema 的显式 vocabulary，这是针对三个
既有 native 实现的受限 owner 映射，且 vocabulary 摘要会绑定到图身份；它不是全仓库 packet vocabulary。snapshot 发布 seam 仅用于诊断，
不会把用户编写的图安装进 native 调度；跨域 schema 选择和 authored graph 接纳仍是独立 gate。

## 第二领域消费者评估（Second-Domain Consumer Evaluation）

本节保留历史资格检查点，不作为新 reference profile 的证据。

可执行评估位于 `python/mechanisms/ground_effects.py` 和
`tests/architecture/mechanisms/test_ground_effects_qualification.py`。本次选择 Ground
消费者的共享 native effects/damage → observation 边界。native fixture 生成
`Ground_Platoon_MVP`，在机体局部坐标 `(0.2, 0.1, 0.0)` 米处调用既有 effects 诊断接口，
验证 mission/survivability capability 下降，以及 target 和事件祖先一致的 native
`EffectsEvent`、`DamageReport`。执行的是 native 诊断调用；authored graph 仍是静态描述。

### 实测 owner 与字段映射

指定 `ef_py` 构建通过 `WorldBatchRuntime.maintained_stage_node_manifests()` 实际导出三个
维护中的 manifest：`fire_control_launch.v1`、`effects_damage.v1`、
`observation_export.v1`。Ground 图绑定后两个真实快照，共两个节点、一条 `DamageReport`
边、两个 external input，不从 Python ports 推导 native 契约。

| 消费者边界 | native owner 与实测契约 | typed authoring 选择 |
| --- | --- | --- |
| Ground effects 解析 | `effects_damage.v1`，owner 为 `src/core/engine/simulation_kernel_damage_debug_api.cpp`；输入 `EffectsEvent`、`MunitionLifecyclePacket`，输出含 `DamageReport`；读取 `engagement`、`physics`、`damage`，写入 `damage` | 外部 `event`（effect）、`munition`（truth）端口；`report` effect 输出。共享 native effects router 处理 Ground target。 |
| 损伤观察 | `observation_export.v1`，owner 为 `src/runtime/facade/runtime_facade.cpp`；输入含 `DamageReport`，输出含 `ObservationBatchPacket`；读取 `engagement`、`damage`、`observation`，写入 `observation` | `damage` effect 输入连接 `report`，`packet` 为 agent-observation 输出；其余 native packet 输入/输出不在本次受限 authored selection 内。 |
| 发布策略 | Effects 为 `committed`、`window_commit`、`event_driven_effects_resolution`，barrier 为 `window_commit`；observation 为 `committed`、`export_only`、`window_export`，barrier 为 `window_commit`、`export` | authored `window` 时钟表示发布；完整 native 策略、延迟、同步、事件族、trace 义务均原样保留在分离的 projection 中。 |
| 复合 packet 语义 | 字段单位、坐标系、target 身份、damage delta、事件祖先仍由 native packet owner 维护 | vocabulary 复用既有 native packet 名称；完整 packet 没有单一单位/坐标系。本评估不增加字段转换、新鲜度保证或数值标定。 |

Ground 的四个 vocabulary 条目保留共享 native owner 的 packet 名称与源引用，与 Air perception
既有六个条目合并为十 schema registry。测试共同编译两个领域，验证输入顺序改变时 registry/graph
身份确定、vocabulary revision 参与图身份，以及任一方向的跨域 owner 冲突均在编译前拒绝。
native projection 另行核对 owner module 与 port-to-packet 成员对应关系。测试固定 Ground
graph/registry/manifest/projection 摘要，并通过 `expected_manifest_registry_digest` 拒绝同一
node ID 下的 native policy 变化。既有 Air fixture、native elapsed-time/fault 证明、vocabulary
版本及 graph/composite 摘要保持不变；不提升既有 schema 或 canonicalization 版本。

### 发现的缺口与处置

native composition evidence 确认已安装 `GroundDamageStateUpdate`、`GroundInfantryMovement`，
维护源分别为 `src/systems/domains/ground/damage_system_ground.h`、
`src/systems/domains/ground/movement_system.h`。前者更新 `Health`、`PlatformDamageState`、
`GroundPlatformDamageState`；后者负责 `Transform`/`Velocity`，读取 `KeyEntity`、
`MissionCommand`、`GroundInfantryCapability` 并查询 environment。movement 不消费 damage
capability，不能仅凭注册顺序建立 damage → movement port edge。这两个独立 Ground stage 均无
`StageNodeManifest` 条目；检查过的 Naval motion、damage、logistics contribution 也无独立条目。
因此成功 projection 覆盖共享 effects/observation owner，不赋予这些独立 tick 资格。

选中的 Ground bootstrap 路径范围受限且未经标定；命中/report 不证明 Ground warhead
mechanism-load 已准入、mobility 下降或一般损伤真实性。projection 不证明完整 native packet
闭包、源 module 绑定的 realized Flecs 顺序、时钟执行、rollback 或 authored graph 的运行。
原始诊断 event/report 当前未填写 `producer_node_id`，由 facade packet export normalizer 补入
`effects_damage.v1`。Ground 诊断测试验证 native 类型、target 身份与事件祖先，不证明该诊断
report 已经通过 facade 交付，也不证明 authored edge 已端到端执行。

**处置：本次证据不足以支持扩大生产准入。** frontend 继续保留为静态 qualification/authoring
seam。第二领域评估证明了 vocabulary 组合与共享 native contract projection；扩大准入仍需独立
stage manifest、owner 评审的 runtime graph lowering，以及 scheduler、clock/barrier 和 failure
证据。Lifecycle 保持 `proposed`；projection 保持 `qualification_only=true`、`executable=false`。

延迟边必须声明正的延迟窗口，并将边的源节点声明为状态拥有者，且源节点的状态窗口必须覆盖该边；组合机制保留节点/边声明的最大延迟窗口。历史原型资格验证记录（`docs/architecture/work/issues/rfc_qualified_composition_implementation.md`，已于 PR `#355`–`#358` 归档至 Git 历史）可通过 `git log` 查阅。Lifecycle 仍为 proposed；此检查点不代表 owner 批准或生产准入。

## RFC #458：实体作用域机制契约与有界原生 lowering

本次在 #229 基础上复用现有机制图 authoring/qualification frontend 及
[Runtime Composition 基线](runtime_composition_baseline.zh.md)，实体绑定由
[平台蓝图 ADR](platform_blueprint_assembly_adr.zh.md) 承载。不将资格投影变为可执行准入。

区分不可变实现配置、实体属性、外部输入、可变状态和输出。环境采样属于 environment service
拥有的运行时输入，按需声明位置、仿真时间、单位/坐标系及 freshness 语义。完全相同的查询可共享
采样；不得静默合并采样契约不同的查询。

状态写入所有权按实际状态实例及作用域解析，而非仅按全局 shard 名称判断：独立实体实例可以有各自
的 writer；共享状态实例需要显式 owner 或聚合契约。组合边界保留类型化端口及内部状态/效果/时钟
义务。延迟反馈及发布屏障保持现有语义；advisory clock metadata 不是实际多频率执行的证明。

在构造阶段解析绑定，将已准入契约 lowering 到现有 StageNodeManifest/system contribution 及
原生状态 owner。不创建第二个机制图解释器、无类型机制 ABI 或平行 schema/identity registry。
共享结构计划不得抹除实际解析证据中的参数或状态实例身份。有界原生证明须使用通用非交战 fixture，
依据 owner 契约比较实际 topology、时间、状态发布及故障行为。每个 selection 在具备所需证据及
owner 准入之前，frontend 仍仅用于资格验证。

### 封闭 reference 包，不是通用 authored graph 执行

当前有界例外是 `cpu_exact.reference` 上显式选择的 `builtin.mechanism_reference.v1`
profile；`builtin.default_compatibility` 的 component/resolved-system/kernel-system
contribution 继续冻结为 94/37/3，reference 当前为 101/43/3。精确 generated closed plan
进入同一 owner admission、service builder、factory 和原生 Flecs system 权威。不将
`qualification_only=true, executable=false` 投影变为 dispatcher，不增加 graph interpreter、
scheduler、schema registry 或 implementation registry。

[reference 包准入 owner](../../../src/models/physics/reference_physics_admission.h) pin 完整
room、drag 和递归 heated-room graph SHA-256，覆盖 edge、port、schema、单位/坐标系、
freshness、state、clock 和 default。重生成或同名 implementation 都不单独授予原生执行权。
`ReferencePhysicsBody` 每个实体恰好一个完整 room/heated-room/drag binding。结构可以共享；
有效模型参数、workspace、published state 和 binding identity 仍为 entity-local。
heated-room 将精确 room child 与不可变 heater source 静态 lowering；parent 只允许覆盖
`heater_source.power_w`，child default 由 hash 绑定，只产生一次 terminal publication，
不是递归 runtime callback。

既有 [StageNodeManifest catalog](../../../src/runtime/contracts/stage_node_manifest_registry.h)
新增 owner-selected reference view，不是平行 registry。无参数/default maintained view
保留三个 entry；reference 追加六个，共九个。`WorldBatchRuntime` 保存已准入 profile，
因此 zero-world metadata 也使用 selected view，但不宣称 realized world。既有内部 Python
wrapper 的 closed-plan overload 用于 metadata inspection；机制业务执行仍走 maintained facade。

有界 [reference qualification projector](../../../python/mechanisms/reference_physics.py)
复用 `project_stage_manifest_qualification`：检查精确 closed graph、native DTO owner/packet
契约及显式传入的 native-system pipeline order。结果保持
`qualification_only=true, executable=false`，不是任意 graph adapter 或新 admission owner。
只有 `reference.publish.v1` 声明持久 thermal/motion/pose/velocity write；五个非 publisher
用 typed packet/read snapshot 描述 scratch，在 `reference_step_reset` 重置完整 workspace，
不虚构持久 scratch writer。heated-room qualification 在静态折叠 heater 后标识精确 pinned
room child，不虚构第七个原生 system 或已执行的 parent graph。`p3d` native/binding 检查已
join owner snapshot 和实际 active pipeline order；仅有 catalog/projection 源码仍不等于
realized-order 证据。

binding identity 对传入参数字节计算 hash。Python author 使用自身的 sorted、compact UTF-8
JSON encoder；native parse 检查 compact ordered-unique object 及允许的有限 model number，
**不证明**参数符合 Python encoder 完全相同的 lexical canonical form。`750`、`750.0` 和
`7.5e+02` 可 lowering 为相同数值，但保留不同 parameter/binding digest；boolean 不算 number。
这不改变现有 composition-v1 configuration 契约及其 integer-only canonicalization。

既有封闭室温准入还接受同一个 mechanism binding DTO 上**可选的分离 compiled-definition
artifact**。只有普通室温定义被选中：原生 owner 在 spawn preflight、签发既有 owner token
之前独立检查精确 key/version、kind、owner、media/format/profile、固定完整 graph pin 和不可变字节，
对传入字节沿用同一原生 graph-package verification。缺省 artifact 保留原生 embedded 路径；
显式传入的不兼容 artifact 会被拒绝而非忽略。既有 binding identity 已包含 graph digest，因此精确产物交接
传递证据但不改变该身份或原生执行。[维护 reader](../../../tools/maintenance/README.zh.md)
可向此 DTO 交接已验证的分离字节；receipt/source 验证仍属维护职责，不是 runtime 签名或通用外部
artifact 准入／分发格式。不新增其他定义、profile、执行方式或 snapshot/fork/replacement 支持。

[原生 system](../../../src/systems/physics/reference_physics_systems.cpp) 在 `PostUpdate`
后实现六个串行 phase node：sample environment、thermal flow、thermal integration、
motion force、motion integration、publish。`IEnvironmentModel::get_atmosphere_at` 每步
在本包采样 phase 按实体 local-ENU placement 重新查询 temperature/wind，不是全局 pre-update
snapshot 或缓存配置；epoch 为 `reference_package_step_start_after_post_update`。thermal
按秒 explicit Euler；drag 显式更新速度，再用新速度 semi-implicit 更新位置。两者均验证
有限正 `dt` 及有界 stability coefficient（`dt*conductance/capacity <= 1`、
`dt*drag/mass <= 1`）；不据此宣称标定、多频率或 timestep 不变性。

全部 reference candidate 验证完成后才执行任何 reference scalar/vector commit。publication
事务仅覆盖本包，不是 default world rollback。`FailureState` 在 Flecs callback 内捕获
child/query 故障；kernel 在 `progress` 后抛入既有 batch fault fence，reset 负责清理。
raw binding 不执行这些 stage。manual exact trace/direct execution/clock restore 和 native
snapshot/fork 尚未获得 reference 准入，保持 fail-closed；model/state 热替换也在准入之外。

`2026-12-07` 的 `p3d` 构建验证了不可变 code revision
`4401e4941f99b762629b4968d821cc20b9327d80`，source tree 为
`99d640f3b019408c2a79597aad40a44713459e3f`。RFC #458 直接 native/Python、实际顺序、
publication/time/fault、确定性及有界默认路径回归已通过，为有界 P3-P6 工程交付提供新构建实证：
thermal/drag 两个不同模型、独立参数/状态绑定、精确递归 heated-room child 及可观察的新鲜环境
输入。不额外增加同端口可互换第二 solver 门槛。正式 shared-process 与 fresh-process 的
construction/step/memory/throughput 运行均成功完成，strict cost-summary 检查已完成且零错误；
精确证据归入[证据账本](../work/issues/rfc458_native_reference_implementation.zh.md#验证与成本证据账本)。
这些同 build overhead 基线不表示算法 speedup 或任意性能阈值。

有界 P3-P6 工程交付已完成；aggregate 验证**并非全绿**。隔离的实现前 baseline 与冻结源码
运行在相关文件 byte-identical 的条件下复现相同 binding-quarantine 失败，确认为继承的跨
owner contract/guard 债务；未放宽 guard、allowlist 或预期数量。原始 `p3d` summary 还因
header selector 包含已不存在的旧输入而保持 partial，并非 native build 失败；补充 proof 和
精确处置留在账本。更广生产 owner 准入及 ADR 的
`proposed` 生命周期分别处理。default parity 依赖冻结 identity/注册、同 build 入口比较及
maintained 回归，不是旧二进制差分。未宣称跨平台 replay、第三方替换或广泛标定。冻结 code
revision 后的仅文档修改不构成重建 native artifact。此前 Air/Ground 实测、失败/中断的 HEI
尝试及失败 cost smoke 保留各自历史范围，不是新的 `p3d` 结果。工程状态来自记录的实证，
而非 issue closed。
