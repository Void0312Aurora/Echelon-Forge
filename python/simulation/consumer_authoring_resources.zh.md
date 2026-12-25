# 选定的 embedded authoring 检视与不可变资源读取

[English](consumer_authoring_resources.md)

两项独立、精确选择的具体读取 binding 推进 #636 的 World Authoring（WP3）和
Resources/Content（WP5）family，复用已有的
[ScenarioCompiler](../scenario/compiler/service.py) 和
[Content presentation resource owner](../content/presentation_resource.py)。
这不是新编译器、通用资源服务或 live World API。

| Family | 精确 contract ref | Version | 实际 owner 与选定事实 |
| --- | --- | --- | --- |
| `WORLD_AUTHORING` | `ef.scenario.inline_compiled_inspection` | `1` | 实际 inline ScenarioCompiler 编译独立选定的原始 JSON 字节 |
| `RESOURCES_CONTENT` | `ef.presentation-resource.v1.selected_read` | `1` | Content owner 校验独立选定的 v1 静态视觉资源 descriptor 及 body |

两者都是可信本地、同步且由调用方串行化的 **EMBEDDED** 读取。
可移植的 [authoring](../../echelon_forge_sdk/contracts/consumer_authoring.py)、
[resource](../../echelon_forge_sdk/contracts/consumer_resources.py) 及
[raw byte selection](../../echelon_forge_sdk/contracts/consumer_bytes.py)
contract 不依赖 EF owner 或引擎。 `PinnedByteSelection` 是独立的
`raw-file-sha256.v1` pin 和精确字节数，不定位、持有、认证、解释或授权所指字节。

## Owner assembly 与 Host 路由

可信 assembly 提供独立选定的不可变字节、对应期望及正数本地字节预算。
消费者不能提供任意路径、URL、可变 registry 名称、替换 source 或每次读取时另选内容。
每个 binding 打开一个新 adapter，完整 assembly 示例见[英文文档](consumer_authoring_resources.md)。

消费者通过现有 embedded transport 和
[选定 Host/session](consumer_host.zh.md)，按精确 family/ref/version attach。
每个 session 只能路由自身选定的 contract；失败的 preflight 仅关闭新 adapter，不影响
其它 binding，也无 fallback。每次读取重复实际 owner 校验。关闭仅释放本 adapter
及其本地读取访问，已交付的不可变数据不能被追回。本地 `ConsumerRefusal` 保留明确
owner 拒绝及关闭语义，不是安全的远程诊断或权威 operation result。
意外 owner 异常仍可见。该 Host 不提供 principal authorization 或并发访问保证。

## Inline authoring 检视：source、product 与 World

`InlineScenarioSelection` 选定精确原始 JSON 字节。每次读取：

1. 对实际及期望输入字节数检查本地预算，校验 raw pin 与字节数。
2. 解码 UTF-8 JSON，对 duplicate key、非有限数值及非法 UTF-8 scalar text 拒绝，
   要求 JSON object。在进入编译器前拒绝任何 `imports` 或 `groups` block
   （含空 block），而不尝试文件依赖。
3. 调用已有 `ScenarioCompiler.compile_data` 编译精确解码 source，形状检查、
   merge、projection 和 layout 语义由已有 owner 实现。
4. 要求 owner 产物 inline provenance 且无 dependencies。使用
   `CompiledScenario.instantiate` 和编译器既有的
   `encode_codepoint_finite_json_bytes` 编码取得分离的 semantic product，
   将原 owner semantic digest 与这些产物字节校验并检查本地输出字节上限。

`InlineScenarioInspection` 提供独立 source selection、owner name、zone/entity 数量、
warnings、编译产物 semantic SHA-256 以及不可变产物字节。摘要标识编译器 code-point
ordered finite Python JSON semantic product，不是 raw source 摘要、Authority v2
canonical JSON 摘要、runtime metadata closure、build/configuration identity 或
live WorldRef。仅中性 inline authoring 检视取得资格；不返回 mutable compiler、
native handle、live World、execution、准入 grant 或 materialization receipt。
字节预算约束准入输入和返回输出，不是编译器 CPU/memory 预算，也不是不可信输入隔离。

独立的[选定 prebound prefab authoring 检视](consumer_prebound_authoring.zh.md)
对实际编译器的显式顶层 prefab 字节输入取得资格，不改变本 inline-only contract，
也不证明通用 dependencies。

