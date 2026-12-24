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
