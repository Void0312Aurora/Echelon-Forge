# RFC #636 — 权威 World 步位置：所有者迁移及验收

English: [Authoritative World step position: owner migration and acceptance](rfc636_authoritative_world_step_design.md).

**状态：HELD；所有者步位置基础已实现，完整迁移及验收尚未完成。**
现有[选定 Dynamics/时间事实契约](../../../../echelon_forge_sdk/contracts/consumer_time.zh.md)
能够读取普通房间所属 World 实际已过仿真时间，但 v1 明确令 world_step_index 不可用；单独商定的 v2 投影读取可选实际所有者计数。
#636 原始 WP2/WP3/WP6/WP7 全部范围（包括通用权威时间、步位置、barrier 与 Window Coordinator）
保持不变。本说明专门明确其中 World 步位置门禁的 Native 前置要求。

## 现有位置不能直接互换

| 已有所有者/路径 | 实际事实及限制 |
| --- | --- |
| [SimulationKernel reset/step](../../../../src/core/engine/simulation_kernel.cpp) | 实际方法使用 ecs.progress 与 ecs_reset_clock，检查 active、未完成状态及推进前后的 reference failure。现用 Flecs 仅重置已过时间，**不重置**生命周期 frame_count_total；后者不是 episode 步位置。 |
| [Exact-stage/replay](../../../../src/core/engine/exact_stage_inventory.cpp) | Direct stage、手动 frame begin/end 和 replay 时间恢复能够改变/推进 Flecs frame，却不等同于完整 World 推进。普通房间 reference profile 不准入这些开发路径。 |
| [Flecs CPU backend](../../../../src/runtime/facade/internal/flecs_cpu_backend.cpp) | native_step_sequences_ 仅在整个批量 advance 成功后增长，只在显式 backend reset 重置，不随 batch setup 或单 World layout setup 重置。无法代表 isolated/selected step 或失败 dispatch 的部分推进。 |
| [World batch runtime](../../../../src/core/engine/world_batch_runtime.cpp) | 批量、选定、隔离步均汇聚于 SimulationKernel::step，setup/layout 与显式 reset 汇聚于 SimulationKernel::reset。失败批量禁止隐式继续，isolated 恢复不代表整体批量恢复。 |
| [Native state codec](../../../../src/core/engine/native_world_state_codec.cpp) | clock.v2/v3 序列化**调用者传入**的 step/barrier；clock restore 设置已过时间、步长及 v3 frame count，却不恢复实际已提交步所有者；World restore 独立于 clock restore 退役 owner incarnation。reference 房间完整 State Transfer 未准入。 |
| [Snapshot/branch owner](../../../../src/runtime/facade/runtime_facade_native_owner.cpp) | 子 branch 单独保持步值；legacy snapshot facts 使用 event_cursor = step，branch clock 序列化使用 step + 1 作为局部 barrier 占位。两者都不是可靠事件或调度器/barrier 证据。 |

房间发布索引是实体局部事实，可能在 World 已推进后才从零开始。发布位置、已过时间与步长之商、
生命周期 frame、branch-local step、Window、输入接受及 barrier 为不同事实，不能相互推算。

## 依赖顺序及实施

1. **Native 步所有者。** 定义为 episode lineage 内已经提交的、完整的维护中固定 World 步计数，
   不是方法调用或 ECS frame 数。实际 kernel 在既有 composition operation 内维护一个与 generation
   绑定的位置。真实 reset 完成后才取得零；可能失败的 reset mutation 前令证据不可用。
   effect 前检查耗尽；完整 step pipeline 及 reference/boundary 检查通过后仅递增一次。
   局部、未知或未成功推进使证据失效，不能返回过期位置、假设回滚或伪造步；保持既有失败语义。
   手动 trace/direct/raw/replay 及单独状态替换须另有明确 step 准入或使证据失效。
   现有 core batch/selected/isolated 均须使用同一所有者；shutdown 或不存在 owner 时拒绝。
2. **精确生命周期及 codec 准入。** 经评审扩展既有 clock 序列化，使用明确版本、
   由实际所有者产生的 step 字段及 restore transaction/identity 边界。Legacy v2/v3 在既有迁移
   准入范围内保持兼容，但本身不能认证新位置：须核对可信元数据，否则保持不可用。
   缺乏来源的独立 clock/world 改变（包括 clock-only restore）不能重新认证计数。
   合规 coherent clone 在**新**精确 World owner 下继承来源 lineage 的步位置并独立推进；
   reset 建立零位置的新 episode。畸形、局部或未准入恢复不认证计数。
