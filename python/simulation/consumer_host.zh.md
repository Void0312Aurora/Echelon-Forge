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
Host 将非空输入复制为确切 route map，在任何 factory 调用前拒绝无 scope 路由的重复 family／reference／version；
即使两个实际 owner 都支持同一合同，没有额外显式 scope 选择也不能消除歧义。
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

同一个 Host 的 attach、route、read、追踪读取及日志写入、session close、
scope 撤销和 Host close 受独占的非阻塞入口保护。并发或重入请求在修改状态或进入
实际 owner 之前以 `LOCAL_ACCESS_BUSY` 拒绝，不排队、不自动重试；失败的 busy close
不宣称访问已撤销。不可变 selector inventory、closed 及身份元数据可作为时间点快照，
不是 owner 准入或同步屏障。SDK connection 对自己的 attach／inventory／close 作同样
的拒绝保护；若 close 遇到 Host busy，会禁止新的 attach，保留未完成关闭的 session，
要求显式重试 close，而不能宣称该 session 已撤销。未参与共享入口的 Host、独立日志访问
及外部实际 owner／factory 活动仍由调用方负责串行化且不可重入。
这里仅有同一可信进程中的独立本地 reader 生命周期，不是认证、安全 capability handle、
并行 owner 执行、持久 live access 或传输复用；Python 属性与 Protocol 不隔离不可信代码。

### 显式 owner 发出的本地读取入口

实际选定的 owner 可为参与组装的 binding 提供同一个进程内 `LocalReadFence`。
例如普通 room 观察 owner 的 `embedded_read_fence` 被现有 room、time facts、固定
completion 及多 room batch Host 工厂复用。可信组装方用
`EmbeddedReadBinding(..., owner_read_fences=(owner.embedded_read_fence,))` 显式
选择该入口；多个实际 owner 的 binding 选择所有准确且不同的入口。缺省空元组
保留既有调用方串行化语义。

Host 自身及所有对应入口均在 factory／preflight 和读之前以非阻塞方式获取；留存读取状态、
实际调用、迟到结果处理以及会话关闭也受保护。Host close、scope revoke 和 attach 时到期清理
先获取所有受影响 active session 对应的入口；任一入口 busy 则释放已获取的入口，
不先撤销任何相关会话／路由，返回 `LOCAL_ACCESS_BUSY`，调用方可显式重试。
取得入口后 provider 清理异常时仍按既有语义撤销本地路由并排空其他受影响会话。
无活跃会话的 scope 仅修改本地路由元数据。不会从相同 scope UUID、合同、来源引用或
owner 相等推导入口；入口本身不可复制为可移植值。

这只拒绝显式共享同一入口的多个 Host 重叠操作，不允许并行执行。独立创建的 selected-owner
wrapper（即使引用同一个 Native runtime／room）、直接 owner 读写、未参与的 journal
和其他外部活动仍需要调用方串行化。组装方仍须选择准确入口并保证 factory 每次产生
独立 reader；不声称 #613 的共享 factory 安全性、Native 线程迁移、实际 owner 租约、
跨进程同步或通用 authority。实际 owner currentness 检查不变，SDK-only 合同不建立入口，
旧版 journal／wire 拒绝语义不变。


## 显式预绑定 owner scope

两个独立选定的实际 owner 提供**同一确切服务合同**时，可信组装方可以为 binding
指定不同的 `owner_scope_id` UUID；factory 仍独立绑定选定的实际 owner 及其预期来源。
此标签仅用于将显式组装的服务分组，不代表实际 Runtime identity、权限或跨服务来源一致性。

```python
from uuid import uuid4

left_scope_id, right_scope_id = uuid4(), uuid4()
host = EmbeddedReadHost(bindings=(
    EmbeddedReadBinding(record_selection, open_left_record, owner_scope_id=left_scope_id),
    EmbeddedReadBinding(record_selection, open_right_record, owner_scope_id=right_scope_id),
))
# 从可信配置独立获得预期 scope 与合同，而不是按照 inventory 下标选择。
left_selection, = (
    offer for offer in host.available_scoped_selections()
    if offer.scope.owner_scope_id == left_scope_id and offer.selection == record_selection
)
session = host.attach(left_selection)
access_ref = session.scoped_access
```

