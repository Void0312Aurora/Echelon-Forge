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
source/evidence 字节引用、可选 prefab（`entities`/`zones`/`groups`）及其组合，另可选择 exact
native unit-catalog manifest/member 闭包。没有自动
catalog discovery、可执行资源、通用 generator dispatch 或 research 自动晋升。
Prefab 解释仍属 ScenarioCompiler。Room-temperature 是独立 Mechanism 资源，
将其作为未消费成员塞进 bundle 不构成第二种 World domain adopter。

Surface zones 进入既有 native setup；metadata-only 建筑、非权威派生索引保留原有
边界，不新增碰撞、LOS、cover、任意 raster import 或可变 topology。可选 Eastern
metric terrain 现在接通下述既有 exact-population owner；bundle 不扩展 native snapshot/transfer。

## 精确构建与历史读取

`WorldResourceInput(declaration, snapshot)` 使用既有 `Declaration` 和不可变
`RawFileSnapshot`，要求 raw SHA-256 pin。`WorldDefinition` 明确 key/version、
`ExplicitReference`、frame/units 和 projection。有限 slot 包括：

- `environment`：`environment.manifest` 或 `environment.generator_request`；
- `catalog:<catalog-id>`：每个被引用的 `environment.catalog`；
- `profile:<profile-id>`：`environment.projection_profile`；
- `source:<label>`：`world.source_evidence`，覆盖全部声明的 generation evidence；
- `prefab:<label>`：`scenario.prefab`，保留选定字节，不重新编码；
- `assembly:<id>`：`scenario.prefab_assembly.v1`，可选的固定组合操作，唯一根为 `assembly:root`；
- `unit_catalog`：一个 `content.unit_catalog_manifest`，精确 catalog/version；
- `unit_member:<relative-path>`：`content.unit_definitions` 或
  `content.vulnerability_evidence`，与选定 manifest 的成员 inventory 完全闭合。
- `terrain`：`environment.metric_terrain_descriptor`，仅 `eastern_plain.metric_terrain@1`；
- `terrain_overlay`：可选的 `environment.held_field_overlay`，仅接纳 `native.environment` 的 `eastern_plain.field_overlay@1`，必须同时选择 `terrain`。
- `ground_acceptance`：可选的 `ground.field_acceptance`，仅允许 `ground.fixture` 的 `eastern_plain.field_acceptance@1`，同时要求上述地形和伴随层。
- `terrain_member:<relative-path>`：`environment.metric_terrain_member`，原 native terrain 精确文件闭包。

`compile_world_resources(definition, resources, previous=None)` 复用 Composition
binding 和领域验证，发布 environment manifest、zone projection、静态 derived products、
透传 prefab、带 build record 的 pinned manifest，以及独立的本次复用 receipt。
不兼容 frame/units/catalog/profile、held capability 和空 setup projection 会失败。
`ef.world-build-record.v2` 固定所选生产者清单，每个配方只绑定自身模块和共享身份、编译代码。
生成器变化会重建生成清单；输出字节相同即可复用投影和索引。仅索引实现变化不重建区域或预制件。
v1 历史记录仍按旧的全清单规则读取，不计作 v2 缓存命中。历史读取不打开当前生产者源码。

记录包含 generator/seed/source identity 和实际 producer 源码 hash，并非完整工具链锁，
也不证明物理 fidelity。Source/license evidence 是作者声明，不自动证明 rights；
是否发布、分发仍由现有 caller/release owner 按仓库许可约定决定。

增量 recipe 绑定 typed selection（key/kind/owner/role/pin）、选项和 producer 源码闭包；
换 kind 的相同字节不复用旧 recipe。历史 reader 验证每个 product 的完整 typed input inventory，
按保留的 producer record 复核 recipe，不依赖当前源文件。Stored manifest 的 generation source
必须与 object-level source/evidence 和 producer identity 一致；给缺边/矛盾 manifest 重新 pin
不构成准入。未变产品保留原不可变对象。
Catalog 闭包还独立核对 retained manifest 顶层 inventory，以及各 object 的
`catalog_ref`/`provenance.catalog_id`。即便协调删除 definition/source/product-input
记录，只要保留产品仍要求该 catalog 就会失败；缺失或矛盾的 object lineage 同样失败。
历史验证不重新打开 catalog 源文件，也不重跑 generator 来重建结构证据。
Prefab-only 更改复用环境产品；生成请求变化使相关下游失效。生成阶段使用的 profile
是 manifest 输入，避免先发布未通过 profile 引用验证的产品。Clean 与 incremental
产物 manifest 一致，复用 receipt 可不同；没有全局 cache/store。

