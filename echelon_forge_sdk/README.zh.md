# Echelon Forge Consumer SDK 源码边界

[English](README.md)

EF 仓库维护唯一规范且可移植的 Python 命名空间 `echelon_forge_sdk`：

- [composition](composition/README.md)：依赖末端结构和身份机制，不裁决领域准入或 owner 权威。
- [contracts](contracts/README.zh.md)：公共被动身份、选定读取、能力清单与服务合同；held 项不授予访问。
- [client](client/README.zh.md)：已支持的消费端读取／连接寿命，不负责构造 owner/runtime。

Runtime 专属 Authority 和 RunReceipt 语义保留于 [EF Runtime 合同](../python/runtime_contracts/README.zh.md)；
实际 World、Information、执行、内容、Host 权威保留于 EF owner。SDK 不反向导入 EF runtime、原生或维护工具。
迁移退休旧内部 `python.composition`、`python.consumer_sdk` 与五个移迁的
`python.runtime_contracts` 模块，不复制实现、不隐式 fallback。通过唯一规范命名空间共享 class identity。
既有分离身份产物 schema、profile 与字节保持不变。

源码边界本身不代表独立分发资格、ABI/wire 承诺或全能力 SDK 发布。参见[拟议分发决策与验证关口](../docs/decisions/consumer_sdk_distribution_and_interface_adr.zh.md)。
