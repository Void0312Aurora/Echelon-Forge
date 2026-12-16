# Runtime composition owner

此纯标准库 value 层拥有维护中的 Runtime composition 合同，不拥有原生执行。
它不同于无领域准入的通用 [`python/composition/`](../../composition/) 机制，也独立于
[Authority 与 RunReceipt](../../runtime_contracts/)。

| Owner | 职责 |
| --- | --- |
| [manifest.py](manifest.py) | Requested/resolved 低层 manifest 与 direct Runtime v1 语义 |
| [projection.py](projection.py) | Runtime request、authority registry 与 admitted catalog lock |
| [profile.py](profile.py) | Profile 选择与类型化 projection |
| [plan.py](plan.py) | Closed execution plan 与六输入 join |
| [evidence.py](evidence.py) | Runtime composition evidence |
| [registry_metadata.py](registry_metadata.py) | 从 [原生声明行](../../../src/core/engine/system_contribution_registry_rows.inc) 派生的不可变 Engine 结构元数据 |
| [package.py](package.py) | Descriptor、raw pin、profile bundle、overlay 与 package 解析 |
| [package_provenance.py](package_provenance.py) | 真实 Python producer 源码／解释器 provenance 和 diagnostics |
| [producer.py](producer.py) | 经 owner 验证的十文件 handoff |
| [artifacts.py](artifacts.py) | 按依赖顺序计算纯 owner 产物 |

生产 producer 使用 Python，替代原 Node/Cordis package。
随包 descriptor 与 owner resource 位于 `packages/`、`profiles/`、`overlays/` 和
`contracts/`。原生 owner 独立重新解析、校验、实例化并执行已准入 profile。
既有交换产物 identity 与历史序列化 host token 不会因迁移产生新语义。
不授予新 backend、trust、plugin 或执行 owner。

使用[统一产物图 CLI](../../../tools/maintenance/README.zh.md) 执行
`generate`、`check` 与显式 `produce`。Owner 模块执行 value 操作，不负责仓库发布。
独立测试 Node oracle 和 native Authority qualification 与生产保持分离。
