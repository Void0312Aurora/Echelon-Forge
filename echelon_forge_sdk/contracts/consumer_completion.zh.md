# 选定 Native 完成状态

English: [Selected Native completion status](consumer_completion.md).

[纯值契约](consumer_completion.py)及[实际嵌入式所有者路由](../../python/simulation/consumer_completion.py)
提供一个独立选定的 Native 普通房间成功操作的同步状态读取。
它与[本地读尝试元数据](../../python/simulation/consumer_host.zh.md)（包括持久化本地元数据日志）
不同。本地读尝试 ID 不是 Native 已准入请求 ID，查询状态也不会执行或重试原操作。

- 能力族：`session_lifecycle`
- 精确服务引用：`ef.runtime.ordinary_room_temperature.selected_completion_status`
- 版本：`1`
- 部署：仅嵌入式，调用方串行化访问。

## 实际权威与范围

既有 Native `RuntimeFacade::step_batch()`（[所有者源码](../../src/runtime/facade/runtime_facade_command_api.cpp)）
本路径不在产生效果之前签发公开请求引用。所有者只保留内部尝试序列，执行已有的
操作；只有在当前 episode 中，实际选定房间恰好完成一次新发布时，才同时签发
公开请求及结果。下一次尝试会退役前一完成结果。
[Native 精确结果验证](../../src/runtime/facade/runtime_facade.cpp)
要求匹配同一个房间、当前 episode 和发布。

可信装配方提供实际的
[`RoomTemperatureObservationOwner`](../../python/simulation/room_temperature_observation.py)，
其房间及结果由所有者所签发的 `RuntimeEntityRef` 及 `RuntimeResultRef` 独立选定。
服务复用既有精确源及发布验证。仅选房间、错误或不再有效的结果选择、
不兼容契约均在新装配时拒绝。本状态路由不接受任意调用者传入的身份或关联号，
也不向消费者暴露底层 facade 或观察所有者。

可信装配调用 `create_room_completion_status_host(selected_owner)`，通过
`ROOM_COMPLETION_STATUS_SERVICE` 精确选择附加 session，取得对应的
service 后调用 `read()`；关闭 Host 或局部 reader 时释放该本地访问。

每次调用复用真实 Native 选定结果及房间读取验证。不可变返回值包含完整的分离式
entity、request 与 result 身份，使用已有
[v1 规范值投影](runtime_identity_projection.py)，涵盖 host、boot、incarnation、
World、episode 及 request 引用，校验规范字节及嵌套关联。
身份投影自身不构成实时有效性、授权或签发证明。

| 实际观测到的条件 | 准入 | 进度 | 当前请求/结果 |
| --- | --- | --- | --- |
| 所有者确认精确选定的成功完成发布 | `ADMITTED` | `TERMINAL` | 精确 Native 请求与 `PublishedRoomCompletion`（同一选定结果及实际发布索引） |
| 已持有的精确结果路由不能再验证当前发布 | `UNKNOWN` | `STATUS_UNAVAILABLE` | 无；保留原分离式选择，仅用于上下文 |

此处 terminal 严格指 Native 选定完成边界的成功发布，并不证明每个底层效果、
通用批量操作结果、结果载荷读取或 Policy 准入。对应的观测数据仍由
单独选定的[房间读服务](../../python/simulation/consumer_room.md)提供。
原成功状态在所有者失效后仍是历史读值；后续不可用状态不否定过去的准入，
不表明效果失败或回滚，也不会替换为其他结果。意外实现异常继续向调用方传递；
本地关闭以明确的局部访问拒绝呈现。关闭只释放对应 adapter，不影响独立 session
或共享所有者。调用方仍须串行化对整个 Native 所有者的访问（包括 reset、
step、resize 及其他 adapter）。

## 仍保留的所有者门槛

这是一个实际选定完成结果的当前状态路径，不是通用
`ConsumerOperationAccess` 的完整实现。效果前准入的单一实际保留状态由[独立选定服务](consumer_admitted_step.zh.md)支持；本服务不宣称通用效果前准入、
从关联号查询权威请求、pending/failed/interrupted 终态判定、重试与幂等权威、
请求取消、持久化 Native 结果历史或重连恢复、commit/partial 判定、
远程服务、通用跨所有者操作或 wire/ABI。以上仍需真实所有者 API 与证据；
已有本地读尝试日志不能补造这些所有者事实。

测试：[隔离纯值契约](../../tests/architecture/runtime_contracts/test_consumer_completion_contract.py)
及[实际 Native 所有者和 Host](../../tests/runtime/bindings/test_consumer_completion_status.py)。
