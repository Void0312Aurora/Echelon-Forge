# ADR：版本化平台蓝图与能力组装

语言：
- 英文规范页：[platform_blueprint_assembly_adr.md](platform_blueprint_assembly_adr.md)
- 中文配套页：`platform_blueprint_assembly_adr.zh.md`

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/platform_blueprint_assembly_adr.md`
Owner: `architecture/content-contracts`
Last verified: `2026-12-03`

**状态：** 待评审的资格验证设计；旧 unit JSON 和 native materialization 仍是权威。

采用可选的平台蓝图/组装 authoring 投影，并将其编译到现有 `UnitDefinition`、
`CapabilityBundle` 与 `ResolvedPlatformSpawnPlan` 契约；受限的
`platform_blueprint_adapter` 只有在绑定到未改变的 legacy `UnitDefinition` 快照时，
才能把已解析的资格计划投影为现有的 `TypedPlatformSpawnRequest` 形状。会改变模块绑定或
覆盖值的计划，必须先走既有 legacy lowering 和 loader 路径。不替换 unit database 或 `DefaultUnitFactory`。
只有 native factory 可以 materialize ECS entity。

逻辑产物分为研究/装备证据、版本化模块、带类型槽位约束的平台蓝图、显式模块选择和白名单
覆盖的组装、scenario instance，以及交给 native admission/materialization 的规范化 resolved
spawn plan。研究资料不会自动变成可生成内容。

验证必须在发布前 fail-closed：schema/version、引用种类与版本、依赖闭包、槽位基数、单位/物理
范围、能力兼容性、证据状态和 native plan。未知必需引用、重复槽位、不支持能力、非法覆盖均在
mutation 前拒绝；稳定 ID 只由逻辑 ID、版本、解析引用和类型化覆盖组成，不依赖路径或遍历顺序。

首个证明应覆盖一个 Air 和一个 Naval/Ground 平台，并保持现有 `load_database`、`spawn_unit`
与生产 profile 不变。

## 方案比较与实现检查点

方案比较以英文规范页的 Option comparison 为准。

原型记录模块参数 digest 和 native ref，校验有限数值及边界，并显式映射到现有 UnitDefinition 字段。新增质量、功耗预算和槽位安装类别检查，在发布前拒绝不兼容组装。显式 hardpoint contract 与 loadout selection 现在校验安装类别、允许的 module kind、数量、容量、物理元数据和 native identity，并将这些值纳入 canonical plan identity；legacy lowering 仍要求声明 loadout 写入路径及匹配证据，避免选择的 loadout 在投影时静默丢失。`UnitDefinition::default_loadout` 保留旧版单字符串格式，并接受有序字符串数组表达同一 station 的多个载荷。原生 factory 在发布前校验引用、导弹类型、非空数组、有效挂点容量、载荷质量和挂点累计质量；生成时按 station 和数组顺序创建稳定命名的载荷实体，释放时按序号还原对应 weapon 定义。F-16 的两枚 AIM-120C-7 改放在 300 kg 的 2、8 号挂点，两枚 AIM-9X 留在 150 kg 翼尖挂点。现有内容审计发现 Su-35 的两处 R-73 引用无法解析，且 190 kg 的 R-77-1 超过 150 kg 翼尖挂点容量，因此维持未准入，待内容记录和挂点分配修复。typed bridge 在 native projection 与请求身份中保留数量，并将完整 legacy 定义 digest 纳入 ID；若 lowering 改变快照则拒绝。它同时使用 authored capability key 到 native capability family 的带版本资格映射，把映射摘要纳入 typed request identity，并在 DTO 发布前拒绝未知 key。source type/capability 语义仍须与原生 factory plan 一致。`WorldBatchRuntime` 通过只读查询暴露 factory 解析计划；只有 factory 负责实例化。F-16 与地面步兵已验证初始化及四步后的公开观察一致性。owner 批准的 mapping、回滚行为、更广泛的 native 单位兼容性和生产审查仍待验收。

详见[原型证据和剩余门槛](../work/issues/rfc_qualified_composition_implementation.md)。Lifecycle 仍为 proposed；此检查点不代表 owner 批准或生产准入。

## Issue #293：桥接退役、兼容边界与实测成本

### 所有权与退役记录

规范链路为 `authored assembly -> resolve_platform_assembly ->
bind_native_platform_definition -> to_expanded_typed_platform_request(native_definition=...)
-> bindings_adapter -> RuntimeFacade.apply_world_setup -> DefaultUnitFactory`。
`UnitDefinitionLoader` 必须为每个 world 加载精确绑定的定义；ECS 实体仍只能由原生工厂实例化。

`LegacyUnitProjection` 明确保留为版本化 legacy JSON 导入/导出转换器，版本为
`echelon_forge.legacy_unit_projection.v1`。该版本描述转换器契约，不修改已发布 unit JSON 的格式。
导入时一次性检查 slot/override/loadout 显式路径、模块证据、物理参数、native identity 和源名称/类型；
`bind_native_platform_definition` 生成绑定到完整解析计划的递归冻结 `NativePlatformDefinition`。
维护中的数据库 parity 与原生绑定调用复用该对象，规范 typed 输入不再携带旧字段路径。
改变模块或覆盖值的组装仍须显式调用 `lower_to_legacy_unit_definition` 导出，并经既有 loader 准入。

| 工作/边界 | 处置 |
| --- | --- |
| 规范桥接每次完整 lowering、解冻/相等比较及整份 JSON 哈希 | 已退役；复用导入时的完整定义 digest 和绑定 seal。 |
| 规范桥接每次遍历 legacy slot/override/loadout 字段 | 已在 F-16C/Ground parity 后退役；仅保留在显式转换器、导入边界和兼容回归路径。 |
| resolver 自有计划的第二次完整解析 | 已退役；每次桥接仍以当前全部公开计划字段、完整蓝图和所选模块（含物理、能力、证据）重算 seal。 |
| adapter 重复检查 module kind/digest/native ref、hardpoint kind/mount、聚合能力 | 已退役，由解析器与当前 seal 承担；原生证据存在性、词汇表/ID、源绑定和原生准入保留。 |
| 外部、复制、无 seal 计划 | 保留完整重解析、公开计划比较与精确序列化 seal 比较；拒绝 Python 相等但 JSON 类型不同的布尔物理元数据。 |
| 无 seal/复制/替换定义、陈旧计划/蓝图/模块 | fail closed；直接构造或 `dataclasses.replace` 不携带绑定，替换冻结源对象拒绝旧身份。 |
| legacy JSON 兼容转换 | 显式保留 v1、单字符串和有序 store 数组；构造与使用时均拒绝不支持版本。 |
| 原生实例化 | `UnitDefinitionLoader` / `DefaultUnitFactory` / `RuntimeFacade` 权威不变，没有第二个原生工厂或新的生产内容入口。 |

此前无条件“永不解冻”的说法限定为：验证通过的规范 `native_definition` 桥接调用不解冻、不 lowering、
不序列化整份源，也不遍历 legacy 字段。初次导入/导出和每个 world 的 loader 序列化仍可执行这些操作。
显式 `projection=` 兼容路径在 int/float 数值相等但 JSON 编码不同的覆盖场景也可能完整 lowering；
绑定步骤将其一次性规范化，保留精确 legacy-lowered 定义摘要与 DTO ID。公开 assembly v1 身份算法不变。

在 #236 原生多载荷桥接完成前，typed 准入继续强制 hardpoint `quantity == 1`，拒绝布尔值、浮点值及其他数量，
包括原地修改过的计划。legacy JSON 数组兼容不扩大此限制；本记录取代此前检查点未限定的 typed 多载荷说法。

### 完整仓库调用清点

对全部 tracked 文件重新执行：

```text
git grep -n -E 'LegacyUnitProjection|lower_to_legacy_unit_definition|ExpandedCapabilityBundle|ExpandedResolvedSpawnPlan|to_expanded_typed_platform_request'
```

共匹配以下 12 个文件。`Legacy` 表示投影/转换两个符号，`Expanded` 表示 bundle/plan 两种 DTO；区分定义、
重导出、类型注解、实际调用和文档引用。

| 文件 | 符号、调用与处置 |
| --- | --- |
| `python/content/platform_blueprint.py` | `Legacy` 定义、lowering、validate、导入绑定及共享字段投影；仅在显式兼容/导入边界保留。 |
| `python/content/platform_blueprint_adapter.py` | `Legacy`、`Expanded`、typed 桥接与 factory 比较；维护路径改用 `native_definition=`，`projection=` 保留为显式兼容输入。 |
| `python/content/capability_bundles/registry.py` | `ExpandedCapabilityBundle` / `ExpandedResolvedSpawnPlan` 定义及 request 字段注解；保留规范内容 DTO 所有权。 |
| `python/content/capability_bundles/__init__.py` | 两种 `Expanded` 的公共重导出，保留。 |
| `python/content/capability_bundles/bindings_adapter.py` | `_to_capability_bundle` / `_to_resolved_spawn_plan` 消费 DTO，保留唯一原生 DTO 构造职责。 |
| `python/content/capability_bundles/submarine.py` | 构造两种 `Expanded` 的潜艇 typed authoring；无 legacy 蓝图字段耦合，保留。 |
| `tests/content/test_platform_blueprint.py` | `Legacy` 转换/物理/载荷/冻结快照/版本回归，保留兼容覆盖。 |
| `tests/content/test_platform_blueprint_adapter.py` | `_expand` / `_database_expand`、Legacy 兼容与负向样例；数据库规范/parity/benchmark 使用绑定；无 seal/full lowering 保留为可执行对照。 |
| `tests/runtime/bindings/test_typed_platform_spawn_bindings.py` | Legacy 仅在初次导入使用；实际原生 factory 比较测试的 typed 调用已改用绑定。 |
| `tests/architecture/composition/test_rfc_qualified_composition.py` | `_legacy_projection`、`_f16_native_expanded_request` 和 loader/hardpoint/override parity 与拒绝测试；保留显式 legacy 资格回归，该文件不在授权写入范围。 |
| `docs/architecture/standards/platform_blueprint_assembly_adr.md` | 文档及调用清点，无执行调用。 |
| `docs/architecture/standards/platform_blueprint_assembly_adr.zh.md` | 中文清点与兼容记录，无执行调用。 |

未发现生产 blueprint spawn 调用；`python/content/unit_loadout.py` 是相关 authored JSON 读者，但不引用上述五个符号。
共享 `Expanded` DTO 与潜艇消费者不是重复桥接实现，无需退役。

### 精确原生 parity 门槛

使用 F-16C `f16c_block50.json` 与 Ground `ground_infantry_soldier_mvp.json`，比较三个真实原生 world：
传统 `WorldSpawnRequest`、无 seal 的 legacy-lowered typed setup、规范绑定 typed setup。
每个 world 加载数据库，typed world 通过现有 loader 加载各自精确快照，并与实际 factory-resolved plan 比较完整能力语义。
初始化及其后四步均要求全部公开 `AgentObservation` / `InstrumentState` 字段和原生 snapshot facts 精确相等：
序列化 ECS world 的 `state_digest`、RNG digest、step、cursor、seed；同时验证精确挂点载荷与导弹数量。
忽略的资格 owner 元数据不改变 authored 定义，移除该元数据后内容值完全相同。
该门槛证明有界原生等价性，不代表所有 mapping 的 owner 批准或生产准入。

负向测试覆盖陈旧蓝图/模块/证据/物理/能力、突变与无 seal 错误计划、无 seal/复制/替换绑定、未知模块、
不支持转换版本、数量限制以及 int/float 精确定义摘要。规范调用守卫禁止绑定后的重复解析、lowering、解冻和旧字段检查。

### 真实延迟与内存基准（2026-12-03）

环境：Windows 11 build 26200、CPython 3.12.4、16 逻辑 CPU、单 world 原生 facade，
`build-project-delivery-20261123/ef_py.cp312-win_amd64.pyd`。
`test_blueprint_bridge_latency_and_memory_benchmark` 用 `perf_counter` 测无 tracing 的真实延迟，
再独立使用 `tracemalloc` 测结果仍存活时的 retained/peak。每阶段预热 3 次；延迟样本数依次为
startup 25、DTO 100、world 15、spawn 50；内存每行独立 tracing 5 次，均报告中位数。

U 为可执行无 seal/full legacy 对照：每次桥接完整重解析、lowering、解冻/相等比较和整份 JSON 哈希；
S 一次导入绑定后复用规范 typed 路径。启动包含读取 authored JSON、模块/蓝图/选择构造和计划解析，S 另含绑定；
DTO 包含 Python 到原生绑定构造；world 包含 facade 构造、数据库及精确 unit 快照加载；spawn 包含 DTO 转换和
预加载 world 中带 seed reset 的 `apply_world_setup`/factory 实例化，不含仿真步。快照文件写入、进程/模块启动、
冷 OS 缓存成本不在计时内。spawn 已包含 DTO，阶段不可直接相加。

| 单位 | 路径 | 阶段 | 中位 ms | Retained KiB | Peak KiB |
| --- | --- | --- | ---: | ---: | ---: |
| F-16C | U | 启动 author/resolve | 8.9097 | 107.58 | 169.16 |
| F-16C | S | 启动 author/resolve/bind | 11.0261 | 116.57 | 169.16 |
| F-16C | U | 桥接至原生 DTO | 7.6107 | 33.30 | 98.46 |
| F-16C | S | 桥接至原生 DTO | 1.1106 | 11.72 | 37.38 |
| F-16C | U | 每 world factory 加载 | 421.3740 | 0.09 | 0.15 |
| F-16C | S | 每 world factory 加载 | 410.7137 | 0.09 | 0.15 |
| F-16C | U | 每 spawn 桥接 + factory | 8.3876 | 33.38 | 98.46 |
| F-16C | S | 每 spawn 桥接 + factory | 3.0983 | 11.79 | 37.38 |
| Ground | U | 启动 author/resolve | 1.8404 | 18.87 | 31.97 |
| Ground | S | 启动 author/resolve/bind | 2.3401 | 21.13 | 33.81 |
| Ground | U | 桥接至原生 DTO | 1.4967 | 14.54 | 25.94 |
| Ground | S | 桥接至原生 DTO | 0.5108 | 8.37 | 18.18 |
| Ground | U | 每 world factory 加载 | 383.0993 | 0.09 | 0.15 |
| Ground | S | 每 world factory 加载 | 407.7525 | 0.09 | 0.15 |
| Ground | U | 每 spawn 桥接 + factory | 1.7102 | 14.61 | 25.94 |
| Ground | S | 每 spawn 桥接 + factory | 1.1057 | 8.44 | 18.18 |

内存只包括 Python tracing；未测 native C++ 堆/RSS。world 加载的 0.15 KiB 只是 Python wrapper 分配，
不是原生 world 内存。S 增加一次性绑定耗时和 retained Python 内存，减少重复桥接/spawn 成本。
每 world 的数据库加载代码不变且占主要延迟，表中波动不归因为优化。此单次实测不设置性能断言或宣称普适提速。

复现命令与英文页一致：设定指定 `CMO_BUILD_DIR`、`PYTHONPATH=.`、
`PYTEST_ADDOPTS=--basetemp=.pytest_cache/issue293-benchmark` 和 `BLUEPRINT_BRIDGE_BENCHMARK=1`，
使用指定 `.venv/Scripts/python.exe` 执行：

```text
-m pytest -q -s tests/content/test_platform_blueprint_adapter.py -k 'latency_and_memory_benchmark or native_factory_state_and_loadout_parity'
```

实测结果为 **4 passed, 44 deselected in 52.45 s**（两项三路原生 parity、两项真实 benchmark）。
常规强制回归中 benchmark 为显式 opt-in；跳过不能作为基准证据。
