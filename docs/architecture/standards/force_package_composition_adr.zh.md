# ADR：兵力包与群组组合

语言：
- 英文规范页：[force_package_composition_adr.md](force_package_composition_adr.md)
- 中文配套页：`force_package_composition_adr.zh.md`

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/force_package_composition_adr.md`
Owner: `architecture/joint-contracts`
Last verified: `2026-12-03`

**状态：** 待评审的资格验证设计；现有 scenario expansion 与 Joint/tasking 契约仍是权威。

定义可复用、带版本的 force-package authoring 投影，描述 unit assembly、角色、包含关系、
指挥关系和布局，并编译到现有 scenario entity 与 Joint/tasking 契约。通用编译器不成为第二套
ECS、命令或领域战术权威。

成员可引用平台蓝图组装或有限的嵌套 package，展开必须形成确定性 DAG；环、重复 scoped ID、
未解析 import 及冲突 side/role 约束在创建 entity 前拒绝。成员关系、任务权威、通信连接和动态
orders 分开处理；嵌套不会自动授予命令、无线电或信息权限。Air/Naval/Ground 的编队、舰载库存
和领域几何由各自 adapter 负责。现有 CSG compiler 通过显式 adapter 保留。

资格验证应覆盖 Air 编队、Naval 群组、Ground squad、嵌套 package 及失败样例；生产启用需经过
schema/identity、native Joint/tasking admission 和领域 owner 审查。

## 方案比较与实现检查点

方案比较以英文规范页的 Option comparison 为准。

编译结果及身份计算已保留实例作用域内的关系，校验嵌套角色能力，并保留 frame、anchor 与 provenance 引用。资格适配器要求显式提供 entity 与 assembly 映射，校验 group/entity/inventory 元数据，并只把新鲜且完整通过资格的快照交给现有 loader。named 和 mirror 两个 S0 fixture 的 native 坐标与 replay 帧保持一致；CSG 位置、geodesy 和 native materialization 仍由原 owner 负责。命令和库存迁移仍待验收；关系记录本身不会授予指挥权限。

历史原型资格验证记录（`docs/architecture/work/issues/rfc_qualified_composition_implementation.md`，已于 PR `#355`–`#358` 归档至 Git 历史）可通过 `git log` 查阅。Lifecycle 仍为 proposed；此检查点不代表 owner 批准或生产准入。

## 资格快照与摘要归属（Issue #294）

### 可变对象对与 owner 签发的 seal

| 边界 | 可变对象对（基线 `3fe2bddd7`） | 选用的 sealed snapshot |
| --- | --- | --- |
| 资格场景 | 可变 `CompiledScenario` 与冻结的证据记录 | 同一编译实例的所有资格群组共享一个不透明 `CsgScenarioSnapshot` |
| 保存的载荷 | 编译字典仍可写 | owner 保存不可变规范 JSON 字符串；handle 无可写状态 |
| 读取与导出 | 可变编译字典 | `merged_scenario_data` 用 `freeze_json_mapping` 生成深冻结视图；`instantiate()` 返回分离的普通 dict/list |
| 证据准入 | 加载时重建绑定投影并重算子集摘要 | 将全部公开证据与 owner 签发的不可变 receipt 比较；receipt 绑定 seal 与完整 package 身份 |
| 发布 | 加载校验后的可变输入 | 从 seal 解码普通 `CompiledScenario`，保留原编译器 runtime DTO/依赖，用解码内容替换 CSG 元数据，再调用一次既有 loader |
| 源及依赖漂移 | 重新校验当前输入 | 仍重新校验当前输入；seal 不替代 `CompiledScenario.is_fresh()` |

本次未修改 compiler。资格与发布阶段均执行 `is_fresh()`，并检查 runtime CSG 元数据与 merged CSG 元数据一致。当前完整场景摘要必须匹配签发 owner 的快照摘要；旧版输出的 semantic digest 为空时仍显式计算规范哈希。发布要求传入原签发编译实例、全部且不重复的群组，以及精确覆盖的独立 compiled package。

