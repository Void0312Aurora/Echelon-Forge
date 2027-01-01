# `src/runtime/facade` 边界

`runtime/facade` 是维护中的 C++ 应用层 API。它面向训练环境、Python 绑定和后续前端主线，提供 typed request/result，而不是暴露底层 world owner 的全部细节。

facade 应以 multi-domain/common-first 口径描述平台，而不是 air-only。
它可以暴露 common setup、air execution、naval tasking/engagement evidence
以及 ground-aware typed setup evidence 的维护中 request/result。它不应暗示
ground movement、sensing、fires、damage 或 full ground runtime 已可用。

## 允许

- `RuntimeFacade`。
- facade request/result/capability 类型。
- 批量 reset、setup、step、command、tasking 和 observation 操作。
- 承载 common、air、naval evidence contract 的 tasking packet 与 engagement-event export。
- 面向早期 ground-aware admission 的 typed platform setup/capability evidence。
- 专用 diagnostics-trace query/export 操作。
- 对 `WorldBatchRuntime` 的受控包装。
- public header 只暴露 facade / contracts 类型；底层 `WorldBatchRuntime` owner 应留在 implementation 中。

## 禁止

- 实现 ECS system 或物理模型。
- 内联 Python 绑定逻辑。
- 把 `WorldBatchRuntime` 的所有低层 API 无选择复制为 facade API。
- 新增未设计 request/result 的主线入口。
- 在 `*_types.h` 或 facade public header 中直接 include `core/engine/*`。
- 通过 facade 命名或 capability flag 宣称仍 held 的 ground-domain runtime 行为。

## 执行阶段选择与保真度

`maintained_stage_node_manifests()` 仅在批次健康且有已认证的实际 World 证据时返回
本后端所选阶段的副本（默认 3 个，参考物理 9 个），否则返回空集合。副本可用于核对
契约，不证明阶段执行，也不授予权限。`run_window` 在输入注入前从后端的不可变清单
选择 P7、P9 和 P10，要求与固定 v1 契约一致且每个分片只有唯一发布者。默认清单是
兼容性约束，不为缺失的后端提供阶段。六个参考物理阶段仍由原生流水线调度，不会在
门面再次执行。精确保真度准入也检查同一 P10 发布者。

## 观测发布

`publish_observation_packet(ObservationBatchRequest)` 仅支持已认证默认 CPU 的单个 World。
选择不重复、存活且有运动状态的实体，至少请求一种输出（智能体观测或仪表）。P10 发布者在
读取前后核对同一原生快照预期，返回不可变的 `RuntimeObservationPublication`。完整快照检查
比比较步号开销大。参考物理支持分支但不支持该操作。`export_observation_packet` 仍返回独立样本。

每次发布成功只增加发布序号，不推进仿真时间。更换 World、实体顺序或输出选项会产生新绑定。
`observation_publication_is_current` 核对最新回执的所有者、绑定和原生状态。准备失败保留上一张
回执，但不会使已变化或故障的来源重新有效。移动门面保留所有权，重置其他 World 不使当前来源
失效。调用方须串行操作；回执不是租约或检查点。

Python 返回独立的包副本。实验层可为 `RuntimeFacadeAgentObservationProvider` 指定
`publication_request_factory`，在数值投影前检查有效性，不回退到独立样本。

## 单位定义

设置前可用 `admit_unit_catalog(UnitCatalogRequest)` 为 CPU 批次选择完整的
[单位目录](../../../docs/systems/content/unit_catalog_admission.md)。调用方应检查
`result.admitted()`。拒绝时原有定义表保持不变，其他后端返回 `UnsupportedBackend`。
原生预期与分支保留该目录，不迁移旧式可变定义表。

`resolve_default_loadout_station(world_index, platform, store)` 从运行中的工厂读取
配置，返回匹配该挂载物的最小挂点编号，支持一个挂点配置多个挂载物。名称或挂载物
不存在时明确报错。返回值不代表实时余量或释放权限。

## 原生观测样本

实体缺失或已销毁时，空的智能体观测仍使用当前 World 时间，不将时钟退回零。
原生分支按请求顺序把有效逻辑引用解析至本地实体，同时返回对应的智能体观测和仪表状态。
无效的分支请求仍整体失败，不返回部分结果。

## 生产共享边界

