# 选定中性记录快照和提交日志

English: [Selected neutral record snapshot and commit journal](consumer_record_journal.md).

[SDK 被动契约](consumer_record_journal.py) 提供单条记录一致快照与游标、以及连续提交拉取。
与[普通房间采样发布](consumer_sampled_publication.zh.md)不同，这个接口是在实际
[`NeutralTextRecordOwner`](../../python/simulation/neutral_record_transfer.py)
变更边界建立的**与提交一致发布的日志**，不是从最新读取推测事件。

- Family：`snapshot_events_streaming`
- Contract：`ef.neutral_record.commit_journal` version `1`，或明确选定的字节有界 version `2`
- Deployment：受信任、调用者串行化的嵌入式本地访问。
- Retention：v1 每个实时记录 generation 保留最近 64 个真实提交（按条数有界），
  保持原有所有者文本长度语义。v2 另外限制一个独立选定的持久 generation 中
  保留的规范提交数据体字节总量。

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
`head`、`oldest_retained_revision` 与 `has_more` 只描述本次串行拉取。两个版本均可
明确提供 `max_bytes`（正整数，最多 16 MiB），限制返回页中的规范提交数据体字节总量。
返回同时满足两个限制的最长连续前缀；`retained_body_bytes` 为此字节总量，
不是传输编码长度或 Python 内存占用。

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
| 可选字节限制非法 | `INVALID_BYTE_LIMIT`。 |
| 下一提交无法装入限制 | `BYTE_LIMIT_TOO_SMALL`；需要增大限制，不跳过、不返回假空页。 |

游标过期要显式获取新的相干快照再以其游标继续，不能制造缺失事件。
revision 耗尽拒绝变更，不回绕。游标为被动位置，不能取得新所有者/会话或访问权限。
此为声明保留范围内内存中的连续**记录**提交序列，并非证明消费者收到了所有数据。

## 可选的选定 generation 持久提交历史

受信本地装配在任何变更前，对独立选定、实际已准入且为空的记录 generation 调用
`enable_neutral_record_durable_history(endpoint, path)`。返回的精确 `RecordJournalSource`
须与受信路径分别保留；不打开旧文件写入、替换、截断或搜索历史。重复附接、非空或过期
endpoint 拒绝。SDK-only 的 [`consumer_record_history`](consumer_record_history.py)
提供 `NeutralRecordHistoryReader(path, source=source)`，无需 Native 或活所有者即可读取
有界相干历史。`recover()` 同时给出快照、精确保留提交和退役证据，复用原 DTO、来源、
游标、过期和分页语义；返回值可被动分页，不是再次实时读取或确认。

同一实际所有者的 WRITE、TRANSFER、RESTORE（包括经过 WRITE 的文本导入）在内存发布
revision 前，以本地 SQLite DELETE/EXTRA 事务原子写入精确来源关联的规范提交、head
与有界淘汰。没有采样或第二个所有者状态机。存储失败、结果不明确或提交确认后故障均
隔离实际记录所有者；拒绝读取、后续变更、reset 与重试，失败的转移/恢复不返回子 World。
若持久提交已形成但调用方未收到内存发布，SDK 仍可能读出实际所有者发出的持久提交，
并不证明活 attachment 已返回、存在或当前有效。不能复活历史所有者。v1 默认维持
原有 64 提交数量限制；初始化失败遗留文件不复用。

### 明确选定字节有界 v2

受信装配端可在首次提交前调用
`enable_neutral_record_durable_history(endpoint, path, max_retained_bytes=N)`。
精确整数配额范围为 [1, 16 MiB]，是独立保留的 v2 来源标识的一部分。
附接成功后，先前选定的 v1 日志访问明确拒绝，而非静默改变保留策略。
记录 revision 与 expectation 不变；新日志访问明确请求契约 version 2。
reset 产生新 generation 时恢复为 v1 策略，直至受信装配端再次选定独立持久历史。
这不授予新成员权限或 World 访问。