handle 没有载荷 slot 或实例字典，连 `object.__setattr__` 也不能替换其摘要。嵌套读取面由 mapping proxy 与 tuple 组成，直接改写几何、库存、绑定或环境均抛出 `TypeError`。修改导出的字典不影响 seal 或源。手工创建的 handle 没有 owner receipt，不能发布。owner 与缓存使用弱引用；receipt 的不可变值不反向引用 handle，避免 source/snapshot 保留环。

保留所有既有公开摘要编码与证据字段，仅新增 `snapshot` handle。发布数据维持普通 dict/list 形状，兼容现有原生 CSG 消费者与 `CompiledScenario.is_fresh()`。receipt 是进程内准入记录，不是可移植认证；持久化证据或重新编译的替代实例必须重新资格验证。本契约提供同步跨阶段保护，不支持验证/加载期间并发修改 compiler/runtime DTO。

| 资格摘要 | 所有者与覆盖内容 | 发布检查 |
| --- | --- | --- |
| `package_identity_digest` | 通用编译器：schema、package reference、entities/role/side/assembly/provenance、relationships、package instances/frame/anchor/provenance、native-type 绑定 | 独立传入的 package reference/digest 必须匹配，并用 `CompiledForcePackage.is_fresh()` 重算完整 v1 身份；保留独立变化检测。 |
| `entity_bindings_digest` | 适配器：排序后的 scoped-ID/native-name 对 | owner receipt 保留原摘要及完整绑定/投影。任何字段篡改，包括同步重算绑定摘要并置换投影，均拒绝。 |
| `scenario_digest` | Scenario 编译器：完整 merged 场景，含位置、成员关系、库存、元数据和环境 | 重新校验源，将当前完整摘要与 seal 及 qualification 比较；仅在 freshness 成功后复用 `semantic_digest`，旧输出显式哈希。 |
| `embarked_inventory_digest` | CSG 所有者：所选群组完整库存 | 保留局部领域审计证据；资格阶段计算，发布时与不可变 receipt 比较；完整场景 freshness 保护实际库存内容。 |
| `geometry_digest` | CSG 所有者：完整 `meta.csg.geometry` | 保留局部领域审计证据；每个 seal 计算一次，由群组和 `evidence_refs` 共用；receipt 保护公开字段。 |
| `compiled_relationships_digest` | 通用 package 关系及 package 归属 | 保留局部关系审计证据；receipt 同时保护摘要与 `relationship_edges`，独立完整 package freshness 保护当前关系内容。 |

`evidence_refs` 仍是 package、relationship、scenario 与 geometry 身份的可读索引；`entity_binding_projection` 与 `relationship_edges` 保留为显式证据。全部纳入 receipt 校验，不授予指挥权限。`CompiledForcePackage.as_dict()` 继续导出分离的记录字典，v1 身份编码不变。

### 删除的重复计算与保留的守卫

资格阶段仍校验 DAG、side/capability、frame/anchor、群组/舰艇成员关系、库存宿主/数量，以及显式 type/role/side/member 绑定。发布阶段不再重建 `sorted_bindings`、`expected_projection`、compiled entity/type 查找表、原生 entity 查找表或投影成员集合，也不再重算绑定/库存/几何/关系子集摘要。这些值已由 owner receipt 与 sealed 载荷固定；每个公开摘要仍有负向篡改测试。

必须保留完整源 freshness（含 source/import mtime 与 OOB 存在性）、runtime CSG 元数据一致性、独立完整 package freshness、精确源实例归属、全部群组与 package scope 检查。未删除任何领域规则，也未删除具有独立变化检测、局部审计或公开证据用途的摘要。

负向固件在 loader 调用前拒绝源 geometry/guide/inventory/type/host/role/side/member/group/environment 漂移，覆盖旧版空摘要与 fresh 重编译替代实例；真实临时 source/import 文件 mtime 变化及 provenance 删除也在加载前拒绝。named/mirror S0 使用种子 3/19，比较完整场景、CSG 库存元数据、全部原生 spawn 名称/坐标和 241 帧原生回放。嵌套 package 继续覆盖原生元数据与回放等价性。

### 资格加原生加载实测

2026-12-03 使用指定 Python/build 目录，在同一进程比较 `3fe2bddd7` 基线与选用实现。每个完整场景、每个版本预热两次、计时 60 次，交替版本顺序及种子 3/19。计时包含两个群组的资格校验、新 loader 创建和真实原生加载；场景编译、调用方独立 package 构造与数据库加载在区间外。未对 recording/mock loader 计时。