WP3 范围保持不变。通用 definition/catalog 查询、imports、依赖闭包及包含外部输入的
approved-byte 编译、结构化 diagnostics、generation/plan、真实 definition 到
instance/resource/runtime 的兼容性与实际准入 materialization（W4/U3-W）,
以及 World/entity/environment 空间查询、GIS、Dynamics/time-control 和 W1/W2/W3
证据均保留为独立 owner qualification。inline 检视不是编译器 path cache 的精确依赖
闭包，也不替代上述 gate。


## 选定静态来源到新建 Native World

受信 EF 装配端可另外对原有精确 inline 或预绑定 prefab authoring adapter 调用
`materialize_selected_static_scenario(authoring, selection=...)`。
这是独立的本地所有者操作，不是 SDK Host 上的变更服务。
SDK 的被动 `StaticScenarioMaterializationSelection` 独立提供同一原始来源/prefab pins、
预期编译语义产品的准确 raw-byte pin 和尺寸（不能从结果反推），以及 1–16 个精确 uint32
逐 World seed。默认 `ef.scenario.selected_static_world_materialization 1` 保留原准入
profile；显式版本 2（`STATIC_SCENARIO_MATERIALIZATION_V2`）还要求独立选择
`StaticScenarioFrameAnchor(latitude_deg, longitude_deg, height_m)`。Native owner
创建前先与实际编译器解析出的局部坐标系基准核对；v2 可独立选择显式声明或继承的基准值。

v3（`STATIC_SCENARIO_MATERIALIZATION_V3`）还需独立选择
`StaticScenarioEnvironmentSettings`：基础风速、风向、风切变参数，太阳方位角/高度角和
可选 `StaticScenarioMaritimeSettings` 海况/波向/波周期覆盖设置。`None`
表示未配置海况覆盖，区别于显式声明平静海面（sea state 为零）。这些是已符合 provider
规范值域的设置，不是场采样数据或从编译结果反推的期望。

已支持静态 profile 为平坦地形及既有区域布局字段（规范化几何量有限、区域尺寸为正）、
显式时间步长、无实体生成、
无随机化、无其它 authored/runtime settings 或外部文件查找；v2 只额外允许既有
编译器输入 `environment.geodetic_anchor`，v1 继续拒绝它。
v3 还允许已有 `wind`、`illumination`、`maritime` 对象的风速/风向/风切变、太阳方位/高度、
海况/波向/波周期字段，默认值仍由编译器提供。Native 创建前拒绝需要 provider 环绕或截取的非规范值、
非零风参考高度、未支持的环境层、非对象或额外嵌套字段；不复制 provider 的规范化机制。
复用既有输入和产品字节预算。
这是一个选定 profile，不限制普通 ScenarioCompiler 能力或 RFC 总体 World 数量。
不添加数据、图形、模型 provider 或针对消费者的 fallback。

EF owner 复用同一实际 pinned 编译路径，独立核对产品后才创建新的
`RuntimeFacade`，将**同一个**拥有真实 runtime metadata 的编译对象交给既有
`load_compiled_scenario_for_setup_target`，不从消费者反序列化的产品构造第二套布局。
不接受调用方提供的 raw owner、callback 或数据库定位器。既有 Native setup
使用选定 seed，退役构造时的旧 World refs，观察健康准确的新 World、实际 Native
currentness、配置步长、所有者快照 episode seed，并记录实际 Native 身份字节和 World payload
摘要。受信 facade 可通过 `read_world_geometry(expected_world_ref)` 精确选定当前 incarnation、
slot 和 generation；既有 batch owner 在实际 composition operation 内核对 generation，
从已准入环境 provider 的 settings export 独立回读，不保留 setup 入参、不取得 raw ECS lease、
不解码更大的状态迁移 payload。拒绝不支持回读的 provider、未完成的 owner operation、
无法表达的矩形区域。回读保留 provider 实际顺序（可能因 surface 优先级与 authored 顺序不同），
包含平坦地形标志及矩形区域名称、局部坐标中心 X/Y、宽长、heading 和数值 surface code。
同一 settings export 还回读实际局部坐标系基准（纬度、经度为度，高度基准为米；
精确有限的 owner 值，不代表坐标变换），v1–v3 均与编译器实际解析值核对。
仅 v3 对同一精确 generation/operation 的 provider 真实回读，进一步核对 independently selected
和 pinned 编译器规范值一致的基础风、太阳、海况覆盖标记及数值，并拒绝未选择的温跃层设置；
这是存储配置的只读快照而非环境响应采样。
物化操作对独立 pinned 编译布局核对这些规范化值的精确多重集合（包含重复项）后才发布证据。
EF-only 返回值为 `(native_owner, detached_evidence)`，受信装配端保留实际所有者生命期。
消费者可获取不可变证据而非 Native 访问权；它不是活句柄、lease、执行收据或跨所有者操作结果。
发生失败不返回部分初始化所有者，不改动此前已存在的活所有者。