所有者及持久历史同时满足数量、字节限制，保留最长可用连续后缀。单个提交超出配额，
在记录变更、淘汰和存储事务之前拒绝；拒绝的私有转移/恢复不向调用方返回准备好的子 World。
配额拒绝保留原有 revision、不隔离所有者；存储结果不明确仍然隔离。
已淘汰历史不会从缺失事实重新生成。字节计量为精确规范 ASCII JSON 提交体长度之和，
包括来源摘要、revision、类型、转义文本与脱离 World 身份/来源事实，不是数据库文件大小、
回滚日志、文件系统分配、进程内存或历史集合总配额。v2 writer 同一事务提交 head、
最早保留 revision、保留正文的字节数及淘汰，并在确认前验证实际事务结果。
独立 reader 检查精确 schema 和来源，获取 v2 提交正文之前验证行宽及字节总量，
拒绝缺失记录或不一致元数据；无法识别受信存储内自洽的恶意篡改。

旧 v1 来源、存储字节和普通表 schema 不变，新 SDK 无需迁移即可读取。旧 reader
不支持读取 v2 文件，不承诺逆向读取兼容。两个版本均验证精确的持久表形状和规范正文摘要，
均不保证 SQLite 释放磁盘页或物理断电持久性。

成功的显式 reset/close 在退役前先持久标记 RESET/CLOSED；这不证明新 reset generation 已返还调用方。reset 产生不同的空本地 generation，
不隐式继承 writer；再次启用须独立选定并创建新文件。退役失败隔离旧所有者。UNKNOWN
仅表示没有持久退役标记，不证明进程或所有者存活；进程丢失或其它成员失效可保留 UNKNOWN。
读取比较独立来源、连续 revision 和正文摘要；发现损坏、文件缺失或锁争用明确拒绝。
文件及目录为受信装配输入，不是认证或防篡改存储；持久性依赖 SQLite 及实际存储，不能
保证识别自洽的恶意改写/删除。此功能不是 Native 状态恢复、执行收据、远程能力或跨所有者事务。

[实际所有者持久历史测试](../../tests/runtime/bindings/test_consumer_record_history.py)
覆盖真实变更、有界过期、退役、SDK-only 精确恢复、错误来源替换、提交前后故障隔离、
精确 v1 持久字节兼容、实际 v2 字节淘汰与有界续读，以及实际 SQLite COMMIT 前或确认后
进程强制退出。

## 可选的带确认本地交付

独立协商的 `ef.neutral_record.commit_delivery` version `1` 在现有**v2 字节有界
所有者日志**之上提供受信、调用方串行化的直接订阅。两个原有日志契约、无状态续读、
所有者 writer 与持久格式保持不变。装配端须独立选择当前实际 endpoint、精确起始日志游标，
以及固定的正整数提交数量上限（至多 64）和规范提交体字节上限（至多 16 MiB）。
获取订阅时拒绝无效、错误来源、超前、过期或当前不足的配额；不隐式选择来源或起点。

- 非空 `poll()` 仅保存一页不可变实际提交及其精确本地 receipt（订阅 UUID、交付 UUID、
  起止游标）；空页不要求确认，不生成待确认状态。
- 确认前，重复 poll 在实际选定所有者仍当前的条件下重交付同一页与 receipt，
  不推进游标，不获取新的交付；精确 `acknowledge(receipt)` 仅推进此订阅。
  最近一次已接受的精确确认支持幂等重试，即使另一页待确认；无效、外来、旧的或
  被修改的非待确认 receipt 拒绝。该 receipt 不是权限、处理完成证明、执行结果或
  持久确认记录。
- 唯一待确认页受选择的数量和字节限制。慢订阅者不阻塞所有者写入、不固定所有者
  历史。已淘汰提交可以从本地待确认页重交付；此页被确认后，如下一提交已淘汰，
  新 poll 明确拒绝过期游标，不静默跳过、不捏造缺口事件、不自动重同步。
- reset、close、成员/资源变化或故障记录 generation 在下一次实际当前性检查时
  拒绝并关闭访问，包括待确认页的重交付/确认；本地 close 丢弃待确认页，保留此前
  返回的确认游标作为脱离的历史事实，不是活接入。
