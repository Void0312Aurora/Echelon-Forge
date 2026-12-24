# Consumer SDK 消费端边界（RFC #636）

本目录维护客户端 API，而不是 Runtime Owner、Provider 或 Host。客户端依赖明确的公共契约与选择，不拥有 World、Agency、UAA、调度、身份、授权与发布。当前是源码层客户端，并非已独立发布的完整 Python SDK。依赖策略允许客户端依赖契约层和自身，不允许依赖 Owner 实现。

## 已实现切片

`offline.OfflineIdentityClient` 接收既有 `RuntimeIdentityArtifactSelection`，委托 P3-B 分离产物读取器。调用方独立提供 kind、schema version、digest profile 与预期 SHA-256 pin；无隐式默认、发现、回退、写入、缓存或活动 Host 连接。返回的不可变 `VerifiedRuntimeIdentityArtifact` 不代表历史快照/回放、实时实体有效性、真实性或权限。

[独立示例](../../examples/consumer/read_runtime_identity_artifact.py)复用该客户端，不能把待检查的摘要旁文件当作独立 pin 来源。既有源码归档及带生产完整性凭据的 `cmo` wheel 安装探针检查该客户端的真实调用、导入来源、无隐式非标准库依赖、精确字节和篡改拒绝，不代表独立 wheel、Native 或实时/远端资格验证。

## 部署与安全边界

| 模式 | 当前边界 | 后续全部要求 |
| --- | --- | --- |
| Offline | 调用方控制的本地普通文件；独立 pin、有界精确读取及解析；不写入。 | 可信源选择、必要的许可/授权、历史/来源与清单闭合。未承诺恶意文件系统路径隔离、时间限额、并发发布一致性或跨版本产物发布策略。 |
| Embedded | 仅在具体 Owner 服务经过资格验证时可信本地调用；客户端对象、身份值不授予权限。 | Host/session、租约/角色/控制权分离及失效、调度、Owner 效应边界、线程/回调/关闭、错误与故障、实际 Owner 验证。 |
| Remote | 不可用；不存在网络、凭据、认证、传输或故障转移实现。 | 认证主体/轮换/撤销及授权，每次调用的 scope/session/capability，传输安全、解析/资源上限、配额/准入、取消/去重/状态恢复、安全日志/审计、隔离与故障注入及清理。 |

`transport.py` 仅提供尚未实例化的连接型客户端及连接生命周期 Protocol，不冻结端点 wire schema，不建立远端传输、会话或权限。离线客户端不连接 Host，保留 Owner 选择错误及显式的静态能力拒绝。

静态能力协商不等于身份认证；契约选择不等于 World/角色准入；摘要正确不等于签名有效。缺失能力显式拒绝，不得回退至原始 Runtime、诊断路径或其他模式。普通错误不泄露未获准的 Owner 状态。客户端不另建权限注册表；RFC 原定安全、管理、生命周期与兼容/发布义务均保留。

## 分发设计约束

现有 `cmo` wheel 拥有 `python` 安装命名空间。若第二个 wheel 安装同一组模块，将引入升级/卸载路径冲突。因此不创建重复的独立 wheel，后续须审查独立命名空间、共享 Owner 迁移、依赖与版本决定。独立 Native C++ value package 已落地，但同源精确匹配不代表稳定 ABI。

公共契约、包/源码、传输/wire、ABI、Owner 语义版本及兼容性分别验证；本目录不宣告新传输、绑定、外部依赖或 ABI 冻结。参见 [#636](https://github.com/Void0312Aurora/Echelon-Forge/issues/636) 与既有 Runtime 及公共契约文档。
