# 选定的被动 Experiment 证据（Consumer SDK #636）

[English](consumer_evidence.md)

这是现有[嵌入式只读 Host](../../python/simulation/consumer_host.py) 的有限实现切片。
纯 SDK [合同值](consumer_evidence.py) 不依赖 EF；真正的[读取适配器](../../python/experiment/consumer_evidence.py)
位于 Experiment owner。可信 EF 装配方在 Consumer attach 前选择准确合同、
本地普通文件路径和独立预期 pin。Consumer 不能借此提交任意路径或改变来源；
`source_ref` 是装配方逻辑标签，不是发布者认证、资源取得、路径限制或授权。

| 准确能力族 / 合同 / 版本 | 复用的实际 owner | 已验证的切片 |
| --- | --- | --- |
| `experiment_research` / `echelon_forge.experiment.input_lock_artifacts` / `1` | [InputLock 产物写入/读取](../../python/experiment/input_lock_artifacts.py)、[Experiment InputLock](../../python/experiment/resolved_input_lock.py) | 选定的未 join 规范 projection 字节及其不同的规范 native input payload 字节，分别核验独立预期 raw SHA-256。 |
| `replay_offline` / `echelon_forge.experiment.recorded_trace_manifest` / `1` | [TraceManifest owner](../../python/experiment/trace.py)、[Experiment 摘要及合同验证](../../python/experiment/contracts.py)，实际 [reference trace producer](../../python/experiment/reference_session.py) 测试 | 选定的规范 manifest 字节、原始声明 evidence label 和明确选定分支的记录引用端点及 transition 数量。仅验证 embedded 本地读取，不是离线包分发、播放或可执行 replay。 |

InputLock 现有路径读取器验证 projection schema 和规范字节，pair reader
验证 native 文件的原始字节与 owner input-lock identity 相同。由于现有
owner API 返回 candidate 而非原始文件，适配器将再次读取的 projection 与
已验证 candidate 的完整规范字节比较，并核验 native 字节仍匹配其 digest；
两者还须各自匹配独立选择的 pin。Projection 元数据可能变化而不改变 native
identity，因此两者不能互相替代。这里只接收 **未 join** projection；
`declared_status` 仅是 owner 文档声明值（甚至可声明 `completed`），不是执行
结果或可比较性、终态、持久签发证明；不 join 或签发 `RunReceipt`。

记录 trace manifest 的完整文件 raw SHA-256 与 owner 带 domain 的语义摘要
是两个不同事实；分支 digest 是第三个单独选择的语义引用。适配器调用实际
manifest decoder（检验 branch 可达性、所属 session、规范顺序和 transition chain），
并对完整规范重编码及原始文件作字节等同性检查，不自动修复字段、重排、补选
分支或重构状态。`final_recorded_snapshot_digest` 是最后记录 transition 的 target，
空分支则是 origin。它只是已记录引用，不是 state payload 或 live cursor。
整个 manifest 可被可信 Consumer 看到，不是分支粒度的 visibility 服务。原始
`toy`/`synthetic`/`runtime_candidate` evidence label 不会升级成 maintained runtime 权威。

每个适配器是独立、可关闭的本地 `SelectedReadService`。每次读取（包括 Host
attach preflight）都进行 owner 与独立 pin 核验并返回不可变精确字节；不匹配合同、
pin、缺失、owner 拒绝、不存在的分支或来源变化均拒绝，不回退、不自动刷新。
关闭 adapter/session/connection 仅撤销本地访问，不影响 owner、底层文件或已取得的
不可变数据。不承诺并发一致性、原子发布、不可信文件解析、任意路径 I/O、大文件
流式读取、持久存储服务及签名者权威。

## 后续 owner 门槛（原有完整目标不变）

以下均不能由此次读取切片证明。继续使用现有不可运行的
[held boundary](consumer_services.py)，不提供假成功或把 pin 当作权限；必须由实际
owner 接入和独立验证对应的能力，不缩减原 #636 验收范围。