- 恢复须重新独立选定实际当前 endpoint，以及明确的起始游标。SDK-only 持久历史
  reader 独立恢复实际提交，不恢复订阅确认状态。调用方可独立保留最近成功确认的
  游标或明确选择新的快照起点，两者均不证明之前的数据均已交付或处理。

该 version 1 订阅复用实际日志所有者、不建立平行事件生产者或接入/传输层。所有者和所有订阅
调用仍由调用方串行化；不提供异步 push、阻塞所有者的背压、全局订阅数或进程内存上限、持久确认、exactly-once
处理、公共服务 wire/ABI、通用 World/Information 发布源、多所有者并发屏障或远程租约。
[实际持久历史测试](../../tests/runtime/bindings/test_consumer_record_history.py) 同时覆盖
独立订阅、交付与确认重试、真实历史淘汰、精确恢复游标重新接入、在待确认页存在时的
实际所有者退役及故障。

## 可选的持久确认检查点

独立协商的 `ef.neutral_record.commit_delivery` version `2` 复用实际 v2 字节有界
记录日志及现有私有 SQLite 历史 writer，在同一文件内可选增加 `delivery_checkpoints`
表，不引入平行事件生产者。原有 v1/v2 历史读取、提交及来源编码、v1 带确认交付语义不变。
受信装配端须独立选择实际当前 endpoint、精确起始游标、数量/字节上限以及新的订阅 UUID。
通过 `RecordDeliveryCheckpointSelection` 保留该独立选择，构造 `NeutralRecordDeliveryService`
时选择 version `2` 并传入 `subscription_id`。纯 SDK 的 `NeutralRecordHistoryReader`
基于独立来源执行 `recover_delivery_checkpoint(selection)`，获得同一事务内的确认
检查点、实际历史 head 与 retirement。

- 注册仅保留起始行，不等同于确认。无效/过期起点、来源不匹配、重复订阅 UUID、
  未启用实际当前 v2 历史或容量不足均拒绝。每个实际 generation 最多保留 64 行，
  每行规范 body 至多 1024 字节，不代表全局数据库文件、进程内存或多租户配额。
  关闭后的行不会改配给其他订阅或被淘汰。
- poll 仍最多保留一页有界不可变待确认页，不推进确认。持久订阅注册、poll/重试和
  ACK 均复核实际选定所有者/成员/代际以及选定历史和检查点。只有精确待确认 receipt
  被原有 `EXTRA` SQLite 事务确认后才推进本地游标；记录起止位置、页 body 字节数及
  规范有序提交体摘要。最近一次精确幂等确认复核持久行、不重复写入；只保留该订阅
  最后一次确认，不构建无限长的确认日志。
- 存储失败或确认响应丢失将关闭此交付，不重试、不推进本地游标；独立读取可能恢复
  前一位置或实际已提交的新位置，不据此虚构记录执行结果或退役健康的记录所有者。
  真实当前性失败仍明确拒绝并关闭。
- ACK 不固定历史保留；当完整已确认页尚在历史保留中，读取端复核记录页规范摘要；
  已淘汰的 body 不会从检查点重建。确认游标仍可能过期，重新接入时须拒绝实际缺口；
  摘要是受信本地模型下的数据检查，不是身份认证或处理完成证明。
- 独立读取精确匹配来源、订阅、起点、限额、规范行及 receipt，并在同一事务读取实际
  head/retirement，支持进程强制退出及退役后的脱离证据。不能据此重启 writer、恢复
  历史 live owner；version 2 续读须使用新的独立选择实际 endpoint、显式游标
  及新的 UUID，起始行不意味着此前数据已确认。待确认页、live identity、exactly-once
  处理均不可从文件重建。

[实际持久历史测试](../../tests/runtime/bindings/test_consumer_record_history.py)
覆盖独立持久订阅、重复/外来/退役拒绝、存储确认前后故障、实际淘汰缺口、容量、摘要
篡改、确认前后强制退出及不导入 EF runtime/Native 的独立 SDK-only 恢复过程。
仍要求调用方串行化及受信本地文件系统，不提供通用一致性发布、并发/Remote 订阅、
物理断电耐久性验收或公共传输/ABI。

