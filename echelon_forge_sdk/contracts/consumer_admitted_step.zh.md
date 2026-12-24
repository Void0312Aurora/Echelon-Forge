# 已准入选定 Native step 状态

English: [Selected admitted Native step status](consumer_admitted_step.md).

[纯值完成契约](consumer_completion.py)与[嵌入式 adapter](../../python/simulation/consumer_completion.py)
支持普通房间选定 episode 的一个实际 owner 所签发的效果前准入记录：

- 能力族：`session_lifecycle`
- 服务引用：`ef.runtime.ordinary_room_temperature.admitted_step_status`
- 版本：`1`
- 部署：仅嵌入式，调用方串行化。

该服务补充既有[当前完成状态](consumer_completion.zh.md)。可信 Native 所有者
选定真实房间及 episode；复用既有[facade 执行边界](../../src/runtime/facade/runtime_facade_command_api.cpp)，
不另建执行机制。消费者只获得持有式读取路由，不获得准入、执行、取消或释放
所有者记录的控制权限。

## 所有者生命周期和范围

1. 可信 owner 使用实际当前 Native 引用调用 `admit_selected_room_step(episode, source)`。
   owner 验证相同真实选定源及先前发布，在效果前保留不重用的正数请求序号和一个
   槽位，不执行模拟推进。槽位已占用时拒绝新准入。
2. 可信装配调用 `create_room_step_status_host(runtime, source, request)`，只解析
   精确保留的 owner 请求和源。关闭 Host 或 reader 不释放 Native 记录。
3. 只有可信 owner 可用精确 pending 请求调用 `execute_admitted_room_step(request)`。
   Native 在进入既有推进机制前再次验证效果前边界。既有 step 不隐式执行该请求。
4. 精确 pending 预留过期、退役或明确取消时不进入其执行边界。实际 Native 异常
   仍传播并退休预留，效果处置不可用。不自动重试。
5. Native 槽位在后续发布、episode 退役或 reset 后保留 owner 签发的终态身份及状态。
   可信 owner 仅在非 pending 后精确释放；不静默替换或驱逐。新槽位使用不重用的
   episode-local 请求序号；耗尽则拒绝。

调用方必须串行化对整个 Native 所有者的访问。本服务不是 lease、持久化存储、
异步操作监督器、通用关联查询或跨进程权威。

| Native 记录状态 | 准入 | 进度 | 终态身份/结果 |
| --- | --- | --- | --- |
| 已准入，尚未执行 | `ADMITTED` | `PENDING` | 无 |
| 实际精确成功新发布 | `ADMITTED` | `TERMINAL` | owner 结果身份及含实际下一发布索引的 `PublishedRoomCompletion` |
| 精确请求未进入执行 | `ADMITTED` | `TERMINAL` | owner 结果身份及 `RoomStepNotExecuted` |
| 同步执行已结束，未获得合格发布 | `ADMITTED` | `STATUS_UNAVAILABLE` | owner 终态结果身份，不断言效果结果 |
| 先前持有的精确记录已释放 | `UNKNOWN` | `STATUS_UNAVAILABLE` | 无，原分离式选择仅用于上下文 |

每个实际准入 Native 请求在本身操作结束后具有一个 owner 签发的终态身份。
不可用记录的身份指向实际 owner 的限定判定，而不是声称已发布结果或推断效果
完成。原 `runtime_result_ref_is_current` 和 `runtime_request_ref_is_current`
仍只检查当前成功房间结果发布。`NOT_EXECUTED` 表明该精确请求没有进入执行，
不否定独立 owner 操作的效果。`OUTCOME_UNAVAILABLE` 不判定失败、回滚、
partial 或 commit 状态。释放记录不否定先前准入。分离身份或构造等价值无法
授予 owner 权限或生成权威状态。

实际选定 owner 的有界本地持久化及恢复由[独立持久协议](consumer_durable_steps.zh.md)提供。
仍保留跨 owner 通用效果前准入、多 pending 并发、通用取消、通用持久化终态历史/
重连恢复（包括进程死亡）、任意操作路由、partial/commit/失败/效果权威判定、
中断恢复、远程 operation/wire/ABI 等门槛。本范围仅为复用现有执行机制的一个
选定中性 Native step 的有界内存精确状态，并非完整 `ConsumerOperationAccess`。

测试：[分离状态契约](../../tests/architecture/runtime_contracts/test_consumer_completion_contract.py)
及[真实 Native 准入、成功、reset、过期、未执行、失败及释放](../../tests/runtime/bindings/test_consumer_admitted_room_step.py)。
