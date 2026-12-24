# 选定静态 Environment 投影检视（Consumer SDK #636）

[English](consumer_environment.md)

`environment` 能力族的 `ef.environment_substrate.world_zone_projection_inspection`
版本 `1` 是准确的 Embedded 选定只读服务。读取已创作的中性 Environment manifest 的
**静态 surface-only zone setup proposal**，不是实际 World 状态、实时地图／环境
provider、地图／World 生成、地形天气查询、导航或者物化。[纯 SDK 合同](consumer_environment.py)
没有 EF 反向依赖；[实际适配器](../../python/scenario/environment_substrate/consumer_environment.py)
归 Environment substrate owner，与 ScenarioCompiler 和 runtime setup 分离。
可信调用方串行的 EF 装配预先固定 source bytes 及全部独立期望；Consumer 不提交任意路径、
取得资源权益或构造 provider。

## 精确 source 与独立选择的 product

`StaticEnvironmentProjectionSelection` 包含逻辑 source 标签、manifest ID、准确 profile
ID、声明 coordinate frame，以及两个独立 `PinnedByteSelection` raw SHA-256/size：

- 完整实际 owner `EnvironmentManifest.to_metadata()` 的精确序列化 source，保留原始
  空白、JSON key 顺序、UTF-8 字节；
- 实际预期 `EnvironmentProjectionSetupPayload.to_metadata()` 的既有 finite ASCII JSON
  encoder 序列化（Environment generator v2 的编码 helper 亦使用它，但不调用 generator）。
  这是 adapter 选择的 detached setup product 原始字节表示，不是 owner semantic digest
  或 World 权威准入证明。

适配器仅接收 v1 static manifest contract、schema `1`、`local_enu_m` frame、预期
manifest/profile identity 和装配者设定的 source/product byte budget。调用实际
[EnvironmentManifest constructor](../../python/scenario/environment_substrate/manifest.py)，
拒绝重复/无效 JSON、nonfinite、字段缺失/默认/不同 normalization 后的完整 metadata
roundtrip。既有 manifest admission 也要求声明为 object 的 properties、provenance、
component attributes 及 opaque relationship/validation-evidence 记录具有正确 collection
shape；此处不验证这些 opaque 记录的语义。既有 projection owner 自身允许的数值转换、
缺省行为不变；投影输出仍须与
独立预期精确字节一致，而非 SDK 实现另一套 geometry/normalization。

[Projection setup owner](../../python/scenario/environment_substrate/projection_setup.py)
已复用[manifest validation](../../python/scenario/environment_substrate/validation.py) 与
[static projection](../../python/scenario/environment_substrate/projection.py)。既有
surface-only setup gate 要求 `world_zone_definition`、可接受 surface code、匹配来源证据、
无丢弃 rich attributes、`no_held_capability_release`。错误 geometry、component、surface、
unsupported target 等返回实际 owner 拒绝；SDK 不重写几何、映射、catalog、validation 或
setup。即使 owner 投影成功，独立预期 product 不匹配也拒绝。

`StaticEnvironmentProjectionReading` 保留准确 source/setup 字节、identity、source
schema/contract 及 setup contract、声明 extent、不可变 typed rectangle rows、每个 zone
的实际 source evidence 与整体 projection evidence。每行保留 source object ID、name、
投影坐标/尺寸/heading、mapped surface，以及 actual owner 的 catalog/branch/layer/
component IDs 和声明 provenance。未转换声明 frame；extent 不是实际覆盖。已验证空
projection 为零行，但不证明实际 World 中空。SDK 不凭空补齐 geometry 或数据。

每次 read 包括 Host attach 预检都重新验证。source 是装配时预选的不变字节，不自动发现
或刷新；变化需重新选定。关闭只撤销本地访问，既得字节和冻结 metadata 仍可使用。
Byte budget 仅限制选定输入和序列化输出，不承诺所有 owner 中间内存或不可信上传处理。

## 实际证据及保持的完整目标

[`tests/scenario/test_consumer_environment_projection.py`](../../tests/scenario/test_consumer_environment_projection.py)
以实际 manifest owner 创作中性 garden rectangle，并由实际 projection setup owner 独立生成
预期 product。验证独立精确 raw pin/size、不可变 owner zone/evidence、known-empty、
unsupported geometry/surface/rich-drop 等 owner 拒绝、无效/变化 metadata、profile、budget、
真实 Embedded Host 与局部关闭。不触发实际 World setup、执行或地图生成器。

WP3 通用 Environment 的 provider/layer catalog、地形/地图 geometry、天气/水/光照、
point/bulk/region/tile 采样和分辨率、有有效时间与真实 source/quality/coverage/absence、
units/frame/datum 转换、资源权益/闭包、物化与实时一致发布仍需各自 actual owner 与原验收
证据；该窄切片不减少完整目标，不是 GIS 实现或 Environment provider 总体验收。
见[能力清单](consumer_capabilities.zh.md)和[held boundaries](consumer_services.zh.md)。
