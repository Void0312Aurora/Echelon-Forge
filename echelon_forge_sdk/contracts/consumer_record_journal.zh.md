# 选定中性记录快照和提交日志

English: [Selected neutral record snapshot and commit journal](consumer_record_journal.md).

[SDK 被动契约](consumer_record_journal.py) 提供单条记录一致快照与游标、以及连续提交拉取。
与[普通房间采样发布](consumer_sampled_publication.zh.md)不同，这个接口是在实际
[`NeutralTextRecordOwner`](../../python/simulation/neutral_record_transfer.py)
变更边界建立的**与提交一致发布的日志**，不是从最新读取推测事件。

- Family：`snapshot_events_streaming`
- Contract：`ef.neutral_record.commit_journal` version `1`
- Deployment：受信任、调用者串行化的嵌入式本地访问。
- Retention：每个实时记录 generation 保留最近 64 个真实提交（按条数有界；
  Python 文本维持原有所有者长度语义，不是全局字节限制或 wire 编码）。

选定来源是一个实际已准入的记录所有者 reset generation 的记录槽，包含最初独立选定、
当前有效的 roster member 和资源 descriptor/artifact pins。装配端明确选择的是
**记录所有者的记录槽**，而不是一个 World 视图。这与
[固定记录及 World 读取](../../python/simulation/consumer_record.zh.md)为不同契约；后者
要求精确记录 revision 和 Native attachment 仍为当前有效，日志则有意允许选定所有者
generation 内的合法记录提交。读取内容是调用者记录数据和历史 attachment 事实，不是
物理 World 真相或进入相关 World 的准入。记录所有者可以通过既有变更规则将数据写入
新选定的不同 World；该提交仍属于同一记录日志。

```python
from python.simulation.consumer_record_journal import NeutralRecordJournalService

# endpoint 由受信任装配端独立选定，为最初当前有效的实际中性记录端点。
reader = NeutralRecordJournalService(
    endpoint,
    contract_ref="ef.neutral_record.commit_journal",
    contract_version="1",
)
try:
    baseline = reader.snapshot()
    # 受信任所有者通过原有 write/transfer/restore 路径实际提交，不依赖消费者拉取。
    page = reader.read_events(after=baseline.cursor, limit=16)
    next_page = reader.read_events(after=page.next_cursor, limit=16)
finally:
    reader.close()
```

## 提交及屏障归属

既有所有者状态是一个不可变发布，包含实际记录值和原有不透明 expectation token、
新生成的 reset 生命周期 ID、uint64 提交索引、以及有界的真实脱离提交记录元组。
单次所有者侧赋值一并发布；准备和拒绝的变更不追加日志，也不推进修订编号。
复用现行资源、成员、记录 revision、Native guards，不新建观测者或公有写接口。
全部 Native 及记录访问仍需调用者串行化，不宣称多所有者并发原子事务。

- `record_world_text` 成功调用产生 `WRITE`，包括相同文本再次写入和空字符串
  （区别于无值）。
- `transfer_world_record` 实际成功的接收端产生 `TRANSFER`，携带新子 World 身份
  和历史来源 World 身份。来源不变。
- `restore_world_record_checkpoint` 实际成功的接收端产生 `RESTORE`。捕获、
  checkpoint 或检查并不修改记录。原有 Policy 决策仍不支持。
- reset 开始新空记录 generation、revision 从零开始并清除旧日志；关闭使 generation
  退役。不会把它们伪装为旧 generation 中已经交付的事件；当前 generation 内不存在
  独立记录删除操作。

无论订阅者数量、读取次数还是 Native 仿真推进，所有者日志都固定有界。
不可变的脱离 `NeutralRecordCommit` 保留实际提交类型/revision、文本、
规范化 Native World 身份，及真实拷贝才具有的不同历史来源 World 身份。
事件不保留过去的 Native handle、expectation、callback、资源 loader 或 Policy 权限。
`snapshot()` 读取同一个所有者已发布状态，返回精确当前记录及游标。generation 基线
revision 0 无值；之后返回的记录与游标指定同一个提交。没有额外采样或仿真查询触发发布推进。

## 恢复、拒绝以及生命周期

每次拉取首先核对独立选定的实际成员/资源所有者和精确 generation。
过期成员、所有者或 generation 明确拒绝，不隐式重选、切换来源，不用脱离数据提供访问权限。
Native attachment 过期不改变已经提交的历史记录；这不意味着 attachment 当前有效。
关闭一个读取仅释放该访问，其他读取和实际记录所有者不变。

`read_events(after=cursor, limit=N)` 必须提供精确来源、uint64 revision 和正整数 limit。
严格返回游标之后实际提交的连续记录，数量不超过 limit。不进行自动确认、采样，不存在
交付权或共享隐藏消费位置。保留范围内重复请求和独立订阅者可以使用同一游标续读。
`head`、`oldest_retained_revision` 与 `has_more` 只描述本次串行拉取。

| 游标关系 | 行为 |
| --- | --- |
| 空 generation revision 0 | 空页、续读游标不变。 |
| 有效保留区内的下一提交 | 返回真实、连续、递增提交。 |
| revision 等于 head | 空页、同一续读游标。 |
| 下一提交是最旧保留记录 | 即使游标自身对应提交被淘汰也允许续读。 |
| 下一提交已淘汰 | `CURSOR_EXPIRED`，不静默跳过。 |
| revision 超过 head | `CURSOR_AHEAD`。 |
| 契约/实际所有者 generation/成员及 pins 不匹配 | `WRONG_SOURCE`。 |
| 游标非法或 limit 非正整数 | `INVALID_CURSOR` / `INVALID_LIMIT`。 |

游标过期要显式获取新的相干快照再以其游标继续，不能制造缺失事件。
revision 耗尽拒绝变更，不回绕。游标为被动位置，不能取得新所有者/会话或访问权限。
此为声明保留范围内内存中的连续**记录**提交序列，并非证明消费者收到了所有数据。

**#636 原始门禁继续保留：**通用 World/Information 快照、多所有者并发快照屏障、
可靠 Native 发布/事件日志、任意事件 schema、跨 reset 可见 tombstone、推送/背压、
wire/ABI、远程授权、崩溃/持久日志恢复及跨来源关联均未在此实现。其他来源需要自己的
所有者发布边界与验收；此中性记录日志不将普通房间最新或采样适配器转变为可靠流，
不替代 WP6 原始要求。

证据：
[`test_consumer_record_journal_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_record_journal_contract.py)
检验被动 DTO 不变量；
[`test_consumer_record_journal.py`](../../tests/runtime/bindings/test_consumer_record_journal.py)
使用实际资源准入所有者与 Native Worlds 验证写入、拷贝、恢复、拒绝、快照和游标相干性、
连续续读、过期、独立读取、attachment 过期区别、reset/退役。源码测试不证明安装、跨平台、
远程、并发或持久化验收。
