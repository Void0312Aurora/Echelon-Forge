# Consumer SDK 消费端边界（RFC #636）

本目录维护客户端 API，而不是 Runtime Owner、Provider 或 Host。客户端依赖明确的公共契约与选择，不拥有 World、Agency、UAA、调度、身份、授权与发布。独立 Python SDK 产品当前为本地候选，尚未正式发布。依赖策略允许客户端依赖契约层和自身，不允许依赖 Owner 实现。

## 已实现切片

`offline.OfflineIdentityClient` 接收既有 `RuntimeIdentityArtifactSelection`，委托 P3-B 分离产物读取器。调用方独立提供 kind、schema version、digest profile 与预期 SHA-256 pin；无隐式默认、发现、回退、写入、缓存或活动 Host 连接。返回的不可变 `VerifiedRuntimeIdentityArtifact` 不代表历史快照/回放、实时实体有效性、真实性或权限。

[独立示例](../../examples/consumer/read_runtime_identity_artifact.py)复用该客户端，不能把待检查的摘要旁文件当作独立 pin 来源。源码归档及带生产完整性凭据的独立 SDK wheel（单独或与匹配的 `cmo` wheel 共装）安装探针检查该客户端的真实调用、导入来源、无隐式非标准库依赖、精确字节和篡改拒绝，只核验实际离线读取，不代表 Native 或实时/远端资格验证。

## 部署与安全边界

| 模式 | 当前边界 | 后续全部要求 |
| --- | --- | --- |
| Offline | 调用方控制的本地普通文件；独立 pin、有界精确读取及解析；不写入。 | 可信源选择、必要的许可/授权、历史/来源与清单闭合。未承诺恶意文件系统路径隔离、时间限额、并发发布一致性或跨版本产物发布策略。 |
| Embedded | 显式连接至 Owner 预绑定的只读 Host，每个 session 精确选择一个服务；可信调用方对实际 Owner 的全部访问负责串行化，不包含主体认证或租约权限。 | 通用 composition/Host 发现、多 scope 准入与权限、租约/角色/控制权分离及失效、调度、Owner 效应边界、并发/回调/关闭、错误与故障、实际 Owner 验证。 |
| Remote | 通用模式尚未验收；显式[选定资源私有管道及 TLS 候选接口](process_read.zh.md)具有本地请求时限及选定主体准入，不是通用 Remote Host 或故障转移。 | 认证主体/轮换/撤销及授权，每次调用的 scope/session/capability，传输安全、解析/资源上限、配额/准入、取消/去重/状态恢复、安全日志/审计、隔离与故障注入及清理。 |

`transport.EmbeddedConsumerTransport` 只连接显式传入的嵌入式 `ConsumerHostAccess`，不搜索 Host、不创建 Owner、不返回 Owner 侧终止 Host 的接口。每个连接只跟踪由自身 attach 的 session；关闭连接阻止保留的连接访问对象继续 attach，关闭相应 session 及其选定 reader，而不关闭 Owner Host、其他连接或 World。现有本地 Host 在可能失败的清理之前先撤销访问；异常清理失败仍然可见，客户端不能强制非合规外部端点撤销尚未撤销的访问。服务的选择与实际源的每次检查由 Owner 负责，而不是静态能力元数据决定。全部访问仍要求可信调用方串行化，不承诺并发或远端 session 安全。

`connection.available_selections()` 对实现 `ConsumerHostSelectionAccess` 的显式连接端点查询精确、不可变的预绑定服务列表。旧端点、已关闭连接显式拒绝；没有 catalog fallback、Owner 调用或权限推断。列出的服务仍可拒绝 attach/read。可信组装方可对单一选定 detached read 启用 `SelectedReadOperationAccess`，参见[本地 Host 契约](../../python/simulation/consumer_host.zh.md)：有界 session 内保留 prepare、调用、结果、调用前取消及不确定失败，不等同于通用权威/持久操作生命周期。

对于显式预绑定 owner scope，`connection.available_scoped_selections()` 通过独立的
`LocalOwnerScopeSelectionAccess` 提供 Host incarnation、owner scope 标签及确切合同的 inventory。
客户端选择独立预期的 scope 与合同，不采用列表首项；裸 `available_selections()` 或
`attach(service_selection)` 不会隐式选择 scoped owner。选定的 scoped session 使用
`LocalScopedReadSessionAccess.scoped_access` 提供独立的本地 access identity，而非权限凭证。
可信组装方可以跨连接撤销该 scope 而不影响其他 scope；客户端自身的 session／connection close
仍相互独立。这是本地可信组装切片，不代表通用认证 scope 准入（见[Host 合同](../../python/simulation/consumer_host.zh.md)）。

`ConsumerTransport` 与 `ConsumerConnection` 仍是结构型 Protocol，不宣告通用远端传输、wire schema、认证、租约或权威持久 operation；独立的选定资源管道及 TLS 候选具有精确 wire profile 及显式授权策略，并非通用 Host 连接；可选本地读取尝试元数据日志支持明确的历史恢复，不保留读取结果或自动重新执行。离线客户端不连接 Host，不回退到嵌入式桥接，并保留 Owner 选择错误及显式静态能力拒绝。[英文示例](README.md)展示从可信 EF 组装方传入已绑定 endpoint 后的独立客户端用法；[实际集成测试](../../tests/runtime/bindings/test_embedded_consumer_client.py)覆盖两个不同的真实中性服务与独立 World scope。源码归档与带完整凭据的 wheel 测试还检查连接客户端的导入不引入 Provider 或非标准库依赖；[独立安装 Owner 验收](../../tests/runtime/bindings/installed_consumer_owner_probe.py) 还从经过精确验证的安装产品执行选定普通房间、记录、inline 创作、展示资源、InputLock 与 trace Owner；扩展验收还执行预绑定 prefab 编译、记录引用历史、静态环境投影及日志重开恢复。每次通过只对对应精确构建及范围有效。

静态能力协商不等于身份认证；契约选择不等于 World/角色准入；摘要正确不等于签名有效。缺失能力显式拒绝，不得回退至原始 Runtime、诊断路径或其他模式。普通错误不泄露未获准的 Owner 状态。客户端不另建权限注册表；RFC 原定安全、管理、生命周期与兼容/发布义务均保留。

## 分发设计约束

本地 #636 候选只迁移一次规范源码至 `echelon_forge_sdk`。纯 Python 第一方产品
`echelon-forge-consumer-sdk==0.2.0` 独占该命名空间；`cmo==0.2.0` 声明精确 SDK 依赖并保留自身
`python`、`gym_envs` 与 Native 成员。不复制实现、不隐式回退。两者由同一经验证的 EF 源码归档构建，
参见[分发验证驱动](../../tests/architecture/build_system/consumer_sdk_distribution_probe.py)。
本地元数据与安装检查不代表授权正式发布、兼容承诺或关闭 WP9 全部逻辑产品。
独立 Native C++ value package 保持不变，同源精确匹配不代表稳定 ABI。

公共契约、包/源码、传输/wire、ABI、Owner 语义版本及兼容性分别验证；本目录不宣告远端传输、额外绑定、外部依赖或 ABI 冻结。参见 [#636](https://github.com/Void0312Aurora/Echelon-Forge/issues/636) 与既有 Runtime 及公共契约文档。

新增安装验收还覆盖同契约不同 Owner scope 的隔离及撤销、实际最新 publication 游标及缺口、选定 Checkpoint 被动元数据，以及真正独立 SDK-only 进程经[私有管道候选](process_read.zh.md)调用实际 Content Owner。未验收一般远端传输或安全准入。详见各自 Owner 合同；所有既定验收关口保留。
