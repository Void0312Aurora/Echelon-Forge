# Joint 命令链与汇报基线

语言：
- 英文主文：[command_link_and_reporting_baseline.md](command_link_and_reporting_baseline.md)
- 中文辅文：`command_link_and_reporting_baseline.zh.md`

Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/domains/joint/standards/command_link_and_reporting_baseline.md`
Owner: `domains/joint`
Last verified: `2026-08-07`

状态：`2026-06-10`，与活跃 `MissionCommandCore` target metadata 对齐的权威 joint command-link contract。

本文档记录 `MissionCommand`、`CommandLink`、`DataLink` 和 `ROE` 在 joint/common core 中的最小闭环。

目标不是把所有真实 C2 能力都建出来，而是定义一个已经与当前运行时和测试对齐的最小合同。

## 1. 最小闭环

当前 joint 命令闭环是：

`TaskOrder -> LeaderIntent -> MissionCommand -> CommandLink -> Execution -> Report -> DataLink`

这是当前代码库里最小且有用的边界。

- `TaskOrder` 负责发起任务意图
- `LeaderIntent` 负责收敛领导者的战术决策
- `MissionCommand` 负责变成可执行的命令状态
- `CommandLink` 负责投递时序、积压和顺序
- `Execution` 负责消费命令
- `Report` 负责回传状态和结果
- `DataLink` 负责共享航迹和汇报数据

## 2. `MissionCommand` 作为可执行合同

`MissionCommand` 是运行时可直接消费的命令对象。

当前 common 部分已经包含：

- `command_code`
- `cmd_heading_deg`
- `cmd_altitude_m`
- `cmd_speed_mps`
- `route_ref_id`
- `active`

命令合同还携带 authority 相关字段：

- `roe_state`
- `engagement_authority_holder_id`
- `engagement_authority_grantor_id`
- `assigned_target_id`
- `authorization_to_fire`

它还携带 command-context target provenance 字段，用于支撑 ROE 与 assignment
决策，但不让 common core 负责 track fusion：

- `threat_state`
- `assigned_target_track_id`
- `assigned_target_source_id`
- `assigned_target_snapshot_time_s`

运行时测试已经说明，这些字段会经过 Python bindings、episode state 序列化和 controller 导入/导出流程保持一致。

## 3. 通用命令与军种专用命令字段

common 命令层应保持中性且小。

通用示例：

- `command_code`
- `target_heading`
- `target_altitude`
- `target_speed`
- `roe_state`
- authority holder / grantor 字段
- threat 与 assigned-target provenance 字段

军种专用示例：

- 空军：
  - `recovery_base_id`
  - `recovery_runway_id`
  - `recovery_approach_type`
  - `takeoff_procedure_id`
  - `takeoff_clearance_id`
  - `takeoff_interval_s`
  - `runway_slot_id`
  - `formation_id`
  - `form_offset_x`
  - `form_offset_y`
  - `form_offset_z`
- 海军：
  - `reference_entity_id`
  - `station_radius_m`
  - `station_bearing_deg`
  - `embarked_helo_entity_id`
  - `launch_helo`
  - `recover_helo`
  - `relay_oth_targeting`

测试已经把这些军种专用字段视为 `MissionCommand` 的有效扩展，但它们不应反过来重定义 joint/common core 的命名边界。

## 4. `CommandLink`

`CommandLink` 是命令生成和命令消费之间的投递与排序层。

当前运行时已经体现出的最小语义包括：

- 可以有积压
- 可以有延迟
- 命令顺序很重要
- 命令到达不等于命令生成

这已经足以把 `CommandLink` 和命令对象本身区分开。

common core 里的 `CommandLink` 应负责：

- 投递延迟
- pending queue 行为
- 优先级和重排规则
- 传输边界的丢弃或丢失处理

它不应负责：

- 平台运动逻辑
- 武器逻辑
- 航迹融合逻辑
- 军种专用执行语义

### Scripted owner 的独立拓扑与 continuation

`ScriptedCommandLink` 接受独立于 `command_edges` 的 `transport_edges`。省略时保留
原 graph-scoped direct-link 兼容路径；显式空拓扑表示 disconnected，不自动发现路由。
Direct edge 保持 one-hop。可选
`transport_routes={(source, target): (source, relay, ..., target)}` 显式选择 fixed simple
relay path：至少一个 intermediate、无重复/未知 node、每 hop 都是 declared direct edge，
endpoint pair 不得同时另有 direct edge。Constructor 复制 exact tuple path；property 返回
detached read-only map。不自动发现、递归展开或故障改路；capacity、per-hop queue/delay/loss、
radio 与 native DataLink/ROE 仍独立。可达不等于 command 或 information-source right。

Selected relay 复用原 single end-to-end envelope/sequence、opaque payload、delay、seeded
drop draw、精确 TTL 和 queue/delivery receipt。保留 ultimate source/target，不把 forwarder
当 issuer。Send 与 Joint inbox 后续 consumption 都要求全部 hop/node available。任一 hop
或 intermediate 失效经原 owner cancel 受影响 pending traffic，无关 path 保留；即使存在
其他可达 path 也不 fallback。恢复后须新 send，不续权或延长 accepted-task lifetime。
Exact-edge writer 仅保留实际 hop，不保留 virtual endpoint pair；原 native host-range adapter
直接驱动这些 path，不新增 packet transport/native clock/availability owner。这是固定工程
route model，不模拟 store-and-forward progress，也不声明 authenticated relay provenance。

`ScriptedJointRuntimeConsumer` 在发布任一 target 前独立检查 graph command permission。
可选、可信 owner `command_authorizer(source, target, payload, clock)` 在 issue、delivery
和 pending inbox 消费前重新检查当前 scope/expiry/revocation，必须显式返回 `True`。
未提供时保持原静态 graph profile；node/producer 字符串不因此升级成 live incumbent 或
cross-World authority。最终 native endpoint admission 保持独立；不新增 grant registry
或 authority-conflict 算法。

`joint_command_inbox` 为 owner-reserved：reset/step 在 transport state 变化前拒绝外部
非空 inbox；旧空占位接受但不复用或修改。每步按 recipient 独立投影新的不可变 tuple，
先复核 current authority、transport availability 和精确 TTL。复用 caller context 不会重发已消费
或已撤权命令。

实际 `JointFacadeCommandRouter` 同样接受 owner callback，调用时必须提供当前 `clock_s`。
它在任何 selected builder 前检查 due time、expiry、current authority，在全部 builder 后
再次检查权限，再使用原单次 backend submission。省略 clock 仅保留原静态 graph profile；
选定 current authorizer 时省略 clock 显式失败。Transport receipt 不是 live grant 或此前
delivery 的凭证，调用者仍负责选择实际 delivered envelope；native 最终校验及
enqueue/execution 区分保持不变。
Delivery/submission 共用 `command_is_due`，仅保留 absolute 1e-12 的浮点边界容差，
不使用 relative tolerance；expiry 仍严格按 `now >= expires_at_s` 优先处理。
`.1 + .2` 在 `.3` 的正常 delivery 因而与后续提交一致，没有放宽 TTL。

可选 `agency_owner` / `position_by_node` 显式把每个 native endpoint 绑定到当前
Agency target assignment 和实际 native World generation。此 profile 要求维护中的
`FacadeBatchBackend` / `JointAgencyOwner`、reset 后的 controlled roster、精确 entity key
以及 node 对应的 active position。Host 显式提供 host-to-entity 对应，node 名称不自动发现
映射。当前 grant 必须匹配 graph destination 的实际 authority scope；宽松 custom callback
不替代 Agency 权限。Authorization callback 前后、builder 后以及最终提交前均复核 owner；
最后一次对全部 selected command 的 sweep 不再调用用户 callback，阻止后一个 callback
使前一个 destination 失效后仍然提交。Rehost、succession、endpoint loss、backend close、
native reset/replacement 均在提交前失败。重新绑定须新建 router 并具备当前权限；旧映射
不会跟随新 grant 转给继任者。Static/callback-only profile 仍单独保留。这些是 caller 串行化
校验，不是 lease、callback rollback、身份认证或 cross-World migration。Native entity-generation
发行仍仅属于原 admitted room 切片，不扩大成通用 Air entity ticket。

Transport receipt 记录 queue/drop/delivery/expiry/cancellation；Joint 另用有界
`command_rejections` 记录消费前 expiry/current-scope rejection。Delivery 不是 execution、
下属 report 或 World mutation 证明。Endpoint/edge 失效只取消受影响 pending traffic，
不删除组织、无关 traffic 或 command relation；恢复后需要重新发送。

#### 显式 direct-edge availability publisher

既有 link owner 的 `bind_edge_availability_writer(writer_id, edges)` 供可信 host setup
选择非空、精确的 declared directed edge 集合。Disjoint 集合可共存；任何 overlap
（包括 `set_edge_available` 直接覆盖已保留边）均报错，不采用 last-writer 仲裁。
Label 只是诊断，不是身份或 grant。合法 cycle/multiple incoming edge 保持支持；token
不授 topology edit/routing、command、information-read 或 Policy-decision 权限。

`commit_edge_availability(writer, availability_by_edge=..., clock_s=...)` 要求当前 owner
发行的 writer 与完整精确 Boolean edge population；校验 finite/nonnegative/monotonic
simulation time，私有准备全部 availability、受影响 queue cancellation、receipt tail 和
counter，再由唯一 link owner 发布。Invalid/foreign/stale/wrong-scope 输入保留所有这些
transport value，当前 binding 可修正重试；成功 refresh 也保留 reservation，不是一发即用
的 command。Recovery 不重发旧 packet，无关 edge/traffic 保持不变。

实际 [native host-range adapter](../../../../python/simulation/joint/host_link.py) 在完成
host/assignment/World/range 选择后绑定该 scope，先算全部 reading，再一次提交整组。
`close()` 或最后一个 writer reference 消失只释放 reservation，不改变已发布 edge value
或 queue。Rehost/succession 显式 close 旧 adapter 再选 replacement。Link reset、成功
restore、close 即使值相同也退休全部 writer；checkpoint/fork 仅保留 transport value，
不恢复 reservation，receiver 必须重新选择。Writer 不可变、非序列化、不延长 link/World
寿命；操作仍由 caller 串行化，不是并发 transaction 或通用 State ACL。此处无 derived
route cache，不声明 cache invalidation、spatial partition 或 native physical Relation。
Native CommandLink/DataLink、node availability、command grant 和 accepted-task lifetime
保持独立。

Link owner 的 process-local `snapshot`/`restore`/`fork` 覆盖已支持的完整 transport closure：
endpoint/topology、availability、pending payload、TTL/delay、counter/receipt、sequence、
clock、seed 和 Python RNG。Payload 只接受 scalar/bytes、tuple/frozenset 及递归不可变
frozen dataclass；mutable array/map、可能别名 mutable map 的 proxy 与任意 model object
显式失败。Checkpoint 是 opaque、非序列化 history，不是当前 command grant；restore 先验证
再替换，不接纳不同 topology 或 closed owner，可在旧 owner 关闭后恢复历史 transport，
但 receiver/current authority 必须重新独立检查。
Frozen dataclass 继承的 non-field slot storage 不在字段 closure 内时显式失败；
完整递归不可变的 field-only slot payload 保持支持。已发布的消息封装与回执没有可写的
实例字典。`JointInformationReport` 将已校验的 JSON 对象保存为仅由元组承载的有序只读
映射，包括各条原生传感器接触记录。选定的 Policy 视图只读取数量，不读取记录内容。

Link checkpoint 本身**不是 Joint/Agency runtime checkpoint**。现有
`ScriptedJointRuntimeConsumer.snapshot()` 另行组合受支持的 **scripted、非 Policy-bound**
Air/StationHold/Joint model、实际 transport、已交付未消费 inbox、last-delivery/rejection
tail，以及每个 member 的 scheduler clock/cadence/decision index/held output。
复用 Air private-controller codec；numeric held vector 保留为不可变 float32 bytes，
恢复时独立重建，不共享 array。各实际 owner 必须 idle，由 caller 串行化；known maintained
roster/model/Policy alias、custom state/model、mutable message closure 与 admitted
`PolicyRuntimeBinding` member 显式失败，不引入 generic model serializer 或第二 scheduler。
未完成的 reset/step 使新 checkpoint 失效，直至一次完整 reset；原 execution failure
继续传播，不把部分 model/inbox 进展认定为完整 Joint boundary。较早捕获的 history 不因
source 后续失败而被撤回。

`ScriptedJointRuntimeConsumer.from_checkpoint(checkpoint, graph=selected_graph,
command_authorizer=current_owner)` 要求 caller 独立选择精确兼容 graph，再构建独立 receiver。
当前 callback 重新提供，不保留在 history；source 选过 callback 时，传 `None` 不会降级为
static profile。Capture 不调用 authorization callback。恢复后的 queue/inbox 仍经原有
issue/consume-time authority、route、TTL gate；restore 不提交 held action，historical
delivery 不是 fresh grant。Source 不 rewind/retire，关闭后 history 仍可用；reset 仍是新
episode，与 continuation 不同。Checkpoint 为不可变 process-local history，不是 pickle/wire
document 或 current member reference。

此处覆盖具体 scripted Joint model/scheduler/transport/inbox closure 和下述可选 bounded
Agency integration，**不是** admitted Policy/resource/native World 协调 continuation
或整个 organization lifecycle。一般 relation state、embodied migration、information
subscription 与完整组织结果仍是 #549 未完成目标。

AG-2/3 的当前证据仅覆盖 command routing、opaque transport 与实际 decision/submission 接缝，
下述 bounded position/assignment/information owner 不替代领域 causal report 或完整
Air/Naval organization parity。
AG-6 仍需 concrete scripted closure 之外的 admitted private Policy/resource/native 协调
continuation；link-only history 继续保持独立窄操作。#549/#564 保留这些 owner 任务，
#643 是局部 runtime 修复而非组织级验收。

### 有界 Joint Agency owner 切片

维护中的 scripted Joint consumer 现在有 owner-specific Agency 接缝：
`python/tasking_contracts/joint/agency_lifecycle.py` 分开保持 subject/incarnation、
command position、host/physical incarnation、communication endpoint incarnation
和 information-source revision。position 在 incumbent、host 或 endpoint 变化时仍
保持自身身份；assignment revision 用来拒绝过期 rehost/retirement，并跨 succession
单调递增，vacant position 的 history 重建也保留该计数；继任者复用 information-source
reference 时，旧 report 不会重新绑定。

该 owner 支持显式 command grant 的 issue/expiry、target-position revision 与 assignment epoch 校验、
endpoint availability、audit，以及显式 succession eligibility/grant/acceptance。
successor transition 必须经过授权并写入审计，不从 transport reachability、graph label
或 incumbent loss 自动推导。`ScriptedJointRuntimeConsumer` 在发布 intent 前询问该
owner，并在 inbox consumption 前复核；scope 选择真实 destination node 的 authority scope，
不接受无关 grant。graph topology、transport delivery 和最终 native execution 仍是独立门禁。
endpoint 不可用会阻止新的 issue admission，但不会删除 position 或无关 identity。

`accept_succession` 和 `revoke_succession_grant` 均要求传入本 owner 实际签发、仍待处理的
`JointSuccessionGrant`。等值副本、独立接收者签发的等值授权、撤销后按原值重签前的旧授权都无效。
撤销保留职位空缺、候选资格和其他待选授权；任命成功才结束本次空缺的全部选择。签发、显式撤销和
任命按顺序记录授权编号、签发者、候选人、事由、时钟与岗位版本。审计只存历史值，不携带权限。
用 `capture_continuation` 和 `restore_continuation` 重建独立接收者；运行中的 Agency owner
不支持直接复制、深拷贝或 pickle 序列化。

任职变更要求精确的整数版本号。即使共用宿主，各类引用也须按其类型使用。授权编号和 scope
要求非空字符串，统一去掉首尾空白；同类授权的签发、判重、查找与撤销共用规范编号。显式撤销
不得早于签发。根命令授权的签发者须是发令岗位当前任职者。信息与继任授权可由其他岗位签发。
这两类授权在签发者仅有一个活动岗位时选定该岗；兼任时必须显式传入 `grantor_position`，
不能按注册顺序或报告端点猜测。授权记录保留签发岗位，读取和任命时复核。离任只撤销与该岗位
关联的权限及其受影响的委派链，不撤销同一主体从其他岗位签发的权限。新增兼任不改变旧授权的归属。

Command grant 默认不可委派。Host 可显式 issue 正数 `delegation_depth`；
`delegate_command_grant` 只接受当前 owner 的 exact parent 对象及当前 holder。
Child 继承相同 target、exact scope、不晚于 parent 的 expiry，且 remaining depth
严格递减；重复 ancestor/target position 失败。这是显式 onward authority，不是
command forwarding 或 graph-derived grant。

Authorize 逐一重查全部 ancestor 的实际 owner entry、current assignment 与
target-position revision、active incumbent、endpoint availability 和 time window。
Unavailability 暂停 chain；rehost/retirement 或显式 revoke 阻止旧 descendant。
Revoke 移除完整 descendant closure，复用 parent id 不会复活旧 child。Detached
equal grant 或另一 owner 的 grant 都不授予 delegation。Root grant issue 仍是
trusted host 操作，不是 caller authentication；history 不恢复 root/delegated right。
Graph command edge、transport route 与最终 native/domain admission 仍独立；不推导
relationship hierarchy、command-conflict priority、dynamic role/territory 扩权或 relay。

同一 owner 还提供有界 information-report 接缝：不可变的 source-owned report 记录
source revision、observation/publication clock、classification、confidence 和
provenance；information grant 独立绑定 source/recipient assignment epoch、
classification ceiling、scope 和 validity window。delivery 后 admission 要求 caller 选定
消费 scope，并复核当前 active source/recipient assignment、source reference、grantor
incumbency、endpoint availability、classification 和 clock。显式 information-grant
revocation 写入 audit；离任撤回与该来源、接收或签发岗位相关的权限。
宿主持有整份报告的读取权时，`consume_information_admission` 返回不可变映射前复查当前权限；detached
admission 是 evidence 而非 access lease，已披露值不追溯撤回。transport path 不产生 information right，digest 不证明
truth，report 也不授予 command authority。

构造 `JointInformationReport` 时须从发布者的任职记录显式传入 `source_position=`。
任职版本号仅在岗位内有意义，两个岗位可能共用信息源且版本号相同，因此没有默认岗位。
报告、当前授权及另行选定的路由来源或角色视图来源必须指向同一岗位。读取时间不得早于该次准入。
新授权可允许回读同一发布岗位、同一任期的历史报告；把同一编号改授给其他发布岗位不会改变报告归属。
来源岗位属于进程内信封，不改变已版本化的 Air 载荷，也不向 Policy 多披露字段。

显式 simulation-side `AirAgencyReportSource` 连接真实
`AirFacadeScenarioRuntime` 或已接受导航任务 `AirAgencyTaskRuntime` 的 completion boundary：
host 在下一步执行**之前**选择当前 Agency assignment 与 native entity/World/episode。
对于已接受的导航任务，发布者须使用执行器本身绑定的 Agency 实例及其岗位节点到实体的实际映射。
独立场景没有这份映射，仍由宿主显式选择。
Provider step（scenario runtime 还包括 terminal evaluation）成功后，Air owner 发布
immutable `AirExecutionReport`，记录 scheduler decision/source、
requested command/phase、前后 clock/position；校验返回 roster、observation identity/cardinality、
finite value 和 clock advance。不完整 step 清空 current report output；scenario runtime
要求 reset，accepted-task adapter 则 terminal，须构造 fresh adapter。Numeric scenario
task-order id 与显式 navigation-task string id 保持区别。
既有 pre-step pilot-report DTO 和 `JointFacadeReportRouter` readback 不升级为 execution 证据。

Adapter 只复制选定后下一次或更晚 completed step 的最新 exact owner output；reset/native World
replacement、source rehost/retirement/unavailability 或 owner close 后 emission 失败，选择
successor 也不会把早先 step 重新贴到新 assignment。它不保活 runtime/Agency owner。
Host-to-entity mapping、classification/confidence 与 publication clock 是显式 host assertion，
不是身份认证、sensor accuracy 或通用 clock conversion。既有 information envelope 经显式
reverse transport edge 传递，再由已有 current recipient grant gate 消费。已发布值是历史，
delivery/read access 不表示 current native snapshot、command completion、mission success 或
target effect。不新增 report serializer、automatic send/subscription 或 fusion algorithm。

`python/tasking_contracts/joint/air_report_observation.py` 的
`AirReportObservationOwner` 把既有 report access 接入 `PolicyRuntimeBinding` 的
owner-input gate。Host 独立选择精确 source/recipient assignment、information grant id/scope、
完整 `AgentBinding`、有序 numeric field ceiling 与 current simulation-clock callback；role
名称本身不授予 visibility。Static Policy compatibility 只支持该精确字段选择与 inert
零维 record output，不产生 command/native action endpoint。

签发该适配器的信息授权时，须向 `issue_information_grant` 显式传入视图，
例如 `view=air_report_view("progress-reader", ("step_index",))`。当前授权指定一个角色、
视图标识、精确版本和可见的**输出**字段。适配器可按 Policy 顺序请求其中的子集；
`native_contact_count` 等派生值也须单独列入。`require_information_view` 在投影前检查整组请求。
另建更宽的视图或多选一个字段都会使整次读取失败，模型不会收到残缺输入。
即使在回调中用同一编号重签，缩减后的权限也立即适用于先前准入的报告。

省略 `view` 保留可信宿主读取整份报告的路径，不代表所有 Policy 均可读。
角色视图授权不允许调用 `consume_information_admission` 读取整份报告；两种用途须分别签发。
可信宿主仍持有原报告和准入记录，这里的检查约束消费行为，不是对传输数据做脱敏。
组织历史不恢复这两种权利。

Adapter 只接收选定 recipient/grant 的 `JointInformationAdmission` 和 Air completed-step
report kind。Agency consumption 也校验独立选择的 **source position**，不只比较可能复用的
information-source reference。既有 Policy binding 在 projection、model、output callback
前后重复 owner currentness，adapter 重采样 host clock 并重复当前 Agency consumption。
Revocation/expiry、rehost、retirement、successor assignment 或 endpoint loss 阻止后续
callback/output；新 grant 不会静默替换选定 assignment，successor 须新 owner 与 Policy
admission。已进入的 callback 不回滚，已披露历史值不追溯撤回。

Policy 只收到选定数值字段与 report/source/recipient identity provenance；injected context
不传完整 payload、grant、admission 或 owner。同一 report 的 progress-only/geometry view
分别验证，覆盖实际 native Air completion 和 installed-wheel consumer。Host reset/context 与
可执行 callback 仍为可信输入，不隔离 hostile Python，也不认证 publisher/native truth。
后续 native progress 不让历史 report 变为 live observation；当前权限仍有效时可读其历史值。
本接缝不增加 subscription、fusion、通用 organization view catalogue 或 wire format。

完成步 report 还会快照所选 native entity 的 contact DTO：entity id、range、azimuth、
elevation、closing speed 与 age。它们仍是既有 immutable report 中的 source assertion；
不会证明传感器精度，也不超出 native DTO 对 track identity 的表达。Role view 可以
显式只选择 `native_contact_count`；contact 列表本身不会进入 Policy context，每次读取
仍受当前 information rights 及选定 source/recipient assignment 门禁约束。这是一个
有限的 local-sensing handoff，不是跨来源 track fusion 或通用 sensor-report contract。

Agency-enabled Joint checkpoint 现在保留 organization-only history：position/assignment
identity、单调递增 assignment revision、endpoint availability、successor eligibility 与
audit fact。公开的 `agency_history` 可显式重建独立 `JointAgencyOwner`，但**不恢复任何
active command/information/succession grant**。该 immutable process-local history 不可
序列化，不保活 source owner，也不是 native host/endpoint、跨 World identity 或 wire transfer。

`from_checkpoint(..., agency_owner=current_receiver)` 要求独立选择 open、精确 maintained
owner，在 model construction 前及 receiver publication 前匹配组织事实。Source owner 本身和
custom/unsupported state 失败。Restore 不安装 grant 或调用 authorizer；receiver 的当前权限
可不同于 history，queue/delivered traffic 在实际消费时复核。缺少 Agency selection 不降级为
static graph profile。Host 串行化 capture/restore，无 cross-owner transaction/lease；consumer
close 不关闭外部提供的 Agency owner。
已知 source container/position alias，以及 live maintained Joint consumer 共用同一 Agency
receiver 的 continuation 会失败；这不是任意外部 Python alias 的发现机制。

### 断联期间的已接受导航任务

Simulation 侧 [Air task adapter](../../../../python/simulation/joint/air_tasking.py)
经同一 current Agency/native router 接受有限 `AirNavigationTask`。每个 controlled entity
显式选择 vector-flight 目标及排他的 native-clock deadline。Delivery TTL、新命令当前
权限和已接受 task lifetime 相互独立；任务不含 engagement permission。既有 Air scripted
Policy、scheduler、observation/action projection 和 native stepping 继续负责本地飞行，
没有新增 decision protocol 或 transport。

原生提交成功可能仅表示命令已入队。开始执行步或捕获导航历史时，原生命令必须已生效且与
任务匹配。内建 `Aircraft` 已有延迟 0.2 秒的原生链路；`is_agent` 只补充缺失的链路。
需要即时本地执行时，在发出任务前用 `set_command_links_batch` 显式选择原生零延迟、
零丢包。Python 队列的延迟、丢包和 TTL 仍独立生效。原生 World 历史也可单独保留在途原生命令。

Air 任务在发出时用关键字参数 `source_assignment_revision` 记录发令岗位当时的任次，不在收到时补填。
原五参数形式仅表示第一任。同一时刻重新托管或继任也会更新任次。新授权不会使旧任的在途命令或未消费消息生效；
这些消息在原生提交前失败，可显式丢弃，恢复和重放均保留原任次。此检查限于所选 Agency 和发送流，
不等于身份认证或授权，也不要求已接受的本地任务持续依赖原发令人。

Air receiver 在本 adapter lifetime 内按精确 `(source_node_id, target_node_id)` 有向边保留
accepted high-water mark。每边一个连续 sender stream 使用正整数 envelope sequence：
accepted sequence 严格递增、issue clock 不回退，同一时间的新 sequence 允许。重复、较小
sequence 或较早 issue 的 backlog 在 native router 再次提交前失败；换 payload/延长 deadline
不让重复 sequence 成为新命令。仅成功 native submission 推进 mark，失败候选可显式 retry；
local cancel 保留 mark，旧任务不会因此复活。Close 随 adapter 退役这份历史。

这是 receiver ordering，不是 transport authentication 或 exactly-once execution，sequence
不证明已 delivery 或 current Agency rights。独立 edge stream 不互相比较，不推导 numeric/
组织 issuer priority。不同 source 即使拥有 current command grant，也不隐式覆盖仍有效的
accepted task。串行 host 须从只读 `accepted_commands` snapshot 选择 exact current envelope，
调用 `accept(incoming, replace_command=current)`；重构等值或 stale selection 在 native
submission 前失败，incoming 仍通过 graph/Agency/target/TTL/domain 全部门禁。这是显式
host arbitration，不是新 grant、delivery 证明或旧 sender 的独立批准。Same-source ordered
update 保留原路径；显式 cancel 或 deadline 后，其他当前有权 source 可直接接受新任务，
ordering history 保留。失败 replacement 不推进 acceptance/order，不替换原 task；不增加
跨 caller native write lease 或自动 rank/OPCON/TACON precedence。

Transport reset sequence 后须显式选择 fresh task receiver 与当前有权
的新任务；本 adapter 不发现 transport epoch。下述显式同 native execution handoff 保留
原 accepted high-water mark，不重置该排序历史。

接受任务后，link/endpoint 失联、原 command grant 撤销/过期或 commander 暂不可达，
不删除 task 或 subordinate assignment。每步以新 native observation 和本地 decision
执行，检查任务在 **step start** 仍有效。到期/取消、target assignment/rehost/succession、
native World 更换或 native navigation command 改变后，该 adapter 停止推进。被拒的新
任务保留 prior task，重连本身不续期；local/native 执行中断令 adapter terminal。
Close 只释放本地 model，不关闭外部 Agency/native owner。这是 host 串行化调用约定，
不是对其他直接 facade 调用者的 native enforcement lease。

Source/native test 纳入 authoring qualification；既有隔离 Air wheel probe 独立检查
断联后的实际运动、截止时间，以及带挂接队列和收件箱的内建 World 恢复。该探针不代表
任意任务延续或完整组织场景验收。
succession 后，旧 runtime 在推进 native time 前检测到 target assignment 已变化，只保留
自己的 stale local task record。Successor 从无已接受任务的 fresh runtime 开始；须有
current grant、单独投递的 command 和新接受的 task 才恢复 progress。不隐含 task checkpoint、
pending queue 转移或自动 successor handoff。

#### 在宿主独立重放的 World 上接续导航

[AirTaskReplayCheckpoint](../../../../python/simulation/joint/air_task_replay.py)
在本地执行器的完整步边界捕获已接受的任务群，不持有活执行器或有效授权。默认模式下，
宿主先在独立、静止的单 World 批次中复现相同场景、资源、受控实体键顺序和输入前缀。
`resume` 核对原生状态与 RNG 摘要、步数、事件游标、种子、时钟、步长、实际导航命令、
任务图、岗位及组织。**这些事实相等并不证明设置或资源相同**。默认模式依赖宿主重放，
不复制原生 World 或旧式可变数据库。

接收端在原仿真时刻显式准许继续执行。准备期间不推进 World、不重发旧命令，恢复本地
模型、调度器、保留动作、截止时间、步序及每条边的命令顺序。新执行器有独立的命令
替换凭据和报告周期；新命令仍需当前权限。回调返回后再次核对接收端。失败只关闭候选
模型和新建链路，保留宿主所有者与回调副作用。同一份历史可接续多个独立 World，
每个 World 代次只发布一次。宿主负责串行访问与独占执行；源执行器继续有效。

#### 在新 World 上恢复已接受的导航任务

`AirTaskReplayCheckpoint(source, include_world=True)` 显式保留
[整批原生检查点](../../../../src/runtime/facade/README.zh.md#整批原生检查点)。
多 World 接续要求每个 World 均有受控实体，原生执行时钟同步；任一成员发生变化都会
阻止交付整个接收端。按输入前缀重放但不保留原生历史的旧模式仍只接纳一个 World。
逻辑任务槽位不合并 World，图本身也不会赋予跨 World 指挥权。
资源不受支持（如旧式可变数据库）时捕获失败，不降级为默认重放。捕获后可关闭源端。
`restore` 无需输入前缀、初始设置回调或源文件。调用者选择兼容的独立 Agency，例如通过
`JointAgencyOwner.restore_continuation(history.organization)` 重建组织历史，并提供精确
任务图、`position_by_node`、`slot_by_node` 和 `authorize_continuation`。槽位按原后端
**受控实体的返回顺序**从零编号，区别于任务图顺序、生成索引及原生实体编号。新报告源
绑定时使用返回执行器的 `entity_key_by_node`。

对此类历史，`restore` 与 `resume` 均在准入回调前后比较完整原生检查点。只核对导航
命令或状态摘要会漏掉实体选择互换、风场设置改变等情况。两条路径同样复核任务、私有
控制器、排序、时钟和组织。原截止时间保留，原命令授权不随之恢复；新报告须等待下一次
实际完成的执行步。仅显式挂接的 Python 链路参与恢复；其他 Policy 绑定、报告源和当前
权限仍由各自所有者管理。

失败时 `restore` 关闭尚未发布的后端和候选模型；`resume` 保留调用者的后端。两者都保留
外部 Agency，不回滚回调副作用。成功后宿主分别负责关闭新执行器和后端。恢复的后端支持
继续推进、提交新命令及再次捕获，不支持通过 `seed`、`reset` 或 `apply_world_setup` 开始
新回合。这是岗位分配未变时的进程内延续，区别于继任和整个组织的持久化检查点。

#### 接续导航队列与收件箱

创建[任务执行器](../../../../python/simulation/joint/air_tasking.py)时，可用 `command_link`
显式挂接尚未消费的 `ScriptedCommandLink`。宿主串行管理发送、通路可用性与链路寿命。
只有执行器轮询：`poll_transport()` 按最近完成的原生时钟投递并返回本批新消息，
`delivered_messages` 列出全部待处理项。外部取走消息或触发过期、重置、恢复（即使恢复
为相同值）、关闭链路或链路时钟超前时，消费和捕获均会失败。断连不终止已接受的本地工作。

`accept`、`admit_delivered_report` 和 `discard_delivery` 都要求选择本地收件箱中的原对象。
前两者先复核当前通路和不含截止时刻的 TTL，再按实际收发端执行已有命令或信息权限检查，
仅在成功后移除该项。失败后可重试，也可显式丢弃，过期后仍可丢弃。取消任务不清空收件箱。
已准入的报告每次读取仍需当前信息权限；在途报告保留原实体键和来源，不冒充接收端的新观测。

在需要证明 Air 报告实际到达所选收件箱时，调用
`agency.issue_information_grant(..., delivery_owner=runtime)`，其中 `runtime` 是当前挂接
链路的 `AirAgencyTaskRuntime`。该授权的 `requires_delivery` 为真。调用
`runtime.admit_delivered_report(...)` 并把返回的原准入对象交给角色视图或获准的整份报告
读取端。每次读取都核对接收实例、原始准入对象、Agency、作用域以及当前原生时钟，
并在接收端回调后重新检查权限。复制字段、手工调用 Agency 准入或使用另一子 World
的等值回执均不成立。授予者仍选择字段上限、有效期、观察年龄与置信度；一次完成的
投递不会自动要求通路永久连通，也不刷新报告时间。接收端和回执都不因验证而延长
生命周期；关闭、交接及重建不移交已消费的本地回执。未指定接收端的旧模式用于受信任
的历史报告，仍按每次读取的当前权限检查，不证明特定链路的投递。

两种重放模式均捕获所挂链路中的待投递导航任务与信息报告、投递时间、随机数状态、回执、
可用性和未消费收件箱。自定义链路状态或其他待处理载荷类型会使捕获失败。仅有挂接历史时，
`resume` 或 `restore` 才要求 `link_options`：独立选择相同的 `active_node_ids`、
`command_edges` 及原来显式使用的 `transport_edges`、`transport_routes`。应选择原始拓扑，
而非仅当前可达的节点。接收端准备新链路和独立的收件箱对象，在准入前后复核传输状态，
不恢复写入权或授权。发布后宿主按需重新绑定边写入者，并在关闭执行器前取得
`receiver.command_link`，单独关闭链路。同一 World 上的执行交接则保留实际宿主链路和
收件箱对象。未挂接的执行器沿用原宿主投递接口，不自动查找或重建外部队列。

#### 显式已接受任务执行交接

`AirAgencyTaskRuntime.handoff` 在**同一 native provider/World 和未变 assignment** 上，
把完整已接受导航任务群交给独立准备的 Air controller/scheduler。Receiver 独立选择精确
graph/entity/position mapping、兼容独立 Agency owner，并在当前 native clock 显式准许
immutable task continuation。Organization history 不恢复 active grant；交接不重发命令、
不 reset model、不续期 deadline、不推导 succession，已接受本地任务也不要求 endpoint
连通。新命令及恢复连通后的命令仍需当前 endpoint 与 receiver 新 command right。

复用原 Air private/scheduler codec，保留 controller integral/phase、effective timestep、
held vector bytes、cadence/decision index/clock、accepted task、每条 edge 的 sequence/
issue-clock high-water mark、显式 replacement 所选 accepted command 与 completed-step 序号。
Native queue/RNG/physics 留在原 owner；
不转移 transport handle/callback。完成 candidate 准备与准入后才退役旧 local executor；
失败关闭候选 model、保留原 executor，不回滚可信外部 callback 自行造成的副作用。
Task 操作重入会失败，准入后重查 native World owner、实际 state/RNG/step fact、native
clock/timestep 与 exact private closure 再发布。不调用 branch admission 或复制 catalog/
settings/resource；这些内容留在同一实际 native owner。

成功退休旧 model/report epoch；新 executor 不把旧 completion 重标为新结果，重选 report
source 后须完成后续真实 native step。历史 report value 原样。未知/custom future state
在 capture 失败。这是 caller 串行化 execution migration，不是 concurrent isolation、
portable checkpoint、跨 World restore、successor task acceptance、通用 admitted-Policy
migration 或任意 owner 间原子 rollback。实际回归见
[原生 Air task tests](../../../../tests/runtime/simulation/test_joint_air_tasking.py)。

Native health 是独立执行前提：接受 task、本地 decision/native submission 前及发布
completed report 前，每个选定 host 都须具有 finite positive health。Native step 内发生
损失时，task adapter 进入 terminal 且不发布 completion。Preflight 失败保留 accepted
task record，但该记录不允许 dead-host 继续执行。物理损失不自动 retire Agency assignment、
revoke grant 或任命 successor；显式 rehost/succession 仍须 fresh binding 与重新派发任务。
已签发历史 report 保留原 provenance。

### 原生宿主与定向链路距离

Simulation 侧 [host-link adapter](../../../../python/simulation/joint/host_link.py)
将显式选择的 Agency assignment 绑定到同一 native World 的 controlled entity。
`refresh()` 读取当前 native clock、位置和 health，再仅更新选定的已声明 directed
transport edge。双端 endpoint 可用、物理宿主存活，且共享 native local frame 中的
Euclidean distance 不超过包含边界的 ceiling 时可达。反向边可选不同 ceiling；共宿主
assignment 可显式选择同一 entity。这是确定性工程距离模型，不是 radio propagation、
local sensing 或通用 routing 模型。

Host 串行化 step、refresh 和 transport use，不拦截其他直接 link caller。该 adapter
负责选定 edge availability，同一 edge 不应再由第二 writer 独立控制。Refresh 不推进
native time、不改 assignment、不产生权限或 relay，也不改未选 edge。失联沿用 transport
queue cancellation；恢复后须重新 send，不重放已取消 traffic。已投递历史 report 保留
provenance，仍经当前 information admission，而非追溯检查 connectivity。

Rehost/retirement/succession、native World 更换或 owner close 后，旧 binding 在 transport
update 前失败。Host 在后续 transport use 前须显式选择并 refresh 新 binding；旧 binding
失败本身不改写 transport history。信息 publisher rehost 还须重选 source、完成后续真实
step 并签发新的 current information grant；prior status 不重标为新 host/source 的输出。
Close 不关闭外部 owner，也不恢复 edge 状态。

Source/native authoring test 与隔离 installed Air probe 覆盖 native 移动越过距离边界、
cancellation、显式共宿主 rebind 和新 completed-source lineage。另一 two-subordinate Air
task composition 在运动引起失联及 commander succession 后继续本地执行，不改 subordinate
assignment 或复活 command grant。这些有界组合不等于 successor task handoff、跨 World
embodiment 或一致 continuation；下述组合场景另行通过相同 owner 验证十项结果。

独立 host-loss composition 使用 maintained PilotAction release、真实 native missile/effects
damage 并删除 generic `Aircraft` surrogate。Missing/deleted entity observation 保留当前
native World clock，同时 position 为空、health 为零，refresh 因而可取消相关 traffic，
而非误判 clock mismatch。验收重复损失轨迹确定、Agency position/assignment/grant 原样、
后续 task/decision/native progress 与新 source report 均被拦截、历史 report value 原样；
隔离 production-wheel probe 运行相同组合。这是工程 lifecycle 证据，不代表校准杀伤概率、
完整物理失能分类、自动组织损失传播或 task-state handoff。

### 可选 admitted director 与 local continuation

既有 runtime 可显式传 `coordination_policy_authorizer`，让 built-in director 经普通
Policy admission/binding。零 domain observation field，exact typed coordination output
先校验再进 current callback；不绕过 route/Agency/current-inbox gate，也不改变 unbound
scripted 默认行为。Selected local history 保留 descriptor、graph/producer、scheduler/
held output 和原 transport/inbox；fresh receiver 独立接纳相同 built-in contract、callback
和 held output 的显式 current authorization clock，不恢复旧 epoch/source callback/grant。
[Policy owner contract](../../../decisions/policy_observation_action_contract_adr.zh.md#已接纳的-built-in-joint-director)
定义 closure 与 preparation failure；native/Air continuation 可选同一 director，任意
admitted Joint model/resource 可走下述显式 owner path，不自动猜测 private state。

### 显式 Joint resource 与 model-state receiver

既有 Registry 可经 [Joint Policy owner](../../../../python/tasking_contracts/joint/policy.py) 的
`bind_joint_coordination_resource` 选择非 built-in protocol model。Host 独立选择 Policy descriptor、
resource descriptor pin 和 current action authorizer；原 verifier/binding 先检查 artifact 及
observation/action compatibility，再调用 owner loader。Joint 仍不准入 domain field，保留 exact
typed coordination endpoint，不按实现技术分类，也不从 metadata 推导权限；原 route/Agency/inbox/
native gate 原样保留。

`snapshot(coordination_state_adapter=JointCoordinationStateAdapter(...))` 显式选择模型 owner 的
capture/restore 实现。Capture 必须 observational、返回完整 detached immutable future state；
history 仅存值、exact Policy、已消费 descriptor/body pins、scheduler/held output 和原 queue/inbox/
RNG，不存 callback/factory/live model/grant。未提供 adapter 时仍显式失败，不猜测 codec。
这些 hook 是 same-process trusted owner code，不是隔离，也不证明 owner 已声明全部内部状态。

Restore 独立提供 graph、registry/resource factory 参数、state adapter 和当前 action callback/context。
普通 factory 重新准入 resource 到 fresh private binding/model，再由显式 owner restore/recapture；
Policy/descriptor/body pin 均需匹配。Held output 重走原 current endpoint authorization；准备变化或
校验失败关闭新 model、不返回 receiver；scheduler 获新 binding epoch，不恢复历史 epoch。原 built-in
continuation 保持默认，无新增 resource 前置。

既有 native/Air/Joint checkpoint 将这些显式选择送入原 private preparation boundary。
[Resource 回归](../../../../tests/runtime/tasking/test_joint_resource_continuation.py)覆盖非 built-in
stateful director、独立 model disposal/current right、missing/wrong state/resource、mutable history
失败、transport/cadence 与真实 native/Air future parity。该路径不搬运任意 native component、跨
World accepted task/embodiment、不获取外部 resource，也不新增 generic model codec registry。

### 维护中组织组合与 owner 对照

[已接受的所有权决策](../../../decisions/cross_domain_ownership_adr.zh.md)区分语义身份，
不要求每类身份单独分配对象。基数由各领域确定。Joint 允许一人兼任多岗，每岗空缺或仅有一位现任。
指挥图是**声明的权限视图**，不另设组织生命周期所有者：
`ScriptedJointTaskGraph` 持有 immutable node/edge declaration，`JointAgencyOwner` 持有
current position/assignment/grant fact；consumer 通过显式注册的 node-to-position map 关联。
Native embodiment、transport 和 information consumption 仍由独立 owner 门禁负责；graph
label 或 declaration 存续不让 expired grant 恢复 current。

| Identity / role | 当前 cardinality 与 reference 边界 |
| --- | --- |
| Decision subject | `JointSubjectRef(owner_scope, subject_id, incarnation)` 与 Policy implementation 分离；同一 subject 可显式赋予多个 position。没有 global person/Agent registry 或 authenticated human identity。 |
| Role context | `AgentBinding` 与 Policy observation/action admission 定义 visibility/output scope；task-graph node 指定 role/scope，不额外授予权限。Policy identity 不是 subject identity。 |
| Persistent command position | 一个 registered node 对应一个 `JointPositionRef`；本 profile 中 position 可 vacant 或有一个 current assignment，尚无 shared/multiple incumbent。Position revision 与 last assignment revision 分离。 |
| Host / physical entity | `JointHostRef` 是显式 host assertion；simulation adapter 独立选择 exact native entity key 与 World generation，允许多个 role/position 显式共宿主；字符串相同不触发 host discovery。 |
| Endpoint | 每个 current assignment 一个 endpoint reference，availability 独立可变；assignment 不建模共享设备/network membership/capacity。 |
| Information source | 每个 current assignment 一个 source reference，报告另带发布岗位和岗位内任职版本。共享信息源或继任后复用引用都不会改变旧报告的归属。 |

保留现有 Joint COCOM/OPCON/TACON/ADCON/support/DIRLAUTH vocabulary；下列 family 只是
owner 边界，不是替换 relationship enum。

| Relation family | Direction / multiplicity / validity | 当前 cycle、conflict 与 precedence |
| --- | --- | --- |
| Membership / containment | Force-package membership 与 native `ChildOf` 属于不同 owner；均不从 command edge 推导。 | 各自 authoring/native 约束独立；membership 不转成 authority。 |
| Command | Declared source node → target node，加 current source/target assignment 与 exact scoped grant；支持多个显式 target。 | Static declaration 不实现通用 command-cycle/conflict adjudication；Air task receiver 对仍有效 task 的 competing source 要求显式 exact-envelope replacement，incoming 仍通过 graph/Agency/native gate；不推导一般 issuer priority。 |
| Delegation | Exact parent grant → child grant；same target/scope，更窄 time/depth，current holder 与 live ancestor。 | 重复 ancestor/target position 失败；depth 递减，revoke 删除 descendant；没有 competing-command priority。 |
| Support / coordination | 显式 supporting/supported node，保留既有 Joint semantics。 | Support declaration 不通过 `allows_command`；domain execution 与冲突解决独立。 |
| Communication | 显式 directed many-to-many direct edge 与可选 fixed simple relay path；edge/node availability、end-to-end message delay/loss/TTL 分离。 | Relation cycle/multiple incoming 合法，selected path 不重复 node；不推导 transitive discovery、alternate-path failover、per-hop queue/capacity 或 authority。只 cancel 受影响 traffic，不删除组织 identity。 |
| Information distribution | Source position/assignment → recipient position/assignment，加 scope、classification ceiling、time window；每 report admission/读取复核。 | 不自动 subscription/forwarding/fusion 或 report-truth precedence；连通网络不等于 information grant。 |
| Embodiment / hosting | Assignment host/endpoint/source 与独立 native World/entity correspondence；选定 adapter 允许共宿主。 | Assignment/World 变化令旧 binding 失效；不推导 physical ownership 或自动 host-loss lifecycle。 |
| Succession eligibility / transition | Position → eligible subject，再独立签发/接受 vacant current position 的 grant。 | Eligibility 不自动任命；stale/reused transition 失败、revision 增长、旧相关权限撤回；无自动 task/private-state transfer。 |

最小 versioned seam 沿用 `scripted_joint_task_graph.v1`、Policy observation/action contract
与 `air.completed_step_status.v1`。Agency reference/grant/continuation receipt 是 same-build
process-local value，不增加 wire/schema 或 persistent-format 承诺。Owner scope、incarnation、
assignment epoch、exact source selection 与 provenance 显式保留，不新增 universal edge record。

#### Joint v1 兼容性与所有权

现有 [Agency 所有者](../../../../python/tasking_contracts/joint/agency_lifecycle.py)
已经负责岗位注册、空缺和任职修订，换任不需要改写[声明图](../../../../python/tasking_contracts/joint/coordination.py)。
因此当前命令图是与该所有者关联的权限声明视图，不另设能修改同一组织的生存期服务。
若多个 Agency 所有者必须共享一个独立管理的组织，需要另外确定唯一写入者、引用迁移、
过期、恢复和冲突裁决。本配置未采用该备选方案，也未规定通用多人同岗模型。

| 边界 | 选择、有效性与兼容规则 |
|---|---|
| 图 v1 | 映射、直接构造和替换共用校验。组号为正整数，不接受布尔、浮点或数字字符串；必填文本不得省略或从别的类型强制转换。要求唯一活动的 Joint 指挥者、唯一节点、同组与已声明的端点。仅定义无环且不重复的 `commands` 和不自动授权的 `supports`。节点与边的序列不再引用调用者的可变列表。 |
| 任职和授权 | 引用类型、共同作用域、主体/宿主/端点/来源代际及当前任职修订共同选择活绑定。另行检查授权身份和签发、过期时间。同名重授不复活旧选择。 |
| Policy 与路由 | 指挥者端点核对完整目标序列与决策上下文；`route_intent` 可选择有声明的子集，含另行授权的委派。二者共用 `matches_intent`，核对图标识、整数组号、模式、来源、类型化目标、协调范围与可用性。持有决策可以早于签发，不能晚于签发且超出原有到期容差。 |
| 交付与原生发布 | 通用链路仍只运输不透明载荷。入箱使用和原生命令构造前，类型化意图必须匹配所选图、信封来源、目标和**原始签发时间**。晚交付不能让未来的决策变得有效。领域载荷由原所有者解释；准入和交付不能代替当前命令权。 |
| 信息 | `air.completed_step_status.v1` 标识完成步载荷；`joint.air_completed_step_status` 的 `1.0` 视图需匹配获准角色和字段子集。生产者、任职、回合、接收者、时钟和质量限制与格式分开核验。 |
| 延续 | 进程内检查点的类型、签发方和兼容图必须匹配。历史不携带活授权；接收者另行提供当前权限并独立准入私有状态。仅凭图版本、复制的标签或旧交付记录均不足。 |

旧输入把缺失名称变成字符串 `None`、把非整数组号截成整数，不是有效的 v1 选择。
需在作者侧修正，不猜测原本想授予的权限。见[运行时用例](../../../../tests/runtime/tasking/test_joint_scripted_coordination.py)
与[实际门面发布](../../../../tests/runtime/simulation/test_joint_facade.py)。

生命周期由 host 串行化：选择 current owner → 获权 → Policy/native endpoint issue →
send/deliver → accept task → local Policy/native step → source report → transport → current
information admission → role projection。Endpoint outage 暂停 new issue/read 并 cancel
选定 pending traffic，但不 retire position 或取消有效 accepted task；恢复须 fresh send。
Rehost 增长 assignment epoch，retirement 使 position vacant；显式 succession 保留 position
identity、安装 fresh assignment。旧 source/range/view binding 失效；须显式重选与 current
rights。替换 Policy implementation 本身不改变 subject/position identity 或授予权限。

Physical/decision/transport clock 分离。Delivery 使用 `command_is_due`；message TTL 与
accepted-task deadline 在 `now >= end` 到期。现有 Agency grant/report window 包含 exact
end，在 `now > end` 才到期；这是不同 owner contract，不是统一 expiry rule。Controlled
endpoint loss 不推导 physical destruction/incapacitation，更广 physical-loss-to-organization
lifecycle 仍待具体选择。

选定 external Air input 现可在既有 callback seam 使用 input-returned receipt/replay owner。
它保留 admitted observation bytes 与已知 Policy/scheduler facts，不保留任意 host context、
rights 或 accepted action。独立 replay cursor 精确匹配每次 selected request，candidate
再经 fresh binding/current owner 校验与正常 native submission。Mismatch/exhaustion 没有
live fallback；reset 不 rewind external history。Callback exception 与后续 action rejection
保持区分。这不是 authenticated human identity、UI/device integration、private callback
continuation 或 native checkpoint；精确生命周期由 maintained Policy ADR 和 Air owner 定义。

### 确定性组合组织场景

`tests/runtime/simulation/test_joint_organization_replay.py` 组合一个 persistent commander
position、两个 subordinate position、一个 reserve incumbent、两个真实 native Air host、
独立 directed transport、local sensor 与选定 information/Policy owner。Commander 显式与
一个移动 entity 共宿主，同次 run 独立记录：

| #549 §9 | Trace 与可观察断言 |
| --- | --- |
| 1 Authorized order | `issue`：admitted commander Policy output、current scoped right、独立 queued task；reachable-without-rights 失败。 |
| 2 Declared delivery | `delivery`：挂接链路的发送结果不是收件箱条目。`poll_transport` 给出实际投递对象，重复应用在再次原生提交前失败。 |
| 3 Execution/report | `execution`：真实 local decision/native movement、immutable owner-emitted task id/clock，completion 前无 report。 |
| 4 Information provenance | `information`：原生来源 → 反向传输 → `admit_delivered_report` → 进度视图。缺少授权时保留收件箱条目；宿主轨迹记录来源、修订、观测/发布/投递时钟、置信度与溯源。 |
| 5 Movement/sensing/reachability | `embodiment`：真实位置变化、native contact 出现，独立 asymmetric distance ceiling 从不可达变为可达。 |
| 6 Link failure | `link-loss`：delay/drop/TTL 与 endpoint cancellation 分离；graph 保留，恢复不重放取消的 report backlog。 |
| 7 Prior valid task | `prior-task`：commander endpoint/grant 失效后，两任务继续使用 fresh local decision。 |
| 8 Succession | `succession`：显式 retire/eligibility/grant/accept 保留 position；旧 view/range/Policy selection 失效，新 grant 与重新投递 task 才执行替代。 |
| 9 Policy parity | `policy-parity` 与 `policy-takeover`：脚本和确定性宿主输入双向接替在岗的指挥员 Policy。接替者为 alpha 指定不同的速度，经投递、原生准入后本地执行；beta 保留原命令。 |
| 10 Limited views | `rights-limited`：带 sensing 的 report 仍仅投影 selected progress field；geometry widening 在 model call 前失败。 |

宿主以当前成员引用和独立准入的新绑定调用 `DecisionRuntimeRoster.replace_member`。
角色不匹配时原成员继续运行。成功切换会关闭原成员并使旧引用失效，新成员须显式重置。
首次决策在相同时钟读取相同的两个字段，重新计数，不继承旧输出。替换本身保留岗位、
任职者、分配修订、权限、链路流量和已接受命令；另行发送并接受新命令后才更新任务。
这与后续的岗位继任是两次独立操作。

报告读取器仍只做记录。串行场景宿主仅将选定的两个数值交给导航 Policy，输入回调后
再次检查同一份报告的准入，并独立检查当前命令权。任一权限在回调中撤销，两个方向
都停止发令，但不收回回调已读的数据。场景输入样本属于测试夹具，与 Air 飞行员输入
记录器分开，也不是通用重放格式。

测试比较两次脚本先行和一次宿主输入先行的全部记录事件与最终原生观测，并纳入
authoring qualification。不宣称 operator 身份认证、UI、trained-model parity、真实 native
destruction、通用组织行为或一致 checkpoint continuation。Foreign World/source、stale
assignment、callback-time revoke、successor task replacement 等仍由 focused test 验证。
§6 七不变量继续有效：本场景覆盖 disconnection、persistent position、delivery independence、
独立权限、Policy substitution 与 admitted operator field。上文独立的原生宿主损失测试
验证选定实体删除与无关岗位隔离；既不用端点中断代替删除，也不推及所有销毁语义。

这是有界 identity/grant/rehost/succession/history、Air completed-step report、per-report access
和 selected role-field Policy view adopter，不是通用组织 runtime。通用 domain execution/outcome report、
更广 role projection/subscription、report fusion、lawful
delegation 的更广语义/conflict resolution、admitted Policy/resource/native continuation 与跨 World
persistence 仍 open；此接缝不选择 fusion algorithm 或推断 report truth。

## 5. `DataLink`

`DataLink` 是共享信息交换层，承载航迹和汇报数据。

在这个项目里，`DataLink` 应理解为：

- 共享航迹
- 共享汇报
- 共享战术态势数据

不应把它当成纯粹的 raw contact dump。common core 更适合使用 `track/report` 语义，因为这与当前运行时方向一致，也更干净。

## 6. `ROE`

`ROE` 是可执行命令合同的一部分。

当前测试表明，这里已经形成了一个最小但真实的合同：

- `roe_state` 是状态值，不只是布尔开关
- `authorization_to_fire` 是挂在命令上的授权门
- 交战 authority 可以用 holder 和 grantor ID 表示

最小可用解释是：

- `roe_state` 表示当前规则状态
- `engagement_authority_holder_id` 表示谁持有当前 authority
- `engagement_authority_grantor_id` 表示 authority 的来源
- `assigned_target_id` 表示 authority 决策绑定的目标
- `threat_state` 携带当前 runtime profile 使用的 command-context threat classification
- `assigned_target_track_id` 在 provenance 可用时标识 assigned target 使用的 track record
- `assigned_target_source_id` 标识提供 assigned target 或 track context 的来源
- `assigned_target_snapshot_time_s` 记录 assigned target context 的 snapshot time
- `authorization_to_fire` 表示当前命令是否允许开火

这只是最小合同，不是完整 doctrine 模型。但它足以保持运行时一致、可测。

## 7. 闭环语义

最小闭环应保持这些性质：

- 命令生成和命令投递是分开的
- 投递顺序有意义
- 报告数据可以经由 data link 回流
- ROE 和 authority 跟着命令走，而不是挂在命令外面

这就是 common core 和 service profile 之间的实用分界。

## 8. 边界总结

建议按下面方式划分：

- `joint/common core`
  - 关系词汇
  - authority scope
  - 通用命令合同
  - 命令投递语义
  - 汇报共享语义
- `service profile`
  - 空军、海军或早期 ground 的解释方式
- `platform/task specialization`
  - 实际运动、站位、回收和武器执行