生产扩展经 `RuntimeFacade` 及其现有的 owned `RuntimeFacadeNativeBranch`
接口消费私有 `ef_facade_backend` 镜像。[共享导出声明](<runtime_facade_export.h>)
覆盖这些类型的 out-of-line 方法与 `RuntimeNativeSnapshotFacts::well_formed`；
它是同次构建边界，不是安装式 SDK 或跨版本 ABI。snapshot/branch 实现和
broadphase provider 注册仍由 backend 持有。生产绑定在编译期省略 raw engine
注册并保留共享 DTO 的注册顺序；diagnostics 保留显式 raw-engine 绑定路径。

安装后的 Windows wheel 将 backend DLL 放在 `ef_py` 旁；ELF wheel 将 backend
放在 `lib/`，通过扩展的 `$ORIGIN/lib` RPATH 解析。在源码树外直接
`import ef_py` 应正常工作，无需 bootstrap 调用、build-directory 环境变量或
调用者添加 DLL 搜索路径。

## Native public owner identity (P4)

既有实际原生 CPU facade 与 native branch 发布 v1 public value 形状；Python
只读属性返回值副本。`runtime_incarnation_ref()` 表示实际已发布 facade；
`runtime_world_ref(index)` 及 `runtime_world_ref_is_current(expected)`
捕获/核验实际选定的存活 world。原生 branch 为本地 slot 0，拥有独立的 published
incarnation，并提供对应的 world 操作。一条维护中的 native host 实现路径内，
host/boot identity 稳定且共用一个单调、不重用的 lifecycle generation 分配源。
static native 和 production shared backend 是两条分离的维护 embedding route；
同一地址空间混合不同 image、process fork 继承、跨进程 identity service 不在此支持
范围。host ID 不取自 plan、digest、地址或 seed，不构成认证。

world generation 是已有 W2 readout 与 W5 snapshot expectation 共用的**同一实际
kernel 生命周期 token**中的数值。reset、destructive restore、销毁及缩减后重建
会使旧值失效；未 reset/移除的 sibling 维持自己的 generation。move 保持原 owner，
新 branch/checkpoint 即使内容相同也有不同 incarnation。失败的 batch、已停止
owner、作用域不匹配均拒绝。身份有效不等于 snapshot freshness 或 transfer
准入。

本阶段 public entity ref 仅支持实际 W2 已准入普通房间。`runtime_entity_ref(readout)`
必须由原 owner 核验当前发布；entity_id 为完整、携带 generation 的 Flecs allocation
handle，正的 entity_generation 为既有 world 生命周期内已 stamp 的 native stable spawn
serial。W2 readout 内部同时保存此实际 serial，区别重复使用的本地 handle。
裸 `WorldEntityRef` 仍只是兼容的本地选择。`runtime_entity_ref_is_current(expected)`
核验实际存活已准入房间、完整 world 和 spawn serial；身份未变化不表示温度发布值仍
当前，消费者仍须验证 W2 readout。不据此授权通用实体查找、私有 provider、状态
迁移、模型执行或写操作。

**P4 有效性范围。** 本次准入仅涵盖上述实际 owner 的进程内、caller-serialized
发放与当前性查询；返回值而不是通过公开 ref 访问通用存储。facade 检查实际
存活 backend、完整 world generation 和真实已准入 source/退休状态；kernel 的
world generation 和 room publication 查询在内部取得既有 composition operation lock。
消费者在操作边界通过实际 owner 核验适用发布，包括既有选定 Agency 消费者的同步
source 核验。identity 当前性检查不等于 snapshot freshness 检查。裸 ref、分离产物
或成功比较均不保持 authority 或存储存活、不解引用 world，也不授权后续操作。

这是 P4 的有界 operation-scoped validity 契约，不是 public active lease、并发读取
保证或联合事务。原生 raw world access 仍遵守已有 `WorldLease` / `ConstWorldLease`
纪律；若需要 retained/concurrent reference access runtime truth，实际 owner
须在准入前核验适用的 active lease。本次不准入该类 public DTO access（即使有
分离证明）；在当前 owner 操作中返回值无需调用方持有 world lease，不得据此在
缺少 lease 时授权 raw access。v1 value 不作为 raw memory wire/storage 格式；
唯一分离产物投影仍是被动 maintainer adapter。

