# 选定的本地中性记录 Checkpoint 证据

[English](consumer_checkpoint.md)

现有[中性记录 Checkpoint Owner](neutral_record_transfer.py) 将实际分支和
已准入的中性文本记录捕获至私有 Native 克隆。新增
[Checkpoint 证据服务](consumer_checkpoint.py) 检视一个明确选定且已存在的
本地 Checkpoint，不代替消费者执行捕获或恢复操作。这是
`STATE_TRANSFER` 的限定被动元数据切片，并非整个状态转移能力族。

## 精确选择与验证

可信组装方须已通过 `capture_world_record_checkpoint` 持有真实不透明的
`NeutralRecordCheckpoint`。Owner 通过
`describe_world_record_checkpoint` 提供分离后的元数据。组装方在可信捕获
边界（或独立可信渠道）选择精确预期元数据，再打开消费者服务；通过
`PinnedByteSelection` 提供预期原始 SHA-256 和确切字节长度。服务不从候选
证据推导预期选择，不搜索 Checkpoint，匹配失败后不自动刷新。
确切契约为 `ef.neutral_record.checkpoint_evidence` 版本 1，部署模式
`EMBEDDED`。使用示例见英文页。

每次读取均调用现有 Checkpoint Owner 的验证路径，检查私有捕获分支的
Native 原始期望是否仍然有效；不创建新克隆。不可变的
[SDK 契约](../../echelon_forge_sdk/contracts/consumer_checkpoint.py) 对应
Canonical JSON v2 元数据文档，schema 为
`ef.neutral_record.checkpoint_evidence.v1`：

- 历史源 World 身份和独立的私有捕获状态 World 身份使用既有 Runtime
  Identity v1 投影；两项均为精确分离的 `runtime_world_ref` 规范
  artifact，在元数据文档中嵌套为 JSON 对象。
- 捕获状态的 Native step、event cursor、state digest、RNG digest、
  termination、episode seed 保留原有快照事实语义；三个 uint64 数值
  按十进制文本编码，避免精度损失。
- 已准入的中性记录 descriptor/artifact pin 描述资源 schema，并非动态记录文本。
- 完整规范文档的原始 SHA-256 和字节长度绑定不可变元数据，但既不是
  Native state digest，也不是既定 Checkpoint codec、完整闭包身份、凭证、
  签名、状态载荷序列化或跨版本兼容身份。

历史源 World 可以推进、改写记录或退休，不改变独立捕获状态。通过既有
独立 Owner API 恢复的 World（不是本服务能力）可以具有相同捕获状态事实，
但 Native 身份不同。同一源和相同事实再次捕获的 Checkpoint 也具有独有
私有 World 身份，不能代替此选择。

错误 Owner、已退休 Checkpoint、失效的私有 Native 期望、错误元数据摘要或
字节长度均明确拒绝。服务将既有 Owner 错误映射为
`ConsumerRefusal(OWNER_REFUSED)`。适配器关闭自身访问，不关闭
Checkpoint、源 World 或独立恢复的 World；已返回的元数据始终是历史
证据，不构成当前性声明。消费者不获得记录内容、状态字节、Native 期望、
分支、roster、资源 Owner、访问授权、变更或恢复能力。私有捕获身份并非
定位符或访问凭证。

所有 Owner 和服务调用均须由可信组装方串行化。不声明并发所有权、主体鉴权、
远程可见性、外部归档验证、持久状态、通用状态转移或回放以及独立执行证据。
Native Owner 继续拥有捕获与恢复；完整 plan/build/profile、时钟、待处理
工作、适用的全部状态/资源/Agency 闭包以及兼容性、安全与 Owner 准入要求
仍需单独满足。

[test_consumer_checkpoint_evidence.py](../../tests/runtime/bindings/test_consumer_checkpoint_evidence.py)
覆盖真实捕获、当前性、历史隔离、错误 Checkpoint 拒绝、退休以及 Host
读取路径；
[test_consumer_checkpoint_contract.py](../../tests/architecture/runtime_contracts/test_consumer_checkpoint_contract.py)
覆盖被动契约结构、精度及选择约束。

## 分离后的元数据制品发布与重新读取

可信 Owner 组装方可在 Checkpoint 退役前，将精确选定的元数据发布至一个
新建本地文件。唯一的输出是该元数据，不是私有捕获状态。离线消费者必须
通过独立可信渠道持有相同的选定 Pin 与字节长度，不能用候选文件计算自己的
预期值。

```python
from pathlib import Path
from python.simulation.consumer_checkpoint import publish_neutral_record_checkpoint_metadata
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import (
    read_checkpoint_metadata_file,
)

path = Path("checkpoint-metadata.json")  # 已存在的可信目录下尚不存在的文件
published = publish_neutral_record_checkpoint_metadata(checkpoint, path, selection=selected)

# 此后即使在无 Native Runtime 的新 SDK-only 进程中也可读取：
reopened = read_checkpoint_metadata_file(path, selection=selected)
assert reopened == published
```