`read_compiled_world_bundle(manifest_snapshot, payload_snapshots, expected=declaration)`
要求独立选定的 exact key/kind/owner/pin，验证必需 payload、role 和依赖事实，并直接
保留字节。历史发布产品无需当前源重新生成；这证明产品 identity，不证明作者的转换
声明真实。缺失或不兼容显式失败，不自动换版本、下载、重建或返回部分 bundle。
Native owner 仍独立解释和 admission。

## 本地发布与只读检查

在源码仓库运行[维护命令](../../../tools/maintenance/world_resource_bundle.py)。
`ROOT` 是 Scenario 读取时使用的项目根目录。`REQUEST_SHA256` 是独立选定的请求文件
原始字节摘要，不通过目录扫描选择版本。

```sh
python -B -m tools.maintenance.world_resource_bundle build \
  --root "$ROOT" --file authoring/build.json --sha256 "$REQUEST_SHA256" --output published
python -B -m tools.maintenance.world_resource_bundle inspect \
  --root "$ROOT" --file "$SELECTION_FILE" --sha256 "$SELECTION_SHA256"
```

有 `terrain` 的选定产品可另用[原生高程预览](../../../tools/diagnostics/terrain_elevation_preview.py)。
它使用同一选择文件和独立摘要，在单独的 CPU World 中只准入地形，不生成实体、不推进场景。
颜色表示每个半开源栅格矩形内的最大值，悬停可读最小值与最大值。改变显示网格仅改变分块，
不重建原场、不改变模拟分辨率或授予观察权限。元数据区分数据提供者、存储格式、带符号的网格间距、
当前布局和显示行列数。高程源的原生分辨率未知，不能借用地表分类的 10 米；高程基准未指定，误差未报告。

```sh
python -B -m tools.diagnostics.terrain_elevation_preview \
  --root "$ROOT" --file "$SELECTION_FILE" --sha256 "$SELECTION_SHA256" \
  --columns 128 --rows 100 --output terrain.svg
```


请求是字段封闭的 JSON 对象。`definition` 使用 `WorldDefinition.to_metadata()`；
`inputs` 必须逐一覆盖引用槽位。每项仅含 `path` 和 `owner_ref`，例如某个 prefab 的
`{"path": "authoring/lead.json", "owner_ref": "my.scenario"}`。路径是根目录下的可移植
相对文件名，键、类型与原始摘要由引用指定，不能用文件当前内容反推。唯一可选字段
`previous` 接收上次构建的四字段 `world_bundle` 选择。复用前必须校验旧产物，缺失
或损坏时不会退回全量构建。需要全量构建时显式省略 `previous`。读取命令不触发构建。

`build` 返回供普通 Scenario 指令使用的 `world_bundle`，供第二条命令使用的
`selection_file`、`selection_sha256`，以及构建诊断用的 `receipt_file`、`receipt_sha256`。
回执不是运行时输入。默认发布包括消费所需的全部产品，不含完整创作源，也不授予再分发权。
加 `--reference-inputs` 时，直接传递的 prefab、组合指令、原生 catalog 和 terrain 文件
仍依赖选定的外部位置，生成产品始终写入本地。两种形式的定位列表可不同，但 manifest
摘要相同。搬迁时须保留相对于根目录的布局。

[暂存发布器](../../../tools/maintenance/artifact_publication.py)先安装按摘要命名的载荷、
清单和回执，最后安装选择文件。已有相同字节不重复暂存或替换；同名异内容则拒绝。调用者
须串行化写入并保持输入稳定。同步安装错误触发回滚，不提供崩溃恢复或文件系统租约。
没有可变的“最新版本”指针，消费者显式选择确切版本。