测试观察并转发真实 Native setup 请求（包括精确编译区域字段），与另外独立运行的既有
setup owner 比较成功后的事实。旧 Native `state_digest` **不包含 scenario settings/区域几何或时钟**，
以 `native_world_payload_sha256` 命名，不代表完整 materialized layout 或可移植闭包摘要。
独立可选 `StaticScenarioWorldEvidence.native_geometry` 记录已核对的实际静态区域几何；
不包含此字段的既有 detached evidence 保留明确 unknown 状态；其中新增的可选
`frame_anchor` 同样保留旧证据的 unknown。v2/v3 必须每个 World 均提供与独立选择一致的
基准回读，缺失或不同则在纯 SDK 值验证中拒绝，不导入 Native/编译器。v1/v2 的
`native_environment` 为空；v3 必须每个 World 的该回读与独立选择完全一致。
这些有限投影和 World payload 摘要均不证明全部环境 provider 设置、外部 GIS layers、地形响应、坐标变换、顺序/重叠语义、
通用权威空间查询或任意形状的一致性。
仍需调用方串行化。更广泛 reference/provider 准入、typed 持久 Host 操作、资源/build/
runtime metadata lock、超出静态布局的实体/prefab materialization、W4/U3-W 和独立生产消费者
原始验收均继续保留。

## 静态视觉资源精确字节校验

`PresentationResourceSelection` 选择精确 declaration key（namespace/local ID/version）、
owner ref、声明的 media type 和 format version，以及**分别独立提供的** descriptor
和 content pin/size。每次读取分别检查 descriptor/body 的实际及期望字节数预算，
在调用已有 Content owner 解析封闭 v1 descriptor 前先校验 descriptor pin/size；
声明的 body pin/size 必须匹配独立期望；owner 的 `verify_presentation_resource`
校验精确 key、owner、compatibility 及整个 raw content 字节。同一 body 原样交付给
消费者，不按名称重新打开，也不重新编码。`PresentationResourceReading` 包含原不可变
body、原 descriptor、选定期望及声明的 source ref 和 license。声明的 media format、
license/provenance 不代表解释、许可证权利、签名、发布权限或授权。本服务不渲染或解析
媒体，也不声明通用资源格式。

WP5 范围保持不变。实际资源发现/resolve、独立 lookup/acquisition、typed dependency
closure 以及真实 World/Agency 消费者的解释/准入（分别为 U3-W/U3-A）、可用性/发布权利、
存储与分发、U4 条件决策、chunk/range/relocation/offline 以及 cache retention/revalidation
都是明确独立的 owner qualification。本 slice 不提供 uploader、publishing store、
access grant、resource cache、通用 UAA registry、授权 remote/offline access 或任意 transfer。

## Qualification 与依赖

[test_selected_authoring_resource_services.py](../../tests/runtime/bindings/test_selected_authoring_resource_services.py)
使用实际 ScenarioCompiler 的中性空地输入及实际 Content owner 生成的静态色块，
将分离的 semantic 字节/摘要与实际独立编译器输出比较；通过真实 reader 和 Host
校验原 descriptor/body；覆盖错误 key/owner/media/version/pin/size、字节替换、非法
输入及预算拒绝，编译前 external dependency 拒绝，冻结的分离读值，失败 preflight
隔离、精确路由及独立 session/connection 关闭。
可移植 [test_consumer_authoring_resources.py](../../tests/architecture/runtime_contracts/test_consumer_authoring_resources.py)
在不依赖引擎/provider 的路径校验精确 pin 与 selection 形状。
这些证据仅推进明确列出的 slice，并保留原 compiler/Content owner 验收与回归测试要求。

独立 SDK-only 本地文件读取使用同一 Content v1 编解码器及资源选择，分别在明确的 descriptor/body 字节预算内核验两份独立 pin 的普通文件。Content API 与 Embedded 读取适配器共用一个验证器。这是独立选择的不可变字节获取，不是通用资源注册、权利、缓存或远程获取合同。
