# 选定源的最新发布拉取

英文规范：[Selected latest-publication pull](consumer_publication.md)。

SDK 的[发布契约](consumer_publication.py)描述直接同步的 **仅最新**
Owner 读取，以及与显式提供的历史位置比较的接口。它们是与 Native
模块无关的纯 Python 值和协议声明。该嵌入式切片不构成完整的快照、事件和流式发布能力族。

[可信普通房间适配器](../../python/simulation/consumer_publication.py)
是唯一维护的该精确 v1 服务提供者：

- 能力族：`snapshot_events_streaming`
- 契约引用：`ef.runtime.ordinary_room_temperature.latest_publication`
- 契约版本：`1`
- 部署方式：调用方串行化的嵌入式读取，不是离线或远程部署。

可信组装方提供真实的、只选定一个房间的
[`RoomTemperatureObservationOwner`](../../python/simulation/room_temperature_observation.py)，
该 Owner 已由实际 Owner 签发的 `RuntimeEntityRef` 独立选定。组装时必须显式选择
上述引用和版本。适配器在每次调用中复用
[现有房间读取](../../python/simulation/consumer_room.md)
及其真实 Native 源匹配、发布和当前有效性检查。固定 Native result 的选定
是单个完成结果的不同视图，不是持续推进的最新发布源，适配器会明确拒绝。

```python
from python.simulation.consumer_publication import RoomTemperatureLatestPublicationAccess

access = RoomTemperatureLatestPublicationAccess(
    source,
    contract_ref="ef.runtime.ordinary_room_temperature.latest_publication",
    contract_version="1",
)
try:
    first = access.read_latest()
    later = access.read_latest(cursor=first.position.cursor)
    print(later.position.progress, later.position.skipped_publication_count)
finally:
    access.close()
```

消费者可仅依赖 SDK 的 `LatestPublicationAccess[RoomTemperaturePublication]`
协议，不必导入具体适配器。结构类型判断不代表接入准入。这是直接的带参数选定读取，
不通过已有无参数选定读取 Host 发现或调用。

## 游标和位置比较

`PublicationCursor` 包含精确视图选定、完整被动 Runtime 身份字节及其
kind/schema/digest pin，以及无符号 64 位 Native 发布索引。身份保留
Host/boot、incarnation、World 和 entity 代次。Native 适配器复用
[既有 v1 canonical projection Owner](runtime_identity_projection.py)，
不会根据调用方提供的游标执行任意 Native 查找。单独的身份字节或摘要匹配
不代表权限或当前有效性；实际适配器始终将整个游标源与其独立预绑定的真实源比较。

`PublicationPosition` 包含 Owner 最新读取的游标，以及调用方显式提供的
先前游标（若有）：

| 比较 | 进展 | 跳过的发布索引数量 |
| --- | --- | --- |
| 无先前游标 | `BASELINE` | `None`（更早覆盖情况未知） |
| 索引相同 | `SAME_INDEX` | 0 |
| 索引恰好增加 1 | `NEXT` | 0 |
| 索引增加大于 1 | `GAP` | 最新索引减先前索引再减 1 |

维护中的房间 Owner 每成功执行一次 reference package 发布即增加一次发布
索引。缺口只表示相对于所选游标的中间索引数量，不代表具体事件的是否投递或确认。
适配器不保留任何历史行，无法补取跳过的发布，只返回当前最新读取。同一精确源
的旧位置可再次用于比较，包括从另一个绑定相同实时源的适配器获取的位置。这些
位置不是投递确认、准入或生命周期授权。无先前游标再次读取只表示基线，不表示
之前无丢失。索引相同只表示索引未推进，不证明一般 World 或事件全等。

非法游标、错误源/视图/代次、游标超过 Owner 当前发布索引，以及实际索引小于
本适配器此前成功返回的最大索引均明确拒绝。过期或被淘汰的 Owner 作用域即使
与过去位置匹配仍被现有选定房间读取拒绝，不自动换绑。错误游标不能改变所选 Owner。
其他 Owner 拒绝、不支持的契约和本地关闭继续使用 `ConsumerRefusal`，意外实现错误
继续向调用方传播。

`RoomTemperaturePublication` 是不可变的分离标量和真实源事实。最后一次发布
间隔保留初始不可用时的 `None`，不是跨越缺口的实际时间计算。读取结果一旦离开
读取操作即为历史证据。仍要求调用方串行化与已选 Native Owner 的 **所有**
访问（包括 step/resize/reset）；关闭仅释放本地 reader，不销毁房间或其他独立 reader。

本接口不承诺一般 World 快照、跨成员同步观测、订阅、通知、事件模式、保留记录、
重连/恢复、缺失记录回放、传输 wire/ABI，或控制和操作权限。分离历史记录仍由
[独立产物契约](consumer_history.md)维护。独立的[所有者保留的采样拉取](consumer_sampled_publication.zh.md)在受信任
所有者边界提供显式有界采样，不提供可靠 Native 流或通用快照屏障。这些以及 #636 的其他
原始 Owner 门槛保持未完成。

相关公有契约及真实 Owner 测试为
[`test_consumer_latest_publication_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_latest_publication_contract.py)
和
[`test_consumer_latest_publication.py`](../../tests/runtime/bindings/test_consumer_latest_publication.py)；
现有选定房间读取及 Policy 路径继续独立验证。源码测试不代表安装后或跨平台验收。
