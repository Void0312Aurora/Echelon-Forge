# 选定资源的私有管道候选接口

这一标准库实现面向 WP8 的传输互操作步骤，并非通用 Remote Host，也未改变 Embedded、Remote、Offline 部署模式。可信调用方显式提供两个已连接的阻塞二进制流，负责串行化调用、进程及流生命周期，并独立提供资源精确预期。产品不启动进程、不搜索端点、不监听网络、不认证授权、不复用连接作多路并发、不自动重试，也不回退。协议错误或对端不响应时，调用方必须自行关闭或终止通道；不可信对端不在本限定验收范围内。

`ef.consumer.selected_read.pipe.v1` 使用四字节无符号大端长度及精确紧凑 ASCII JSON 消息体（有限值、按代码点排序、拒绝重复键和额外字段）。精确帧字节上限在 512 字节至 8 MiB；超限、截断或不兼容的消息均拒绝。序号为 0 至 2^53-1 的精确整数，一次只允许一个请求；序号 0 协商后只能读取或关闭。协商精确匹配服务族、契约引用及版本、编码与帧预算，以及独立选择的资源身份、描述符和内容两组 raw SHA-256 pin 及字节长度。不得通过请求打开任意路径、选择任意 Owner 或回退。

若协商帧预算能容纳握手但无法容纳实际读取应答，服务端在发送该结果任何字节前明确失败，并关闭对应 reader；调用方应选择足够预算。

当前选定展示资源 profile 以规范 base64 传输实际 Content Owner 验证的不可变描述符/正文，SDK 在返回之前重新校验两组 pin 和字节长度。SDK 不复刻 Content schema；source/license 是可信对端的声明元数据，并非 SDK 独立认证其真实性、版权或准入。Owner 侧以已有选定读取服务装配，仅关闭对应 reader，不关闭底层 Host/World。实际 Owner 拒绝只传类型，不泄露诊断；协议错误/EOF 使客户端失效，不自动重执行，也不作为权威操作状态。

参见[英文接口及示例](process_read.md)。实际中性资源的独立进程采用测试调用方启动，并在 SDK-only 与 CMO+SDK 两套隔离环境中验证。生产接口本身没有外部程序运行功能。完整 Remote Host 仍须完成 Owner 准入、作用域及 principal 安全、传输认证/TLS、限额及时限、可恢复操作、其他编码与异步流、多平台和跨版本验收，均未被本候选实现替代。

## 新增二进制与 TLS 候选（第八轮）

原 Base64 profile 保持不变。显式使用
`resource_bulk_pipe_offer(max_frame_bytes, max_payload_bytes)`
选择 `ef.consumer.presentation_resource_read.binary_chunks.v1`。
描述符和内容合计最多 64 MiB，独立于单帧 512..8 MiB 上限；
先传相关 JSON 元数据，再按描述符、内容的顺序传输已知长度的原始分块。
只有两份独立 pin 都通过才返回结果；不支持自动降级、公开增量流、
随机访问、压缩或断点续传。

`SelectedResourceTLSClient` 与
`python.simulation.consumer_process_tls.serve_selected_resource_tls`
在已连接的原始 socket 上复用相同 profile，入口会自行执行 TLS 1.3 握手，拒绝已握手 socket。
两端均需证书验证和独立选取的 DER 叶证书 SHA-256 pin，
客户端另需主机名验证，socket 需有限正超时。
可信组装方把预期对端绑定到精确资源与实际 Owner 工厂；
只有对端和精确协商均通过后才取得读取权限，退出时关闭选定
读取与 socket，不关闭底层 Owner/Host。证书、信任配置及原始连接由调用者提供，禁止并发修改 TLS Context。
这不是通用授权、PKI 生命周期、分布式权威、期限/取消或服务发现机制，
不能将其视为已验收的 Remote Host。

### 选定证书主体准入（第九轮候选）

显式 `ScopedResourceTLSSelection` 合并精确 Host incarnation、Owner
scope、资源 pins 及 offer。新增独立 scoped 初始选择 profile，握手
最多 16 KiB，不会自动回落；旧无 scope Base64/二进制协议不变。
客户端只提供独立选定路由与预期服务器证书 pin，不能自行声明主体、
权限、任意定位符或底层 Owner。

可信服务端组装通过专用实际 `EmbeddedReadHost` 和有限不可变
`ScopedResourceGrant` 集合建立 `ScopedResourceTLSAuthority`。
实际验证的 TLS 1.3 叶证书映射至唯一可信主体，授权对应精确路由。
不存在、未配置、过期、撤销、占用或预算耗尽的授权统一拒绝，
且只有验证对端和路由后才获取读取权限。每授权同时最多一个访问，
读取尝试预算跨重连累积；可信撤销关闭读取而非 Host。
租期自组装起按单调时间计算，打开前、读取前和成功读取后检查。
专用 Host 操作与撤销串行；不将拒绝或超时解释为执行终态。

并非通用 Remote Host、PKI 管理或外部监听器；可信调用者负责证书、
信任、socket、主体映射、独立 scope 与资源选择。租期不能中断阻塞
Owner 调用或撤回已经发送的 detached 字节；socket 空闲超时并非完整
请求 deadline。未宣称分布式授权、持久策略、通用配额限流或 token 签发。