Owner 侧发布先复用现有选定读取路径，验证实际 Checkpoint 当前性以及摘要和
长度；写入同一现有元数据契约的规范字节，不另增封装或 Schema。在调用方
串行化组装、且本地文件系统支持硬链接的前提下，发布方写入并刷新临时文件，
再将完整字节链接至新目标。已有目标（包括符号链接）不被覆盖；普通的拒绝
或链接前故障不会产生已发布文件。I/O 错误明确传播，不静默覆盖或回退复制。
该能力不是追加式 Journal、存储服务、签名、目录隔离机制或断电保证
（未确认目录项持久化）。仅限由调用方选择的可信已存在父目录及普通文件。

脱离 Owner 的读取器还支持
`read_checkpoint_metadata_bytes(data, selection=selected)`。两种读取入口均
要求选定长度为正且不超过 16,384 字节；解析之前验证独立原始字节 Pin 和
精确长度，再拒绝重复键及非规范 v2 JSON、非精确 Schema / 字段，并复用现有
元数据与嵌套 Runtime Identity Validator。即使重新计算候选制品的 Pin，非
规范编码或无效字段仍被拒绝。文件最多读取选定长度加一个字节。无效选择、
不匹配及畸形制品均产生 `CheckpointMetadataArtifactError`，文件访问错误
按 I/O 异常传播。合法的分离制品仅可验证选定内容及格式，不证明发布者。
退役后可在无 Native Runtime 依赖的 SDK-only 进程读取，但不证明 Checkpoint
仍有效、执行成功、访问权、Replay 或恢复。实际发布、退役、隔离进程重新读取、
替换拒绝、独占目标及 I/O 故障的测试均扩展上述两个现有测试模块。

## 剩余 RunReceipt 与 World 关联依赖

不能把该元数据制品标记为 RunReceipt，亦不能作为实际执行的 World 关联。
[Experiment InputLock 与可比性 ADR](../../docs/architecture/standards/resolved_experiment_input_lock_adr.zh.md)
记录此前 Native Receipt 引用资格验证，并说明旧的可选 RunRecorder / Ledger
外壳已随 #356 退役。历史证据并非受维护的生产发布方。现有 Native Facade
以及 [Session](../experiment/runtime_session_adapter.py) /
[Backend](../experiment/runtime_facade_backend.py) Adapter 提供选定的本地操作
及结果事实，但未提供现有
[RunReceipt Validator](../runtime_contracts/run_receipt.py) 所要求的持久化
终态运行证据与确认。独立的
[Training Export](../experiment/runtime_facade_training_export.py) 也明确不是
RunReceipt。Checkpoint 捕获的私有 World 与历史源 World 不同，二者均不提供
实际执行结果索引到 Receipt World ID 的观测关联。

后续由生产 Owner 主导的集成需要满足以下依赖，均超出本次元数据实现：

| 依赖 | 责任与验收边界 |
| --- | --- |
| 1. Admission / Attempt | 真实受维护执行 Owner 将独立规范 InputLock 和已准入 Composition 绑定至 Run/Attempt/Host 身份，在执行发生效果前写入已确认的 Admission。拒绝的 Attempt 不得成为已准入 Run；Admission 与执行之间中断时保留不确定性，不构造虚假完成。 |
| 2. 终态生命周期与输出 | 同一已准入生命周期内捕获真实调度器拓扑、Plan/Build/依赖、有效种子/配置、Native Validation 及实际操作/结果；持久化真实终态事件、Journal 尾部、结果及引用输出制品。仅 Owner 观测并完成持久化确认后才可 Receipt 完成。中断、状态未知及部分 World 完成不得通过完整成功门槛。 |
| 3. 精确 World 关联 | 同一实际执行边界记录每个预期结果索引对应的真实 World ID、Host Boot、Incarnation 及 Epoch；持久化由 Receipt 绑定的拓扑与 World Scope 制品。不得用排序、数量、分离 Checkpoint ID 或调用方构造值替代。 |
| 4. 重新打开并 Join | 生产 Owner 按现有 Writer Role / 规范契约输出 RunReceipt 封装，复用 `validate_run_receipt` 和 [ResolvedInputLock](../experiment/resolved_input_lock.py) 的 `join_run_receipt_path`。新进程重新打开并验证规范字节、制品长度/摘要/媒体/保留类别、运行来源及完整 World 关联。拒绝损坏、缺失、替换、过期或外部运行的证据。中断、失败及部分完成运行不得与完整成功样本一并比较。 |

前两项要求明确选择和设计受维护的持久化 Owner 机制，而非赋予 SDK 新的 Authority，
或复活已退役 Candidate。Native Owner 集成必须满足现有生命周期语义并采用独立
观测的真实事实。校验和资格测试 Fixture 不是生产证据。脱离 Owner 的 SDK 可以
传输和校验后续 Owner 输出，不可签发、补造或提升其保证等级。

