# 选定 reference trace 的历史遍历与比较（Consumer SDK #636）

[English](consumer_history.md)

`replay_offline` 能力族中的 `echelon_forge.experiment.recorded_trace_history`
版本 `1` 是准确的 Embedded 只读合同。在既有 [Experiment 证据读取](consumer_evidence.zh.md)
基础上增加 detached 引用历史遍历；不是通用历史状态、播放或可执行 replay。
可信 EF 装配方预选单一 `RecordedTraceSelection`（source 标签、raw SHA-256、
owner manifest digest、branch digest）和本地文件。Consumer 不可借此直接提交路径、
任意选择分支、取得 owner 或扩大权限。

[实际 Experiment owner 适配器](../../python/experiment/consumer_history.py)
与既有 evidence service 共用同一实际 [TraceManifest owner](../../python/experiment/trace.py)
验证入口。每次 Host attach 预检及 read 都核验精确字节、owner 解码、规范重编码、
manifest 和分支语义 identity；还要求声明的 maintained reference backend profile、
`toy` 或 `synthetic` evidence label。声明并非发布者认证或 production 权威；仅可信、
调用方串行、预选本地普通文件。适配器不触发 receipt、runtime operation、World 修改
或 native state codec。

[纯 SDK 合同](consumer_history.py) 无 EF 反向依赖。`RecordedTraceHistory` 是
已选**整个分支**的 detached 不可变引用投影，包括 session/policy identity、原始证据
标签、分支 lineage（label、parent digest、depth）及 origin step。Transition 行保留
owner transition digest、源/目标 snapshot 引用、provenance 及声明终止，不复制 action/
reward payload、推断缺失状态或冒充通用事件。既有 `TraceProjection` 面向学习/评估的
seed split、非空 transition 与用途 gate 不适用于历史浏览；不为了复用而伪造 split
或丢弃空分支。

## 本地分页与明确覆盖范围

| View | 已记录的半开区间 | 行 |
| --- | --- | --- |
| `TRANSITION_RECORDS` | `[origin_step, origin_step + transition_count)` | 精确 transition digest、源/目标 snapshot 引用、声明终止及 provenance。 |
| `SNAPSHOT_REFERENCES` | `[origin_step, origin_step + transition_count + 1)` | Origin 和每个 transition 的已记录 target 引用，不含 snapshot payload。 |

实际 owner 验证通顺链及分支可达性。区间仅描述当前选定文件中记录的行，不是全
World 时间/完整历史。空分支为零 transition 和一个 origin 引用；范围以外明确
`OUTSIDE_RECORDED_RANGE`，不是零值或实际运行事件缺失的证明。坏链由实际 owner
拒绝，不填补 gap。exclusive end 可用作读完的 cursor，产生空页；不裁剪或自动改选。

`history.page(kind, limit=..., cursor=...)` 返回不可变 typed rows、选定来源、view、
记录区间、起始 step 及下一 cursor。`cursor_at(kind, step)` 允许明确区间内 seek。
Cursor 绑定完整 source/manifest/branch 及 view；错域拒绝。
`RecordedHistoryError` 区分无效本地 query、错 cursor scope、记录范围之外及不兼容
比较来源，不是 runtime/owner outcome 或授权。Cursor 只是调用方可构造的本地位置。
`limit` 仅限制本地每页行数，不限制实际 owner 文件读取/整个分支物化；后续分页不读
文件或调用 owner。不存在 live stream、backpressure、retention lease、reconnect
或跨 release resume。选定来源变化后后续实际 provider read 拒绝，既得 detached
数据仍可读取；关闭 connection 不改变历史来源。

## 同一精确 manifest 比较

`compare_recorded_snapshot_references(left, right, limit=..., cursor=...)` 要求同源
标签、raw/semantic manifest identity、session/policy identity 及 evidence label。
可信装配可在两个独立单一选择 Host 读同 manifest 不同分支（不会让同合同的歧义
绑定被静默选择）。只按双方已记录 snapshot step 区间交集对齐；page 保留双方范围、
共同范围、引用对以及绑定**有序**两完整选择的 cursor。无交集明确
`shared_span=None` 与空行，不算相等或不等。仅在单方有记录时不补值或移位。
`same_reference` 只是对应 step 已记录 reference digest 等同，不是物理 state 相等、
因果效果、指标等价、跨实验 comparable 或 runtime 可重复性。

## 验收及保持的完整目标

[`tests/experiment/test_consumer_history.py`](../../tests/experiment/test_consumer_history.py)
使用 actual maintained `ReferenceSession` 中性 canary，覆盖 root、空分支、非零 origin、
引用分歧/重合及无交集 siblings；验证实际 owner identities、跨度、typed paging/seek/end、
不补值、错来源/分支/view/cursor、profile/chain/pin 拒绝、同一 manifest 比较、真实
Host attach、来源变化及 connection close。既有 `consumer_evidence` 回归继续验证共用
owner gate。

现有 native neutral record service 只拥有选定当前记录、实际 World attachment 和
copied-from provenance，未提供通用 checkpoint archive 或 Consumer state codec。
因此 WP4 role/view/visibility/revocation；WP6 owner-published coherent snapshot/
event/telemetry/observation streams、retention/resume/gap/source-switch、记录来源发现、
资源闭包、历史状态与时间、播放；WP7 native state closure、restore/remap/branch/
execution、experiment 生命周期、RunReceipt、可重复性及 batch/learning 仍须满足
原 owner 验收要求。窄切片不替代、不减少原目标。见 [held boundaries](consumer_services.py)
和 [passive evidence owner gates](consumer_evidence.zh.md)。
