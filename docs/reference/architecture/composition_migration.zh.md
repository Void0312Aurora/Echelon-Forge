# 组合实现参考

语言：[英文主文档](composition_migration.md) | 简体中文配套

Document kind: `reference`
Lifecycle: `maintained`
Canonical: `docs/reference/architecture/composition_migration.md`
Owner: `architecture/composition`

## 用途与权威性

本页用于定位现行组合实现及其 owner 边界，不构成第二套规范或验收门禁。
[Runtime 组合基线](../../architecture/standards/runtime_composition_baseline.zh.md)及
[#558](https://github.com/Void0312Aurora/Echelon-Forge/issues/558) 中已接受的决定仍在各自范围内具有权威性；
当前源码与执行证据描述实际实现。发生不一致时按[权威性规则](../../README.zh.md#权威顺序)处理。

## 实现与验证 owner

| 职责 | 维护中的实现或入口 |
| --- | --- |
| 共享结构机制与身份 | [Python composition](../../../python/composition/README.md) 和 [Native kernel](../../../native/kernel/README.md) |
| Runtime 语义所有权、authoring 与 producer | [Runtime composition owner](../../../python/simulation/composition/README.zh.md)、[Runtime value contracts](../../../python/runtime_contracts/README.zh.md)、[producer](../../../python/simulation/composition/producer.py)与[产物图 CLI](../../../tools/maintenance/runtime_composition_artifacts.py) |
| 正常消费者所有权 | [Experiment](../../../python/experiment/)（包括其 [InputLock owner](../../../python/experiment/resolved_input_lock.py)）、[Scenario compiler](../../../python/scenario/compiler/)与[Scenario runtime](../../../python/scenario/runtime/) |
| 生产准入验证（测试而非准入权威 owner） | [生产 Authority 测试](../../../src/tests/test_runtime_authority_production.cpp)、[Authority 合同测试](../../../src/tests/test_runtime_authority_contract.cpp)与[独立 JS oracle](../../../tests/composition/authority_oracle.test.mjs) |
| 通用开发导航及验证 | [代码导航](code_navigation.zh.md)与[测试与 CI](../../guides/engineering/testing_and_ci.md) |

保留共享通用机制、owner 准入与独立验证在现行文档中的区分；复用不授予生产准入权。
维护中的 UAA 资源族／消费者及七个原始问题的 disposition 见
[资源族台账](../../architecture/reference/uaa_resource_family_ledger.zh.md)
（[English](../../architecture/reference/uaa_resource_family_ledger.md)）。
各具名持久化身份仍遵循分别定义的合同，不得静默重封存产物。保留真实的 owner 特有语义及独立准入
oracle，而非重复的通用实现。原生产 Cordis package 已退役，独立 JS oracle 仅用于测试。
变更必须遵循现有[迁移闭合政策](../../../CONTRIBUTING.md#architecture-conformance-ownership-reuse-first-and-migration-closure)，
同步受影响的消费者、导出、产物、打包、测试及现行文档。任何拟议范围调整由已接受的
[范围冻结决定](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7704666608)
及 owner 合同约束，而非由本页授权。

## 迁移裁决

**K0–K7 已接受；#558 已按完成关闭。**
[维护者最终裁决](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7909900645)
于 2026-12-21 在精确集成版本
[`2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94`](https://github.com/Void0312Aurora/Echelon-Forge/commit/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94)
接受了原始冻结的完整 Kernel 范围及明确限定的残余代价裁决。该版本指定的
[smoke](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781690434)、
[coverage](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781690427)
和 [CUDA 编译／链接](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50781773337)
任务分别通过 10/10、1/1、1/1。这些是该版本的历史凭据，不代表后续 CI 状态或 CUDA 运行时通过；
记录中的跳过项不计为通过。相较 pre-K3，实测热态空负载的 native 初始化／fork 代价和 C++ allocation-event
计数仍然不利；最终裁决只接受有界的实测结果，并非针对通用稳态性能的结论。
该裁决不代表普遍性能提升，也不批准新的领域能力、性能 SLA 或产品发布。
后续优化或能力建设需要独立的范围与审阅。

原实现 TODO、详尽的中间凭据及已被取代的检查点从现行参考中退役，不重写其历史：
[验收前英文快照](https://github.com/Void0312Aurora/Echelon-Forge/blob/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94/docs/reference/architecture/composition_migration.md)、
[中文快照](https://github.com/Void0312Aurora/Echelon-Forge/blob/2d8833c7c3dd9a5e8c144f9a02fc1398a017cd94/docs/reference/architecture/composition_migration.zh.md)
及[不可变 K7 证据](https://github.com/Void0312Aurora/Echelon-Forge/tree/31e9636f9e07e680842aa47f00544b58017eac23)
保留详尽记录与链接。最终裁决取代快照当时的开放状态，早期观测仍保留其原版本、结果及证据局限。

## World、Agency 与资源采用边界

本节是开放目标
[#545](https://github.com/Void0312Aurora/Echelon-Forge/issues/545)、
[#549](https://github.com/Void0312Aurora/Echelon-Forge/issues/549)、
[#564](https://github.com/Void0312Aurora/Echelon-Forge/issues/564) 的描述性 owner/迁移映射，
不是新门禁、公共 ABI 或验收决定。提议的
[共同](https://github.com/Void0312Aurora/Echelon-Forge/issues/545#issuecomment-7988994878)、
[World](https://github.com/Void0312Aurora/Echelon-Forge/issues/545#issuecomment-7989002012)、
[Agency](https://github.com/Void0312Aurora/Echelon-Forge/issues/549#issuecomment-7989002202)、
[资源](https://github.com/Void0312Aurora/Echelon-Forge/issues/564#issuecomment-7989048786)
整改 ID 只用于定位原始义务，不表示全部新 API 已选定或工作完成。W0–W5/A0–A4/U0–U4
原有凭据维持原范围；三个原始 issue 保持开放。#558 冻结裁决和 #636 独立 host/SDK 产品
ownership 不变。

### 状态、权限与 continuation owner

| 实际 family / owner | 身份、mutation 与 derived data | 支持的 continuation / 保留边界 |
| --- | --- | --- |
| Native Entity、ChildOf / [codec](../../../src/core/engine/native_world_state_codec.cpp)、[partition owner](../../../src/core/engine/simulation_kernel_relations.cpp)、[公共值](../../../include/echelon_forge/runtime_contracts/runtime_identity.h) | Native scoped generation 和实际 owner currentness；C++ facade 提供一个 top-level SimObject ChildOf subtree 的 immutable sorted read-only index。每次 read/currentness 重查 native membership、parent edge 与 stable serial 后才复用 cache。Detached local ID 不授予权限。 | 既有 guarded default World branch 含 component/ChildOf、clock/RNG/settings closure。该 partition 只是 observed derived index，不是 write grant、mutation journal、generic pair reader 或 transfer payload；multi-parent representation 与通用 permission 仍 open。 |
| Thermal/motion / [reference owner](../../../python/mechanisms/reference_physics.py)、[readout](../../../src/runtime/contracts/mechanisms/room_temperature_readout.h) | 单一 final publisher；sampler/algebra workspace 可丢弃。Ordinary-room readout 与独立 Environment Field owner 共用 scoped source/revision fact，Kelvin 重投影保留原 source。 | V1 graph 精确字节不变。Native reference transfer、空间 thermal Field、general refinement/reconstruction 和其他 State owner adoption 仍开放。 |
| Analytic/raster/zone/overlay Field / [interface](../../../src/core/interfaces/environment_model.h)、[implementation](../../../src/models/environment/default_environment_model.cpp)、[source 合同](../../../src/models/environment/README.zh.md#有效高程源与存储布局) | Effective elevation 绑定实际 provider source/World scope，logical publication 与 representation revision 分离。精确 metric-raster 存储置换保留值和 height/slope/ground-query consumer，使旧 representation receipt 失效并保留 feature overlay。Selected Eastern terrain 与 companion settings 已形成完整 native transfer pair，私下准备 receiver。 | Exact frozen population 准入不变；独立 loaded raster/overlay settings export 仍显式失败。仅完整 World 历史可迁移已加载且固定摘要的 Eastern 元数据层；其他栅格集合拒绝。Scalar fallback 不代表 datum/coverage/paired surface，rich optional query 仍 unavailable。未新增数值 resolution、AMR 或 general retile/partition。 |
| Generated Environment / [bundle 合同](../../systems/environment/world_resource_bundles.zh.md) | Exact input、producer-source evidence 和 dependency recipe 生成 immutable manifest/projection/derived product。Typed recursive Environment operator 有明确 conflict/property/unit 规则；可选 catalog/member passthrough product 形成实际 native-content handoff。Instance-only 改变不修改资源。 | Historical product 不依赖当前 source，rebuild 需 exact input/current producer。Catalog/prefab-only edit 复用 Environment product；显式接纳的 facade 经原 native Content 准入 retained catalog bytes，nonadmitting target 失败。通用跨域 recursion、mutable/cross-process catalog transfer 仍 open；下述独立既有 analytic wind Field 不是 generated resource。 |
| Policy/controller/scheduler / [binding](../../../python/tasking_contracts/policy.py)、[scheduler](../../../python/tasking_contracts/common/decision_runtime.py)、[Air continuation owner](../../../python/rl/runtime/air_continuation.py) | Descriptor/resource identity 与 current role binding/reset epoch 分离；observation/action owner 权威不变。Held output 是 scheduler state，不是新 decision 或 fresh grant。 | 精确 scripted Air owner 现捕获/恢复 phase、三个 private controller、effective timestep、scheduler clock/cadence/decision index 和 detached held PilotAction。Restore 独立验证双 static release pin、复核 held-output authorization 并发布 fresh binding epoch；不保留原 callback/grant/member ref。Built-in native-branch 组合 parity 是有界证据，不代表 external catalog transfer 或协调跨 owner publication。一般 Joint admitted Policy 与 whole Agency 仍开放；concrete scripted Joint/Agency-history closure 在下一行单独说明。Static spec 不是 checkpoint，fresh replacement 不是 succession。 |
| Joint message / [link 与 consumer](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md) | Directed transport topology/availability 与 command edge 分离；current callback 和可选 Agency owner 复核 destination scope。Queue/delivery/rejection 不等于 execution/report；显式 Air/source adapter 只在选定 native step 完成后生成历史 status，广义 outcome report 仍归领域 owner。 | Link-only history 独立。Concrete non-Policy-bound Joint continuation 闭合实际 Air controller/StationHold/director、scheduler、queue/RNG/availability、delivered inbox 和 receipt/rejection tail。可选 Agency history 保留组织/assignment epoch、eligibility/audit，不保留 active grant。Caller 独立选择 exact graph/current callback 和兼容独立 Agency receiver，消费时复核当前权限。Custom/admitted Policy 与 unsupported/shared mutable closure 失败。Native/resource 协调、通用 outcome report、role subscription/fusion 与跨 World persistence 仍 open。 |
| Selected inert record / [transfer owner](../../../python/simulation/neutral_record_transfer.md) | 实际 current native World 与独立准入 record/resource owner；known shared scheduler/binding/model owner 在 capture/retirement 前失败。 | Default World/text continuation 是实际支持切片，不代表一般 Policy/organization closure。Historical restore 不复活旧 member epoch。 |
| 已接受 Air navigation / [任务所有者](../../../python/simulation/joint/air_tasking.py)、[导航历史](../../../python/simulation/joint/air_task_replay.py) | 精确任务图、岗位与受控实体选择；兼容独立 Agency 接收端及当前准入。同 World 交接保留原生所有者；默认重放依赖宿主复现输入前缀，显式原生捕获则保留一个已准入 World 并按有序槽位重映射。 | 三条路径均保留任务、截止时间、命令顺序、决策节奏、保留动作、私有状态与步序，不恢复授权或旧报告周期。只有交接退役源端。原生恢复在准入前后核对设置和资源。显式挂接的[队列与收件箱](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md#接续导航队列与收件箱)随任务接续；外部写入权、自定义状态及继任者接受任务另行处理。 |

### 实际 State 权限、commit 与 cache 清单

以下清单描述已有 owner operation，不另建通用 permission service。Typed selection、
source fact、representation digest 或 detached readout 都不是 access grant；可信 native
setup/raw diagnostic 与 admitted Policy action scope 分开。

| 实际 State/scope | Read/decision 边界 | Contributor 与 final publication | Future-affecting 与 disposable value |
| --- | --- | --- | --- |
| 普通 room Entity temperature | Native owner 按 admitted room/serial/World/publication 发出 readout 并重查 currentness；Kelvin/Celsius 保留 source，不授 grant 或任意 scalar inverse。 | 已准入 graph/parameter 选择过程，唯一 room publisher 提交已验证 candidate；Policy admission 独立。 | Published temperature/settings 影响未来；sampler/algebra workspace 和 detached projection 可丢弃；reference transfer 未开放。 |
| Effective terrain Field | Environment 在选定 local XY 返回 metre height；readout 绑定 provider/World/logical/representation revision。Fallback 不证明 datum/coverage/paired surface 或 movement permission。 | 可信 setup 显式绑定排他 whole-Field writer，overlap 失败；原 decoder 完成 prepare 后由 Environment 发布。失败保留 binding，成功消费。 | Retained bytes/settings/overlay 影响 height/slope/ground；layout 是 representation，不是 owner。Sample 可丢弃；source/layout/reset 退休旧 receipt，sibling World 独立。 |
| [实测 elevation region](../../../src/models/environment/README.zh.md#实测-elevation-region-关系) | Provider 签发 half-open logical-cell coverage，保留 source/logical/representation revision、声明的 frame/datum、geometry 和精确 metre extrema。Strict refinement 支持重叠 parent；overlap 对称，不是 dependency cycle。 | Immutable range receipt 不授 movement/mutation；原 LOS 消费保守 proof，否则走原 first-blocker sampler。Kernel profile/fixture/frame 旧 setter 遵守 active terrain writer，frame 也遵守 wind reservation。 | Range/index 可丢弃、有损且 receiver-local；exact storage correspondence 签发新 current receipt，不复活旧值。新 source/frame/publication 拦下 correspondence；无 reconstruction、cross-World grant、AMR 或独立 cell/partition commit owner。 |
| Analytic wind Field / [实际 owner](../../../src/models/environment/README.zh.md#独立-analytic-wind-field) | Native readout 读取 Air 实际消费的同一 world-frame m/s vector，选择 finite metre altitude；独立 wind provider/World/publication facts 不授 Policy access，也不宣称 rich weather query。 | 显式可信 whole-wind writer 排除 overlap/旧 setter bypass，finite 参数先验证再 normalization；provider 唯一 scalar config 发布。非法参数保留 reservation，成功消费；wind/terrain writer 可共存。 | Speed/NAV-from direction/altitude shear 随原 native settings 持久化，sample 可丢弃；wind 更新保留 elevation/index，terrain/layout 保留 wind。Frame、changed settings、reset/restore/removal 退休相关 source；不是独立 spatial owner 或通用 weather validity 声明。 |
| Native ChildOf Relation/root | 每次检查真实 membership/parent/stable serial；foreign scope/malformed serial 失败。Immutable index 不授 hierarchy mutation。 | 既有 native factory/ChildOf lifecycle 写 hierarchy，无新 generic commit API。 | ChildOf 影响 cascade/lifetime/codec；sorted index 可重建，仅改变的 observed partition 退休；未观察 ABA 仍为 value-current，不伪造 mutation journal。 |
| Directed command-link transport Relation | Send 前检查显式 topology/availability，command graph 和 live Agency command/information right 独立。 | 可信 setup 保留精确 disjoint edge set，overlap/direct bypass 失败；host-range consumer 先准备 reading，唯一 serialized link owner 一次提交完整集合与 cancellation/receipt/count，非法输入不发布。 | RNG/clock/queue/availability/sequence/receipt/count 属 transport continuation；live writer reservation 不属 history，reset/restore/close 退休，receiver fresh bind。没有隐式 relay/capacity/propagation/fusion 或 derived route cache。 |
| Naval physical Entity population | 读取 prior publication 和 admitted config，不读 sibling 未发布 candidate。 | 全 bound ship 私有准备，全部验证后唯一 scalar barrier 发布；failure latch，reset 恢复。 | Physical/config/clock/wave phase 影响未来；每次 solver candidate 可丢弃，receiver content 独立选择。 |
| Policy/controller/scheduler | Observation/action owner 独立准入 exact role/interface/fields 并重查 live right；read/transport 不授 decision/write。 | Policy 产出 bounded action，由 domain/native 应用；held action 不是新 decision/grant/truth write。 | Model/controller/reset epoch/held output/cadence/index/time 影响未来；detached observation 不是通用 checkpoint。 |

Transport 是选定的既有**非树 Relation** adopter：directed many-to-many，合法 cycle
与多个 incoming edge 不要求 topological sort。Availability 是 finite nonnegative simulation
clock 上的 per-edge Boolean，不是距离单位、frame 或数值近似；host-range adapter 另以
显式 same-World metre position/inclusive ceiling 计算可达性，不把 topology 当 local sensing。
Outage 只取消该 edge pending，recovery 需 fresh send；同 due time 按 sequence，TTL 精确
到期优先，backward clock 失败，不自动推导 transitive route。维护中的
`test_non_tree_transport_relation_allows_cycles_and_multiple_sources_without_transitive_routes`
覆盖这些合法 cycle/multiple-source 与 unrelated-edge isolation。Build dependency 仍是
无环 producer graph；该 Relation 与未解释的 Environment relationship payload 均不进入 sorter。

[Scoped edge publisher](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md#显式-direct-edge-availability-publisher)
是真实非树 Relation write/commit adopter，与只读 ChildOf index 分开。覆盖 overlap/conflict、
disjoint edge isolation、exact batch publication、current owner/lifecycle 以及保留历史值但
不恢复 authority；host-range rehost/succession caller 显式 close 原 reservation。该切片无
derived route cache，不推导 generic read/decision ACL 或 native physical Relation mutation。

既有 native station owner 已独立实现 physical Relation exact-source writer、唯一 scalar
publication 和相交 derived-index invalidation；原 CSG transit 在初始命令交付后准入一次。
它按源序号的数值顺序标识选择，而非按本地 ID；检查端点序号、命令投影和 World 世代。
它与 transport/ChildOf 不同，不代替任意 ECS pair 或空间细化。

通用 permission matrix、独立 spatial write partition、更广 native physical Relation
refinement/correspondence、lossy reconstruction/error budget、cross-owner transaction
与更广数值 validity 仍是明确未完成的原始目标，不由 setup token 或 transport test 推导。
既有 transport owner 的 exact-edge writer 不替代这些原生 State/cache 目标；它只完成真实
host-range consumer 的 serialized non-tree availability write/commit 与 overlap 边界。

Environment owner 现有实际 terrain LOS consumer 使用
[递归 elevation query-partition index](../../../src/models/environment/README.zh.md#递归-elevation-查询分区)。
Parent/child coverage 与 source-cell exact min/max correspondence 显式定义；summary 证据不充分
就回到原 cell，不重建 coarse surface。Disposable cache 随 exact layout permutation 保留，
raster replacement 丢弃，独立 restored receiver 重建。这只闭合 selected derived-index
consumer，不代表通用 refinement/permission、跨 World correspondence、独立 spatial write
owner 或新 logical Field。

同一 owner 另有[实测 region 关系](../../../src/models/environment/README.zh.md#实测-elevation-region-关系)：
显式 cell coverage、geometry、frame/datum、source revision 和精确 extrema。支持递归 strict
refinement、重叠 parent 的共同 child；exact storage correspondence 签发 fresh current receipt，
旧 representation 仍 stale；不兼容 source/frame、新 publication、foreign provider 不对应。
它们是 LOS 实际消费的 typed read-only range relation，不是 generic Relation writer、
reconstruction 或独立 spatial ownership。Region/index 均可丢弃，在 receiver 自有 source 重建。
Provider trusted read 不等于 admitted Policy information/decision right。Kernel 旧 profile/
fixture/frame setter 遵守 live terrain setup writer，frame mutation 另检查 wind reservation。

### 资源 consumer、lifecycle 与迁移

[实际Air AeroState owner](../../../src/systems/domains/air/README.zh.md#气动状态发布与生命周期)
现完整matched population私下准备，全部atmosphere sample与source/current target验证通过后
才发布；AoA/sideslip history仍是future-affecting native State，candidate storage/callback
health不是transferable solver。Native retry/codec/direct/trace/reset复用原fail-stop边界，
不授grant，也不代表force contributor、其他Air stage、sensor/damage或whole World step atomicity。

原[推进owner](../../../src/systems/domains/air/README.zh.md#推进发布与生命周期)与
[gravity/thrust contributor](../../../src/systems/physics/README.md#gravitythrust-contribution-publication)
现各有完整matched population preparation/publication与native failure fence，保留原numerical
helper、control/mass participation、damage/fuel语义，无新State store/force merge policy/scheduler。
各边界独立于更早force clearing及随后aerodynamic/contact publication；spool/AB history仍在原
component/codec，contribution candidate只属本次invocation。

| Family / 实际 consumer | 当前裁决 | Availability/replacement 与未完成项 |
| --- | --- | --- |
| Scenario/prefab → Experiment/Training [input lock](../../../python/training/input_lock.py) | **正常路径已修正：** actual-read canonical identity 合并 alias、保留 occurrence role、拒绝矛盾 fact。编译时 semantic evidence 投影到 lock，diagnostic path 不产生 file fact；opt-in training factory 把已准入 compiled result 交给真实 WorldBatch owner，不重编译 mutable path。 | 保持历史 semantic-JSON/raw-other profile 和 existence-only OOB。Timestamp 是历史 metadata 而非 current content identity：普通或 same-mtime edit 都使旧 admission 失败；旧 object 保留 captured fact，recompile 选择新 current product。该有界 handoff 不是 filesystem lease 或 whole-run receipt。 |
| Environment/bundle → 普通 Scenario/native setup | **新增 strict selection：** 同一独立 pin 的 bundle 供不同 scenario 使用；typed role inventory、producer/phase/source/object edge 与 recipe selection 可验证。Recursive Environment operator、可选 exact catalog/member 及选定 `eastern_plain.metric_terrain@1` 闭包复用原 owner。Direct/file 共用 detached provenance，拒绝 caller conflict，仅 file admission 产生 actual-read fact。 | Historical product 不依赖当前 source，clean/incremental 一致失败，不替换版本/hot reload。Catalog/terrain 仅为原 native file admission 建 operation-scoped private locator，成功或失败均清理；native Content/Environment 独占解释与发布。Terrain 保留十文件闭包及 opaque binary/raw fact，reset 重新准入；nonadmitting target、frame/rotation 冲突在丢弃选择前失败。完整 native snapshot/fork/checkpoint 现将 settings 与 selected Eastern terrain 配对，独立核对私下恢复的 receiver；单独加载的固定 Eastern 元数据层仅随完整原生历史延续。独立资源设置和其他栅格集合仍拒绝。通用跨域 recursion、第二 metric Field 与其他完整 State transfer 组合仍 open。 |
| 执行中的 Air configuration resource | **默认迁移：** 独立 descriptor/body selection 经原 `from_checkpoint_resource` 和实际 loader。 | `legacy_body_only=True` 明确保留 body-pin；只有 supported caller/artifact 已裁决才退役。SB3 ZIP/sidecar、其他 trained model 与 executable trust 仍需独立选择；host input 不声明 scripted checkpoint provenance。 |
| Gym leader scripted executive | **保留 configured adapter：** 既有 registry 构造所选 Air model；explicit reset 重选 action dimension、timestep、transition altitude、runway length 与 agent/model identity。等值时复用/reset，变化时 fresh receiver 构造/reset 成功后替换并关闭旧 owner。 | 候选选择/reset 失败传播且不发布。修复 stale setup reuse，不代表完整 leader/native continuation、live hot reload、rights admission，亦不强制迁移到不兼容的 four-action release profile。 |
| Trained SB3 ZIP/launch sidecar → frozen execution、training test/resume/init/best-EMA | **保留字节采用：** 原 `load_sb3_policy` 一次读取并用相同不可变 ZIP/所需 sidecar 完成 inspection/loading，provider 与 training caller 委托该 owner。`SB3CheckpointSelection` 可独立固定每个 member 的 raw pin；按 launch config 返回前校验真实 loaded weight/optimizer/replay manifest。初始化只复制 policy weights，保留新 run optimizer/history；matching shape/dtype 冲突在 target mutation 前失败。Best-EMA save 生成必需 sidecar 且传播写失败。 | 可信未 pin 本地加载保留为兼容，不冒称 release identity；不增加 universal descriptor、executable trust 或 Policy/action grant。实际 trained caller 与 installed model consumer 分别取证；完整 training/RNG/native continuation 保持 owner-specific。Pair 写入非文件系统原子事务，independent pins/compatibility/manifests 检查一致性。 |
| Presentation registry → retained HTTP bytes → GLTFLoader → WebGL | **随附注册表已迁移：** 六个严格选择锚定仓库而非 CWD。快照标识排除显示路径与加载代次。[浏览器](../../../tests/viz/test_spectator_browser.py)核对摘要后解码同一份字节，暂停时也更新现有单位。[合同](../../../python/content/presentation_resource.md)区分独立选择与静态预检。 | 服务端选择失败保留旧快照；切换选择时卸下旧网格，客户端解码失败明确显示程序化标记。预览显式重载时重读可变路径。两项 UAV 描述符第 2 版按保留署名修正许可声明并更新摘要，GLB 字节保持原样；不授予仿真或发行权限。 |
| Research → semantic platform/catalog → native definition | **Selected native catalog adopter：** 普通 CPU facade/no-RL provider 选择 exact manifest/member，关闭 required typed reference 后准备全部 factory table 再发布。[合同](../../systems/content/unit_catalog_admission.md)。Research 与 native admission 继续分离。 | Strict v1 无 duplicate precedence、ambient fallback 或后续 legacy mutation；既有 airbase 是 shipped 实际 adopter。保留 legacy directory loading。广泛 RCS/catalog、Python loadout 迁移与 resource-backed branch、#236 全量切换仍开放，不自动 promotion 或授予 rights。 |
| Room mechanism product/runtime composition package/frozen terrain | **保留 specialized owner：** 既有 exact pin、source/product reader、native admission、package closure。 | 不迁移到 universal store/descriptor；room reader 仍核对 current source，frozen terrain 仍只选 exact population，five-scope package 不代表仓库整体 availability。 |
| Experiment artifact、learned/generated private value | **Owner-specific：** provenance/config/output role 分离；不是所有 output、cache 或 private state 都是 reusable resource。 | Persistent publication、dependency、compatibility、rights/retention 由实际 producer 明确；不自动 promotion/acquisition 或执行模型。 |

内部 selection/publication/rights 已触发 U4 evaluation，不能因缺少 external requester 视为
N/A。当前 consumer 保留 local/repository/installed-package 路径；有具体 offline 需求时，
per-owner immutable package 是候选方案；remote acquisition/cache/distribution 或 repo split
需另行选定，不新增 network provider。保持 K6 精确 repo-only exclusion 和
[release asset gate](../../specifications/engineering/release_and_dependency_policy.zh.md#第三方与资产门禁)：
integrity、provenance text、source availability 不代表 rights clearance 或 redistribution。
Missing resource 按实际 owner 失败，不全局静默 download/rebuild。

Retained-catalog 扩展补齐一个真实 resource-backed branch 缺口：native owner 将
Content-issued immutable snapshot 绑定到完整 expectation，经既有 catalog admission
准备 fresh factory，恢复受支持 native state，并在返回前重查全部 child export。
World bundle 与 Air/Joint caller 在源移除后消费该路径。Factory cache、World state、live
epoch 独立，仅共享 immutable resource；unbound scenario-settings wire codec 仍限 built-in。
下文仍 open 的 catalog transfer 指 legacy mutable table、durable/cross-process 或其他
未支持闭包，不指此 selected process-local 路径。见
[实际合同](../../systems/content/unit_catalog_admission.md#publication-and-lifetime)。

### 原始目标追踪与下一步 owner 决策

下表是**部分实现**，不是 objective-level completion：

当前 caller 对照：上述 native station owner 是实际 Relation scope/final publisher/cache
witness，不代表通用 permission/refinement 完成。Retained World prefab 现接纳既有 CSG
groups，经原 root/import merge 与 CSG compiler，保留 Environment product reuse 和原
source-existence/frame/collision 检查，并进入实际 native transit/station admission；没有
第二 topology interpreter。Same-native accepted Air task 已有独立 receiver/private-state
显式交接；独立的[导航检查点](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md#在新-world-上恢复已接受的导航任务)
可在岗位分配未变时恢复一个已准入的 World，不代表继任者自动继承任务。下表旧 open 项
须结合这些已完成的具体 consumer 阅读，不重复实现它们。

独立 analytic wind Field 已有自己的 source/currentness/exclusive trusted writer，与 terrain
及其 query partition 分开。[显式 Joint resource/model-state receiver](../../decisions/policy_observation_action_contract_adr.zh.md#显式-joint-resource-与-state-owner-continuation)
现复用原 descriptor/body verification 与 Registry admission，接纳非 built-in same-contract
director。History 保留 immutable model-owner value/exact pin；独立 receiver factory/state
adapter 重新准入、restore/recapture、current held-output authorization 后签发 fresh epoch，
真实 native/Air composition 透传该选择。下表旧 general Joint open 指未声明/未支持 state 与更广
组合，不再表示 built-in-only 限制；跨 World accepted-task、external human state 和完整
trainer/RNG closure 仍独立。

| Work package | 实际裁决 / 未完成 owner 工作 |
| --- | --- |
| W-A0 | 上述 owner/closure map；更完整 native State/domain per-scope inventory 仍开放。 |
| W-A1 / W-A2 | 实际 room Entity、Environment elevation Field 和 C++ ChildOf root-partition index 共用 scoped source/revision fact。普通 facade 准入 exact `eastern_plain.metric_terrain@1`，检查 owner currentness 并保留失败原子性；精确 layout 置换保留 logical value。内部 terrain setup 现显式选择排他的 whole-Field writer，阻断 stale/foreign/overlap，失败输入保留 authority，Environment owner 唯一 final publication 成功后消费 authority；这不是 Policy/read grant 或 cell owner。ChildOf index 重查 native membership/edge/serial，并隔离 root/World lifetime。通用 Relation permission、multi-parent/recursive refinement、semantic frame/coverage compatibility 与更广 derived-index adoption 仍开放。 |
| W-A3 | Cadence 不再推出 `stateful=True`，delayed feedback 仍需 retained source state，frozen v1 pin 不变。既有 observation export owner 现提供显式不可变 publication：exact ordered selection/config、独立 binding epoch、同时间 publication sequence、实际 native clock/step，以及既有 codec 的完整 native source freshness。旧 detached packet 行为不变。这是 non-reference export adopter，不等于 damage contribution/final state publication、一般 authority 或完整 Dynamics closure；后三者仍开放。 |
| W-A4 / W-A5 | 实际 Environment+prefab compiler、historical read、incremental reuse、Scenario/Experiment/native setup。Typed recursive Environment reference/include/compose/overlay/patch/derive 以保守 conflict/unit/provenance 规则复用原 producer；可选 exact native catalog/member 由原 Content/factory 准入。Ordinary recursive import 与 strict retained prefab CSG groups 共用原 merge/compiler，保留 source-existence/frame/collision 检查和 Environment reuse，进入实际 native transit/station admission。完整跨域 recursive operator 与更广 resource-backed State transfer 仍开放；catalog/CSG 都不是第二个 metric Field。 |
| W-A6 | 已实现精确 admitted Air private-model/scheduler/held-output 延续和具体 scripted Joint model/scheduler/transport/inbox 闭合。选定双机组合在返回子端前准备原生分支和双方决策及传输所有者。已接受导航支持同 World 交接、宿主重放、独立单 World 恢复与有序实体重映射；历史不恢复有效授权。一般 Joint admitted Policy、其他任务类型及旧式可变或跨进程资源转移仍开放。 |
| W-A7 | Elevation 精确存储置换与 room source projection 在独立 State owner 保持选定语义。广义 fidelity compatibility/validity 仍开放，不推导 numerical equivalence/reconstruction/AMR/multi-rate/camera→physical fidelity。 |
| AG-0 / AG-1 | Bounded Joint owner 分开 subject/incarnation、position、assignment、host、endpoint/source；rehost/retirement/succession 与 vacant history 保留单调 assignment epoch。Whole-organization cardinality/lifetime integration 和 native embodiment 仍 open。 |
| AG-2 / AG-3 | Independent topology、scoped command grant/current callback、owner inbox 和外部 injection preflight。显式 depth-bounded command delegation 继承 exact target/scope，重查 live parent chain、级联 revoke，history 不恢复 right。Information grant 在消费时重查 source/recipient/grantor、classification/scope/validity。Delivery/submission 共用 fractional due boundary，expiry 按 owner 保留。Competing Air source 替换仍有效 task 须显式 exact accepted-envelope selection 和 current incoming right；same-source ordering、cancel/deadline 保持独立。Fixed simple relay path 现复用唯一 transport queue/exact hop availability，保留 ultimate issuer 及 supported history，不含 fallback/per-hop packet model/权限推导。一般 issuer priority、Joint conflict adjudication、更广 delegation vocabulary 和 richer routing 仍 open。 |
| AG-4 / AG-5 | 预选 native Air/source 生成 immutable completed-step status，并包含该实体 native sensor contacts 快照，经 reverse transport/current access；显式 source/recipient assignment、role binding 与有序 field ceiling 接入既有 Policy owner-input，role 可选择 contact count，contact 列表不进入 Policy context。Callback 前后复核 current access，injected context 不含未选 payload。Rehost/retirement/reset/failed step 阻止新发布，历史值按 current right 消费。Requested command/phase 不声明 completion/success；更广 domain outcome/role projection/subscription/fusion 和 native embodiment movement 仍 open。 |
| AG-6 / AG-7 | 具体 Joint model/scheduler/queue/inbox 延续接纳独立兼容的 Agency 接收端；组织历史不恢复授权。已接受导航支持岗位分配未变时的交接和独立 World 恢复，要求当前准入和新报告周期。挂接的 CommandLink 按独立选择的拓扑恢复队列和未消费收件箱。可选 Air input-returned receipt 与精确请求重放在动作校验前保留已准入字段和调度证据；以当前权限和原生提交为准，没有实时回退或重置倒带。内建 Joint director 可选普通 Policy 准入和精确本地延续，使用新接收端周期和当前保留输出授权，实际 native/Air/catalog 组合保留此选择。任意 Joint 模型与资源、其他传输所有者、认证人工输入交接和完整组织闭合仍开放。 |
| AG-8 | 一次 native non-engaging scene 组合十项有界结果，比较重复 automated/recorded-input trace；八项架构输出在下文有明确落点和剩余 identity/taxonomy/graph/lifecycle/migration 决策。这不代表 umbrella acceptance、authenticated UI 或真实 native destruction 资格。 |
| UA0 / UA1 / UA2a | Family map、existing exact-reference reuse；修正正常 compiler-to-lock，保留历史 profile/cache；family-complete compatibility 仍开放。 |
| UA2b / UA3 / UA4 | 实际 Environment/executing Air、保留 trained SB3 ZIP/sidecar、strict Viz 与 selected native airbase-catalog adopter。Gym configured reset/replacement、retained-byte SB3 policy-only initialization/best-EMA 已沿原 owner 实现，不强套不兼容 fixed Air release profile。广泛 RCS/catalog/Python loadout、其他 model caller、release trust/rights 与全 family coverage 仍开放。 |
| UA5 / UA6 | Environment lineage、exact retention/replacement、selected private receiver；一般 research publication/rights、unsupported model/resource lifecycle 仍开放。 |
| UA7 / UA8 | 内部 U4 alternative 如上；provider implementation 仍 conditional，最终 cross-owner objective/migration acceptance pending。 |

### 仍需实现的依赖与验收

下列 Draft 修复选定 consumer，不豁免原验收或新增架构裁决。精确 commit/tree/run receipt
放在对应 PR；标为未实现的依赖尚无 implementation PR，先由 umbrella 跟踪。

| 未完成工作 | Owner / 当前依赖 | 下一步实现及行为验收 |
| --- | --- | --- |
| W-A0/1/2：heterogeneous State、Relation、partition/permission/cache | Native State/provider；[#645](https://github.com/Void0312Aurora/Echelon-Forge/pull/645)、#545 | ChildOf 复核 native edge/serial；whole-Field terrain/wind 与 exact-edge transport 各有 owner scope。Native station Relation 已有 exact-source/disjoint writer、唯一 scalar publication、相交 cache invalidation 及真实 CSG adoption。实测 elevation region 现有递归包含 refinement、重叠 parent、exact storage correspondence、typed frame/datum/coverage/currentness 与实际 LOS consumer；terrain/frame 旧 setter 遵守 setup reservation。更广实际 owner read/decision right 和 validity 仍 open。独立 spatial commit/lifetime owner 须有具体独立需求与 coordination contract，不按 tiling 强行新增；不推导 generic reconstruction、任意 pair editor 或 universal permission service。 |
| W-A3/7、关联 W-A6：Dynamics | Mechanism/native publisher；[#644](https://github.com/Void0312Aurora/Echelon-Forge/pull/644)、#545 | 既有 surface-ship process 现对全部 bound ship 计算 private candidate，全 population 校验后才发布 scalar，child/invalid-state failure 锁存并接入 native retry/reset/export fence。Naval 保留既有操纵方程/configuration、native clock、previous-step damage 与 stable wave phase；moving station feedback 按 prior publication 消费，不再依赖 table order。健康闭包无跨调用 private solver history；scalar-only facade branch、独立加载 content 的 native receiver 与尚未支持的隐式 catalog transfer 分开。它是具体第二 physical process adopter，不是完整 Dynamics/fidelity/validity 验收。CUDA fixed-air metadata 仍为声明：资格构建 `EF_ENABLE_CUDA_RESIDENT_BACKEND=OFF`，device assertion 未执行。Mixed-fidelity compatibility、更广 publisher 与跨 owner 协调 continuation 仍 open。 |
| W-A4/5、UA2b/5：recursive resource/public metric Field | Scenario/Environment/content/backend；[#642](https://github.com/Void0312Aurora/Echelon-Forge/pull/642)、#645、#545/#564 | 精确既有 metric admission 保留全 cell/layout、held consumer 与失败证据。选定 Eastern metric terrain 有 Environment-owned descriptor/geometry/metadata/retained-byte transfer closure。递归 Environment operator 与独立 exact catalog/member World product 现进入普通 Scenario/facade setup，原 native Content 独立准入；nonadmitting/detached target 阻断 catalog handoff。通用跨域 recursive operator、第二 metric Field 与更广 raster/catalog transfer 仍 open。保持 frozen population、Ground quarantine 与显式 unsupported path；剩余目标不豁免。 |
| W-A6、AG-6、UA6：continuation | Native/resource/Policy/controller/scheduler/Joint；[#638](https://github.com/Void0312Aurora/Echelon-Forge/pull/638)、[#643](https://github.com/Void0312Aurora/Echelon-Forge/pull/643)、三个 umbrella | [选定 Air/Joint 组合](../../decisions/policy_observation_action_contract_adr.zh.md#选定-native--air--joint-continuation) 准备原生分支、私有控制器与调度器、实际 Joint 传输和收件箱。独立[任务交接](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md#显式已接受任务执行交接) 原地保留原生所有者和挂接链路；导航历史则可恢复新原生 facade、任务执行器和具有独立收件箱对象的所选 CommandLink。两者都不恢复授权或源回调。一般 Joint admitted Policy、其他传输模式、旧式可变或跨进程资源仍开放。每次扩展须有未来一致性、旧周期失效及发布前失败证据。 |
| AG-0/1/2/3/4/5/7/8：organization | Joint/domain tasking/information；#643、#549 | 保持 bounded identity/grant/rehost/succession/history、exact-target/scope depth-bounded delegation、真实 Air completed-step report、live access 和 selected role-field Policy view。原生距离适配器将真实移动接到直连边可用性和宿主、来源变更。组合重放在指挥员继任后保留两个任务，在同一 World 交接执行并发布新报告，不恢复权限。独立导航测试覆盖连续恢复两代 World，并比较含待处理报告及命令的多个链路接收端。补更广 delegation/conflict、domain outcome/role projection/subscription/fusion 和 authenticated human/automated handoff；保留下列 §9/§10 全部目标。 |
| UA0/1/2a/3/4：family adoption | Compiler/Experiment、Air/trained model、catalog/Presentation；[#639](https://github.com/Void0312Aurora/Echelon-Forge/pull/639)–[#641](https://github.com/Void0312Aurora/Echelon-Forge/pull/641)、#564 | 保持 canonical read/真实训练 handoff、installed Air、retained SB3 ZIP/sidecar test/resume/frozen consumer、exact browser replacement 与 strict native catalog 回归。Gym reset 重选 configuration、准备 fresh receiver 后替换；SB3 policy-only initialization 与 best-EMA sidecar save/reload 已用 retained-byte loader，各自保留证据。广泛 catalog/RCS/Python loadout、其他 caller 和完整 training/RNG/World replay 仍开放；处置 package/version/rights/load admission 后才退役旧支持路径。 |
| UA5/7/8 与集成验收 | Resource/release 与前述 owner；#545/#549/#564 | 保持 provenance/rights/publication/availability 与原 selected semantics；有实际理由时选择 external pack/provider。依赖完成后对 current-main 实际 candidate 跑全 native/browser/wheel/Windows/CUDA/coverage。Draft skip/定向 HEI 不等于全 CI，#638 canceled Linux facade/wheel 仍需完整 candidate run。 |

State 切片的 ordinary-room Entity publication/readout、Environment Field source/epoch
和 C++ ChildOf root-partition index 是实际 adopter。普通 facade metric setup 选择精确既有 resource、检查 owner-issued
readout currentness，并验证 all-cell/layout 与现有 ground consumer 行为。Native frozen-raster
conversion、exact value、row-major snapshot 仍是独立证据。内部 setup writer 仅覆盖一个
排他 complete-Field write/commit，不证明通用 Relation/partition permission；独立 catalog
World handoff 是第二资源域，不是第二 metric Field 或通用 resource continuation。

共同 I1–I5 对应 exact definition、native/member currentness、historical restore；I2 heterogeneous
State identity 仍 partial。O1/O3/O4 对应 owner/read/commit map，O2 contribution/final publisher
与 O5 persistent/cache 不泛化。C1/C3/C6 对应 typed selection/separate native admission；C2
recursive/multi-parent、C4 contextual conflict 仍 partial；C5 分离 build DAG/semantic
relation/transport/feedback。L1/L2/L3 对应 owner generation/availability/historical lifetime；
L4 replacement 不等于 hot swap；L5 只声明实际 publication outcome；L6 supported closure
由 owner 决定；L7 分离 physical step/decision cadence/transport/wall time。M1–M7 保留
heterogeneous/multiscale 兼容方向，不表示已实现 AMR/learned reduction/multi-rate/fidelity
switching 或物理有效性证明。将未选算法分类为 non-goal，不会豁免其对应的原始语义目标。

原 Agency organization 测试的十项结果仍分开记录：

| #549 §9 | 当前实际证明 / 缺失行为 |
| --- | --- |
| 1 Authorized issue | 维护中 Joint owner 已有 graph relation、current Agency source/target/grantor 与 scoped grant gate；显式 same-target/scope delegation 保留 bounded depth、live ancestor 和级联 revoke，更广 delegation/conflict adjudication 仍 open。 |
| 2 Declared delivery | Explicit direct topology 与可选 fixed simple relay path 复用确定性 end-to-end queue/order/loss/TTL；每 hop/node 均复核，失效 cancel 受影响 pending 并阻止 slower inbox consumption。不推导 path/fallback 或 per-hop packet engine。 |
| 3 Subordinate execution/report | Air scenario 与 accepted-navigation 两个真实 executor 共用 Air-owned immutable completed-step value；组合场景消费实际 navigation task id/clock，不由 builder 伪造结果。Requested command/phase 与 task success 分离；完整 domain outcome 与 Naval parity 仍 open。 |
| 4 Information provenance | 原生 Air 完成步 → 反向传输 → 当前接收授权 → 选定 Policy 输入。导航报告使用执行器实际绑定的 Agency 和节点到实体的映射。即使传感器和任职版本相同，报告也标明发布岗位。Policy 授权指定角色、视图及其版本、输出字段上限，独立于宿主整份读取权。回读历史须满足准入时间和当前权限，含回调时同编号重签缩权。原生 Track 所有者不变；传感器来源、更广角色投影、订阅与融合仍开放。 |
| 5 Embodiment movement | 显式 native entity/assignment selection 应用包含边界的 directed distance ceiling；组合场景中 commander 与移动 entity 共宿主，native contact 出现且 asymmetric edge 变可达。Sensor 与 range availability 保持独立，不表示传播/relay 或跨 World lifetime。 |
| 6 Failure 不删除组织 | Direct edge/endpoint 与 selected relay-hop cancel/recover 保留 graph 与无关 traffic。Native host-range 通过原 exact-edge writer 发布 hop availability；restored receiver 保留 route value，独立选择 fresh scope。 |
| 7 Prior valid task | Simulation-side Air navigation task adapter 经 current Agency/native admission 接受有限任务，在 link/endpoint/original-grant 失效后继续用新 observation 和本地 scripted Policy decision。Deadline 在 step start 排他；取消、assignment/rehost/succession、native World 或 navigation command 改变后停止。World、任务与挂接传输的联合恢复要求岗位分配未变且原生命令已生效并匹配；原生队列中的待投递命令本身不构成可执行任务。 |
| 8 Succession | 组合场景按序记录空缺岗位的授权签发、撤销、等值重签及任命。仅本 owner 仍在等待处理的原授权对象可以变更任职者并递增任职版本。两个下属任务保留，旧 view/Policy/range selection 失效，替代任务须重新获权和投递。同 World 交接及新 World 导航恢复均不让新任者自动继承前任任务。 |
| 9 Human/automated parity | 组合场景双向替换在岗的指挥员 Policy，保持 Agency 身份、角色、权限与已接受任务。重新决策、投递和接受后才更新其中一个任务。独立的 Air 定周期输入适配器与固定资源控制器在动作保持期内双向切换，重新准入并实际执行。不声明操作员认证、UI、训练模型或私有状态迁移。 |
| 10 Rights-limited view | Agency 按当前权限检查进度和几何视图。导航 Policy 仅收到两个进度字段。错误接收者、原始载荷、端点中断和继任后的旧选择在输入前失败；接替者回调中撤销信息权或命令权均阻止发令。角色名称本身不授予访问权。更广的组织视图和订阅仍开放。 |

[Accepted-task 合同](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md#断联期间的已接受导航任务)
及 source/native authoring test 分开 delivery TTL、新 command authority、accepted-task validity
和本地继续执行。既有隔离 Air wheel probe 另行检查 installed route；
[组合 native organization scene](../../../tests/runtime/simulation/test_joint_organization_replay.py)
现另行记录十项有界结果并比较完整 trace。它不豁免 AG-6 native/Policy/resource 一致恢复、
physical-destruction lifecycle qualification 或 succession task-state handoff。Task adapter
复用既有 owner，不增加通用组织服务或 scheduler。

§10 八项输出的当前落点如下，不表示整体接受：

| 输出 | 当前记录与剩余决定 |
| --- | --- |
| 1 Pinned audit | 本 implementation map 加 exact-candidate source/hash/test receipt；未提交候选不等于 clean hosted-CI revision。 |
| 2 Ontology | [维护中 owner/cardinality map](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md#维护中组织组合与-owner-对照) 分离 subject/role/position/host/endpoint/source，每 position 一个 current incumbent。通用 multi-incumbent ontology 仍需 maintainer 局部决定。 |
| 3 Taxonomy / graph boundary | 同一 map 记录八 relation family 的 direction/cardinality/time/cycle/conflict/precedence 及明确未支持行为；不另造 COCOM-like enum 或 universal edge。 |
| 4 Command graph owner | 当前 Joint graph 是 declaration/permission view，以 node-to-position reference 关联 Agency lifecycle owner，不拥有组织寿命。推广成通用 Agency graph 决定仍 open。 |
| 5 Minimum versioned boundary | 沿用 `scripted_joint_task_graph.v1`、Policy observation/action version 与 `air.completed_step_status.v1`；Agency value 为 same-build process-local，不新增 wire/persisted compatibility。 |
| 6 Lifecycle | Baseline 记录 issue/delivery/task/report 顺序、独立 clock/expiry、断联/恢复/rehost/retire/succession 与 stale binding fence。Native host loss 阻止 execution/report，但不自动改变 Agency lifetime。同 World 交接及单 World 导航恢复在岗位分配未变且独立准入时保留任务、截止时间和顺序。继任者须另行接受任务。 |
| 7 Validation | 一次 non-engaging native scene/replay 加 focused owner negative；endpoint outage 不是 native destruction，recorded adapter 不是 human UI。 |
| 8 Migration | 保留 Joint Tasking/native DTO、CommandLink/DataLink owner、Policy/AgentRole admission、declaration-only Agency Registry；只把 Air completion value 供两个实际 executor 共用。Domain payload 保持 opaque，static graph-only compatibility 显式保留；不引入替代组织服务或废弃 forwarding shell。 |

上述记录不表示新审阅、远端 issue 操作、通用 ontology 接受或原 Agency 目标结项。

原资源七问题分别对应：(1) family disposition；(2) existing key/kind/owner/pin 与 owner-specific
closure，不设 mandatory base descriptor；(3) local/package/remote alternative 已评估，具体 route
由 owner 选定；(4) Environment source/generator/product lineage，广义 publication pending；
(5) per-family setup/live/replacement，不设统一生命周期；(6) research evidence/semantic definition/
presentation 明确分离；(7) 保持 K6/license exclusion，新 external pack/split 需具体分发决策。

M1 保留 conversion/projection/aggregation/reconstruction 区分，当前实现选定 readout projection 与 elevation 存储置换；
M2 分离 logical process/implementation，不推导 dynamics equivalence；M3 分离 representation/
topology/discretization/cadence，去除 cadence-statefulness 限制不等于 multirate；M4 单一 final
authority 与 supported closure，mixed-fidelity lifecycle 待定；M5 要求领域 validity/assumptions/
evidence，不从 parity 推导现实有效性；M6 保持 Compiler/Experiment/Dynamics/Native/Kernel/
Presentation owner；M7 simulation fidelity/observation/rights/rendering 独立，visual detail 不提权。

维护中的[实际 Dynamics adopter 对照](../../operations/reference/physics_engine_inventory.zh.md#8-实际-dynamics-adopter-合同对照)
现将 W-T05/06/11 与 M1–M7 对应到全部native registration group、Environment/observation query
及Python Policy/Agent/Joint consumer，逐项分离process、implementation/config/binding、future
state、cadence和实际publication/failure outcome。SubmarineMotion现整组private prepare、验证后
physical/diagnostic publication，并接kernel retry/reset/transfer fence。Air/sensor/damage的in-place路径不
继承room/ShipMotion/SubmarineMotion atomicity；缺失typed State-reference/permission/validity adoption的实际
owner仍保留为未闭合。Inventory不替代实现，也不新增generic runtime或reference witness。