`inspect` 与 Scenario 复用同一受路径约束的读取器。先按保留清单中的对象核对区域顺序、
几何、表面映射和来源，再核对选定的静态表面索引、遮挡候选索引及其版本、能力标志。
即使同步改写区域与索引并重新计算所有摘要，也不能覆盖保留对象的语义。这是只读视图，
不构成原生地形准入、视线或掩体能力授权；摘要也不证明作者身份。
见[发布与原生消费测试](../../../tests/scenario/test_world_resource_publication.py)。

## 从同一份历史 World 派生和执行 Ground 用例

将已固定 `field_acceptance.json` 作为 `ground_acceptance` 单独发布。它不是第十二个
原生地形文件，也不为碰撞、火力或通行规则授予权限。旧地形包不会隐式补选报告。
[Ground 读取器](../../../python/rl/ground/fixture_resources.py) 使用独立的选择文件摘要，
只读取已发布的字节；不要求原生成目录或默认测试目录仍然存在。

```python
from python.rl.ground import GroundFieldProxy, SelectedGroundFixture
from python.rl.ground.fixture_cases import ArnisInfantryFixture
from python.rl.ground.curriculum import run_stage

selected = SelectedGroundFixture.read(root, selection_file, sha256=selection_sha256)
fixture = ArnisInfantryFixture(selected)
proxy = GroundFieldProxy.from_fixture(selected)
report = run_stage("S1_flat_waypoint", seed=42, fixture=fixture)
```

用例派生、预检、步数预算、原生执行、回放和可选的 PPO 管线检查使用同一选择。
原生探针每次重置独立核对私有目录内的地形和覆盖层；验收报告只供 Ground 读取。
缓存和回放区分 World 清单摘要，即便两个选择的栅格和轨迹相同。目录模式保留，显式
目录同样贯穿预检和执行。探针仍是 `native_probe_only`；不替换生产 WorldBatch，
不接管原生数据库或 PPO 配置。

## 选定 metric terrain 的真实消费

`terrain`/`terrain_member:` 保留原 descriptor、两个 opaque raster，以及七个 evidence
文件（合计十个文件）。`environment_substrate.terrain_resource.SelectedTerrainResource`
核对既有 Environment owner table，不按 descriptor 字段选择 geometry、文件或 parser，
不读取 preview/report。仅显式选择 `terrain_overlay` 时，独立传输约定才要求第十一个文件
`field_overlay.json` 和准确摘要。缺失、额外、别名路径、版本/pin 或字节变化
均在构建及历史读取阶段失败。`read(root)` 仅一次读取显式 root；历史 bundle 无需原 locator。
新增该选择保持未变 Environment 产品复用，clean/incremental manifest 相同。

ScenarioCompiler 通过 canonical base64 保留 opaque bytes，并持有不可变
`CompiledScenario.terrain_resource`。普通 bundle 的 occurrence/read facts 覆盖二进制：
实际 JSON 保留原 JSON digest profile；非 JSON 即使 locator 以 `.json` 结尾也记录
raw-byte fact。传输编码不是 raster conversion/refinement，也不是另一来源。
显式非 flat terrain、geodetic anchor 或 world-yaw randomization 与固定 local frame
冲突，在 setup 前失败；没有隐式 reprojection。

显式接纳的 `FacadeBatchBackend` 先完成普通 native setup，再将 retained bytes 暂存于
独立 operation-private 目录，以各 World 新鲜的 owner-issued elevation precondition
调用原 `RuntimeFacade.admit_terrain_resource`。Native Environment 独立核对全部 frozen
闭包，继续独占 decoder/publisher。成功或失败均清理临时 locator；reset 重新准入 retained
选择，独立 backend 保持各自 mutable World。Native admission 失败使该 reset 保持 unready，
不是跨 World transaction/rollback 承诺。临时文件消失后由 native Environment 保留内存 raster。
完整 native snapshot/fork/checkpoint owner 将 settings 与 selected terrain closure 配对，绑定
digest，私下准备接收方并在发布 child 前独立重新导出核对。该闭包可同时包含 selected catalog。
独立设置仍拒绝已加载栅格。已加载的固定 Eastern 元数据层仅随完整原生历史迁移。其他集合仍显式失败。接收方 epoch、writer
authority 各自独立，不重新打开临时 locator。
Detached layout、注入 setup applier、尚未显式接纳
terrain 的 target均在静默丢弃 Field 前失败。