在既有单 world facade 的 step 边界支持一个实际已准入普通房间的 Episode。
`runtime_episode_ref(readout)` 核验并选定真实当前房间，发行既有公开 episode 值，
不推进 world。episode ID/generation 源自实际 reset/world 生命周期，而非 seed、
摘要或调用方构造。重复选定同一房间保持 identity；同一 world epoch 内更换房间、
跨越未支持的 batch 大小后缩回均拒绝重新选定。reset/recreation 后可重新选定。
这不是另一套 controller 或通用 experiment/session adapter。

选定后，仅既有 `step_batch()` 执行边界推进操作。在 advance 之前退休上一
completion；若选定 source 符合资格，则保留不重用的正数 episode-local **内部
attempt sequence**。此序号不是 publication index；预留序号并不发行公开
request，也不必然实现 completion。只有实际 Native advance 成功且同一房间实际
发布下一份当前 readout 后，才一并准入 public request 与其唯一权威 terminal-result
identity；核验完整 owner、spawn serial、发布序号递增 1 及 W2 当前性。request
sequence 来自该内部 attempt，而非由结果发布反推。

`runtime_request_ref(readout)` 和 `runtime_result_ref(readout)` 仅针对精确匹配的
最新完成发布；初始、未选定、过期、跨 owner 或未完成发布均拒绝。
`runtime_episode_ref_is_current`、`runtime_request_ref_is_current` 和
`runtime_result_ref_is_current` 依真实选定 owner 及当前发布验证；failed-closed owner
均拒绝。原 Native exception 仍为失败的权威结果。失败或其它未符合资格的内部
attempt 不产生已准入 public request/result；获取 provenance 失败也不得将已成功的
既有 step 转为失败。Python 只读值包含全部嵌套 identity。既有未选定 step/readout
行为不变。

每个已公开准入 request 仅有一个权威 terminal-result identity 的原义务保持不变。
本次实际选定 owner 仅支持已完成成功的公开 receipt，不准入 pending request 或通用
失败 terminal-result owner。若其他 owner 在完成前准入 request，则仍须基于原
义务解决失败 terminal ownership 及当前性/退休问题，不得沿用此次成功 completion
资格作为证明。任意 Episode、host-control command、失败/异步/流式/历史结果、通用
执行准入仍不受支持。公开 shape 不证明当前性、权限、
发布、迁移或 release ABI。

## Native snapshot owner 的当前性及恢复闭合

`native_snapshot_expectation(world_index)` 发放与真实 Native owner incarnation
绑定的进程内只读预期；branch 使用 `snapshot_expectation()`。该对象不是持久
快照，不持有 world，不可通过 detached facts 构造。C++ 和 Python 的
`validate_native_snapshot_expectation(world_index, expected)`，以及 branch
的 `validate_snapshot_expectation(expected)`，复用现有 guarded fork 的实际
owner 与 codec 检查。不创建子世界，结果为 `Current`、`RetiredExpectation`、
`WrongOwner`、`StaleState`、`SourceRejected` 或 `InvalidRequest`。
Current 仅表示该次检查时当前，不赋予持续 lease、转移权或其他 owner
权限。Python 的 `facts` 返回独立副本，不提供预期对象的公开构造和持久化。

