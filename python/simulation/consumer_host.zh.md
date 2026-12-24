# 可信嵌入式只读 Host 与本地 Session

`EmbeddedReadHost` 是面向**显式预绑定的实际 owner 与确切服务合同**的本地访问适配器，
由调用方串行化全部访问。它不拥有 World、Runtime、能力目录、provider 注册、通用 owner
选择、授权或权威 operation ledger。本轮实现推进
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
不存在默认路由、近似版本、fallback、动态注册、provider registry 或 owner discovery；两种构造形式不能混用。适配器不能独立证明任意 factory
具备 EF owner 权威或语义；actual service owner 继续负责 currentness 与精确来源校验。
具体实例见 [实际 room owner](consumer_room.md)。

## 访问与生命周期

可选的纯标准库 `ConsumerHostSelectionAccess` Protocol 为本地组装 Host 提供 `available_selections()`：
不可变有序的确切预绑定 selector tuple，而不是能力目录或 currentness 证明。该 inventory 不调用 provider，不检查 owner、World 或 principal。
选定的 provider 随后拒绝时 inventory 仍保持不变，实际 attach 仍必须通过 owner preflight。
关闭 Host 后拒绝 inventory 查询。调用者保留的 selector tuple 仅为元数据，不是 live 权限或凭证。
不具备此扩展的 Host 不推导 inventory。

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

attach、route、read、追踪读取与 close 及全部底层 owner 操作必须在调用方串行化且不可重入的条件下进行。
这里仅有同一可信进程中的独立本地 reader 生命周期，不是认证、安全 capability handle、并发 session、
持久 live access 或传输复用；Python 属性与 Protocol 不隔离不可信代码。

## 可选的有界本地读取尝试访问

可信组装方仅对已经审查过的、**脱离 live owner 的不可变读取值**开启 retention，例如已选 room 或 neutral text record。
在相应 binding 设置正整数 `retained_read_limit`；默认值 0 和原单服务构造方式保留原 `read()` 合同。
这是各路由显式的可信组装决定，不是消费者可调整的 quota、新 catalog capability、授权或 provider registry。

```python
from echelon_forge_sdk.contracts.consumer_operations import SelectedReadOperationAccess

host = EmbeddedReadHost(bindings=(
    EmbeddedReadBinding(room_selection, open_room_reader, retained_read_limit=16),
))
session = host.attach(room_selection)
reader = session.service(
    room_selection.family,
    contract_ref=room_selection.contract_ref,
    contract_version=room_selection.contract_version,
)
if isinstance(reader, SelectedReadOperationAccess):
    prepared = reader.prepare_read("summary-key", correlation="summary request")
    status = reader.execute_read(prepared.reference)
    known = reader.read_status(prepared.reference)
```

可移植的 [`consumer_operations`](../../echelon_forge_sdk/contracts/consumer_operations.py) 合同新增本地
`LocalReadAttemptRef`（新 session scope、确切合同、调用方 key）及 `LocalReadAttemptStatus`。
两者不是 owner request ref、权威准入、owner outcome、传输 identity 或权限凭证。
Key 仅对**同一选定 session 中的无参数读取**去重，correlation 为单独的调用者标签；二者均为不超过 128 字符的非空文本，严格匹配。
重复 key 返回已有状态及初始 correlation，后续 correlation 标签可不同。这不是可变请求 payload 的通用指纹或幂等合同。

| 本地观测 | 含义 |
| --- | --- |
| `PREPARED` | 本地保留名额，未调用 owner，也未获得 owner 准入。 |
| `INVOKING` | 本地同步读进入执行的内部状态。 |
| `READ_RETURNED` | 实际 owner guard 的读取已返回；保留历史不可变读值，不代表当下有效。 |
| `READ_REFUSED` | 实际 provider 的 `ConsumerRefusal`；保留原 reason 与本地 diagnostic，不推论成功。 |
| `CANCELLED_BEFORE_READ` | 取消尚未执行的本地预约，此尝试未调用 owner。 |
| `INDETERMINATE` | 意外异常已经向上传播，没有确立成功读取或权威失败／回滚。 |
| `NOT_RETAINED` | 本 session 未保留该 key；不调用 owner，不推论其他 session 状态。 |

`execute_read` 对 PREPARED 尝试仅一次调用既有实际 owner `read()`，保留真实返回值或拒绝。
尽管 attach 已经 preflight，实际读取仍然执行 owner guard。重复执行、查询及尝试取消已调用的读取均返回历史状态，
不再次调用 owner，也不校验 live currentness。预期拒绝明确记录；意外异常传播，并将该尝试记录为不可重执行的 INDETERMINATE。
无 timeout 推论或自动重试。普通 `read()` 保持可用；新的追踪读取必须显式使用新 key。仅支持调用前取消，
不提供 owner cancellation acknowledgement，不能撤销一次读取或改变 owner operation。
调用方继续负责全部访问串行化及不可重入。

配置值只限制**此 session 保留的尝试数量**，并非 byte budget、全局 session 上限或面对不可信方的资源限制。
在本地 session 生命周期内不逐出、替换或复用已完成／取消 key。达到上限后新 key 以 `READ_ATTEMPT_CAPACITY_REACHED` 拒绝；
错误的 session／selection 以 `READ_ATTEMPT_SCOPE_MISMATCH` 拒绝；同 session scope 的未知 key 返回 `NOT_RETAINED`，不保留或执行。
关闭 route、session、connection 或 Host 时在 provider cleanup 前撤销本地访问并丢弃 retained history，即使 cleanup 失败也不恢复。
已返回给调用者的脱离 owner 的值不会被收回，但也不代表当下 owner 有效性。新 attach 使用独立 scope，
不支持重连或持久恢复旧尝试。保留的 owner diagnostic 为本地信息，不代表远程 disclosure 合同。

## 仍待实现的 Host 与 operation 职责

通用 provider discovery／selection、World 创建、动态或状态化的 provider／owner 组装、同一合同多 owner 消歧、
多服务 session、跨 owner 一致操作、principal/session 准入与授权、
租约及控制权限、owner 生命周期与时钟控制、并发访问、远程 attach/detach/reconnect、并发撤销、
崩溃或断连恢复及隔离仍开放。`ConsumerOperationAccess` 和 `ConsumerOperationStatus` 仍只是 held 声明，
上述可选本地读取尝试不等于通用权威 operation admission、correlation/deduplication、持久状态、取消、执行 commit 或恢复实现。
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
本地读取尝试测试
[`test_consumer_read_operations.py`](../../tests/runtime/bindings/test_consumer_read_operations.py)
使用相同两个实际 owner 及 preflight，验证新 publication、record 更新后的历史读值、实际 owner 失效拒绝、无重复调用、读取前取消、
确切 session／route scope、未知 key、有界数量、不调用 owner 的本地确切 selector inventory、意外异常与 cleanup 失败后撤销。
[`test_consumer_read_operations_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_read_operations_contract.py)
隔离验证可移植合同结构。本验证不证明持续 live 或并发 owner access、通用 operation 协议、安全、独立发布、权威 operation status 或远程传输。