## 可选的同一仍存活 owner 交付重新接入

独立协商的 `ef.neutral_record.commit_delivery` version `3` 沿用持久确认契约，
新增针对**同一仍存活**实际选定 owner 和 history writer 的显式重新接入操作。
原有 v1/v2 选择、receipt 及持久检查点编码不变；resume 不迁移文件、不创建新行、
也不重新打开历史 writer。version 3 可以像 version 2 一样通过普通构造函数注册
新订阅 UUID；只有 version 3 支持显式 `NeutralRecordDeliveryService.resume`，
version 2 构造仍拒绝已注册 UUID。

装配端必须在旧访问关闭后，独立选定实际当前 endpoint、原来源和准确订阅，
从 `reader.recover_delivery_checkpoint(selection)` 获取脱离证据，并调用
`NeutralRecordDeliveryService.resume(current_endpoint,
contract_ref="ef.neutral_record.commit_delivery", contract_version="3",
expected_checkpoint=observed.checkpoint)`。结果仍使用原有 poll/acknowledge/close 操作。

- 重新接入复核独立选定的实际当前成员、owner generation 和 writer、完整预期
  规范检查点（包括 receipt 和正文证据），以及实际续读游标是否仍保留且符合固有限额。
  version 3 可显式选定此前 version 2 已提交行；无效、变化、过期或外来来源拒绝，
  下一页超过限额亦拒绝，不自动改变选择。
- 实际 writer 给每个活跃持久订阅（包括 v2 注册）签发一个有界进程内不可转移 claim，
  最多 64 个。已有活访问时再次 resume 在检查点事务前明确拒绝
  `CHECKPOINT_IN_USE`。失败验证释放此次 claim，close 仅释放自身 claim，
  不改变持久行；调用方须显式 close。owner reset、close 或隔离故障使旧 claim
  失效，重复关闭旧访问不会释放后续接入者。原有调用方串行化和 SQLite 线程亲和性
  仍适用，这不是通用多客户同步、远程或可移植租约。
- 仅重新接入最后一次持久确认的 receipt；旧待确认页与 receipt 从未持久化，不恢复。
  若实际记录仍保留，重新 poll 返回连续实际记录并生成新的交付 UUID。最后一次已持久
  确认仍可精确幂等重试，已丢弃的待确认 receipt 不能确认新页，不宣称 exactly-once 处理。
- ACK 响应丢失时旧访问关闭且不推进本地游标，调用方须显式读取并独立选定最新持久位置。
  SQLite 已提交时旧 checkpoint 不能 resume；未提交时可重新 poll 仍保留的实际记录。
  不自动重试、不持久化待确认页、不恢复进程已丢失的 owner。SDK-only 退役或进程丢失后
  的脱离恢复不构成重新接入的活权限。

实际所有者测试覆盖关闭后同代际 resume、提交前后 ACK 响应丢失、准确陈旧检查点拒绝、
重叠或重入 claim 拒绝、旧待确认 receipt 不恢复、最后确认幂等性、过期和退役。
这些是选定本地记录路径门禁，不是通用 World/Information 发布、Remote 交付或
持久多 owner 租约验收。

**#636 原始门禁继续保留：**通用 World/Information 快照、多所有者并发快照屏障、
可靠 Native 发布/事件日志、任意事件 schema、跨 reset 可见 tombstone、通用推送/背压、
wire/ABI、远程授权、通用 Native 崩溃/持久日志恢复及跨来源关联均未在此实现。其他来源需要自己的
所有者发布边界与验收；此中性记录日志不将普通房间最新或采样适配器转变为可靠流，
不替代 WP6 原始要求。

证据：
[`test_consumer_record_journal_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_record_journal_contract.py)
检验被动 DTO 不变量；
[`test_consumer_record_journal.py`](../../tests/runtime/bindings/test_consumer_record_journal.py)
使用实际资源准入所有者与 Native Worlds 验证写入、拷贝、恢复、拒绝、快照和游标相干性、
连续续读、过期、独立读取、attachment 过期区别、reset/退役。源码测试不证明安装、跨平台、
远程、并发或通用 Native 崩溃/持久化验收。
