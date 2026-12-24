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
| Native Entity、ChildOf / [codec](../../../src/core/engine/native_world_state_codec.cpp)、[公共值](../../../include/echelon_forge/runtime_contracts/runtime_identity.h) | Native scoped generation 和实际 owner currentness；component 经准入 native system 发布。Detached local entity ID 不授予跨 owner 权限。 | 既有 guarded default World branch 包含支持的 component/ChildOf、clock/RNG/settings closure。任意 non-hierarchical ECS pair 仍显式失败；尚无一般语义 Relation identity 或 multi-parent representation contract。 |
| Thermal/motion / [reference owner](../../../python/mechanisms/reference_physics.py)、[readout](../../../src/runtime/contracts/mechanisms/room_temperature_readout.h) | 单一 final publisher；sampler/algebra workspace 可丢弃。Ordinary-room readout 与独立 Environment Field owner 共用 scoped source/revision fact，Kelvin 重投影保留原 source。 | V1 graph 精确字节不变。Native reference transfer、空间 thermal Field、general refinement/reconstruction 和其他 State owner adoption 仍开放。 |
| Analytic/raster/zone/overlay Field / [interface](../../../src/core/interfaces/environment_model.h)、[implementation](../../../src/models/environment/default_environment_model.cpp)、[source 合同](../../../src/models/environment/README.zh.md#有效高程源与存储布局) | Effective elevation 绑定实际 provider source/World scope，logical publication 与 representation revision 分离。精确 metric-raster 存储置换保留值和 height/slope/ground-query consumer，使旧 representation receipt 失效并保留 feature overlay。 | Exact frozen population 准入不变，analytic settings/zone 沿用 export，loaded raster/overlay export 显式失败。Scalar fallback 不代表 datum/coverage/paired surface，rich optional query 仍 unavailable。未新增数值 resolution、AMR、general retile/partition 或 resource-backed reconstruction。 |
| Generated Environment / [bundle 合同](../../systems/environment/world_resource_bundles.zh.md) | Exact input、producer-source evidence 和 dependency recipe 生成 immutable manifest/projection/derived product；instance-only 改变不修改资源。 | Historical selected product 不依赖当前 source 读取；rebuild 需要选定 input/current producer。Prefab-only edit 复用 Environment product，producer-source 改变保守失效；不是完整五种 composition operator、递归 World 或第二个准入 raster/catalog domain。 |
| Policy/controller/scheduler / [binding](../../../python/tasking_contracts/policy.py)、[scheduler](../../../python/tasking_contracts/common/decision_runtime.py)、[Air owner](../../../python/rl/runtime/air_policy.py) | Descriptor/resource identity 与 current role binding/reset epoch 分离；observation/action owner 权威不变。Held output 是 scheduler state，不是新 decision 或 fresh grant。 | Air controller/private integrator、held output/cadence 影响未来；admitted model/roster transfer 仍未支持。Static spec 不是 checkpoint；fresh member replacement 不是 succession/model continuation。 |
| Joint message / [link 与 consumer](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md) | Directed transport topology/availability 与 command edge 分离；current owner callback 复核 scope。Queue/delivery/rejection 不等于 execution/report。 | Link-only checkpoint 覆盖支持的 immutable payload、RNG/clock/availability/receipt，排除 delivered inbox/model/grant/native state；whole Joint snapshot 显式失败。Persistent position/incumbent/host/source/distribution 和 succession 仍开放。 |
| Selected inert record / [transfer owner](../../../python/simulation/neutral_record_transfer.md) | 实际 current native World 与独立准入 record/resource owner；known shared scheduler/binding/model owner 在 capture/retirement 前失败。 | Default World/text continuation 是实际支持切片，不代表一般 Policy/organization closure。Historical restore 不复活旧 member epoch。 |

### 资源 consumer、lifecycle 与迁移

| Family / 实际 consumer | 当前裁决 | Availability/replacement 与未完成项 |
| --- | --- | --- |
| Scenario/prefab → Experiment/Training [input lock](../../../python/training/input_lock.py) | **正常路径已修正：** actual-read canonical identity 合并 alias、保留 occurrence role、拒绝矛盾 fact。编译时 semantic evidence 投影到 lock，diagnostic path 不产生 file fact；opt-in training factory 把已准入 compiled result 交给真实 WorldBatch owner，不重编译 mutable path。 | 保持 target 的历史 semantic-JSON/raw-other profile、existence-only OOB 与 timestamp cache。Admission 前普通 edit 使旧 lock 失败；same-mtime edit 仍可保留旧 content/fact。该有界 handoff 不是 filesystem lease 或 whole-run receipt。 |
| Environment/bundle → 普通 Scenario/native setup | **新增 strict selection：** 同一独立 pin 的 bundle 供不同 scenario 使用，经原 ingestion/native admission。验证 typed role inventory、producer/phase、source/object edge，recipe 绑定 typed selection。Direct/file 共用 detached key/manifest/product provenance 并拒绝 caller conflict，仅 file admission 产生 actual-read fact。 | Historical product 不依赖当前 source；clean/incremental 对错误 typed input 一致失败。不替换版本或 hot reload。当前 flat selection；recursive operator、public metric raster/catalog 与完整 State transfer 仍开放。 |
| 执行中的 Air configuration resource | **默认迁移：** 独立 descriptor/body selection 经原 `from_checkpoint_resource` 和实际 loader。 | `legacy_body_only=True` 明确保留 body-pin；只有 supported caller/artifact 已裁决才退役。SB3 ZIP/sidecar、其他 trained model 与 executable trust 仍需独立选择；host input 不声明 scripted checkpoint provenance。 |
| Presentation registry → retained HTTP bytes → GLTFLoader | **已迁移 shipped registry：** 六个 strict selection 锚定 owner repo 而非 CWD；snapshot identity 排除 display locator，真实 GLTFLoader 在相同 path/name/count 的 selected content 改变时替换 mesh。[合同](../../../python/content/presentation_resource.md)区分 selection/preflight。 | Failed replacement 保留旧 snapshot，已返回 response/mesh 不追溯撤回。Explicit custom preview/discovery 仍独立且 non-strict。Geometry 不获得 simulation authority，hash 不补齐 CC-BY version 证据。 |
| Research → semantic platform/catalog → native definition | **保留 distinct：** research evidence 不等于 admission；已批准 bounded assembly 与普通 native DB loading 分离。 | Strict ordinary catalog manifest、duplicate precedence、Python loadout overlap 需 owner 决策；external catalog branch 仍失败，不从 mutable directory 重建。不宣称 #236 全量切换或 research 自动 promotion。 |
| Room mechanism product/runtime composition package/frozen terrain | **保留 specialized owner：** 既有 exact pin、source/product reader、native admission、package closure。 | 不迁移到 universal store/descriptor；room reader 仍核对 current source，frozen terrain 仍只选 exact population，five-scope package 不代表仓库整体 availability。 |
| Experiment artifact、learned/generated private value | **Owner-specific：** provenance/config/output role 分离；不是所有 output、cache 或 private state 都是 reusable resource。 | Persistent publication、dependency、compatibility、rights/retention 由实际 producer 明确；不自动 promotion/acquisition 或执行模型。 |

内部 selection/publication/rights 已触发 U4 evaluation，不能因缺少 external requester 视为
N/A。当前 consumer 保留 local/repository/installed-package 路径；有具体 offline 需求时，
per-owner immutable package 是候选方案；remote acquisition/cache/distribution 或 repo split
需另行选定，不新增 network provider。保持 K6 精确 repo-only exclusion 和
[release asset gate](../../specifications/engineering/release_and_dependency_policy.zh.md#第三方与资产门禁)：
integrity、provenance text、source availability 不代表 rights clearance 或 redistribution。
Missing resource 按实际 owner 失败，不全局静默 download/rebuild。

### 原始目标追踪与下一步 owner 决策

下表是**部分实现**，不是 objective-level completion：

| Work package | 实际裁决 / 未完成 owner 工作 |
| --- | --- |
| W-A0 | 上述 owner/closure map；更完整 native State/domain per-scope inventory 仍开放。 |
| W-A1 / W-A2 | 实际 room Entity 与 Environment elevation Field 共用 scoped source/revision fact。精确 row/column 存储置换只改变 representation revision，ground consumer 值不变。General typed relation、partition、recursive refinement、semantic frame/coverage compatibility、其他 owner adoption 和 derived-index invalidation 仍开放。 |
| W-A3 | Cadence 不再推出 `stateful=True`，delayed feedback 仍需 retained source state，frozen v1 pin 不变。广义 Dynamics binding/config/time/outcome、non-reference publication adoption 仍开放。 |
| W-A4 / W-A5 | 实际 Environment+prefab compiler、historical read、incremental reuse、Scenario/Experiment/native setup；全 operator/recursive definition/second admitted resource domain 仍开放。 |
| W-A6 | Known-alias record 修正与 link-only closure 已实现；完整 controller/scheduler/inbox/native/resource capture/restore 待 owner qualification，unsupported 路径继续失败。 |
| W-A7 | Elevation 精确存储置换与 room source projection 在独立 State owner 保持选定语义。广义 fidelity compatibility/validity 仍开放，不推导 numerical equivalence/reconstruction/AMR/multi-rate/camera→physical fidelity。 |
| AG-0 / AG-1 | 上述实际映射；独立 subject/position/assignment/host/endpoint/source、cardinality、organization lifetime owner 仍开放。 |
| AG-2 / AG-3 | Independent topology、issue/inbox/native submission 当前 callback、owner-only fresh immutable inbox 与外部 injection preflight。消费前复核 transport/authority/TTL，delivery/submission 共用 fractional due boundary，expiry 保持精确。无 grant issuer/delegation/conflict engine、relay 或 endpoint migration。 |
| AG-4 / AG-5 | 保留 Track/DataLink/owner observation；因果 subordinate execution→report→role projection、persistent position/incumbent/rehost/succession 仍开放。 |
| AG-6 / AG-7 | Link-only closure；实际 host-input/automated Air 共用准入并验证 native trajectory。Human identity/input event recording、handoff、general private continuation 待 owner 决策。 |
| AG-8 | 原十项组织结果尚无一次完整 qualified end-to-end run；八项架构输出的 identity/taxonomy/graph/lifecycle/migration 决策仍保留，不由定向测试推导 umbrella acceptance。 |
| UA0 / UA1 / UA2a | Family map、existing exact-reference reuse；修正正常 compiler-to-lock，保留历史 profile/cache；family-complete compatibility 仍开放。 |
| UA2b / UA3 / UA4 | 实际 Environment/executing Air/strict Viz adopter；strict native catalog、trained multi-payload checkpoint 仍开放。 |
| UA5 / UA6 | Environment lineage、exact retention/replacement、selected private receiver；一般 research publication/rights、unsupported model/resource lifecycle 仍开放。 |
| UA7 / UA8 | 内部 U4 alternative 如上；provider implementation 仍 conditional，最终 cross-owner objective/migration acceptance pending。 |

### 仍需实现的依赖与验收

下列 Draft 修复选定 consumer，不豁免原验收或新增架构裁决。精确 commit/tree/run receipt
放在对应 PR；标为未实现的依赖尚无 implementation PR，先由 umbrella 跟踪。

| 未完成工作 | Owner / 当前依赖 | 下一步实现及行为验收 |
| --- | --- | --- |
| W-A0/1/2：heterogeneous State、Relation、partition/permission/cache | Native State/provider；[#645](https://github.com/Void0312Aurora/Echelon-Forge/pull/645)、#545 | 补实际 inventory，选择 typed Relation、partition/currentness，再验证跨 owner isolation、write/commit conflict、cache invalidation、递归 compatible representation。Entity/Field label 本身不是该实现。 |
| W-A3/7、关联 W-A6：Dynamics | Mechanism/native publisher；[#644](https://github.com/Void0312Aurora/Echelon-Forge/pull/644)、#545 | 区分 logical process 与 implementation/config/binding；实现第二个真实 adopter 的 read/contribution/final publication、time/delay/failure/lifecycle；独立验收 private/pending closure 与 fidelity/validity。本局部修正不要求 universal solver。 |
| W-A4/5、UA2b/5：recursive resource/public metric Field | Scenario/Environment/backend；[#642](https://github.com/Void0312Aurora/Echelon-Forge/pull/642)、#645、#545/#564 | Recursive operator/第二资源 domain 仍未实现。普通 facade 只准入 analytic terrain；metric 正向证据来自 quarantine/source-test。先经 owner 审定 typed metric setup/transaction/currentness，再做普通 facade 全 cell/layout/ground query/snapshot；保持 frozen population、Ground quarantine 与 unsupported transfer，尚无 promotion implementation PR。 |
| W-A6、AG-6、UA6：continuation | Native/resource/Policy/controller/scheduler/Joint；[#638](https://github.com/Void0312Aurora/Echelon-Forge/pull/638)、[#643](https://github.com/Void0312Aurora/Echelon-Forge/pull/643)、三个 umbrella | 协调 private integrator、held output/cadence、delivered inbox/grant/native/resource capture/restore；验证 branch independence、future parity、stale epoch 与发布前失败。Link-only checkpoint 拒绝未知/non-field slot closure，不等于 whole Agency。 |
| AG-0/1/2/3/4/5/7/8：organization | Joint/domain tasking/information；#643、#549 | 选定 subject/position/incumbent/appointment/host/source identity/lifetime；实现 lawful issue、causal execution/report/entitled view、rehost/succession 与 human/automated handoff；完整验证下列 §9/§10。 |
| UA0/1/2a/3/4：family adoption | Compiler/Experiment、Air/trained model、catalog/Presentation；[#639](https://github.com/Void0312Aurora/Echelon-Forge/pull/639)–[#641](https://github.com/Void0312Aurora/Echelon-Forge/pull/641)、#564 | 保持 canonical read/真实训练 handoff、installed Air 与 exact browser replacement 回归；Gym/ScriptedExecutiveController、SB3/trained/resume、strict catalog 迁移仍开放。处置 caller/package/version/rights/load admission 后才退役旧支持路径。 |
| UA5/7/8 与集成验收 | Resource/release 与前述 owner；#545/#549/#564 | 保持 provenance/rights/publication/availability 与原 selected semantics；有实际理由时选择 external pack/provider。依赖完成后对 current-main 实际 candidate 跑全 native/browser/wheel/Windows/CUDA/coverage。Draft skip/定向 HEI 不等于全 CI，#638 canceled Linux facade/wheel 仍需完整 candidate run。 |

State 切片的 ordinary-room Entity publication/readout 与普通 analytic Environment Field
source/epoch 是两个真实 adopter；native frozen-raster conversion、exact value、row-major
snapshot 是另一组正向证据，不证明普通 facade metric setup、一般 Relation/partition 或
resource continuation 已实现。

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
| 1 Authorized issue | Graph command relation 与可选 current owner callback；独立 live incumbent 签发 grant 仍缺失。 |
| 2 Declared delivery | Explicit direct topology、确定 queue/order/loss/TTL/edge failure，不推导 relay。 |
| 3 Subordinate execution/report | 实际 command submission 和独立 Air/Naval behavior 已有；test builder 制造 report 不是 execution→owner-emitted report 因果证明。 |
| 4 Information provenance | 既有 native Track/report 保持合同；尚无单一 causal source→transport→entitled role 证明。 |
| 5 Embodiment movement | Physics/link range 不等于 independent role rehost；host/source/endpoint rebinding 仍缺失。 |
| 6 Failure 不删除组织 | Direct edge/endpoint cancel/recover 保留 graph 与无关 traffic。 |
| 7 Prior valid task | Held decision cadence 已有；独立 subordinate task/current-scope continuation 仍未闭合。 |
| 8 Succession | Fresh roster replacement 不是 persistent position 的 authorized incumbent succession，仍缺失。 |
| 9 Human/automated parity | 实际 Air host input 共用 observation/action/native trajectory；不声明 UI/handoff。 |
| 10 Rights-limited view | 已有 field/owner admission 与 extra-field negative；完整 organization distribution/source 证明仍开放。 |

§10 八项输出分别对应：(1) 本部分 implementation map；(2) 待选 independent identity/cardinality；
(3) 现有独立 relation vocabulary 但八 family typed taxonomy 未齐；(4) Agency-view 与独立
organization lifetime owner 待选；(5) existing v1 但 combined identity/validity/provenance 未齐；
(6) incumbent/host/succession lifecycle 待选；(7) 上述部分 deterministic test plan；(8) 上述
retain/migrate/retire 表。维护查询表不意味着创建子 issue 或执行远端 issue 操作。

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
