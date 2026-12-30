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
loaded raster/overlay settings export 与 native resource reconstruction 仍未支持，
不会在 child World 中静默丢失。

### 准入与证据边界

普通 `RuntimeFacade` setup 当前只准入 analytic terrain profile，不准入 metric raster。
因此 public layout selector 对这些 profile 返回 `false` 且不改变 source fact。普通 binding
测试覆盖 analytic setup、owner/World isolation/retirement、只读 value 与不支持的转换结果，
不构成正向 raster admission 证据。

[`test_environment_fixture_transactions.cpp`](../../tests/test_environment_fixture_transactions.cpp)
中的 raster/overlay 正向用例通过 `world_raw_quarantine` 加载 exact frozen population；
[`test_environment_terrain_point.cpp`](../../tests/test_environment_terrain_point.cpp)
的全 cell/slope/row-major snapshot 用例使用 Environment source-test access。
它们证明 native owner 转换，不证明普通 facade importer。
既有 [Ground/Arnis 晋升边界](../../../docs/architecture/work/issues/rfc458_native_reference_implementation.zh.md)
保持不变。正向 public raster 声明之前仍需 owner 批准的 typed metric-resource setup request、
backend admission、原子 publication/failure 与普通 facade consumer qualification；
公开 fixture loader 或绕过 unsupported transfer 不等于这些实现。

### 独立 analytic wind Field

`wind_field_source_reference()` 标识 `get_atmosphere_at` 已有的风速向量。默认模型对
`environment.atmosphere.wind` 与地形高程分别记录修订。风向仍按 NAV 来向解释，风速
单位为 m/s，风切变随高度线性变化。成功写入风场或改变坐标锚点后旧引用失效；恢复设置时
若风场与锚点均不变则保留引用。非有限参数在归一化或发布前被拒绝。未实现该可选接口的
模型不提供风场时效性保证。

### 递归 elevation 查询分区

既有 terrain LOS consumer 使用 owner-private
[`ElevationPartitionIndex`](elevation_partition_index.h)。Binary refinement tree 将半开
logical cell rectangle 递归分到有界 leaf；children 无重叠或遗漏地覆盖 parent。每个 summary
保留 descendant source cells 的精确 min/max（metre、原 raster frame/datum）。这是有损 derived
view，不是第二 elevation Field 或可逆 coarse surface；partial-leaf query 读取原 cell，错误
coverage 返回空 range。Signed/anisotropic step 与 row/column layout 通过原 raster owner 映射，
不推断新 frame。

只有实际 rounded ray 的最小有限高度不低于 bounding maximum 时，LOS 才用该上界证明原
interior samples 全 clear；其他情况运行原逐 sample 路径，保留 first blocker、coverage failure
和 provenance。`sample_count` 表示逻辑上决定的 sample 数，不是 memory access 次数。该索引
不改变 sampling、terrain source、physical fidelity 或 Ground 晋升边界。

首个适用 query 私下构建全部 immutable index，再发布 cache。它可丢弃、不序列化，
不改变已加载 raster 的原生转移限制。Exact storage permutation 保留 cell correspondence 与 cache；新 raster
publication 丢弃 cache，失败 replacement、wind 和 surface-only 变化保留。独立 Environment
owner 构建独立 cache，仍适用既有 caller-serialized provider/kernel operation scope。这些
query partition 归单一 Environment authority，不是独立 commit/lifetime owner、通用 recursive
representation/permission API、跨 World correspondence 或 AMR。

### 实测 elevation region 关系

实际 provider 现可签发 immutable
[`TerrainElevationRegion`](../../runtime/contracts/environment/terrain_elevation_region.h)：
仅在实测 raster 生效且 frame/datum 已声明时，接受非空 half-open source-cell rectangle。
Receipt 保留 source instance、logical/representation revision、grid geometry、coverage 和
精确 metre extrema。Analytic fallback 或未知 metadata 不升级为 region authority。
它是有损 range view，不是重建 height、新 Field、数值 resolution 或 task visibility／movement／write permission。

Owner 检查 currentness 和严格包含的 refinement。支持递归嵌套 region，以及重叠 parent 的共同
subregion，不新增 ChildOf 或 dependency-DAG 边。Refinement 严格减小 coverage；反向是
containment，而非合法 refinement cycle。Overlap 对称，无 build/execution 次序语义。
Region 比较要求同 current source 和 geometry。Exact storage permutation 后可由 owner
显式 correspondence 得到新 receipt，logical cells/extrema 不变，但不复活旧 representation。
新 logical publication、frame/datum、provider 或 lifetime 即使 bytes 相同也不对应。

普通 terrain LOS 在 metadata 允许时消费 region range proof；rounded ray bound、原 source
sampling/count/first blocker 保留。未知 metadata 的 legacy fixture 仍用既有 private index
优化，不伪造 frame/datum。Range facts/index 可丢弃、不序列化且限于单个 provider，不带来跨 World authority 或独立 spatial commit owner。
