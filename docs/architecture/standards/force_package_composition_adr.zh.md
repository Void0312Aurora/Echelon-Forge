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

详见[原型证据和剩余门槛](../work/issues/rfc_qualified_composition_implementation.md)。Lifecycle 仍为 proposed；此检查点不代表 owner 批准或生产准入。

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
