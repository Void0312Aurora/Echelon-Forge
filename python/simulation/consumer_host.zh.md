# 可信嵌入式只读 Host 与本地 Session

`EmbeddedReadHost` 是面向**显式预绑定的实际 owner 与确切服务合同**的本地访问适配器，
由调用方串行化全部访问。它不拥有 World、Runtime、能力目录、provider 注册、通用 owner
选择、授权或 operation ledger。本轮实现推进
[Consumer Host RFC](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)
的局部进展，不代表其余 Host 能力已经可用。

## 合同与 owner 组装

纯标准库的 [Host 合同](../../echelon_forge_sdk/contracts/consumer_host.py) 区分 `ConsumerHostAccess`
（mode 与 attach）、可信 owner 侧 `ConsumerHost`（可关闭该 Host 访问边界）、
`ConsumerSession` 和 `SelectedReadService`／`SelectedReadSession`。实际本地 session 仅由 Host 创建，
具体构造器为内部实现。`ConsumerServiceSelection` 包含确切 family、
合同引用和版本；它不是实体引用、访问权限、租约或 principal 身份，也不会发现或选择 owner。

可信组装方先独立选定实际 owner 和经审查的合同。单服务继续支持原有 `EmbeddedReadHost(selection, open_service)`。
对于多个各自独立的确切服务合同，以同一 Host 实现显式组装：

```python
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost

host = EmbeddedReadHost(bindings=(
    EmbeddedReadBinding(room_selection, open_room_reader),
    EmbeddedReadBinding(record_selection, open_record_reader),
))
```

每个 `open_service` 都是 owner 侧 factory，每次 attach 返回绑定于同一选定 owner／合同、可以独立关闭的新 reader。
Host 将非空输入复制为不可变的确切 selector map，在任何 factory 调用前拒绝重复的 family／reference／version；
即使两个实际 owner 都支持同一合同，在没有独立 owner 选择与准入的场景下也不能消除歧义。
不存在默认路由、近似版本、fallback、动态注册或 provider discovery；两种构造形式不能混用。适配器不能独立证明任意 factory
具备 EF owner 权威或语义；actual service owner 继续负责 currentness 与精确来源校验。
具体实例见 [实际 room owner](consumer_room.md)。

## 访问与生命周期

嵌入式消费者使用 `host.attach(selection)` 显式请求确切 family、引用和版本。Host 在创建 reader 前
拒绝不匹配的选择，检查所返回的 reader 独立、属于 embedded mode 且匹配合同，然后执行一次同步的
实际 owner 读取作为 preflight。该读取不作为 attach 的返回 observation 或 operation receipt。
失败时传播错误，仅关闭本次失败的新 reader。不会根据 attach 合成 owner、权限、请求／结果 identity、
异步提交或持续有效性保证。

同一 Host 可具有多个预绑定合同，但**每个 session 仅访问被选定的一个服务**。
`session.service(family, contract_ref=..., contract_version=...)` 只路由该合同。每个 session 具有
自己的可撤销读 wrapper，不暴露原始 provider；同一确切路由返回同一个 wrapper。
读取另一服务需在同一 Host 中显式 attach 另一 session；不同领域读取结果继续具有各自语义，不扁平化为统一状态、交易或一致的跨 owner snapshot。
`SelectedReadService` 的运行时结构检查只用于路由后的类型收窄，不用于证明 owner qualification 或授权。
每一次 `read` 都由实际 provider 执行 currentness 校验；过去的成功不能证明未来新 publication 或 owner 仍有效。

单服务 session 与其 reader 的任一关闭操作都会撤销该 session 的所有本地读 wrapper、释放该 adapter，
但不影响其他 session 及服务绑定。preflight 拒绝或已选来源失效不会触发其他服务的 factory、替换 owner scope 或撤销其他 reader。
已关闭 session 从 Host 的活动集合移除。可信 owner／组装方关闭 Host 后，拒绝新的 attach，
撤销所有服务下剩余的本地 session，释放 factory map；**不会**隐式关闭底层 World／Runtime。重复本地 close 是幂等的。
意外 provider 异常向调用者传播；provider close 失败不会恢复已撤销路由，Host 继续撤销其他本地路由后传播关闭异常及其上下文。
这只证明本地撤销，而非任意 provider 清理成功。`closed` 指本地路由生命周期，而非 owner／来源 currentness；
在外部保留并关闭 factory 创建的 provider 不属于受支持的组装行为。

attach、route、read、close 与全部底层 owner 操作必须在调用方串行化且不可重入的条件下进行。
这里仅有同一可信进程中的独立本地 reader 生命周期，不是认证、安全 capability handle、并发 session、
持久 live access 或传输复用；Python 属性与 Protocol 不隔离不可信代码。

## 仍待实现的 Host 与 operation 职责

通用 provider discovery／selection、World 创建、动态或状态化的 provider／owner 组装、同一合同多 owner 消歧、
多服务 session、跨 owner 一致操作、principal/session 准入与授权、
租约及控制权限、owner 生命周期与时钟控制、并发访问、远程 attach/detach/reconnect、并发撤销、
崩溃或断连恢复及隔离仍开放。`ConsumerOperationAccess` 和 `ConsumerOperationStatus` 仍只是 held 声明，
没有通用 operation admission、correlation/deduplication、持久状态、取消、执行 commit 或恢复实现。
已有 owner request/result 引用只能作为选定来源证据，不代表新的 consumer operation。
领域 owner 继续拥有领域访问与 effect 的职责。

## 验证范围

[`test_embedded_consumer_host.py`](../../tests/runtime/bindings/test_embedded_consumer_host.py)
使用实际 Native ordinary-room owner，验证确切路由、两个调用方串行化 reader 的独立生命周期、错误 owner 及失效 scope、
过期 selected result、关闭隔离、preflight 失败清理、factory 元数据不匹配及重复 reader 拒绝、异常传播和本地路由撤销。
Host 关闭后 owner 仍然存活。实际多服务测试
[`test_multi_service_consumer_host.py`](../../tests/runtime/bindings/test_multi_service_consumer_host.py)
将 [room](consumer_room.md) 与 [neutral text record](consumer_record.md) reader 组装于同一 Host，通过既有嵌入式客户端调用两者，
验证 selector 重复拒绝、不可变绑定集合、跨服务 session／connection 关闭、失效来源隔离、错误或重复 reader 拒绝与跨服务清理异常。
这里只验证两个实际 owner 的明确预绑定，不代表通用 provider 或多 owner 一致性模型。
本验证不证明持续或并发 owner access、通用协议、安全、独立发布、operation status 或远程传输。