| 完整 S0 场景 | `perf_counter` 中位数 ms，对象对 → seal | 进程 CPU 均值 ms，对象对 → seal | SHA 载荷计算次数，对象对 → seal |
| --- | --- | --- | --- |
| named Ford vs Fujian | 28.726 → 29.434 | 27.604 → 28.385 | 22 → 14 |
| Ford mirror | 26.230 → 26.531 | 25.521 → 26.042 | 22 → 14 |

每次完整资格/加载中，适配器摘要从 15 次降至 7 次，完整场景摘要保持 3 次、package 摘要保持 4 次。仅发布阶段即删除全部 7 次适配器子集重哈希。签发快照新增一次规范 JSON 编码，不新增 SHA 计算；既有摘要字节和值不变。

| 分配/代码指标 | 可变对象对 | Seal |
| --- | ---: | ---: |
| named：正向净保留 Python 分配块 | 553 | 1611 |
| named：跟踪峰值字节 | 65238 | 145990 |
| mirror：正向净保留 Python 分配块 | 546 | 1627 |
| mirror：跟踪峰值字节 | 66316 | 148278 |
| publication 函数物理行数（AST span） | 84 | 52 |
| 完整 adapter 物理行数 | 340 | 386 |

分配跟踪在垃圾回收后单独执行一次不计时的原生加载；计数是正向净保留 Python 块，并非累计分配，且不含 native heap。seal 有意保留分离的发布 JSON，因此增加分配。发布函数缩短 38.1%，而 owner/seal 支持使完整 adapter 增加 46 行。数据证明重哈希减少、发布逻辑简化，**没有证明 CPU 或完整模块体积减少**：named 耗时高 2.5%，mirror 高 1.1%。Windows 进程 CPU 时钟较粗，这些本机样本不是吞吐保证。

复现：设置 `CMO_BUILD_DIR=D:\\workshop\\Research\\Echelon-Forge\\build-project-delivery-20261123` 与 `PYTHONPATH=.`，执行英文页中的指定解释器命令；手动入口为 `tests.scenario.test_force_package_csg_adapter.benchmark_csg_qualification('3fe2bddd7', samples=60)`。

## 共同 authored ForcePackage 格式迁移与桥接退役

1. **确定共同 authoring 契约与所有权。** 跨 Air/Naval/Ground 审查并版本化可序列化 `ForcePackage` DAG、assembly reference、scoped ID、role、side/capability、provenance、relationship 和 frame/anchor。CSG station/geodesy 与库存参数保留在带类型的 Naval 扩展；通用成员关系不推断领域战术或任务权威。
2. **经由既有所有者 lowering。** 增加显式 authored ForcePackage 固件，与旧 CSG groups 并存。通用组织仅编译一次，将 Naval 布局引用传给现有 CSG 几何编译器，继续产出既有 scenario entities/CSG 元数据。保留显式旧格式 importer，不按名称猜测 assembly 身份。
3. **影子比较与迁移门槛。** 对 named/mirror S0 与嵌套包、种子 3/19，比较旧路径和共同 authoring 路径的规范实体、原生 type/spawn 名称/坐标、库存、geodesy 和 replay；保留畸形输入、sealed 写入与 source/package/disk 漂移拒绝门槛。要求 schema/领域 owner 审查及既有 native Joint/tasking admission。
4. **迁移消费者与快照所有权。** 调用方切到共同 authored package 及 compiler 所有的共享 sealed-snapshot 准入 API；保留完整独立 scenario/package freshness 与公开审计摘要。reload/recompile 后重新签发进程内 receipt，不信任序列化的 qualification。可执行命令关系仅通过既有 Joint/tasking 契约迁移。
5. **退役 CSG 专用桥接。** 维护中的调用方/固件均使用共同 authoring、旧 importer 无消费者后，以共享准入 owner 替代 CSG 反推 package、调用方维护的 entity binding 表、CSG 专用 qualification 入口/投影检查及其本地 receipt registry。经审查的弃用窗口结束后移除旧 authoring 兼容层。全过程保留 CSG geometry/station/geodesy 编译器、Naval 库存语义、native loader 与回归固件，不替换它们。

