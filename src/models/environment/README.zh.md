# `src/models/environment` 边界

`models/environment` 保存环境模型默认实现和环境 snapshot。

这里的 terrain 与 maritime/environment snapshot 是供 engine 和 system 查询的模型，不构成
land-domain terrain control、movement、sensing、fires 或 damage runtime。

## 允许

- wind、terrain、environment snapshot 等模型实现。
- 环境查询所需的纯计算辅助。

## 禁止

- ECS system registration。
- runtime owner 或 batch runtime。
- Python binding。
- land-domain terrain ownership 或 ground movement/sensing/fires/damage 行为。

## 迁移备注

环境状态 component 属于 `components/basic` 或更明确目录；环境计算模型属于本目录。

## 有效高程源与存储布局

默认 provider 的 `terrain_elevation_source_reference()` 描述现有 **effective scalar
elevation**。固定语义标签为 `environment.terrain.elevation`，weak provider epoch
区分实际实例，logical publication 与 storage representation revision 独立。
Native readout 另外绑定 kernel 当前 World epoch。普通 room entity reader 复用同一
source-fact 合同；detached fact 比较本身不是 live owner check、access grant、content
digest 或持久 identity service。

已准入 metric raster 经 `set_terrain_raster_layout` 支持精确 row-major/column-major
置换，三个 cell array 同步转换，geometry、cell size、pin、feature overlay 和数值查询
不变。成功 layout change 只推进 representation revision，返回旧 layout 也不复活旧
revision。完整 raster replacement 即使输入相同，也视为新的 logical publication；
切换 effective analytic profile 或 geodetic frame 同样使旧 logical fact 失效。
Wind、仅 surface 的 zone、companion field overlay 不改变 elevation。输入验证失败
不修改 revision 或 active data。该操作不准入其他 source population、不重采样或改变
数值 resolution、不实现 AMR，也不定义独立拥有的 partition。

现有 height/slope/ground-query consumer 实际读取置换后的存储；snapshot surface code
仍按 row-major 输出。Raw paired terrain-point query 保持原 coverage/source 语义。
Effective scalar readout 保留原 off-raster analytic fallback，不声明 datum-aware paired
surface、passability 或 richer `query_terrain`。Rich optional query 仍 unavailable；
独立 settings export 仍阻断 loaded raster/overlay；完整 selected native transfer 使用另一条成对路径。

### 准入与证据边界

普通 `RuntimeFacade::admit_terrain_resource(request, expected)` setup 操作现可准入精确的
既有 `eastern_plain.metric_terrain` version `1` population。Typed request 选择 raw descriptor
byte pin、horizontal frame、vertical datum、metre unit、固定 tile coverage 与 resource-root
locator。Environment owner 独立固定 geometry、file closure 和 decoder，并在 private candidate
中验证完整 frozen file closure；locator 迁移不选择另一 population，可用 `field_overlay_pin` 显式选择固定的
`field_overlay.json`。栅格与伴随层在同一候选中解码，一次发布；错误保留旧栅格、伴随层及修订。
省略 pin 则只替换为栅格，清除旧层。

CPU backend 在同一个 kernel operation lock 下核验 owner-issued elevation readout、读取资源并
发布。旧 logical/representation revision、另一 World/owner、reset、retired slot 均不发布；错误
selection/bytes 保留 active instance、revision 和 mutation flag。成功 replacement 即使输入相等
也退休旧 logical readout；layout conversion 仍只改变 representation。Analytic setup 保留，
其 layout selector 返回 `false` 且不改变 source fact。

[`test_environment_fixture_transactions.cpp`](../../tests/test_environment_fixture_transactions.cpp)
中的 ordinary-facade 全 cell conversion 用例使用 public typed admission，另一个 held raster/overlay
用例仍通过 quarantine setup；
[`test_environment_terrain_point.cpp`](../../tests/test_environment_terrain_point.cpp)
的全 cell/slope/row-major snapshot 用例使用 Environment source-test access。Binding 测试另外
验证 typed selection、bytes/失败原子性、scoped currentness 与 layout round trip。Diagnostics
在 public admission 后检查既有 held height/slope/ground/snapshot consumer，不新增 public Ground query。
既有 [Ground/Arnis 晋升边界](../../../docs/architecture/work/issues/rfc458_native_reference_implementation.zh.md)
保持不变；本 metric Field setup 不是 Ground runtime promotion、任意 raster ingestion 或授予叠加层物理作用。

### 完整 selected native transfer

