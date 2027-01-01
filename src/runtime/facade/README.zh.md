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

## Owner 签发的 observation publication

独立 `read_wind_field(world_index, altitude_m)` 返回 Air 实际消费的 analytic wind-to vector
owner-issued reading，不是已准入 Policy observation。`bind_wind_field_writer(id, expected)`
只授可信 native whole-wind setup，`commit_wind_field(parameters, writer)` 显式返回 admitted、
stale-source 或 invalid-parameters；terrain authority 独立。未支持 backend 显式失败，不伪造
receipt。单位、normalization、currentness/reset/restore/continuation 见
[owner 合同](../../models/environment/README.zh.md#独立-analytic-wind-field)。

Pristine CPU setup 可经 `admit_unit_catalog(UnitCatalogRequest)` 和既有 backend
content operation 选择独立 pin 的 native manifest。参见[目录合同](../../../docs/systems/content/unit_catalog_admission.md)：
exact member、typed reference closure、全 World prepare 后 publication、保留资源供
grow 使用、legacy loading 与有界进程内 selected-catalog branch。它不是通用资源服务或权限授予。

`resolve_default_loadout_station(world_index, platform, store)` 读取指定 World 的
实际 factory definition，返回携带 exact store 的最小 authored station，支持有序
multi-store list。它与 spawn 共用 normalized definition，适用于 retained selected
catalog 和 legacy loading，不 reopen JSON locator。空名、未知名、缺失 store、无效
World、failed/stopped owner 和未支持 backend 均显式失败。这是 caller-serialized
只读查询，结果为 detached configuration，不是 live inventory、weapon availability、
currentness 或 action authority；实际发射仍经过普通 execution/release gate。

`maintained_stage_node_manifests()` 仅在批次健康且有已认证的实际 World 证据时返回
本后端所选阶段的副本（默认 3 个，参考物理 9 个），否则返回空集合。副本可用于核对
契约，不证明阶段执行，也不授予权限。`run_window` 在输入注入前从后端的不可变清单
选择 P7、P9 和 P10，要求与固定 v1 契约一致且每个分片只有唯一发布者。默认清单是
兼容性约束，不为缺失的后端提供阶段。六个参考物理阶段仍由原生流水线调度，不会在
门面再次执行。显式观察发布和精确保真度准入也检查同一 P10 发布者。

`publish_observation_packet(ObservationBatchRequest)` 选择既有
`observation_export.v1` final export owner，而非 physics writer。它返回不可变的
`RuntimeObservationPublication`：ordered-ref/output-selection configuration digest、
独立签发的 binding generation、单调 publication index、实际 native source step 和
simulation timestamp 分别保留。Implementation 为
`runtime.facade.observation_export.v1`；实际 source/execution authority 仍为原生准入
composition，名称或 digest 不授予 read、decision 或 commit 权限。

该显式路径只支持一个 World、唯一且存活的 kinematic entity，以及至少一种选定输出。
读取前后复用完整 native snapshot expectation/validation owner，包含 exact settings、
clock/RNG 和已准入 resource closure。该路径承担完整 codec 成本，不宣称 fast path 或
性能提升。Reference physics、legacy mutable catalog、未支持 raster/overlay、unreflected
component 等现有未支持 population 继续失败。原 detached
`export_observation_packet` 行为保持原样，不获得 publication/freshness 语义。

全部可能失败的准备发生在唯一 publication update 之前。准备失败不发布新值并保留旧
owner slot；source 本身若已变化或失败，旧 receipt 依然过时。该操作不修改 native
state，因此没有 native rollback 或 partial/unknown native commit 的声明。同一
timestamp 的重复发布增加 publication，而非物理时间。只有选定 binding 的最新成功
publication 为 current；configuration/World 改变后生成新 binding，即便随后重新
选择旧配置也不复活旧 binding。Native mutation/step、reset/restore、failure/shutdown
在 `observation_publication_is_current` 由实际 owner 独立复核。另一 World 的 reset
不使当前 source 退役；移动 facade 保留 owner，销毁 facade 不因 receipt 被持有而
延长 native state lifetime。

操作仅为 in-process、caller-serialized，不是 concurrent lease 或 durable snapshot。
Python 获得 detached deep-value packet copy，编辑它不修改不可变 publication 或
native truth。Packet provenance 分别标明 binding/publication 与 native source step。
该 owner-specific adoption 不选定通用 Dynamics executor，不改变 frozen stage
manifest/graph，不赋予 diagnostics truth authority；damage contribution/final
publisher、State permission 和 Agency closure 仍待后续实现。
既有 Experiment `RuntimeFacadeAgentObservationProvider` 可通过显式
`publication_request_factory` 选择该路径，在 numeric projection 前检查实际
publication，失败不回退 detached export。原默认 reader 与 branch reader 保留各自契约。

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

现有 clone/checkpoint 不再仅依赖逐项 restore 的成功返回。未发布的 child
必须通过原有 codec 重新导出相同的 canonical logical world、RNG、clock
及 scenario-settings payload，并具有相同的实际 executable graph、domain
mask、phase policy。scope-local incarnation、generation 和 Flecs id
独立，未承诺转移任意 provider 状态或 manifest metadata。任何不一致均
拒绝该 child，而不是发布非完整的 owner。即使是空世界，child 也按源的实际内建
profile 创建。对 `MechanismReferenceV1` 的普通房间、加热房间和线性阻力，
[引擎](../../core/engine/README.zh.md) 重新准入各绑定并恢复已提交反馈与时钟历史。
空动作列表可推进分支；以 reference 实体为目标的飞行员指令在预检时失败，不消耗
步数或增加写入者。读数、授权和旧 expectation 不随实体复制。未发布窗口、故障、
reference 与独立 unit catalog 的组合、任意图和不可重现的设置仍不受支持。
Python 还公开同一现有 guarded fork，返回原生结果的只读 status/diagnostic，
通过一次性的 `take_branch()` 获取独立 child；拒绝或已取出的结果没有 child。
该 fork 接口本身不引入历史恢复或调度能力。重新导出有额外验证开销，不构成新的
性能资格声明。

Native branch `read_observation_packet(refs)` 经同一 logical-handle remap 按请求顺序
返回 agent observation 和 instrument state，沿用既有 instrument read/default contract，
不是新增 sensor 或权限面。默认 profile 可使用显式保留的选定 catalog；旧式可变定义
加载仍在 snapshot admission 失败。

多代分支和检查点使用[引擎](../../core/engine/README.zh.md)复核的两侧 World 捕获索引
逐代映射原始调用句柄，不按本地短名或根路径猜测。不同父级的同名 `ChildOf`、嵌套
的唯一子实体和既有组件引用沿用相同逻辑键。源分区读数或写权限不会转成子分支能力。

来源检查包括[完整 SimObject 集合](../../core/engine/README.zh.md#分支复制中的本地实体身份)。
即使每条可见记录与旧观测一致，只要存在查询隐藏的 `SimObject`，就不能捕获。
受保护的当前性检查与分支操作返回 `SourceRejected`，不会确认旧预期有效，也不会发布
只含可见子集的分支。

迁移准入核对选定 World 实际安装的调度和自身发布的服务引用，不仅检查声明注册图。
未结束的精确跟踪帧或延迟命令缓冲区会拒绝捕获，不替调用者提交。受保护的分支操作
返回 `SourceRejected`，既有即时分支入口返回空指针。见[状态所有权与剩余限制](../../../docs/architecture/reference/world_state_ownership.zh.md)。

## 整批原生检查点

`capture_world_batch(expected, refs)` 捕获已认证默认 CPU 批次的全部 World。按索引提供
每个 World 各自的当前 expectation。受控实体引用必须非空且按 `(world_index, entity_id)`
互异，允许交错，也可以不选择某个 World 的实体；选择只决定返回的实体映射，不裁剪历史。
捕获按固定顺序持有各 World 的快照锁并逐个复核。宿主仍须串行访问，不允许并发推进。

`RuntimeFacade.restore_world_batch(checkpoint)` 在私有批次逐一重建并核对逻辑状态、时钟、
随机流、事件、设置、资源与执行选择。全部完成后才交付新门面及原顺序的接收端引用。
后续扩容继续使用已准入的共享目录；各 World 的可变状态不共享。`world_count` 表示
检查点中的 World 数量，`same_state_as` 同时比较全部历史与逐槽选择。单 World 接口仍拒绝
多 World 输入，不会暗中取第一个。此能力不包括通用多后端恢复、重置配方或训练器状态。

## 单 World facade 检查点

`capture_single_world(expected, entity_ids)` 要求唯一 World 的原生 expectation 当前有效，
实体选择有序、非空、互异且可转移。支持已认证的默认 CPU 组合、全域和语义因果阶段，
使用内建定义或已准入且保留的单位目录。旧式可变定义加载不参与转移。源端退役后仍可在
进程内重复使用不透明的 `RuntimeNativeWorldCheckpoint`。它不是持久存档或持续访问权。

即使步号不变，写入新事件也可能使原有 expectation 失效。分离事实中的 `event_cursor`
仍跟随步号。受保护的分支和单 World 检查点另行保留[记录器历史](../../core/engine/native_engagement_history.cpp)，
`same_state_as` 能区分同一步内的不同历史。导出接收端数据包时须用接收端自己的编号，
不能沿用已退役源端的编号。

`RuntimeFacade.restore_single_world(checkpoint)` 创建新 facade，按请求顺序一并返回接收端
本地实体编号。区别于只推进动作的 branch，新 facade 也接纳普通批处理命令。共用原生
codec 按已准入的执行图恢复并再次导出逻辑 World、RNG、时钟、场景设置及受支持资源。
`same_state_as` 比较上述历史、步数、执行计划、目录身份及有序逻辑选择，不比较当前所有权
或时效性。旧引用、写入者、授权和 Python 所有者均不随选择转移。宿主串行访问并在使用前
绑定新的本地所有者。

## Owner-scoped State source readout

Ordinary-room temperature 与 effective terrain elevation readout 共用内部
`StateSourceReference` fact：semantic kind/label、logical revision、representation
label/revision 和 weak actual-owner scope。这不是新的 public identity family 或持久
representation codec。Binding 发行无构造器的只读副本，只有对应 live facade 方法
核验 currentness；detached fact 匹配不授予 state access，也不证明当前有效。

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
readout。Unsupported backend 或 analytic-only source 返回 false。该 readout 不授予 rich
Environment query 或 transfer authority。独立 native snapshot/branch owner 支持精确
selected Eastern terrain/settings pair，先私下准备 receiver 再独立重新导出核对。已加载且固定
摘要的 Eastern 元数据层仅随完整历史迁移。它会使先前的快照预期和观察发布失效，但不使
原本有效的高程读数失效。其他叠加层和栅格仍显式失败。适用 caller-serialized operation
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
