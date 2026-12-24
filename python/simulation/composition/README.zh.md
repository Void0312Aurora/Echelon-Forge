# Runtime composition owner

当前 producer 生成 `runtime_package_provenance.v2.json` 与 `producer_metadata.v2.json`，
采用对应 v2 schema ID 与实际源码闭合清单。SDK namespace 迁移改变源码事实，不改变 Runtime
request/lock/projection 或分离身份产物字节。历史 v1 provenance 与 producer metadata schema
文件保留迁移前精确字节；当前 producer/validator 不将 v1 收据准入为当前证据。历史核验需使用其
精确旧源码／解释器／schema 上下文，不能通过源码别名或静默重写收据伪造证据。diagnostics v1
结构不变。

此纯标准库 value 层拥有维护中的 Runtime composition 合同，不拥有原生执行。
它不同于无领域准入的通用 [`echelon_forge_sdk/composition/`](../../../echelon_forge_sdk/composition/) 机制，也独立于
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

Package resolver 的只读 Mapping 视图可导出用于检查，但导出值并不能证明原始
descriptor、profile、bundle 或 overlay 字节。Producer 与直接 receipt builder
均要求 resolver 的原始输入解析结果，重新准入其确切字节，并绑定实际的五项
raw bundle artifact；由 closed-plan owner 校验六项 owner 输入后才声明 readiness。
Producer 源码证据来自实际提供的源码字节，而不是从导出摘要推断的证明，也不构成
原生执行 authority。

Default 与限定 reference 的静态图生成使用同一套选定的 engine metadata binder、
registration/factory/domain owner 比较与图 identity 组装。静态图产物表达 fixture
identity；原生执行证据仍以独立观测的 registration、owner scope 与 topology 为准。

使用[统一产物图 CLI](../../../tools/maintenance/README.zh.md) 执行
`generate`、`check` 与显式 `produce`。Owner 模块执行 value 操作，不负责仓库发布。
独立测试 Node oracle 和 native Authority qualification 与生产保持分离。