Native codec 在同一个 kernel operation lock 下捕获 settings 与精确 Eastern terrain closure。
Resource-backed settings 绑定 companion digest，独立 settings reader 不接纳该 envelope。
Environment 先在独立实例中准备全部 raster/layout、zones、frame、weather 和 maritime settings，
再进行一次无抛出发布。重建重新核对固定 geometry、原 raster byte pins 及 literal river/bridge
geometry；caller 重算 digest 不会选择其他数据。失败保留接收方数据、source revisions 与 mutation
state；成功推进接收方自身 revisions，不复制源 epoch 或 writer authority。

Native snapshot expectation、guarded fork、checkpoint 使用该成对路径，在返回前独立重新导出
child 并比较。如果装载请求或原有夹具操作已经加载 Eastern 伴随叠加层，**仅完整 World 历史**还会保留
生成该元数据的确切字节。Environment 区分含伴随项的载荷与普通栅格，核对叠加层原文件的
固定长度和摘要，在私下恢复的栅格上复用原证据约束和几何解码器。无需源目录。各接收端
独立持有数据，替换栅格只清除本端的伴随项。加载伴随项改变历史，不改变高程身份或布局。

独立设置、仅地形和场景配对导出仍拒绝丢弃已加载的叠加层。独立恢复不能安装扩展历史
或静默替换已有伴随项。其他栅格集合、未保留的旧内容仍不支持。叠加层仍限元数据，不授予运动、通行、视线、掩护或火控权限。
见[夹具测试](../../tests/test_environment_fixture_transactions.cpp)及[目录拒绝与重试](../../tests/test_unit_catalog_admission.cpp)。

仅地形载荷为空表示未选择外部资源。只有接收方也无外部地形且能独立导出设置时，
恢复才会成功且不改变状态。空载荷不能清除或默许保留已装载的栅格或叠加层。

### 递归 elevation 查询分区

精确子区域查询使用 Environment 私有的
[`ElevationPartitionIndex`](elevation_partition_index.h)。Binary refinement tree 将半开
logical cell rectangle 递归分到有界 leaf；children 无重叠或遗漏地覆盖 parent。每个 summary
保留 descendant source cells 的精确 min/max（metre、原 raster frame/datum）。这是有损 derived
view，不是第二 elevation Field 或可逆 coarse surface；partial-leaf query 读取原 cell，错误
coverage 返回空 range。Signed/anisotropic step 与 row/column layout 通过原 raster owner 映射，
不推断新 frame。

栅格校验时同步记录整幅高程的最小值和最大值。短射线按原顺序采样。对于至少 32 个间隔的
射线，只有两端绝对高度都不低于整幅最高点时，才检查实际舍入后的首尾内部样本是否在
覆盖范围内，且高度有限、不低于最高点。证明不充分时从首个样本开始原序检查，保留首个
遮挡点、覆盖失败和逻辑 `sample_count`。LOS 不构建分区索引，也不扫描矩形边缘的叶节点。

仅精确子区域查询按需构建不可变索引；缓存可丢弃且不序列化。Exact storage permutation 保留 cell correspondence 与 cache；新 raster
publication 丢弃 cache，失败 replacement、wind 和 surface-only 变化保留。独立 Environment
owner 构建独立 cache，仍适用既有 caller-serialized provider/kernel operation scope。这些
query partition 归单一 Environment authority，不是独立 commit/lifetime owner、通用 recursive
representation/permission API、跨 World correspondence 或 AMR。

### 实测 elevation region 关系

实际 provider 现可签发 immutable
[`TerrainElevationRegion`](../../runtime/contracts/environment/terrain_elevation_region.h)：
仅在实测 raster 生效且 frame/datum 已声明时，接受非空 half-open source-cell rectangle。
Receipt 保留 source instance、logical/representation revision、grid geometry、coverage 和
精确 metre extrema。Analytic fallback 或缺失的 frame/datum 标签 不升级为 region authority。
它是有损 range view，不是重建 height、新 Field、数值 resolution 或 task visibility／movement／write permission。

Owner 检查 currentness 和严格包含的 refinement。支持递归嵌套 region，以及重叠 parent 的共同
subregion，不新增 ChildOf 或 dependency-DAG 边。Refinement 严格减小 coverage；反向是
containment，而非合法 refinement cycle。Overlap 对称，无 build/execution 次序语义。
Region 比较要求同 current source 和 geometry。Exact storage permutation 后可由 owner
显式 correspondence 得到新 receipt，logical cells/extrema 不变，但不复活旧 representation。
新 logical publication、frame/datum、provider 或 lifetime 即使 bytes 相同也不对应。