默认 CPU 分支和嵌套检查点都使用[原生迁移](../../core/engine/README.zh.md#有界事件历史)。
预期同时绑定时钟、场景、选定地形与目录、有界事件、组合和实际调度。即使步号及独立
facts 不变，记录器变化也可使预期失效。接收端重新导出一致后方可发布；按逻辑行键重绑
实体，不用全局名称查找，不同父级下的同名子实体互不混淆。

支持内置定义或已准入的保留目录、Eastern Plain 栅格及已选伴随层。旧式可变定义、未提交
的执行状态和不支持的组件分布仍拒绝迁移。不会转移旧的
写入权、所有者代次或可变文件路径。Python 的 `take_branch()` 只能取出一次独立子分支。

`MechanismReferenceV1` 的分支沿用源 World 的实际执行配置，即使 World 为空也不会退回
默认配置。对于房间、加热房间和线性阻力模型，[引擎](../../core/engine/README.zh.md#reference-physics-发布状态的延续)
重新核对绑定，恢复已提交的反馈和时钟。空动作列表可以推进分支；对参考实体发出的
驾驶指令在执行前被拒绝，不消耗剩余步数。分支不继承读数的有效性或授权。未提交或故障
窗口、参考配置与选定单位目录的组合及任意模型图不受支持。

## 默认 CPU 批量检查点

`capture_world_batch(expected, refs)` 按 World 下标顺序接收每个 World 的当前预期；
引用列表非空，须由不重复的有效 `(world_index, entity_id)` 组成，允许跨 World 交错。
检查点保留所有 World 及独立步号，包括未选中实体的 World。仅支持已认证的默认 CPU
批次、全部域及语义阶段策略。

`RuntimeFacade.restore_world_batch(checkpoint)` 新建门面，按原顺序返回本地引用。
多次恢复不共享可变状态。`same_state_as` 比较完整历史、执行计划、目录身份和有序选择，
不比较本地句柄，也不证明当前所有权。该值仅适用于同构建同进程，不是持久文件格式。
调用方须与分支操作一样串行调用。

仅有一个 World 时可用 `capture_single_world(expected, entity_ids)` 和
`RuntimeFacade.restore_single_world(checkpoint)`。二者复用批量操作，恢复返回新门面和
有序本地 ID。与实时预期不同，已保存的检查点可在源端重置或销毁后继续恢复。

## Owner-scoped State source readout

Ordinary-room temperature 与 effective terrain elevation readout 共用内部
`StateSourceReference` fact：semantic kind/label、logical revision、representation
label/revision 和 weak actual-owner scope。这不是新的 public identity family 或持久
representation codec。Binding 发行无构造器的只读副本，只有对应 live facade 方法
核验 currentness；detached fact 匹配不授予 state access，也不证明当前有效。

独立 `read_wind_field(world_index, altitude_m)` 返回 Air 实际消费的 analytic wind-to vector
owner-issued reading，不是已准入 Policy observation。`bind_wind_field_writer(id, expected)`
只授可信 native whole-wind setup，`commit_wind_field(parameters, writer)` 显式返回 admitted、
stale-source 或 invalid-parameters；terrain authority 独立。未支持 backend 显式失败，不伪造
receipt。单位、normalization、currentness/reset/restore/continuation 见
[owner 合同](../../models/environment/README.zh.md#独立-analytic-wind-field)。

`read_terrain_elevation(world_index, x_m, y_m)` 在 native composition operation lock
内读取既有 scalar effective elevation；nonfinite coordinate、缺失或未实现的 provider、
failed/stopped owner 和 unfinished native pipeline 均失败。Reset、destructive restore、
recreation 和 shrink/regrow 退休 enclosing World scope。独立 World/native owner 可使用
同一 local semantic label 而不共享 instance。Historical value 仍可读取。保留原有
off-raster analytic fallback，不声明 measured paired sample、datum、coverage、coherent
surface 或 move permission。

`read_terrain_elevation_region(world_index, bounds)` 用 `TerrainCellBounds` 的半开列、行范围
读取已准入的实测格点极值。解析回退、越界或后端未支持均无区域结果。`refine_terrain_elevation_region`
只接纳同一当前来源的严格子集。`terrain_elevation_region_is_current` 复核 World、提供者、
修订、几何及极值；精确存储置换后可用 `correspond_terrain_elevation_region` 获取新凭据。
重新发布相同数据、重置或跨 World 均不对应。极值既不能代替单点写入前提，也不是重建或决策权限。

`set_terrain_raster_layout` 只选择已准入 metric raster 的精确 storage permutation，
不是新 source 或 numerical resolution。Environment owner 准备全部 array 后发布，
仅推进 representation revision，不改变 logical elevation；回到旧 layout 不复活旧
readout。Unsupported backend 或 analytic-only source 返回 false。Rich Environment
query、raster-backed native transfer 未因此准入。适用 caller-serialized operation
scope，而非 retained lease 或 transactional read/write API。

### Native ChildOf 根 partition（仅 C++）

`read_child_of_partition(WorldEntityRef)` 选择实际 top-level、有 stable serial 的
SimObject，返回不可变 sorted child/parent index 和 `StateKind::Relation` source。
选择不授予权限，不是 generic pair reader、hierarchy editor 或 portable identity。
`parent_of(id)` 区分不存在的 member 与 root 的 zero parent。

每次 read/currentness 都在 composition operation lock 下检查实际 native storage，
验证后才复用 cache；既有 compatibility writer 没有 facade notification 合同。
membership/parent/serial 变化退休已观察 index，独立 root/World 和纯 component 变化
不影响该 index。Revision 是 observed index publication，不是 causal mutation journal；
未被观察的相同值 remove/re-add ABA 不作检测。检查发现 selected partition 无效时淘汰
cache，不发布 replacement。持有的 index 仍是可读历史，reset/destructive restore/
销毁/recreation 退休实际 World scope。Cache 不进入 native ChildOf transfer bytes。

Missing/non-root/unstamped selection、selected invalid serial、in-flight pipeline
与 failed batch 走既有 owner fence。当前仅 C++，未新增 Python constructor/raw-world
surface。操作仍 caller-serialized；generic permissions、conflicting writes/commit、
multi-parent Relation 与 recursive World operator 仍开放。

### 精确 metric-resource setup

`admit_terrain_resource(request, expected)` 准入精确既有的 `eastern_plain.metric_terrain@1`，
不是通用 raster importer。`TerrainResourceRequest` 明确选择 descriptor `ContentPin`、frame、
datum、metre、固定 coverage 和仅作为 locator 的 resource root。Environment owner 独立验证
完整 frozen file closure，在 private candidate 中解码后一次发布。

CPU owner 在同一个 operation lock 下验证 `expected` elevation readout 并执行读取/发布。
另一 owner/World、reset/retired scope、旧 logical 或 representation revision 返回
`SourceNotCurrent`；错误 selection/bytes 保留原 state/revision/mutation flag。成功同值 replacement
仍退休旧 logical readout，layout conversion 只改变 representation。其他 backend 保留显式
unsupported 结果。仅显式的 `field_overlay_pin` 可选择固定 Eastern 元数据层；缺省只装载栅格，
不从目录推断。提供方在同一未发布候选上核对并解码两者，成功才发布。不开放 Ground 能力，
完整历史迁移与装载分开。

`apply_world_layout` 只重建目标 World，`apply_world_setup` 和 `apply_world_setup_batch`
重建整批。即使省略地形模式，重建仍选择解析地形，并在生成实体前以初始程序化地表
替换原栅格、伴随层与区域索引。单纯 `reset_batch` 开始新回合，保留资源选择。预检拒绝
不改变原选择；进入执行后的故障仍会隔离批次，不承诺写入后的回滚。

## 生成 detail 布局

`detail/` 下生成的 facade X-macro 列表分为 `batch`、`runtime` 与 `window`。
新增列表必须进入对应 facade 目录，并同步维护
`tools/maintenance/dto_schema/schemas/<domain>/` 下的声明源；schema 领域名与
输出领域名不要求完全相同。不得再向 `detail/` 根层直接添加 `.inc` 文件。

## 逃逸口退休

`RuntimeFacade` 不再公开 raw `WorldBatchRuntime` 逃逸口。维护前端必须使用 facade-level request/result API；低层 diagnostics 或能力验证如果确实需要 raw runtime，应在 diagnostics/test scope 直接实例化 `WorldBatchRuntime`，而不是从 facade 向下钻。

主线前端不得缓存 raw `WorldBatchRuntime`、不得从 adapter 重新暴露 compatibility runtime，也不得根据 raw runtime 是否可用分叉。新增长期能力时，应补充设计过的 facade request/result，并在 Python 层绑定 facade 方法。

新增长期 API 时，应优先补充 facade request/result，并在 Python 层绑定 facade，而不是直接暴露新的底层 runtime 方法。

## Diagnostics Surface

`DiagnosticsTrace` 本身就是维护中的 facade surface。它可以与 engagement
export 共享 kernel evidence，但 facade 必须提供独立的 diagnostics query path，
不能要求使用者为了读取 trace 只能 piggyback 到
`export_engagement_event_packet()`。

engagement export 也是 N4 pre-fire/contact 与受限 engagement-evidence DTO 的维护中
facade 路径，例如 track packet、launch request/event、effects、damage 和
diagnostics trace。保持它们作为导出的 evidence surface；不要把 engagement
ownership 搬到 facade。

## Split Threshold

`RuntimeFacade` 的治理计数规则如下：

- 只统计维护中的 public request/result 方法。
- 不统计 constructor 和简单 accessor。
- 当维护中的方法数接近约 40 个时，应先围绕 Session、Setup、Execution、
  Observation、Diagnostics、Engagement 与 Capability groups 规划拆分，再继续扩张主线 surface。