若独占硬链接已经成功但移除临时链接失败，调用可能报告 I/O 错误而完整目标已存在。
不得覆盖重试；应使用独立保留的精确 pin 重新读取目标确认结果。该接口不承诺目录持久确认事务。

## 明确选定的中性文本状态制品与独立记录导入

Checkpoint Owner 另提供一项**包含记录内容**的独立制品，限定于一个中性无
决策文本记录；它不是原元数据 Consumer Read，也不是可移植 Native
Checkpoint。可信组装方明确选择实际捕获 Checkpoint 所含文本，在可信捕获
边界独立保留新制品的精确 Pin 和长度。Schema 为
`ef.neutral_record.checkpoint_text_state.v1`，仅包含 Schema Version、
原有规范 `checkpoint_metadata` 对象与该条 `record_text` 字符串；
不输出其他动态记录、Native World 状态、Policy/Model 可执行数据、
源 Grant 或活跃 Owner。

```python
from python.simulation.neutral_record_transfer import (
    describe_world_record_checkpoint_text_state,
    import_world_record_checkpoint_text_state,
)
from python.simulation.consumer_checkpoint import publish_neutral_record_checkpoint_text_state
from echelon_forge_sdk.contracts.consumer_checkpoint_artifacts import (
    read_checkpoint_text_state_file,
)

# 可信捕获边界通过 describe_world_record_checkpoint_text_state(checkpoint)
# 明确选定实际文本状态，retained_selection 独立绑定整个新制品的规范字节，
# 不使用元数据制品 Pin，也不根据候选文件计算预期 Pin。
published = publish_neutral_record_checkpoint_text_state(
    checkpoint, record_path, selection=retained_selection,
)
# 此后即使原 Checkpoint / 进程已退役：
reading = read_checkpoint_text_state_file(record_path, selection=retained_selection)
# destination_world: 独立选定实际当前 Native World 和 Expectation
# destination_record: 独立准入且当前为空的中性记录 Endpoint
expected = import_world_record_checkpoint_text_state(
    reading.state.canonical_bytes(), destination_world, destination_record,
    selection=retained_selection,
)
```

发布重新检查实际私有 Checkpoint 当前性和精确选定内容，复用元数据制品的
独占本地文件发布机制。SDK-only 读取器限制选定正字节长度最多 65,536，
解析前校验独立原始 SHA-256 及精确长度，拒绝重复键，复用原有 Checkpoint
元数据校验，并验证整个规范 v2 编码。精确保留 Unicode Scalar 文本（包括
换行和未规范化字符）；超限文本或编码后的制品、无法编码的现有文本值明确
拒绝，不做静默规范化。元数据和文本状态读取器不接受对方格式。字节/格式
失败通过 `CheckpointTextStateArtifactError` 表示，I/O 错误传播。与上文相同
的可信本地路径和发布限制仍适用。该制品包含调用方记录的**数据**，没有加密、
签名，因此需明确选择发布以及存储/访问方式。原元数据读取路径不会自动附带
文本内容。

文本记录导入是可信调用方串行化的 **Owner 侧**操作，不是 Consumer
写权限，也不是 `restore_world_record_checkpoint`。重新验证独立选定
的完整字节制品，复用现有 Owner Resource / Admission 检查来解析实际
当前已准入中性记录 Member，要求与捕获记录完全相同的 Descriptor/Artifact
Pin 和当前空接收 Revision，并验证独立选定的实际 Native World 及
Expectation。六项实际观测快照事实（Step、Cursor、State/RNG Digest、
Termination、Seed）必须匹配捕获元数据；不匹配不通过推进或迁移 World
修复。唯一提交边界是现有 `record_world_text`。不从制品重建之前的
记录或 World Expectation，而将精确文本写入新的实际 Attachment，由 Owner
返回新记录 Revision。历史身份仍在制品中；新记录的 `copied_from` 不
宣称发生 World Copy。

目标端提供**自身**独立 Admission / Grant；Resource Pin 相同不等于
完整 Policy Descriptor / Grant 相同。源 Policy / Role 不被加载或继承。
接收 Owner 已独立存在；导入不建立授权、发布来源或跨版本兼容。六项快照
事实并非完整 Native World / Continuation Identity；匹配只说明该实际目标
的对比事实符合要求，不能证明 World 完全等价或确定性复现。这里未实现
Native State/World Rehydration、Replay、通用 State Transfer 或 RunReceipt。
完整 World + Record Restore 仍限定于现有本地私有 Checkpoint Owner 更强的
完整 Resource 和 Guarded Native Clone 契约；可移植完整状态闭包和实际生产
RunReceipt / World Association 保留原有依赖与验收门槛。

实际测试在源退役后读取选定制品，在新进程独立构造真实 Native/Record
接收 Owner，确认目标为新的独立 World，导入不改变当前 Native 状态，并通过
实际记录提交边界恢复文本。错误 Pin、不同实际捕获、畸形格式/元数据、
过期或不同 World 事实、不同 Resource、非空/过期接收端及覆盖均拒绝，不
重建任何 World 或替换接收端先前文本。