Lifecycle 仍为 proposed。以上明确退出门槛，不表示共同生产 authoring 格式、owner 批准或桥接退役已经交付。

## RFC #237 堆叠后的收敛门槛（2026-12-03）

独立创作证据为
`tests/scenario/test_force_package_csg_adapter.py::test_independent_authored_blueprint_package_converges_through_native_facade`。
固定的 `_FORD_AUTHORED` 描述两级 task-group/screen、七个舰艇实例及显式位置绑定；
组织 ID 独立于 CSG 名称，没有从编译后的 CSG 元数据反建组织。每类舰艇均通过 #236
`resolve_platform_assembly` 和 `bind_native_platform_definition` 绑定不变的数据库定义；
assembly ID 包含源定义摘要，package 叶子引用 assembly ID。此证据仅覆盖原样舰体导入，
不代表任意舰艇模块替换或 typed capability 映射已经准入。

先编译 package，再将其舰体内容通过显式映射交给既有 Naval layout；
`ScenarioCompiler` 负责 CSG 展开和 geodesy，sealed qualification adapter 经既有 loader
进入原生 `RuntimeFacade`。反转根与 screen 的成员顺序不改变完整 package/qualification
身份。种子 3、19 下，独立路径与 Ford vs Fujian S0 fixture 的完整场景、semantic digest、
原生舰艇名称/位置、舰载库存、geometry 及 spectator replay 一致。既有 named/mirror
测试仍检查 241 帧；新增独立测试检查 setup 与两个 native step。

成员关系仅是组织证据。场景、runtime metadata、`task_order`、`mission_command` 与
历史 fixture 一致；不会向 agent observation 添加组织图或 qualification snapshot。
完整快照/replay 是特权测试和 spectator 证据，不是 agent 获准的真值视图。
信息权限与指挥准入仍归现有 observation/Joint owner；本门槛未迁移 policy view 或可执行命令。

### 完整拒绝矩阵

`test_force_package_negative_controls_reject_before_publication` 检查精确 code/path、
recording loader 零调用和场景 freshness；多个独立错误保持排序。

| 负对照 | 稳定 code | path 形式 |
| --- | --- | --- |
| 重复 scoped member ID | `force.member_id_duplicate` | `packages.<package@version>.members.<id>.member_id` |
| 缺失 assembly | `force.assembly_unknown` | `members.<scoped.member>` |
| 缺失 subpackage | `force.package_unknown` | `members.<scoped.member>` |
| 成员环 | `force.membership_cycle` | `packages.<package@version>` |
| side 冲突 | `force.side_conflict` | `members.<scoped.member>` |
| 子包 frame/anchor 冲突 | `force.frame_anchor_conflict` | `members.<scoped.member>` |
| 角色必需能力缺失 | `force.role_capability_missing` | `members.<scoped.member>` |
| 未授权指挥声明 | `force.command_authority_unauthorized` | `relationships.<scoped/source>-><scoped/target>` |

通用 compiler 可将 `task_authority` 保留为身份绑定的声明证据；CSG 发布桥没有 Joint
授权 receipt，因此在签发 seal 前拒绝此类声明。成员关系不能满足授权条件。
membership 正例与显式 authority 负例共同验证此边界。源漂移、receipt、inventory host/count、
binding/type/role 和 snapshot 篡改的既有拒绝门槛仍保留。

### 历史入口完整清单

2026-12-03 用 `git ls-files`、`git grep` 检查全部 tracked `scenarios/`、
`python/scenario/`、`tests/scenario/`。字面 `groups` shorthand/metadata 入口如下；
完整英文清单是同一清单的规范文本。