纯标准库 `LocalOwnerScopeRef` 将组装标签与每次 Host 创建时发布的新 incarnation UUID 结合。
`LocalOwnerServiceSelection` 再绑定确切服务合同，可选的 `LocalOwnerScopeSelectionAccess`
提供预绑定 scoped inventory；原 `available_selections()` **仅列出无 scope binding**。
即使 scoped 路由只剩一个，裸合同也不能自动路由至它。同一合同混用裸 binding 与 scoped
binding 或重复同一 scope 路由时，在调用任何 factory 之前拒绝；同一 scope 可显式分组不同
合同。其他 Host incarnation、未知 scope、原始 owner identity 或错误合同均在 provider
打开之前拒绝。不存在自动查找、默认路由、按近似版本或其他 scope 回退。

attach 继续使用既有实际 owner factory 验证及当前来源读取 preflight。成功的 scoped
session 通过可选 `LocalScopedReadSessionAccess.scoped_access` 暴露 `LocalScopedReadAccessRef`；
旧无 scope session 返回 `None`。每次 attach 独立产生 access ID，与 scope、合同标签不同，
也用于本地 tracked-read 的 session UUID。关闭后的 detached access ref 仅为历史元数据，
不是凭证或重开渠道。同一合同的其他 scope/session 不可执行之前 session 的读取尝试。

只有可信 Host 组装方可以调用 `host.revoke_scope(left_selection.scope)`。消费者连接不暴露
scope 撤销或终止 Host 的方法。撤销在可能失败的 cleanup 之前移除此确切 scope 全部路由，
关闭由任意连接 attach 的相关 session，阻止再 attach；不重绑该标签、不影响其他 scope 或 legacy
无关服务。对同一开放 Host 已撤销的 scope 重复调用幂等，未知或外来 scope 拒绝。清理失败可见，
不会恢复路由，仍会关闭其余相关 session。普通 session／连接 close 不撤销组装 scope。
全部 scope 撤销后，Host 保持空的开放访问边界，直到显式关闭；这些操作均不销毁、重置或推进 owner。

scoped binding 可启用既有 detached 读取尝试保留与 journal。组装方必须独立选择预期 owner
历史对应的 journal namespace；同一 Host 下不同 scope（包括无 scope）不可共用一个 journal
UUID。撤销只关闭 live access 与内存读取值，保留单独组装的 journal 元数据和 recovery access。
日志保存的是确切合同和本地 session identity，不是 Host scope 或 owner identity；
跨 Host 保留历史选择仍由可信组装方明确决定，无法从日志恢复 owner 状态或访问权限。

这是**显式预绑定本地路由**的同合同选择与撤销，不是通用 owner discovery、已认证 scope 准入、
租约／控制权转移、跨 owner 一致读取或并发。实际来源失效仍由 owner preflight/read 拒绝，
不会调用其他 scope；inventory 不代表 currentness。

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
| `READ_REFUSED` | 实际 provider 的 `ConsumerRefusal` 或实际 owner 入口前本地期限届满；保留本地 reason 与 diagnostic，不推论成功。 |
| `CANCELLED_BEFORE_READ` | 取消尚未执行的本地预约，此尝试未调用 owner。 |
| `INDETERMINATE` | 意外异常已经向上传播，没有确立成功读取或权威失败／回滚。 |
| `NOT_RETAINED` | 本 session 未保留该 key；不调用 owner，不推论其他 session 状态。 |

`execute_read` 对 PREPARED 尝试至多一次调用既有实际 owner `read()`；本地期限门禁可在 INVOKING 日志提交后禁止实际入口，否则保留真实返回值或拒绝。
尽管 attach 已经 preflight，实际读取仍然执行 owner guard。重复执行、查询及尝试取消已调用的读取均返回历史状态，
不再次调用 owner，也不校验 live currentness。预期拒绝明确记录；意外异常传播，并将该尝试记录为不可重执行的 INDETERMINATE。
无 timeout 推论或自动重试。普通 `read()` 保持可用；新的追踪读取必须显式使用新 key。仅支持调用前取消，
不提供 owner cancellation acknowledgement，不能撤销一次读取或改变 owner operation。
同一 Host 拒绝重叠调用；Host 以外的 owner／日志访问仍由调用方串行化。

