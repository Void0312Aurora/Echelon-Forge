# 选定的 World 资源包

语言：[English](world_resource_bundles.md) | 简体中文

## Owner 与支持范围

`python.scenario.world_resources` 封装可复用的 authoring product，不保存 live World
state。它复用既有 Environment Substrate generator、catalog、manifest、projection
和 derived-product owner；`ScenarioCompiler` 和 native `RuntimeFacade` 继续负责
实例化与 admission。这是 #545/#564 的有界实现，不代表 World/State/Dynamics
目标全部完成，也不替换 #558 冻结的迁移结论。

当前只接纳显式选择的 local-ENU/metre/degree Environment manifest，或既有
`deterministic_fixture_generator@g0-k.20260606` 请求，以及 exact catalog/profile、
source/evidence 字节引用和可选普通 prefab（`entities`、`zones`、`groups`）。没有自动
catalog discovery、可执行资源、通用 generator dispatch 或 research 自动晋升。
Prefab 解释仍属 ScenarioCompiler。Room-temperature 是独立 Mechanism 资源，
将其作为未消费成员塞进 bundle 不构成第二种 World domain adopter。

选定的 `groups` 原样保留。场景合并根、普通导入和已选预制体中的编组后，才由既有 CSG
编译器展开。重复标识、坐标系、编制来源文件的存在性及生成名称冲突仍由原编译器检查。
编组本身不授予指挥权。初始命令送达后，航行控制器通过原生写入接口提交精确的站位关系。
包内预制体不允许文件导入、环境覆盖及任意元数据。

Surface zones 进入既有 native setup；metadata-only 建筑、非权威派生索引保留原有
边界，不新增碰撞、LOS、cover、raster import 或可变 topology。冻结 Eastern raster
仍由原 exact-population owner 管理；bundle 不扩展 native snapshot/transfer。

## 精确构建与历史读取

`WorldResourceInput(declaration, snapshot)` 使用既有 `Declaration` 和不可变
`RawFileSnapshot`，要求 raw SHA-256 pin。`WorldDefinition` 明确 key/version、
`ExplicitReference`、frame/units 和 projection。有限 slot 包括：

- `environment`：`environment.manifest` 或 `environment.generator_request`；
- `catalog:<catalog-id>`：每个被引用的 `environment.catalog`；
- `profile:<profile-id>`：`environment.projection_profile`；
- `source:<label>`：`world.source_evidence`，覆盖全部声明的 generation evidence；
- `assembly:<id>`：`scenario.prefab_assembly.v1`，选定的根为 `assembly:root`；
- `prefab:<label>`：`scenario.prefab`，保留选定字节，不重新编码。

`ef.world-build-record.v2` 记录选定的生产者，按产品绑定相关实现文件。生成器变更后，
若清单字节相同，投影和索引仍可复用。修改索引实现不会重建区域或预制体。旧版 v1
仍可读取，但不作为 v2 缓存命中；历史读取不依赖当前实现文件。

`compile_world_resources(definition, resources, previous=None)` 复用 Composition
binding 和领域验证，发布 environment manifest、zone projection、静态 derived products、
透传 prefab、带 build record 的 pinned manifest，以及独立的本次复用 receipt。
不兼容 frame/units/catalog/profile、held capability 和空 setup projection 会失败。
记录包含 generator/seed/source identity 和实际 producer 源码 hash，并非完整工具链锁，
也不证明物理 fidelity。Source/license evidence 是作者声明，不自动证明 rights；
是否发布、分发仍由现有 caller/release owner 按仓库许可约定决定。

增量 recipe 绑定 typed selection（key/kind/owner/role/pin）、选项和 producer 源码闭包；
换 kind 的相同字节不复用旧 recipe。历史 reader 验证每个 product 的完整 typed input inventory，
按保留的 producer record 复核 recipe，不依赖当前源文件。Stored manifest 的 generation source
必须与 object-level source/evidence 和 producer identity 一致；给缺边/矛盾 manifest 重新 pin
不构成准入。未变产品保留原不可变对象。
Prefab-only 更改复用环境产品；生成请求变化使相关下游失效。生成阶段使用的 profile
是 manifest 输入，避免先发布未通过 profile 引用验证的产品。Clean 与 incremental
产物 manifest 一致，复用 receipt 可不同；没有全局 cache/store。

`read_compiled_world_bundle(manifest_snapshot, payload_snapshots, expected=declaration)`
要求独立选定的 exact key/kind/owner/pin，验证必需 payload、role 和依赖事实，并直接
保留字节。历史发布产品无需当前源重新生成；这证明产品 identity，不证明作者的转换
声明真实。缺失或不兼容显式失败，不自动换版本、下载、重建或返回部分 bundle。
Native owner 仍独立解释和 admission。

## 包内递归组合