| 仓库相对路径 | 作用及处置 |
| --- | --- |
| `scenarios/naval/csg/csg_s0_ford_vs_fujian_named_v1.json`、`csg_s0_ford_mirror_v1.json` | 历史静态 groups；保留为 parity fixture。 |
| `scenarios/naval/csg/csg_s1_ford_vs_fujian_named_v1.json`、`csg_s1_ford_mirror_v1.json` | 历史 groups 加 transit；保留既有 owner/回归。 |
| `python/scenario/compiler/group_composition.py` | 唯一 group 校验、展开、station、inventory、geodesy owner。 |
| `python/scenario/compiler/service.py`、`validation.py` | compile_path/compile_data、单次展开、OOB 依赖、meta.csg 与 raw/merged/import shape 校验。 |
| `python/scenario/force_package_csg_adapter.py` | 临时显式映射、资格证据及 sealed 发布；满足退出条件后移除映射专用层。 |
| `python/scenario/runtime/csg_replay.py`、`csg_transit.py` | 特权 replay/库存投影与 S1 transit；保留领域行为。 |
| `tests/scenario/test_csg_group_composition.py`、`test_csg_surface_transit.py`、`test_force_package_csg_adapter.py` | shorthand、原生坐标/库存、transit 与 bridge 回归。 |

其余历史/特殊入口（均不构成第二套 group expander）：

| 入口 | 清单及收敛处置 |
| --- | --- |
| 公开别名 | `python/scenario/__init__.py`、`compiler/__init__.py` 暴露同一 ScenarioCompiler。 |
| prefab 与 expanded 输入 | `compiler/merge.py` 消费 imports[].file 的 entities/zones；service.py 接受展开后的重放输入，避免二次展开；`test_scenario_compiler.py` 覆盖 import/cache。 |
| 场景生成 | `compiler/generation_request.py`、`generation_runtime.py`、`test_scenario_generation_contracts.py`；生成请求仍交原 compiler。 |
| 环境投影 | `environment_substrate/scenario_ingestion.py`、`projection_setup.py`；测试为 `test_environment_projection_contracts.py`、`test_environment_substrate_contracts.py`、`test_environment_substrate_arnis_bundle.py`、`test_eastern_plain_infantry_fixture.py`。 |
| 原生应用变体 | runtime 的 `kernel_apply.py`、`batch_apply.py`、`world_setup.py`、`models.py`、`roster.py`、`randomization.py`、`geometry.py`、`red_scripted_agent.py` 及 exports；测试为 `test_batch_maritime_setup.py`、`test_batch_seed_contract.py`、`test_scenario_timestep_setup.py`、`test_scenario_side_validation.py`、`test_scenario_surface_validation.py`。 |
| Ground 兼容场景 | ground 下 `ground_platoon_tasking_smoke_v1.json`、`ground_platoon_static_occupy_v1.json`、`ground_platoon_support_relationship_v1.json` 保留 G0/G1 tasking/Aircraft shell；`ground_platoon_native_static_occupy_v1.json` 是 native static schema 证据；均为 entities/tasking，不从 platoon 名称猜组织。 |
| 其余场景 | tracked Air/combined/cruise/landing/takeoff/stable-flight/test/template JSON 通过普通 entities/import/参数进入原入口；cooperative roster/formation/tasking 保持原契约；`scenarios/README.md`、`.zh.md` 索引规范入口。 |

### 旧格式导入范围与映射层退出

本记录将兼容边界版本标记为 `force.csg_legacy_import.v1`：仅上述四个 CSG fixture 的
显式 group/member ID、count/branch、OOB、station/guide、embarked host 与既有 transit。
实现仍为 `ScenarioCompiler -> expand_group_composition`，输出 schema 为
`csg.group_composition.v2`；这里没有宣称新增可序列化 importer API。
未来序列化入口必须显式携带 converter version，拒绝未知版本；不得根据 type/scenario 名、
目录或 OOB 文字猜测 assembly。#236 映射须绑定原样已接受的定义；改变定义先经既有 content
lowering/native admission。展开的 meta.csg 只用于 replay，不授权反建 authored organization。

当独立创作的版本化 fixture 覆盖四个 CSG 入口及 S1 branch/transit，#236 解析 assembly
身份，共享 compiler-owned admission 替代 CSG receipt registry 后，才移除 `_full_package`、
`_nested_package` 反建组织与调用方 binding tables。退出须通过 named/mirror 的 inventory、
geodesy、spawn/replay parity、完整负例、依赖漂移、observation 权限保持和可执行 authority 的
Joint receipt 门槛。旧 authoring 兼容须在审查后的弃用窗口结束、维护调用归零后删除。
CSG 几何、库存、原生 materialization 和回归始终保留。本次完成有限的 post-stack 测试门槛；
生产启用、通用序列化 authoring、其余 importer 迁移与 bridge 退出仍为 proposed。