配置值只限制**此 session 保留的尝试数量**，并非 byte budget、全局 session 上限或面对不可信方的资源限制。
在本地 session 生命周期内不逐出、替换或复用已完成／取消 key。达到上限后新 key 以 `READ_ATTEMPT_CAPACITY_REACHED` 拒绝；
错误的 session／selection 以 `READ_ATTEMPT_SCOPE_MISMATCH` 拒绝；同 session scope 的未知 key 返回 `NOT_RETAINED`，不保留或执行。
关闭 route、session、connection 或 Host 时在 provider cleanup 前撤销本地访问并丢弃内存 retained history，即使 cleanup 失败也不恢复。
已返回给调用者的脱离 owner 的值不会被收回，但也不代表当下 owner 有效性。新 attach 使用独立 scope，
不可执行旧 session 的尝试。默认追踪读取没有持久恢复；下节是独立的、可选的元数据恢复。保留的 owner diagnostic 为本地信息，不代表远程 disclosure 合同。

## 可选的持久本地读取尝试元数据

可信组装方若需要进程重启后的元数据恢复，可以显式启用标准库 SQLite 的
[`LocalReadAttemptJournal`](consumer_read_journal.py)。它记录上述既有本地读取尝试状态机的**元数据**，并非第二套权威 Runtime operation ledger。
不持久化／恢复／重演领域读值、provider、owner 引用、Runtime request/result 或 diagnostic。SDK 便携恢复合同保持仅标准库且不导入 EF；[仅 SDK 的独立选定日志 reader](../../echelon_forge_sdk/contracts/consumer_read_journal_recovery.zh.md)可不构造 Host writer 而重开同一个 v1 文件。
不引入第三方依赖或消费者文件定位服务。

组装方独立选择可信本地文件路径、对此历史 namespace 唯一的 journal UUID、确切服务 selector 及跨全部使用该历史 session 的正整数尝试数上限。
显式 `create` 新历史（排他创建，不覆盖）；恢复时使用之前独立保留的上述相同预期调用 `open`（只打开已存在的文件，不自动创建或回退）。
UUID 标识此本地历史，不标识实际 owner 或权限。重用哪一份历史由组装方负责，而非根据同名合同、调用方 key 或数据库中的元数据推测。

```python
from python.simulation.consumer_read_journal import LocalReadAttemptJournal

journal = LocalReadAttemptJournal.create(
    journal_path, journal_id=expected_journal_id,
    selection=room_selection, capacity=64,
)
host = EmbeddedReadHost(bindings=(
    EmbeddedReadBinding(room_selection, open_room_reader,
                        retained_read_limit=16, attempt_journal=journal),
))
recovery = journal.recovery_access()
```

Binding 仍需正的内存 retention 上限，并匹配 journal 的确切 selector。Journal 不是 attach selector，旧 binding 和普通 `read()` 不变。
Journal-enabled 引用新增确切 journal UUID，内存-only 引用为 `None`；仍只能由原先的新 session UUID 及确切 selection 执行。
Key 与 correlation 标签保留原文本限制且须为有效 UTF-8，不做归一化。PREPARED 在返回引用前事务提交，INVOKING 在实际 owner callback 前提交，
终态或取消在对应追踪调用返回前提交；SQLite 使用 rollback-journal 模式及 `synchronous=FULL`，调用方继续串行化包括实际 owner 的所有操作。

| 恢复元数据状态 | 含义 |
| --- | --- |
| `PREPARED` | 持久记录预约，未记录进入 callback 的 marker；新 session 不可继续执行。 |
| `READ_RETURNED` | 旧本地 adapter 观察实际读取返回并记录；**读值不可获得**，不代表当下有效。 |
| `READ_REFUSED` | 旧本地 adapter 记录实际 provider 或入场前期限拒绝；保留 v1 兼容 reason，不保留 diagnostic 或读值。 |
| `CANCELLED_BEFORE_READ` | 旧本地预约在进入 callback 前取消。 |
| `INDETERMINATE` | 中断的 INVOKING marker 或记录的意外异常；无法确认实际 owner 是否读取或返回，不推论执行或回滚。 |
| `NOT_RETAINED` | 此确切引用没有记录，不构成权威证据。 |

`LocalReadAttemptRecoveryAccess.recover_read_metadata(reference)` 返回独立的 detached `LocalReadAttemptMetadata`，不是含歧义 `None` 读值的 `LocalReadAttemptStatus`。
可信方可以用相同预期在新进程打开 journal 后独立组装恢复接口，无须构造 provider 或获取 live Host；调用方须保留原始引用（含 session UUID 及 journal UUID），
不会根据 correlation 猜测。错误 journal／route 以 `READ_ATTEMPT_SCOPE_MISMATCH` 拒绝。新 attach 继续新建 session scope，不能执行或作为 live read 恢复旧尝试，
且仍必须走实际 owner preflight。历史 metadata 不授予来源或 owner 访问。

