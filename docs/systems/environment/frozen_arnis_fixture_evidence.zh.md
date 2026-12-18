# 保留的 Arnis 工件诊断

历史 Arnis 源码准备、实时导出器、构建锁、补丁、prepare/export/verify CLI 和 field-overlay 源数据生成器
均已退役。原有受版本控制的工件及其独立源码测试验证义务保持不变；退役的
生成器不再属于受支持的发行或重生成流程。不清理外部源码、构建目录、缓存或安装。

历史来源：Arnis `v3.0.0`，上游 commit
`af521c99124b5e07ecba018ea54f2ac47b6441d5`，连续导出器补丁
`0001-cmo-continuous-bundle-export-v1`，SHA-256
`26536836d46aa7bc3e03da3449b4c52391f096527ab58f365d5dd4b96b9052ee`。
旧锁和补丁仍可从 Git 历史追溯。

两份保留的七项校验清单、全部 31 个原始文件 pin 与语义断言由 `tests/scenario/` 与 `tests/tools/`
下的源码测试承担。保留的 field-overlay 原始字节及仅元数据的断言仍接受独立验证。旧 field-acceptance 命令已退役，原有报告核对及负向断言由源码测试承担。正常 Viz 已使用 `examples/viz/assets/scene_geometry/` 下的固定展示快照。历史 Python importer 已停止作为生产 reader 导出及分发；原通用测试 importer 与合成 bundle writer 同时退役。命名 Chicago/Eastern 证据绑定同一份已校验的原始字节，用固定 grid 和独立 float64 数学保留历史断言，不恢复任意 descriptor 选择资源或格式准入。

Native Environment 现通过 `load_eastern_plain_terrain_fixture(fixture_root)` 仅准入精确 Eastern
population，`load_eastern_plain_field_overlay(fixture_root)` 保持独立事务。迁移根目录只选择同一组
锁定字节，不选择新 bundle。Environment-owned literal table 提供几何、grid 与来源元数据，原始
raster 的字节 pin 和插值保持。Ground 使用其 literal mirror 与持有的字节快照，预测数学继续独立于
native。仅测试的编译态 table probe 对照原件检查跨语言一致性。fresh native/runtime/distribution
资格与独立 K6 验收仍区别于该实现状态。

旧 tools 侧预览命令、绘图、reader 和几何推导模块已无生产入口；受控内存数学样例和历史几何断言仅由独立源码测试保留。
历史输出契约如下：

- `continuous_field_overlay.png` 与 `continuous_field_metrics.json`；
- 合同为 `cmo.static_scene_geometry.v1` 的 `static_scene_geometry.json`；
- 使用真实米制 Z 比例的 `static_scene_preview.png`。

已解析建筑生成刚性棱柱，源 XY footprint 不变；已解析零层道路按实际宽度生成 DEM
贴合走廊，派生边界面会裁到 DEM 范围，但源 centerline 不变。桥梁
（`bridge=true`、正 layer、线状 centerline）解析为 `abutment_interpolated_deck`
走廊：centerline 两端点从 DEM 采样作为桥台锚点，桥面标高沿弧长线性插值。此推导不
声称任何实测桥面标高（`deck_profile.deck_elevation_measured` 恒为 `false`），
桥台落在有限 DEM 之外的桥仍保持 held。缺少米制剖面的屋顶、非桥梁高层通道和地下
道路保持显式 held，不猜测高度。

冻结输入和签入的 bundle 仍可逐字节校验。历史来源不构成实时重生成承诺。
