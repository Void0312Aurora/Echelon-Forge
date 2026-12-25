# 仅 SDK 的本地读尝试恢复

English: [SDK-only local read-attempt recovery](consumer_read_journal_recovery.md).

现有[Host v1 元数据日志](../../python/simulation/consumer_host.zh.md)现在可使用
已安装的仅标准库 `echelon_forge_sdk` 独立查询。[reader 及共享 codec](consumer_read_journal_files.py)
复用已有 schema/version、精确选择验证、状态解码和中断标记解释。writer 创建、
状态转换与实际 owner 调用仍由 CMO Host 实现，SDK reader 不导入该实现，也不提供 writer。

可信装配方必须独立保留本地已有路径、日志 UUID、精确
`ConsumerServiceSelection`、容量及包含 session UUID 和 idempotency key 的原
`LocalReadAttemptRef`。不能从日志本身或关联标签反推这些期望。

```python
from echelon_forge_sdk.contracts.consumer_read_journal_files import LocalReadAttemptRecoveryReader

reader = LocalReadAttemptRecoveryReader(
    journal_path, journal_id=expected_journal_id,
    selection=expected_selection, capacity=expected_capacity,
)
try:
    metadata = reader.recover_read_metadata(original_reference)
    print(metadata.state, metadata.refusal_reason)
finally:
    reader.close()
```

reader 实现既有 `LocalReadAttemptRecoveryAccess`，仅返回
`LocalReadAttemptMetadata`：预留、已取消、已返回、已拒绝（仅原因）、不确定、
未保留。已有 `INVOKING` 标记统一为 `INDETERMINATE`，不能判定实际读取是否
发生。返回标记不恢复读值，也不证明当前 owner 有效性或本地期限前交付。既有 v1
拒绝词汇将新 busy 保存为 OWNER_REFUSED，将本地期限届满保存为 LOCAL_ACCESS_CLOSED，
不恢复新的本地生命周期代码。引用、选择不匹配、路径不可用或存储损坏
按照已有读日志拒绝语义故障封闭。打开以及每次元数据读取时检查 v1 实际普通表、列类型及主键顺序；
替换为视图或畸形 schema 的相同投影行不足以认证格式。不恢复 owner 准入或 Runtime 终态结果，
不执行、重试或创建新历史。

v1 文件保持不变，rollback-journal 和 `synchronous=FULL`。reader 只打开精确
已有路径，允许 SQLite 自身 hot-journal 回滚，然后启用 `query_only`，仅查询记录。
不是敌对文件解析器、可写日志接口或网络/存储硬件恢复保证。关闭独立选定 reader
不关闭 writer、Host 或 owner；关闭 writer 的委托恢复访问也不撤销独立打开的历史 reader。

共享的[已有文件连接工具](local_sqlite.py)核验同步级别，不推断 schema 或状态机。
另一套实际 Native [持久操作日志](consumer_durable_steps.zh.md)继续使用
`synchronous=EXTRA`，并非读元数据格式。两者只使用 SQLite 标准库。

证据：[实际 Host v1 记录、实际 owner 读中断及独立仅 SDK 进程](../../tests/runtime/bindings/test_consumer_sdk_read_recovery.py)；
[已有 Host 元数据生命周期与存储故障](../../tests/runtime/bindings/test_consumer_read_journal.py)。