写入使用条件事务，不会悄然回退为仅内存追踪。可能产生不确定性的持久化故障使此 journal 实例对所有追踪路由及恢复接口不可用；
新追踪操作、查询或绑定 attach 以 `READ_ATTEMPT_JOURNAL_UNAVAILABLE` 拒绝。写入 INVOKING marker 失败不能调用 owner。
callback 后故障不得重试；未最终记录的旧 marker 恢复为 INDETERMINATE。意外 owner 异常继续向上传播，并在可能时记录为 INDETERMINATE。
已 attach reader 的显式普通读取保持可用，但不宣称持久追踪。

容量是整个历史的固定尝试数，不是 byte/disk quota、全局 EF/session 限制；不会逐出、替换或重用 key，达到 journal 或 session 上限拒绝新预约，旧记录仍可查询。
Route、connection 或 Host 关闭释放内存读值并撤销 live access，但不关闭组装方拥有的 journal。独立恢复接口可以独立关闭；journal 关闭撤销其恢复接口及追踪访问，
释放 SQLite connection，保留持久元数据，不会恢复执行，也不会关闭 World。独立选定的 SDK reader 使用自己的连接，不随 writer 关闭。

验证覆盖正常关闭及新进程打开、实际读取 callback 前后进程中断、实际 SQLite 状态写入失败、错误 identity、畸形持久记录及容量拒绝。
假设可信本地普通数据库存储，不支持意外文件替换、外部修改或并发调用；SQLite 持久性亦依赖文件系统／平台正确实现同步。
这不是分布式／断电验证、认证日志、owner 状态持久化、全局幂等 key、保留期清理／迁移服务或 exactly-once owner operation 保证，
没有自动重试、凭据、远程状态、持久读值或通用作业取消，不缩减原有 RFC 范围。

## 仍待实现的 Host 与 operation 职责