3. **闭环所有权迁移。** 维护中的 backend snapshot 与 branch 消费者改用同一实际所有者，
   协调脱离 legacy facts，且确认无合法消费者后退役冗余内部步计数。
   保留独立 branch horizon 与迁移限制。不能借步迁移改变 event_cursor 或 barrier 语义；
   可靠事件和 Window Coordinator 各需独立的实际 owner commit facts。
4. **Consumer 准入。** 仅公开精确当前 RuntimeWorldRef/generation 或独立选定的普通房间/
   source/publication，检查 provider、pipeline/owner 健康、生命周期及计数有效性。
   不暴露 raw ECS 或任意调度操作。未知 provider 拒绝，未验收的脱离 step 为 None。
   受限的 MechanismReferenceV1 普通房间可以独立验收，但不代表通用 State Transfer、
   全 provider 或 barrier parity。宣称新通用 World step 能力前须完成统一 owner/codec 迁移及适用验收。

## 当前所有者基础实现

Kernel 现在在既有 composition operation 内保有可选的权威 World 已提交步位置。
没有存续 raw Flecs lease 的完整 reset 建立合法零；完整正常步仅对有效 lineage 加一。
effect 进行时位置不可用；失败或不确定推进、未经准入 raw/manual stage 访问、
独立 replay-time 修改、实际 legacy World/clock/RNG/settings 恢复均使位置失效。Flecs const-world
lease 也并非不可变能力，所以原始 lease 保守地使该 episode 位置失效；仍存续 lease
使重入 reset 不得认证新位置。Batch helper 沿用故障门禁；普通房间 Native 读取
沿用 elapsed time 的精确 generation/source/publication 准入，不从发布计数推算。
既有 SDK v1 time route 仍返回 None；单独商定的只读 v2 路径仅投影此精确实际 Native 计数。

维护中的进程内 Native clone 现由 `NativeWorldStateCodec` 所有者完成同一 four-shard
transaction：捕获实际来源 lineage、incarnation 和 canonical World/RNG/clock/settings，
在新恢复的 child incarnation 上恢复、重新导出核对各 shard 及实际组合投影。
codec 原有 canonical logical identity 直接用于 source/child entity remap，不再为名字映射
暴露 raw Flecs lease。仅完整核对的实际 owner transaction 可继承已知步位置；未知来源
在 clone 后仍未知。既有 clock codec 保留独立 legacy step/barrier 参数，但这些参数不认证计数。
未准入 transfer profile 在捕获前拒绝；准入后若 World serialization 失败则撤销不确定步证据。
普通房间 reference profile 仍不支持 Native State Transfer。中性空输入 branch 能独立推进且
不暴露 raw lease；其他仍暴露兼容 raw capability 的 branch/兼容读取尚不认证。

这不是统一迁移：legacy snapshot/branch step 计数、event 和 barrier 字段仍独立不变；
可移植版本化 owner-derived state-transfer 元数据和跨进程准入、其他内部可信读路径、
通用 provider/time/visibility 及原始全部验收仍为 HELD。不新增通用 SDK 支持宣称。

## 实际验收门禁（所有门禁继续适用）

| 层级 | 必须取得的证据 |
| --- | --- |
| Kernel | 构造/重置在新精确 identity 下合法零；变更步长时完整步每次仅增一；非法 preflight、取消及只读操作不推进；注入 failure/局部 effect 不认证位置；耗尽在 effect 前拒绝。 |
| Batch lifecycle | 曾推进后的 setup 重置每个重建 episode；单 layout/reset 只影响该 World；selected/isolated/full-batch 仅推进实际目标；失败批量访问拒绝，单独验证显式健康 sibling 恢复；resize 缩减/再添加拒绝旧 generation，保留 World 维护实际位置。 |
| 来源与 World | 在 core World 已有步之后 spawn 实际中性房间，房间 publication 为零、World 步位置非零；无发布或步长重建。 |
| State Transfer | 实际 owner-derived codec 在新目标 owner 下通过 clone/checkpoint/branch/fork 往返步位置并独立推进；合法旧 bytes 不意外认证传入 sequence；畸形/部分 restore、独立 clock/replay 使位置失效或未认证，替换后旧 owner 拒绝。 |
| Consumer | 精确当前来源及预期发布；重复/无 effect 取消；过期/外部/generation、关闭/失败/未知 provider 拒绝；已过时间与步位置分离；重新构建 Native 双包的安装 probe 验证声明路径。 |

使用实际 C++/bindings 所有者入口及既有故障注入，不使用 Python 替身。
重新运行实际 State Transfer、branch、batch 恢复、架构/兼容门禁、双包安装及适用 provider/platform
验收；局部实际 fixture 不能关闭 WP2/WP3/WP6/WP7 全部范围。
