# 选定资源的私有管道候选接口

这一标准库实现面向 WP8 的传输互操作步骤，并非通用 Remote Host，也未改变 Embedded、Remote、Offline 部署模式。可信调用方显式提供两个已连接的阻塞二进制流，负责串行化调用、进程及流生命周期，并独立提供资源精确预期。产品不启动进程、不搜索端点、不监听网络、不认证授权、不复用连接作多路并发、不自动重试，也不回退。协议错误或对端不响应时，调用方必须自行关闭或终止通道；不可信对端不在本限定验收范围内。

`ef.consumer.selected_read.pipe.v1` 使用四字节无符号大端长度及精确紧凑 ASCII JSON 消息体（有限值、按代码点排序、拒绝重复键和额外字段）。精确帧字节上限在 512 字节至 8 MiB；超限、截断或不兼容的消息均拒绝。序号为 0 至 2^53-1 的精确整数，一次只允许一个请求；序号 0 协商后只能读取或关闭。协商精确匹配服务族、契约引用及版本、编码与帧预算，以及独立选择的资源身份、描述符和内容两组 raw SHA-256 pin 及字节长度。不得通过请求打开任意路径、选择任意 Owner 或回退。

若协商帧预算能容纳握手但无法容纳实际读取应答，服务端在发送该结果任何字节前明确失败，并关闭对应 reader；调用方应选择足够预算。

当前选定展示资源 profile 以规范 base64 传输实际 Content Owner 验证的不可变描述符/正文，SDK 在返回前重验两组 pin、字节长度和共享规范 Content descriptor 合同。SDK 不复刻 Content schema；两种编码均拒绝 wire 冗余 source/license 与精确 pinned descriptor 不一致的结果。source/license 仍属于该 descriptor 的声明元数据，并非 SDK 独立认证其真实性、版权或准入。Owner 侧以已有选定读取服务装配，仅关闭对应 reader，不关闭底层 Host/World。实际 Owner 拒绝只传类型，不泄露诊断；协议错误/EOF 使客户端失效，不自动重执行，也不作为权威操作状态。

参见[英文接口及示例](process_read.md)。实际中性资源的独立进程采用测试调用方启动，并在 SDK-only 与 CMO+SDK 两套隔离环境中验证。生产接口本身没有外部程序运行功能。完整 Remote Host 仍须完成 Owner 准入、作用域及 principal 安全、传输认证/TLS、限额及时限、可恢复操作、其他编码与异步流、多平台和跨版本验收，均未被本候选实现替代。

## 新增二进制与 TLS 候选（第八轮）

原 Base64 profile 保持不变。显式使用
`resource_bulk_pipe_offer(max_frame_bytes, max_payload_bytes)`
选择 `ef.consumer.presentation_resource_read.binary_chunks.v1`。
描述符和内容合计最多 64 MiB，独立于单帧 512..8 MiB 上限；
先传相关 JSON 元数据，再按描述符、内容的顺序传输已知长度的原始分块。
只有两份独立 pin、规范 descriptor 合同及 wire 冗余元数据精确一致均通过才返回结果；不支持自动降级、公开增量流、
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
读取尝试预算跨重连累积。可另显式配置
`ScopedResourceGrant(max_attachment_attempts=...)`（1..1,000,000）
累计限制已认证精确路由的 Host 打开尝试。在实际 Host attach（含
factory/preflight 读取）之前消耗预算；失败 preflight 或打开后租期/
请求时限过期均不返还。未知/外部/占用/撤销/耗尽的授权或 Host
attach 前已拒绝的逾期部分请求不消耗。打开尝试与显式读取预算分别
累计，任一耗尽后均用原一般 owner 拒绝后续 attach，不暴露额度
或新增 wire 字段。未指定打开预算时保留原策略；需显式配置才能
限制只打开/关闭的反复调用。可信撤销关闭读取而非 Host。
租期自组装起按单调时间计算，打开前、读取前和成功读取后检查。
专用 Host 操作与撤销串行；不将拒绝或超时解释为执行终态。