通用 provider discovery／selection、World 创建、动态或状态化的 provider／owner 组装、显式预绑定本地 scope 之外同合同多 owner 的通用发现与准入、
多服务 session、跨 owner 一致操作、principal/session 准入与授权、
租约及控制权限、owner 生命周期与时钟控制、并发访问、远程 attach/detach/reconnect、并发撤销、
通用 owner 崩溃或断连恢复及隔离仍开放。`ConsumerOperationAccess` 和 `ConsumerOperationStatus` 仍只是 held 声明，
上述可选本地读取尝试不等于通用权威 operation admission、correlation/deduplication、持久状态、取消、执行 commit 或恢复实现；可选元数据 journal 也不提供 owner 结果持久化或权威证据。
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
隔离验证可移植合同结构。
[`test_consumer_read_journal.py`](../../tests/runtime/bindings/test_consumer_read_journal.py)
验证实际 SQLite 本地元数据恢复与独立撤销，使用实际选定 room、neutral text record 与 neutral Content owner，包含进程中断及存储故障。
[`test_consumer_read_journal_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_read_journal_contract.py) 隔离验证元数据合同。
[`test_scoped_consumer_host.py`](../../tests/runtime/bindings/test_scoped_consumer_host.py)
验证同合同的两个实际 neutral record owner 与独立 native World 选择、精确 scoped／外来选择拒绝、
本地 access identity、读取尝试与 journal 隔离、实际来源失效不回退、scope 撤销与清理异常隔离。
本验证不证明持续 live 或并发 owner access、通用 operation 协议、安全、独立发布、权威 operation status 或远程传输。


## 可选本地 active-session 上限

可信组装方可向同一 owner 模块的 `EmbeddedReadHost` 显式传入
`limits=LocalReadHostLimits(max_active_sessions=..., max_active_sessions_per_scope=...)`。
Host 全局正整数上限覆盖跨合同和所有独立连接的活动 session；
可选 per-scope 正整数上限不超过全局限制，对同一 Host incarnation
及组装 owner scope 的全部合同合计。旧 unscoped 路由仅适用全局
上限，不构造隐式 owner scope；未指定参数时继续采用既有不限活动容量的策略。

有效路由预算用尽时在 owner factory 或 preflight 读取调用之前以
`ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED` 拒绝；
无效、外部或撤销 selector 保留原有拒绝语义。旧选定资源 pipe/TLS
v1 不暴露这一新的本地容量诊断，仅映射为一般 owner 拒绝。
factory/preflight 执行途中不能重入并绕过 admission；同一 Host 非阻塞拒绝竞争操作，
不授权实际 owner 并行执行。

连接、读取服务或 session 关闭、选定 scope 撤销及 Host 关闭按
原路径撤销活动访问并释放容量。factory/preflight 失败不遗留
虚假 session。清理异常继续可见，而且活动访问先撤销；上限
限制的是**本地活动访问路由**而不是出错 provider 未能释放的资源。
不影响其他 scope，不宣称认证、租约、Owner operation 配额、字节
配额或通用并发准入。


## 可选实际 selected-owner active attachment 上限

实际 selected owner 可在既有 shared fence 上规定正整数 `active_session_limit`。
Room、Time、Completion 和 Batch 的现有 owner Host factory 通过
`RoomTemperatureObservationOwner(..., embedded_read_session_limit=...)` 选择此限制，
同一个实际 selected owner 的 guard 由不同 Host／服务合同共享；默认 `None` 维持原无限额行为。

有效 attach 在获取全部既有 guard、清理该 Host 自身到期 route、检查既有 Host
capacity 后，在进入任何 factory／实际 preflight 前为每个有上限的参与 owner
预留一个 active attachment slot；任一个 owner 耗尽时以既有 `LOCAL_SESSION_CAPACITY_REACHED`
拒绝，并释放本次已取得的所有 slot，不创建 reader，也不改变既有 wire/journal
拒绝语义。成功后的本地 session 持有这些 slot；factory/preflight 失败、到期、
close/revoke 或 provider cleanup 抛出异常均按相同 guard 释放 slot。Busy 拒绝不提前
撤销 route。其他 Host 中到期的 session 须由其自身过期清理或关闭，不进行跨 Host
自动撤销。可信组装方仍须显式关闭／撤销 route；丢弃活跃引用并触发 GC
不能替代 owner guard 保护下的清理或释放容量。

仅限制显式共享 exact guard 的本地活跃访问 route，不限制独立构造的 selected-owner
wrapper、直接 Native 操作、其他未参与的访问或外部 provider 资源。不是 owner lease、
认证、持久化容量账本、执行权限或通用 #613 并发闭环。实际 owner 及多 owner Batch
验证见
[`test_embedded_consumer_host.py`](../../tests/runtime/bindings/test_embedded_consumer_host.py)。

## 可选的本地 attachment 有界生命周期

可信组装者可在 `EmbeddedReadBinding` 指定 `session_lifetime_seconds`，要求有限、
大于零且不超过一天；默认 `None` 保留原不限生命周期策略。每次精确 attach 自己的
单调时钟期限在 factory/preflight 之前开始；读取、状态查询或脱离的访问身份不会
续期。factory 迟到则关闭新 reader，不进入实际 owner preflight；preflight 迟到不发布
已准入 session。每次 route 操作在入口及成功返回前检查期限，拒绝迟到结果，
不取消或回滚已经进入的 owner 调用。

期限届满在下一次访问或后续有效 attach 检查容量前清理；不给未过期的其他 reader
或预绑定 scope 造成撤销，不运行后台计时器，不关闭 World。selector inventory 仍
只观察元数据，不触发清理。过期 reader 清理异常可能使该 attach 失败且不打开新
provider；已撤销 route 的拒绝原因保持本地 `LOCAL_SESSION_EXPIRED`。显式重新 attach
仍必须实际 preflight，并使用新身份及期限，不复活旧 handle、key 或权限。

已经提交 INVOKING 日志但实际 owner 尚未进入时，期限可禁止执行；若实际 owner
已经返回，v1 日志可能真实记录 READ_RETURNED 但拒绝迟到交付。不构成结果交付、
回滚或权威 outcome 证据。既有 v1 日志和 pipe/TLS profile 将新 busy 原因映射为
OWNER_REFUSED，将本地期限届满映射为 LOCAL_ACCESS_CLOSED；本地 typed 原因仍保留，
wire 不发送私有诊断。不宣称认证、持久/可转移 owner lease、分布式 grant 或实时调度。
[实际双 scope 测试](../../tests/runtime/bindings/test_scoped_consumer_host.py)与
[实际持久日志测试](../../tests/runtime/bindings/test_consumer_read_journal.py)
验证冲突拒绝、延期关闭、factory/preflight 迟到、容量回收与重新 attach，以及实际 owner
入口前后期限届满的区别。
