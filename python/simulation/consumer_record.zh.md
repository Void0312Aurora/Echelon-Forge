# 选定的本地中性记录消费者

[English](consumer_record.md)

[NeutralTextRecordConsumerService](consumer_record.py) 是实际 resource-admitted
本地中性文本记录的独立、可信、由调用方串行化的 **embedded 只读** 消费路径。
它复用[已有中性记录 owner](neutral_record_transfer.py) 对实际 resource/member、
固定 record revision、实际 World/state attachment 的校验。
这是选定的中性记录 projection，不是单室物理观测、通用 Information/Policy 或 UAA
服务、checkpoint reader 或 transfer API。记录内容是调用方明确记录的惰性文本，
不是物理或观测 World truth。

## 精确选择与使用

在可信的 owner assembly 边界：

- 独立选定既有 `NativeRecordWorldSelection`：实际支持的 native facade/branch、
  公共 World 值及不透明的当前 state expectation。
- 独立选定既有 `NeutralRecordEndpoint`：实际 roster 与当前 member、
  精确 descriptor/artifact pin 及固定 record expectation。
- 选择 contract ref `echelon_forge.neutral_text_record`、version `1`、
  family `INFORMATION_VIEWS`、mode `EMBEDDED`。此选择仅指具体 v1 本地记录形状。
  已有 resource body 仍严格为 `echelon_forge.neutral_text_record.v1\n`，
  服务不增加资源编码、跨 release API 保证或 transport profile。

```python
from python.simulation.consumer_record import NeutralTextRecordConsumerService

# world 和 endpoint 来自可信 assembly 边界独立选定的实际准入 owner。
service = NeutralTextRecordConsumerService(
    world, endpoint,
    contract_ref="echelon_forge.neutral_text_record",
    contract_version="1",
)
try:
    reading = service.read()
    text = reading.text
    source_world = reading.world_ref
finally:
    service.close()
```

独立消费者可以通过选定的同步只读 Protocol 获取此服务，而非接收原生 facade、
record owner 或 roster。读取返回冻结的时点 `NeutralTextRecordReading`：精确惰性文本、
分离且只读的 World 标识、已有复制操作中的来源 World 标识（若有），以及独立选定的
descriptor/artifact pin。不会返回 native snapshot expectation、model、member、
callback、branch handle 或 resource bytes。结果不授予 receipt、state transfer、
visibility 或后续 owner access 准入，也不是可移植产物序列化。

支持的 API 无法获取或推进 World、写入记录、加载资源、reset/replace member、
capture/restore checkpoint 或进行决策。每次 `read()` 复用 owner 的
`read_world_record` 和精确校验。对于缺失 record value（不可用不表示为空字符串）、
错误 resource/member/world 选择、陈旧记录或 World state/attachment、已退役
member/resource 均拒绝；已真实记录的空字符串是合法值。服务不会自动 refresh
陈旧 expectation 或按名称改选更新的记录。可信 assembly 必须重新独立选定 record
和 World，再建立新服务。先前返回的惰性读取值不随 owner 状态更新而改变，
不构成当前性声明。

`close()` 仅释放本地选择引用并可重复调用；不关闭 World、不 reset/retire record，
也不销毁其他独立消费者。关闭后的读取拒绝。调用者必须对实际 World、roster、
record owner、service 及其他消费者与 lifecycle 操作进行外部串行化。
本地 `ConsumerRefusal` 映射既有显式 owner 拒绝，不是权威执行结果或安全远程诊断。
不承诺多客户端并发、sandbox、认证、权限、远程访问或持久历史。

[test_consumer_record_service.py](../../tests/runtime/bindings/test_consumer_record_service.py)
的资格验证使用现有真实 resource/member 准入及 native World/branch fixture，不伪造
current expectation。单室读取与中性记录读取是不同的选定 owner 路径。
广义 Information、资源获取、state transfer 仍需 owner 单独取得资格，否则保持 held。

独立的[所有者提交日志服务](../../echelon_forge_sdk/contracts/consumer_record_journal.zh.md)
读取明确选定的记录所有者 generation，包括一致记录快照及实际保留提交。该服务不宣称
本固定读取所要求的精确当前 Native World/attachment，两者的准入和当前性范围不同。