并非通用 Remote Host、PKI 管理或外部监听器；可信调用者负责证书、
信任、socket、主体映射、独立 scope 与资源选择。租期不能中断阻塞
Owner 调用或撤回已经发送的 detached 字节；仅 socket 空闲超时并非完整
请求 deadline。未宣称分布式授权、持久策略、通用配额限流或 token 签发。


### 显式本地 TLS 请求时限

既有的选定 TLS 路由在客户端 `SelectedResourceTLSClient` 和服务端
`serve_selected_resource_tls` / `ScopedResourceTLSAuthority.serve`
增加可选参数 `request_timeout_seconds`，为有限正值且不超过一天的本地
单调时间预算。其独立于既有必需的 socket 超时（TLS 握手仍受该超时
限制）与授权租期，不新增 wire 字段、不改变两种精确编码 profile，
亦不把 Owner 准入或时限决定移交客户端。无效本地配置在握手及 socket
所有权转移前拒绝。

客户端从协商、每次读取、关闭各自开始预算，覆盖请求、应答的所有
帧头/体、二进制分块和最终 pin 验证。服务端从等待协商及每次后续
请求开始各自预算，覆盖实际准入读取与发送，因而可在 socket 空闲
超时之前主动关闭空闲连接。慢速持续发送的对端不能通过多次部分收包
重置预算。未要求两端时钟同步或协商共同 deadline；未指定参数时
保留既有 socket 空闲超时行为。

本地时限用尽时抛出
`echelon_forge_sdk.contracts.consumer_tls.TLSRequestDeadlineExceeded`，
撤销对应路由，不返回不完整或逾期结果，不自动重试。其他传输/协议
故障及有类型拒绝仍与 Owner 终态区分。已认证 scoped 服务端在取得
专用 Host 锁后和实际 Owner 读取成功后再次检查预算；前一次失败
不调用 Owner 或消耗新的读取尝试，后一次失败则已发生读取尝试仍
消耗预算，不接受逾期结果。显式重新附着仍需通过相同精确可信准入，
仅使用该授权剩余累计预算；不重建上一连接的结果、执行状态或
重试权限。

这是传输时限，而非可中断 Owner 操作。若 Owner 调用、锁等待或
清理阻塞，服务端仍可能在时限后返回；客户端须自行应用本地预算
停止等待，且已经发送的 detached 字节无法撤回。不宣称通用异步
取消、持久状态恢复、服务监听器或 Remote 模式已获得验收。真实
TLS 测试覆盖慢速帧头、全分块时限、实际 Owner 逾期结果、独立
scope 锁竞争、清理、显式重新附着及预算耗尽，并保留既有精确安装
Owner 验收。

## 独立选择的 Experiment InputLock 文件对

`ef.consumer.input_lock_artifacts.base64.v1` 精确传输 profile 复用已有
`echelon_forge.experiment.input_lock_artifacts` v2 Owner 读取接口、私有管道
序号和拒绝处理、双向 TLS 认证及请求总时限。可信装配先独立固定两个
文件的原始哈希、字节数及实际 Experiment Owner；选择帧和最坏情况响应帧
均须在 Owner 获取之前满足预算。每次读取重新调用 Owner，SDK 独立验证两个
文件的精确字节。协议不允许请求控制文件路径或声称语义运行状态；返回的
`InputLockArtifactBytes` 可包含 Owner 原有文档元数据，但不是运行结果、
RunReceipt 或执行权限。原资源的 base64/bulk 及 scoped TLS 契约保持不变。
此路径不宣称通用 Remote Host、作业、监听器、principal 注册或持久恢复能力。

独立协商的 `input_lock_bulk_pipe_offer(frame_bytes, aggregate_bytes)` 采用
`ef.consumer.input_lock_artifacts.binary_chunks.v1`，仍连接同一个 v2 Owner。
Owner 获取前验证独立选择的总字节数（最多 64 MiB）及精确选择帧。
关联的空读取帧后按 projection、native 顺序发送有界原始分块，复用已有
Content bulk 分块实现。在小帧预算下可读取较大实际文件，不产生 Base64
膨胀；只有两文件精确大小和原始哈希均通过才返回不可变文件对，不单独暴露
任一部分。长度、顺序、哈希、EOF 或元数据错误终止该路径。原 Base64
和 Content profile 保持不变；不宣称降级、重试、断点续传、流式结果或新权限。