训练锁准入的同一编译产物可交给 `WorldBatchVecEnv` 和 `CooperativeWorldBatchVecEnv`。
显式选择单位目录时禁止同时给出 `database_path`，也不再打开缺省数据库。没有目录选择时保留原数据库路径。
原生工厂在生成前准入目录。批量、逐世界和自动重置均使用保留的栅格与可选元数据层，
只重置一个 World 时不重装其他 World 的地形。批量重置在修改任一 World 前检查全部旋转覆盖；
已开始的原生装载失败仍按环境的重置失败处理，不承诺跨 World 回滚。分离布局不获得资源准入权。

这是实际 metric-resource World/Scenario/native consumer，不代表另一逻辑 metric Field、
任意 raster import、Ground runtime、AMR、跨域 reconstruction 或全部 UAA 资源族已闭合。

## 独立 native content 资源域

可选 catalog/member product 保留原字节、declaration 与 passthrough input pin。
Manifest 的 `catalog_id`/`exact_version` 必须与选定 declaration 一致，每个成员的
kind/path/raw pin 精确闭合。缺失、额外、重复、大小写别名及文件/目录冲突均失败；
路径须为 normalized portable child。`SelectedUnitCatalog` 只验证传输 envelope，
不解析 unit definition、不从 ambient factory 补依赖、不解释 research 或授予 rights。

Catalog-only 修改复用相同 Environment product，clean/incremental bundle 一致。
历史读取保留原 catalog/member，无需再打开源路径。ScenarioCompiler 将 exact UTF-8
字节作为 `unit_catalog_resource` 和不可变 `CompiledScenario.unit_catalog` 保留，
detached Scenario 数据重编译也保留该选择。File-backed bundle 仍按普通 `resource`
依赖进入 Experiment input lock。

`FacadeBatchBackend(scenario_path=...)` 或 `(compiled_scenario=...)` 以该选择替代
显式 `database_path`/`catalog_request`，冲突显式失败。Native setup 前，在独立、私有、
operation-scoped 目录暂存 retained bytes，再调用既有 `RuntimeFacade.admit_unit_catalog`。
Native Content/factory 独立验证并预备完整 population；成功或失败均清理临时 locator，
成功后的 native snapshot 不依赖其寿命。Reset 与独立实例使用各自 mutable World/cache，
native growth 使用 retained snapshot。没有新 global cache/locator service、hot replacement、
隐式下载或第二套 definition interpreter。

`scenario_path`、`compiled_scenario` 和 `setup_factory` 三种装载方式只能选一种。
即使场景没有单位目录，同时传入工厂与场景也会在读取文件或构造原生后端前报错。
独立工厂仍可配合 `database_path` 或 `catalog_request` 使用。场景重置复用已选编译产物，
不会重新从路径选择。

