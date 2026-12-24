# 选定 Native 准入的持久化与恢复

English: [Durable selected Native admission and recovery](consumer_durable_steps.md).

本地选定历史与[实时 Native 准入状态](consumer_admitted_step.zh.md)及本地读尝试日志
不同。它保留中性普通房间 Native step 的实际 owner 准入、执行边界意图与实际终态判定。

- 能力族：`session_lifecycle`
- 精确服务引用：`ef.runtime.ordinary_room_temperature.durable_step_recovery`
- 版本：`1`
- writer：可信、调用方串行化的 embedded owner 装配。
- recovery：仅 SDK 的选定本地文件查询，无 Native owner。

## 所有者协议

[可信 writer](../../python/simulation/consumer_durable_steps.py)复用真实 Native
选定 step 的 admit/execute/status/release，可信装配提供已有当前房间、episode，
独立选定日志 UUID、精确 Native 源规范投影、容量（1–4096 条）及本地路径。
仅独占创建，不覆盖或附加旧历史。**不支持 writer 重开或恢复执行。**

1. `admit()` 预留实际 Native 请求而不产生效果，验证 owner 保留的 pending 状态，
   提交其精确分离式源、请求与先前发布位置。只有持久提交成功后才确认引用。
2. `execute(reference)` 仅接受当前精确管理、已确认的请求；进入既有 Native 效果边界
   之前必须提交执行意图。持久化失败或不存在精确已准入记录则不推进模拟。
3. wrapper 读取真实 Native 保留的终态身份及 owner 处置，提交终态记录成功后
   才调用实际 owner release。Native 执行异常继续传播；若实际终态可用，先提交
   终态。不会从异常、超时或客户端关联号合成结果。
4. 也可使用 `cancel_before_execution(reference)` 调用真正的 Native owner 执行前
   取消；提交精确未执行终态后才释放槽位，不创建执行意图。
5. 不静默驱逐历史、不重执行旧请求。容量拒绝发生在 Native 准入前，随后请求
   由 owner 签发且 episode 范围内不重用序号。

Native 准入后或后续边界的存储失败会永久故障封闭当前 writer。仍持有的 Native
槽位隔离，不自动释放、取消或恢复。若终态提交成功但释放 owner 失败，该
持久终态仍保留，writer 仍故障。关闭 writer 仅关闭本地日志及状态访问，不销毁
Native owner 或释放其未完成槽位。

可信装配须独占管理上述请求并串行化对整个 Native owner 和日志的访问；
原始 Native API 仍独立支持既有调用。**不宣称此协议外的任意 Native 操作均记入
日志。** 不向 SDK 消费者授予 owner 执行或取消权限。

## 精确恢复

[纯值契约](consumer_durable_steps.py)及[仅 SDK 的 reader](consumer_durable_step_files.py)
复用现有 Runtime 身份规范投影，不另建请求/结果身份机制。先前已确认的
`DurableRoomStepRef` 包含独立选择的 `RoomStepJournalSelection` 和精确
`SelectedRuntimeStep`。调用方独立提供期望，不从日志自行发现或信任选择。
用 `RoomStepRecoveryReader(path, selection=reference.journal)` 后调用
`recover(reference)`，结束后关闭 reader。

| 持久阶段 | 准入 | 进度/结果 |
| --- | --- | --- |
| `ADMISSION_DURABLE` | `ADMITTED` | `STATUS_UNAVAILABLE`，无持久执行意图、终态身份；不声称仍实时 pending |
| `EXECUTION_INTENT_DURABLE` | `ADMITTED` | `STATUS_UNAVAILABLE`，效果可能已开始或完成，无持久终态；不重试或继续执行 |
| `TERMINAL_DURABLE`，实际 `PUBLISHED` | `ADMITTED` | `TERMINAL`，实际 owner 结果身份及精确下一发布索引 |
| `TERMINAL_DURABLE`，实际 `NOT_EXECUTED` | `ADMITTED` | `TERMINAL`，精确请求未到达其自身执行边界 |
| `TERMINAL_DURABLE`，实际 `OUTCOME_UNAVAILABLE` | `ADMITTED` | `STATUS_UNAVAILABLE`，实际 owner 签发的终态身份，不断言效果结果 |
| `NOT_RETAINED` | `UNKNOWN` | `STATUS_UNAVAILABLE`，无 owner 事实 |

持久意图不证明 Native 调用已经发生。实际 Native 成功发布之后、持久终态提交
之前的进程丢失必须恢复为不可用，而不是重构成功或开始新执行。既有持久终态
跨 owner reset 或进程死亡保留为分离历史证据，不代表当前性、权限。检测到的
损坏、选择不匹配、锁失败或缺失文件为明确日志不可用，不是操作拒绝或结果。
在可信文件边界内，选定记录缺失无法区分逻辑删除与未保留历史；仍为
`NOT_RETAINED` / 未知，不推断任何执行效果，也不允许重试。

选定文件为可信本地 SQLite，rollback-journal 模式，`synchronous=EXTRA`。
writer 依赖 SQLite 成功持久提交契约及受支持的本地文件系统/存储行为。
recovery 只打开精确已有文件，允许 SQLite 自身进行 hot-journal 回滚，然后以
`query_only` 查询，不暴露逻辑写操作。不是认证、防篡改数据库或远程存储，
不支持处理敌对文件，也不宣称经过所有掉电/硬件故障验证。当前验证真实硬进程丢失
（包括实际终态事务中断），而非所有文件系统故障。

仍保留 RFC 门槛：通用跨 owner 操作持久化及幂等性、多并发准入、owner 重启/
重新附加及丢失终态写入后的实际效果协调、远程准入/取消/恢复、通用 commit/partial
判定、分布式权威和跨平台发布资格。本协议仅建立选定有界本地 owner 证据及
明确未知效果恢复。

测试：[纯值契约](../../tests/architecture/runtime_contracts/test_consumer_durable_steps_contract.py)
及[真实 Native/SQLite 故障和独立仅 SDK 进程](../../tests/runtime/bindings/test_consumer_durable_room_step.py)。