| 工作包 / Concern | 下一 owner 责任与验收证据 |
| --- | --- |
| WP4 `InformationViewsBoundary` | Information/publication 与权限 owner 管理 role、visibility、source revision、scope/admission；不同 principal/view、一致 revision、stale/forbidden/absent 区别、撤销与跨 scope 不泄露验证。当前 neutral record 仍只是选定来源。 |
| WP6 `SnapshotEventsStreamingBoundary` | Native snapshot/publication、event/telemetry/observation owner 提供一致 barrier 与 cursor、retention/delivery；验证同 revision snapshot-to-change、可靠与采样/合并语义、顺序/重复/缺口/resume、有限队列/backpressure/reconnect/source-switch 与 visibility。 |
| WP6 `ReplayOfflineBoundary` | 实际 recorded-source 发布及 resource/manifest 闭包、记录 time/version、absence/gap，另行准入 playback 和 executable replay；确证持久重开、seek/range/gap/source-switch 和身份/资源闭包，不从 trace 引用推断 state 完整性。 |
| WP7 `StateTransferBoundary` | Native codec 与 World/Agency/clock/RNG/task/resource/Policy owner 的完整 scoped state manifest、明确兼容/remap，实际 deterministic native roundtrip/branch、baseline isolation、过期/不兼容/缺失/partial/unknown 结果。不以 ReferenceSession 内存分支代替。 |
| WP7 `ExperimentResearchBoundary` | Experiment input closure、Runtime 执行与持久 receipt/association owner，job admission、run/attempt/scope、生命周期/对账；实际 owner 生产执行证据、failure/cancel/recovery/restart durability 及可比较 metric/trace/artifact/input binding。不能由静态 InputLock 推导。 |
| WP7 `BatchLearningBoundary` | WorldBatch/failure-domain/data owner；成员 scope、失效/幸存者/reset fence、排序与 mask，一致输入输出、buffer layout/device ownership 和实际吞吐。Learning adapter 仅消费。 |
| `DiagnosticsEvidenceBoundary` | Runtime/operation/receipt/security owner 的 scope 证据发布；实际 bound receipt/durable artifact provenance、diagnostic release、结构化 failure/unknown。现有 receipt validator 和 synthetic fixtures 不是 production 签发服务。 |

## 验收

[`tests/experiment/test_consumer_evidence.py`](../../tests/experiment/test_consumer_evidence.py)
使用实际 Experiment builder、两件套 writer（中性静态 fixture）和实际 `hold`
reference session（非空 root、空 child）；验证精确不可变字节、独立 raw/语义 pin、
owner schema/chain 拒绝、只改 projection metadata、路径 alias/缺失/变化、owner
验证后再次读取故障、声明 status 不等于 receipt、非规范/重复字段拒绝、多 service
Host 预检及仅关闭本地访问。不宣称 actual native 执行、production receipt 或任意
记录格式得到验收。

## 独立协商的有界证据文件契约（版本 2）

可信 EF 组装端独立选择每一文件的原始字节摘要、准确长度以及正整数
单文件预算。预算在读取前检查，只读取普通文件，至多读取选定长度加
一字节。InputLock 文件角色仍须不同；实际 Experiment owner 对捕获
的同一份不可变字节运行现有规范解码及语义检查。保留版本 1。

SDK-only 的 `consumer_evidence_files.py` 只返回独立选定的原始字节，
不认定文档状态、分支语义或执行凭据。Owner 仍负责规范文档、
InputLock 身份、Trace 分支及链完整性验证。读取后文件发生变化不改变
已返回的 bytes；新读取拒绝变化后的文件。不提供路径发现、跨文件事务、
签名信任、RunReceipt 签发、通用回放或 Experiment 执行权限。
原始目标与其余 owner 验收要求保持不变。
