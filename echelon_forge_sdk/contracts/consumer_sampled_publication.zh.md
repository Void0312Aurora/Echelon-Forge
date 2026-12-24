# 所有者保留的采样发布拉取

English: [Owner-retained sampled publication pull](consumer_sampled_publication.md).

[SDK 声明](consumer_sampled_publication.py) 提供有界保留位置、精确保留范围和选定的拉取协议；
属于纯 Python 值和协议声明，不依赖 Native。
[普通房间实际适配器](../../python/simulation/consumer_sampled_publication.py)
是下列独立契约的现有实现：

- Family：`snapshot_events_streaming`
- Contract reference：`ef.runtime.ordinary_room_temperature.sampled_publications`
- Contract version：`1`
- Deployment：受信任、调用者串行化的嵌入式部署。

这里提供的是**所有者保留的采样材料**，不是可靠 Native 事件日志。Native 目前维护实际房间的
最新发布，不具有这里所需要的原生历史发布所有者或通用一致快照和游标的原子屏障。
受信任装配端利用独立选定的实际
[`RoomTemperatureObservationOwner`](../../python/simulation/room_temperature_observation.py)
创建保留所有者，只支持房间本身的生命周期；不支持固定结果所有者。装配端明确提供正整数的保留
样本容量。适配器复用[选定源的最新发布读取](consumer_publication.zh.md)及其实际 Native
身份、发布检查，不根据消费者游标选择其他所有者。

```python
from python.simulation.consumer_sampled_publication import (
    RoomTemperatureSampledPublicationOwner,
)

# 由受信任装配端提供独立选定的实际房间所有者。
retention = RoomTemperatureSampledPublicationOwner(room_owner, capacity=16)
subscriber = retention.subscribe(
    contract_ref="ef.runtime.ordinary_room_temperature.sampled_publications",
    contract_version="1",
)
try:
    # 由受信任所有者的调度逻辑明确采样实际 Native 读取。
    retention.sample()
    # 消费者仅取得选定的订阅接口。
    page = subscriber.read_retained(limit=4)
    next_page = subscriber.read_retained(limit=4, after=page.next_cursor)
finally:
    subscriber.close()
    retention.close()
```

创建、订阅和拉取均不采样，Native 推进也不自动追加记录。所有者显式调用 `sample()`，
每次成功采样读取预选来源当前的实际发布。相同索引、相同事实去重且不会淘汰记录；相同索引、
不同事实明确拒绝，不替换已保留记录。现有最新发布适配器拒绝索引回退。每个新样本按实际
Native 索引严格递增追加，容量满时淘汰最旧的**采样记录**。容量和累计淘汰样本数不同于
Native 索引中的缺口，缺失发布不会被推断或重建。

Native 推进、替换、关闭、采样、订阅及拉取均需由受信任调用者串行化。订阅和每次拉取
复用实际所有者既有的来源生命周期守卫，**不执行采样**；即使缓存尚有已脱离的记录，
过期 Native 所有者也拒绝读取。此检查不能把历史样本变成当前发布。意外实现异常保持可见，
本地关闭和所有者拒绝遵守已有的保守 `ConsumerRefusal` 边界。

每个保留所有者拥有新的内存 generation UUID，包括同一 Native 来源重新创建保留实例。
`SampledPublicationCursor` 绑定精确保留契约、Native 完整来源身份（含其原生生命周期/
generation）、保留 generation 以及实际 uint64 发布索引。相等仅表示精确位置匹配，不是
权限、交付确认、持久化凭据或可转让的当前访问令牌。

| 显式拉取请求 | 语义 |
| --- | --- |
| `after=None`（基线） | 从最旧保留样本开始，此前覆盖情况未知。 |
| 有效且仍保留的 `after` | 严格递增返回后续真实样本，最多 `limit` 条。 |
| `after` 正好为最新保留位置 | 空页，续读游标保持不变。 |
| 空保留且无前置游标 | 空页，不提供游标或边界。 |
| 游标无效、数量非正整数 | `INVALID_CURSOR` / `INVALID_LIMIT`。 |
| 保留契约、Native 来源或保留 generation 不匹配 | `WRONG_CURSOR_SCOPE`。 |
| 游标索引早于最旧保留位置 | `CURSOR_EXPIRED`；不自动追赶，即使声称的旧索引可能从未采样。 |
| 索引处于保留区间但没有对应样本，或者保留区为空但提供了索引 | `CURSOR_NOT_RETAINED`。 |
| 索引晚于最新**保留**位置 | `CURSOR_AHEAD_OF_RETENTION`，即使 Native 实际已推进。 |

每页包含不可变保留记录、最旧和最新保留边界、累计 `evicted_sample_count`，
以及明确的续读游标 `next_cursor`。`has_more` 仅表示本次串行拉取时还有后续保留材料。
相邻选定样本之间的索引缺口复用 `PublicationPosition`；跳过数量表示其间的 Native 索引，
不表示重建的记录、无损交付或事件确认。基线的跳过数量未知。游标过期后可以主动放弃游标、
重新建立基线，不会在后台自动前移，也不承诺无损恢复。

独立订阅者共享同一有界保留区，不共享隐藏的消费游标或交付确认状态。位置仍然保留时，
重复请求返回一致的选定材料（后续上界、淘汰元数据和可用性可以变化）。消费者不通过受支持
接口进行采样、改变或推进 Native。关闭一个订阅不影响其他订阅或保留所有者。关闭保留
所有者撤销全部订阅、释放样本和所有者引用，但不使底层 Native 实体退役。此前返回的脱离
DTO 仍是历史材料，不代表访问权限。

**#636 原始门禁仍未解决**：具备来源所有者 revision、journal 和 retention 的可靠 Native
事件流；通用原子快照及与事件流游标相匹配的屏障；事件 schema 和有序 tombstone；
可靠推送、背压、确认及跨所有者/传输故障恢复；传输 wire/ABI 与路由会话准入等均不是
这一有界采样切片所提供的能力。原始 WP6 要求仍然完整保留。本接口也不授予通用 World
快照、可见性/Policy 权限或操作修改权限。脱离的已记录历史属于独立的
[artifact 契约](consumer_history.zh.md)。

验收证据：
[`test_consumer_sampled_publication_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_sampled_publication_contract.py)
检查被动声明形状与不变量；
[`test_consumer_sampled_publication.py`](../../tests/runtime/bindings/test_consumer_sampled_publication.py)
使用实际中性房间 Native 所有者验证显式采样、去重、索引缺口、淘汰、独立拉取和关闭、
精确范围、过期所有者拒绝及冲突故障注入。源码测试不代表安装、跨平台或远程部署验收。
