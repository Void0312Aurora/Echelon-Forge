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
直连边只有一跳。公共链路也可通过 `transport_routes={(source, target): (source, relay, ..., target)}`
指定固定中继路径。每一跳必须是已声明的有向边，路径至少含一个中继，不得重复节点或与同一对端点的直连边竞争。
全程只用一个信封，保留原发送者、延迟、TTL 和投递回执。任一跳不可用只取消受影响的排队消息，恢复后须重新发送。
链路不自动寻路或改道，不模拟逐跳容量，也不授予指挥或信息读取权限。各领域须自行选择路径，不改变原生 DataLink/ROE。

`bind_edge_availability_writer` 独占一组非空直连边。不同写入者的范围不得重叠，已保留的边也不能绕过写入者直接修改。
`commit_edge_availability` 先核对整组边再更新。重置、关闭或成功恢复都会使旧写入者失效。
分支继承可用性，不继承写入权；接收方须重新绑定。恢复失败不撤销原写入权。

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

Transport receipt 记录 queue/drop/delivery/expiry/cancellation；Joint 另用有界
`command_rejections` 记录消费前 expiry/current-scope rejection。Delivery 不是 execution、
下属 report 或 World mutation 证明。Endpoint/edge 失效只取消受影响 pending traffic，
不删除组织、无关 traffic 或 command relation；恢复后需要重新发送。

Link owner 的 process-local `snapshot`/`restore`/`fork` 覆盖已支持的完整 transport closure：
端点、直连边、固定路径、可用性、pending payload、TTL/delay、counter/receipt、sequence、
clock、seed 和 Python RNG。Payload 只接受 scalar/bytes、tuple/frozenset 及递归不可变
frozen dataclass；mutable array/map、可能别名 mutable map 的 proxy 与任意 model object
显式失败。Checkpoint 是 opaque、非序列化 history，不是当前 command grant；restore 先验证
再替换，不接纳不同 topology 或 closed owner，可在旧 owner 关闭后恢复历史 transport，
但 receiver/current authority 必须重新独立检查。
Frozen dataclass 继承的 non-field slot storage 不在字段 closure 内时显式失败；
完整递归不可变的 field-only slot payload 保持支持。

这**不是 Joint/Agency runtime checkpoint**。Delivered inbox、roster cadence/held output、
private model、current assignment 和 native World state 仍有各自 owner。
`ScriptedJointRuntimeConsumer.snapshot()` 对缺失 closure 显式失败。Incumbent succession、
host/embodiment migration、一般 relation state 和 information-distribution grant 仍是
#549 未完成目标，不因 transport 测试变成已实现或 N/A。

AG-2/3 的当前证据仅覆盖 command routing、opaque transport 与实际 decision/submission 接缝，
不是 persistent position/incumbent/appointment 或 information-access owner。后者仍需明确
identity、appointment/succession 与领域 report/permission 合同和真实 Air/Naval parity。
AG-6 仍需协调 inbox、scheduler/private Policy 与 native continuation；link-only history
刻意不冒充该实现。#549/#564 保留这些 owner 任务，#643 是局部 runtime 修复而非组织级验收。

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