没有 `assembly:` 时仍逐个合并选定的 prefab。使用组合时，每一步都是单独的
`WorldResourceInput`，由同一 WorldDefinition 的 `ExplicitReference` 指定版本和内容。
[完整 JSON 示例](world_resource_bundles.md#composing-pinned-prefabs)先对 `Lead` 的航向做
有前提的修改，再与另一个 prefab 顺序组合。

[组合规则](../../../python/scenario/world_prefabs.py)只读取已选择的槽位，不解析路径。
所有叶子和操作都要从唯一根可达；环、缺失输入、重复操作数与额外字段会报错。
共享叶子的各分支独立解码，依赖排序决定计算顺序，输入数组顺序决定结果顺序。

- `include` 引入一个输入；`compose` 顺序拼接至少两个实体名互不冲突的输入。
- `overlay` 接收两个输入，`replace_entities` 须逐一列出全部同名实体且不得重复。
  替换保留原位置。组和区域只追加，仍由原 Scenario 所有者检查约束。
- `patch` 要求具名实体的原值与 `expected` 精确一致。只支持三元本地位置 `pos`（`m`）
  和数值航向 `heading`（`deg`）。
- `derive` 指定 `entity`、`object_id`、原位置 `expected` 和 `unit: "m"`，按选定
  Environment 的唯一矩形对象取 x/y 并保留 z。它依赖保留的 manifest，不采样地形高度。

[World 编译器](../../../python/scenario/world_resources.py)保留源、操作及每个 `assembled:<id>`
产品。仅 `assembled:root` 进入普通合并，原始叶子仍接受形状检查。历史读取和增量复用
都从包内输入重放每个 v1 纯操作，逐字节核对中间及最终结果；仅重新固定摘要并不足够。
投影和派生产物还须对应已选 manifest、profile 及请求。验证不重新执行外部生成器，
也不替代原生准入。[行为测试](../../../tests/scenario/test_world_prefab_assembly.py)覆盖
增量复用、嵌套顺序和中间产物不一致。

## 普通 Scenario、Experiment 与生命周期

普通 file-backed Scenario 可使用 `world_bundle`，字段为 `manifest_file`、
`manifest_pin`（`profile`/`digest`）、`key`（`namespace`/`local_id`/`exact_version`）
和 `payload_files`。完整示意 JSON 见英文页；路径为相对 compiler repository root
的 portable child，不依赖进程 CWD。`ScenarioCompiler.compile_path` 验证后复用原
prefab merge 和 projection ingestion，随后编译 native layout；冲突 identity 显式失败，
不引入 last-load-wins。指令变为 detached `meta.world_bundle` provenance。
两个 Scenario 可复用一个资源包，以不同 seed/initial conditions 创建独立 native state。
内存调用可用 `compile_world_bundle_scenario`；shared seam 与 file caller 保留相同的选定
key/manifest pin/product provenance，拒绝 caller 预填冲突 `meta.world_bundle`；diagnostic
source label 不生成文件来源事实。

实际 manifest/payload read 以 `resource` role 记录。Experiment projection 连同 root
scenario 投影这些已消费事实，保留历史 semantic-JSON/raw-other digest profile；资源包
raw pin 单独保存在 provenance，不冒充历史 lock profile。每次读取同时保留原路径和解析后的目标。
查找缓存时复核目标和摘要，修改时间不变也可能使缓存失效。`compile_path` 还会核对
选定 World 资源的精确字节。只改 JSON 格式可能不影响历史语义摘要，但新选择仍须满足
原始字节固定值。上述检查不提供文件系统租约。

新 bundle 是显式新选择，保留产品和已 admission 实例不随源文件热更新；失败加载不改
旧产品。历史读取可不依赖原 source evidence 的可用性，重建仍需要精确输入与支持的
producer。不新增 distributed acquisition/cache、lease、通用 state codec 或跨 owner rollback。

### 编译模板与实例隔离

命中路径缓存时，编译器同时检查派生运行模板和合并后的场景。修改缓存内的航路、
生成配置、奖励或原生目标会使缓存失效，不改变已记录的输入摘要。每个加载器拥有
独立的目标和奖励塑形值。运行时副本隔离嵌套值，轻量批次上下文仍省略完整布局。

## 证据与未完成目标

`tests/scenario/test_world_resource_bundle.py` 覆盖独立选择、历史 relocation、错误 pin/
缺失/版本、generator/profile/catalog 兼容、clean/incremental parity、未受影响产品复用、
普通 Scenario/Experiment read facts，以及两个真实 native setup/observation/step owner。
原 generator API 默认不带 profiles，既有 fixture 保持不变；新增 keyword
`projection_profiles` 用于生成期间验证显式 catalog 的 profile 引用。

五种完整 composition operator、任意递归 World Definition、第二类 native raster/content
资源 admission、semantic retile/multi-parent State identity、通用 Dynamics 调度和完整
managed-state transfer 仍是明确未完成的原始目标/owner 决策，不因本测试而成为 N/A。
#636 SDK 与新分发路线继续独立推进。