只有核对过编译目录的装载目标才能执行实体生成。旧式载荷回调可能把生成请求转交其他工厂，
因此目录装载在调用该回调或改变任一 World 之前就会报错。分离的布局和尚未接纳目录的目标
也会在丢失选择前报错。见[原生目录用例](../../../tests/scenario/test_world_resource_bundle.py)。
这是第二个实际 World bundle 资源域交接，不代表通用递归
catalog operator、第二 metric Field 或完整资源族 UAA。准入后的有界
[进程内 native branch](../content/unit_catalog_admission.md#publication-and-lifetime)
可保留同一 immutable catalog，准备独立 factory/World receiver；不输出 durable/cross-process
catalog checkpoint。

## 递归 Environment 组合

内部 authoring owner
[`environment_substrate.composition`](../../../python/scenario/environment_substrate/composition.py)
接收 exact `EnvironmentManifestSource` 和有限 typed `EnvironmentCompositionNode` DAG，
扩展现有 Environment producer，不引入 Runtime/Kernel admission 或通用图解释器。

- `reference`/`include` 保留选定不可变 manifest 字节。
- `compose` 仅组合无重复 object identity 的资源；frame、extent、generation/seed、
  registry、profile、capability 语义必须一致。
- `overlay` 只替换显式列出的重叠 object ID；缺失、额外、过时 conflict target 均失败。
- `patch` 要求 exact object/property 和 expected value；仅接纳 rectangle 坐标
  （`m`/`deg`）及既有 `surface_material.surface`（`surface_code`），不开放任意字典、
  identity、behavior 或 provenance 修改。
- `derive` 以显式 profile/product kinds 调用既有静态派生 owner；held capability 仍被拦截。

输入和旧产品保持不可变，候选准备成功后才返回新发布。逐节点 recipe 包含 typed source
selection、input pin、producer 源码闭包与选项；仅改动分支及其下游失效，无关产品复用
相同对象，clean/incremental output record 一致。重复 node/source identity 与 build cycle
显式失败。Relationship payload 保留但不构成已验证的 Relation owner，也不作为 build
dependency。Reference/include 不创建 runtime mutable share。结果 manifest 经
`WorldResourceInput` 进入原 World bundle producer、ScenarioCompiler 和 native setup。
进程内计划不是持久图格式、external ABI 或 hot-reload API。

不同 seed/generator/extent 的归并仍需明确 reconciliation，不伪造合成来源；该切片尚未
证明跨第二资源域的通用递归操作。

### 在 World 发布中保留组合来源

`publish_composed_environment(compiled, key=...)` 显式生成两个不可变的
`WorldResourceInput`，不安装文件。WorldDefinition 需同时绑定 `environment`
（`environment.composed_manifest`）与 `environment_lineage`
（`environment.composition_lineage`）。后者的 local ID 在前者后追加 `/lineage`，
命名空间、精确版本和 Environment 组合所有者相同。沿用 `world_resource_bundle build`
的请求格式，分别给出路径、所有者与原始字节摘要。原有 `environment.manifest` 仍只表示
已存储的清单，不承诺保留其作者侧组合历史。

`ef.environment-composition-lineage.v1` 回执保留原始构建记录、所选来源的键、所有者和摘要、
有序输入与操作、补丁前提、生产者代码指纹、中间输出摘要和规范化 World 清单摘要。
公共生产者清单只存一份，每个节点的配方摘要均涵盖它。读取时核对成对选择、配方摘要、
v1 必需的生产者名称、补丁路径、单位及替换值，以及类型化依赖边和按前置顺序可达的
全部节点，包括共享分支。不会用当前源码比对历史指纹，也不会用未保留的输入重验补丁前提。配方改变但清单字节相同，
会让 World 清单配方失效；只依赖相同清单字节的下游产品仍可复用。进程内缓存只接受
编译器实际签发的记录，不能靠重新构造 dataclass 获得复用资格。

仅此类选择的 `inspect` 输出含 `environment_lineage`。普通文件场景和 Experiment 锁
消费保留的实际字节。历史读取不需要原输入或当前生产者；不重算未保留的中间产物，
不执行回执，不证明来源所有权或授予分发权。需要重现时仍应另行保留精确源材料。
沿用 `--reference-inputs` 时，被外部引用的来源回执文件必须仍然可用。

### 保留的 CSG group prefab

Strict bundle prefab 现接纳既有 `entities`、`zones`、`groups`。选定 group 字节原样保留，
原 merge owner 收集 root/import/World-prefab occurrence 后才交原 CSG owner 展开 entity、
station geometry 与 embarked inventory。重复 group/member、frame/anchor、OOB source
存在性、生成 entity name 冲突和 transit constraint 仍由既有 owner 检查，不静默覆盖。
CSG source 仍记为 existence-only prerequisite，不冒充 exact research-content evidence。
Environment projection 与 CSG expansion 保持独立；spawn/command delivery 后，原 transit
controller 才单独准入实际 native station Relation。Group 声明不授予 command/Agency right。
Strict prefab 仍拦截 `imports`、environment override、任意 metadata；普通 file import
沿用递归 occurrence/read fact。

### 包内递归组合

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
增量复用、文件输入锁和两个独立的原生 World。

## 普通 Scenario、Experiment 与生命周期

普通 file-backed Scenario 可使用 `world_bundle`，字段为 `manifest_file`、
`manifest_pin`（`profile`/`digest`）、`key`（`namespace`/`local_id`/`exact_version`）
和 `payload_files`。完整示意 JSON 见英文页；路径为相对 compiler repository root
的 portable child，不依赖进程 CWD。`ScenarioCompiler.compile_path` 验证后复用原
prefab merge 和 projection ingestion，随后编译 native layout；冲突 identity 显式失败，
不引入 last-load-wins。指令变为 detached `meta.world_bundle` provenance。
两个 Scenario 可复用一个资源包，以不同 seed/initial conditions 创建独立 native state。
内存调用可用 `python.scenario.compiler.compile_world_bundle_scenario`；shared seam 与 file caller 保留相同的选定
key/manifest pin/product provenance，拒绝 caller 预填冲突 `meta.world_bundle`；diagnostic
source label 不生成文件来源事实。

实际 manifest/payload read 以 `resource` role 记录。Experiment projection 连同 root
scenario 投影这些已消费事实，保留历史 semantic-JSON/raw-other digest profile；资源包
raw pin 单独保存在 provenance，不冒充历史 lock profile。Resource facts 同时保留原
occurrence locator 与实际解析读取目标。Compiler freshness 检查这项绑定及原 semantic/raw
digest；同 mtime 的重新指向也使新 admission 失效，不重标旧事实。`compile_path` 新选择即使
命中缓存，也要逐项核对清单和载荷的原始字节摘要。缓存失效后重新走与冷读相同的路径约束和原始
字节校验，失败时保留旧产物。训练预检和原生构造前也会再次核对这些资源。只改 JSON 空白可以
保持历史语义锁相等，却使上述三处精确选择失效。这里不保证文件系统租约或原子读取与检查。

新 bundle 是显式新选择，保留产品和已 admission 实例不随源文件热更新；失败加载不改
旧产品。历史读取可不依赖原 source evidence 的可用性，重建仍需要精确输入与支持的
producer。不新增 distributed acquisition/cache、lease、通用 state codec 或跨 owner rollback。

### 编译模板与实例隔离

路径缓存命中和已准入训练输入的交接同时检查合并后的 Scenario 与派生运行时模板。即使输入文件
都没变，修改生成位置或风场的随机化配置、航路、奖励或条件目标也会使缓存选择失效。新的路径
选择可以重新编译；已获准的工作进程遇到变化时拒绝构造，不能悄悄换成新产品。这是进程内检查，
不修改持久化输入锁格式。实例化已保留的数据不因此重开源文件，签发的对象也不是永久有效的租约。

完整运行时副本隔离所有嵌套值，包括资源元数据。批量上下文仍省略完整布局与资源载荷，但独立
持有所保留的字段。每个加载器分别拥有可写的条件目标和奖励塑形配置；修改一个 World 的航路或
奖励不会连带改变模板或其他 World。

## 证据与未完成目标

`tests/scenario/test_world_resource_bundle.py` 覆盖独立选择、历史 relocation、错误 pin/
缺失/版本、generator/profile/catalog 兼容、clean/incremental parity、未受影响产品复用、
普通 Scenario/Experiment read facts，以及两个真实 native setup/observation/step owner。
原 generator API 默认不带 profiles，既有 fixture 保持不变；新增 keyword
`projection_profiles` 用于生成期间验证显式 catalog 的 profile 引用。

上述选定 Environment operator 由 `tests/scenario/test_environment_composition.py` 验证，
包括普通 native setup。Catalog handoff 另由 World bundle 测试覆盖 native setup/step、
独立实例、源移除、失败的新 native admission、冲突与临时文件寿命。任意递归 World Definition、
第二 native raster 族、semantic retile/multi-parent State identity、通用 Dynamics 调度和完整
managed-state transfer 仍是明确未完成的原始目标/owner 决策。选定的 Eastern metric
terrain 现在具备有界 native Environment closure：精确 descriptor/geometry/metadata
与 retained raster/vector bytes 只经 Environment owner round-trip。必须显式选择叠加层且仅作元数据；
完整 World 历史可延续已加载的固定 Eastern 元数据层，不重开源文件。其他集合及未固定的
叠加层明确拒绝。更广的所有者决策不因
本测试而成为 N/A。
#636 SDK 与新分发路线继续独立推进。