空的 frame 或 datum 标签不产生区域凭据。固定 Eastern Plain 数据的
`source_provider_native_unspecified` 明确表示提供方未指明垂直基准，允许同一来源内按原始
米值比较，不表示已知物理基准，也不能据此跨来源匹配。

Range facts/index 可丢弃、不序列化且 receiver-local；selected
native terrain resource 在新 receiver 重建它们，不带来跨 World authority 或独立 spatial commit owner。

Trusted kernel 的旧 terrain-profile、fixture-load、frame setter 现先遵守 active terrain
setup writer。Frame mutation 也检查 wind writer，因为两个 logical Field 都依赖 frame。
Layout 仍是 representation 操作，退休旧 writer precondition，而非发布新 logical elevation。
Surface-only 与无关 Field 更新仍独立。Raw provider access 保留为 trusted compatibility seam，
不推导任意 concurrent mutation isolation。

[`test_terrain_elevation_regions.cpp`](../../tests/test_terrain_elevation_regions.cpp)
覆盖实际 provider、range/LOS consumer、storage correspondence、writer compatibility setter
及独立 selected-resource receiver。Range validity 是 static-source publication 有效性，
不是 interval prediction 或 physical error calibration。精确 extrema 在 binary64 保留已准入
binary32 source cells；不提供 interpolated surface 或从两个 extrema 逆向重建。Detached
comparison/proof 仅描述其 receipt；retained user 在 live 消费前仍须由 owner 确定当前有效性。

### 独立 analytic wind Field

既有 `get_atmosphere_at` 的 wind-to vector 现有独立 optional
`wind_field_source_reference`：逻辑 Field 为 `environment.atmosphere.wind`，有独立 provider
lifetime/publication revision，`WindFieldReadout` 再绑定 native World scope。Representation
仍是既有 binary64 NAV-from horizontal wind 与 linear altitude shear；返回 world-frame m/s，
Transform altitude 用 metre，负高度按零、负结果 speed 按零处理。这不是 datum conversion、
新 temperature Field、rich weather-layer admission 或天气物理标定。

普通 CPU facade 读取真实 Air consumer 使用的同一 source，并显式绑定 whole-wind setup writer。
Overlap、foreign/stale source、reset/removed World 的旧 scope 失败；copy 共用 reservation，最后
一份释放后才可重新绑定。先检查 finite parameter 再做原 speed/direction normalization；非法输入
无 publication、保留 writer。Provider 唯一 scalar publication 成功后消费 writer、退休旧 wind
receipt；kernel 旧 setter 也遵守当前 reservation。Readout/label 不授 Policy decision/action
right，该 scope 不是 spatial tile。

普通风场写入和坐标锚点变更必须尊重当前写入权。批量初始化和单个 World 布局会重建
目标 World。请求通过预检后，内核在修改配置前退役该 World 的旧风场写入权，并持有
操作锁直至重建完成。即使风场和锚点不变，旧写入权也不能沿用。未选中的 World 不受影响。
预检拒绝保留原有读数和写入权；进入执行后发生的故障仍按批次失败契约隔离。
未实现可选风场来源接口的模型不提供时效性保证。

Wind 与 elevation 即使同 provider 也为不同逻辑 Field：terrain admission/layout、surface 变化
保留 wind fact/reservation；wind 变化保留 elevation fact/derived elevation index。Geodetic frame
变化使两者失效。仅恢复设置时，只有风参数或坐标系变化才使原风场读数失效。恢复带地形的场景配对
会重新发布接收方的环境状态，即使风参数与坐标系相同，也会使原风场读数及写入权失效。
其他 World 的写入权不变。原 settings 已覆盖影响未来的三个参数，不携带
live writer/read receipt，因此 native branch 复用原 codec。Sample 可丢弃，参数是 persistent state。

[Native owner/实际 Air consumer 测试](../../tests/test_environment_fixture_transactions.cpp)和
[普通 binding 测试](../../../tests/runtime/bindings/test_wind_field.py)覆盖 source 独立、writer
冲突、无关 Field 提交、legacy bypass、非法输入、lifetime/reset/restore 及 branch future。
Operation 仍 caller-serialized；finite 参数不保证任意巨大 coordinate 的结果有限，非有限 read
返回 unavailable。没有新建 generic permission service、任意天气 importer、spatial partition
owner 或全 Dynamics transaction。
