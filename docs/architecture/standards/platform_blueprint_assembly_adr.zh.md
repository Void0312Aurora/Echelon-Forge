# ADR：版本化平台蓝图与能力组装

语言：
- 英文规范页：[platform_blueprint_assembly_adr.md](platform_blueprint_assembly_adr.md)
- 中文配套页：`platform_blueprint_assembly_adr.zh.md`

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/platform_blueprint_assembly_adr.md`
Owner: `architecture/content-contracts`
Last verified: `2026-12-07`（有界 RFC #458 证据更新）

**状态：** 待评审的资格验证设计；旧 unit JSON 和 native materialization 仍是权威。
RFC #458 的有界原生 reference 例外复用同一 typed request 和 factory，不切换 database。
其 `2026-12-07` `p3d` 直接验证及已记录正式成本证据完成有界 P3-P6 工程交付，并
[单独记录](../work/issues/rfc458_native_reference_implementation.zh.md)。aggregate 验证**并非全绿**；
继承的跨 owner guard 债务及原始 partial summary 仍为账本限制，与更广生产 owner 签字及本 ADR 的
proposed 生命周期分别处理。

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

原型记录模块参数 digest 和 native ref，校验有限数值及边界，并显式映射到现有 UnitDefinition 字段。新增质量、功耗预算和槽位安装类别检查，在发布前拒绝不兼容组装。显式 hardpoint contract 与 loadout selection 现在校验安装类别、允许的 module kind、数量、容量、物理元数据和 native identity，并将这些值纳入 canonical plan identity；legacy lowering 仍要求声明 loadout 写入路径及匹配证据，避免选择的 loadout 在投影时静默丢失。`UnitDefinition::default_loadout` 保留旧版单字符串格式，并接受有序字符串数组表达同一 station 的多个载荷。原生 factory 在发布前校验引用、导弹类型、非空数组、有效挂点容量、载荷质量和挂点累计质量；生成时按 station 和数组顺序创建稳定命名的载荷实体，释放时按序号还原对应 weapon 定义。F-16 的两枚 AIM-120C-7 改放在 300 kg 的 2、8 号挂点，两枚 AIM-9X 留在 150 kg 翼尖挂点。本次 post-stack 修复新增 105 kg 的公开 Tier C R-73 记录，将 Su-35S 的 R-73 放到 1/10 号 150 kg 导轨，190 kg R-77-1 放到 2/9 号 300 kg 挂架；现有 loader/factory 已验证准入与生成。typed bridge 在 native projection 与请求身份中保留数量，并将完整 legacy 定义 digest 纳入 ID；若 lowering 改变快照则拒绝。它同时使用 authored capability key 到 native capability family 的带版本资格映射，把映射摘要纳入 typed request identity，并在 DTO 发布前拒绝未知 key。source type/capability 语义仍须与原生 factory plan 一致。`WorldBatchRuntime` 通过只读查询暴露 factory 解析计划；只有 factory 负责实例化。F-16 与地面步兵已验证初始化及四步后的公开观察一致性。下文 post-stack 门槛补充 Naval parity、映射证据、负向控制和可逆回滚流程；owner 签字与生产启用仍由评审决定。

历史原型资格验证记录（`docs/architecture/work/issues/rfc_qualified_composition_implementation.md`，已于 PR `#355`–`#358` 归档至 Git 历史）可通过 `git log` 查阅。Lifecycle 仍为 proposed；此检查点不代表 owner 批准或生产准入。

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

在本次 #236 post-stack 门槛，typed 准入继续强制 hardpoint `quantity == 1`，拒绝布尔值、浮点值及其他数量，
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


## RFC #236 post-stack 门槛（2026-12-03）

### 模块到原生能力映射

以下为 `tests/content/test_platform_blueprint_adapter.py::_database_assembly` 的可执行资格映射，
已与 `DefaultUnitFactory::build_platform_capability_bundle_template` 比较。
模块 key 同时是原生 `capability_type`；带版本 capability key 词汇表将 family key 映射到同名原生 family。
实现引用保留 `platform.definition.<规范化单位名>`，实例化由 `DefaultUnitFactory` 负责。
比较同时要求 family、type、implementation、required/supported 完全匹配。

| 平台 / 样例 | 模块 key -> 原生能力 family |
| --- | --- |
| Air / F-16C | `sensor_ref` -> sensing；`airframe`、`landing_gear` -> mobility；`default_loadout` -> launching；`data_link` -> communication；`health_and_damage_model`、`aircraft_vulnerability_synthetic_profile` -> survivability |
| Ground / 步兵 | `ground_mobility_flat_deferred` -> mobility；`land_tactics` -> doctrine；`command_link` -> command；`health_and_damage_model` -> survivability |
| Naval / DDG-51 Flight I | `sensor_ref`、`sensor_refs` -> sensing；`ship_platform_mobility` -> mobility；`ship_platform_survivability`、`naval_stores`、`health_and_damage_model` -> survivability；`naval_weapon_system` -> launching；`command_link` -> command；`data_link` -> communication；`naval_platform_doctrine` -> doctrine |

Ground 的 deferred 标签不宣称机动模型已实现。导入样例使用原生忽略的 `_qualification_native_owners`
元数据保存 owner 引用；去掉该元数据后与原始 JSON 值完全一致，模块声明不会虚构原生字段。
舰船物理值仍在绑定的原生快照内，由 ECS parity 覆盖；不从排水量推断模块质量或功耗分解。

### 挂点、多载荷及 Su-35S 修复

`HardpointContract` 声明 station、安装类别、允许的模块 kind 和可选 kg 容量；
`LoadoutSelection` 声明单个模块与正整数数量。解析器检查存在性、kind、安装类别及
`mass_kg * quantity <= capacity_kg`，并执行显式组装质量/功耗预算。
legacy lowering 将单枚载荷写为字符串，同型号多枚写为有序字符串数组。
原生 legacy JSON 可含异型号数组；一个 blueprint selection 不能表达混合挂架，重复 station selection 拒绝。
原生准入逐枚检查引用及累计质量。typed 桥接在发布前拒绝整数一以外的数量；
legacy 数组支持不代表 typed 多载荷 parity 已建立。

Su-35S 的全部 12 处挂点已检查，1..12 号容量依次为
`150, 300, 500, 1000, 800, 800, 1000, 500, 300, 150, 150, 150` kg。
1/10/11/12 为导轨；2/3/4/7/8/9 为挂架；5/6 为机身挂点。
四枚默认载荷调整为 1/10 号 R-73（105 <= 150 kg）、2/9 号 R-77-1（190 <= 300 kg），未放宽容量。
`test_unit_loadout.py` 验证全部容量、Python 查询、原生 factory 准入、精确定义重载和生成。
`unit_loadout.py` 本身只是读者，准入仍由原生负责。

`r73.json` 只采用本地研究叶子的公开 Tier C 事实：105 kg 发射质量、约 2.90 m 长度、0.17 m 直径、
Mach 2.5 等级、公开 7.4-8.0 kg 区间内的 8.0 kg 连续杆战斗部、IR 制导、雷达近炸及触碰备份。
几何及来源区间记录在 provenance 元数据中；850 m/s 明确为 Mach 2.5 x 340 m/s 的恒速工程代理，
不是经过标定的大气性能。未编写的机动、导引头、引信和毁伤系数沿用引擎默认值并标记为未标定代理。
触碰备份记录为来源证据，不新增组合原生引信模型；不虚构杀伤半径、抗干扰或命中概率。

### Naval 规范迁移证据与编写规模

`DDG-51_Flight_I_USS_Arleigh_Burke` 已加入 Air/Ground parity 矩阵：
`resolve_platform_assembly -> lower_to_legacy_unit_definition -> bind_native_platform_definition`
之后复用既有 adapter、原生 DTO 构造器、loader 和 factory。
三个相同 seed 的原生 world（legacy、无 seal typed、规范绑定 typed）在初始化及四步后，
要求序列化 ECS state/RNG digest、全部公开 observation/instrument 字段精确一致。
`ship_platform`、主/附加 sensor refs、抽象 stores 和四个原生武器 mount 均与原内容完全一致。
Burke 没有飞机式 `default_loadout`；Naval 弹药与武器挂载仍在 `naval_weapon_system`，蓝图 station loadout 为空。
规范桥接调用守卫同时禁止绑定后重复 resolver/legacy lowering。

`test_naval_blueprint_identity_and_authoring_measurement` 反转模块字典插入顺序、蓝图槽位及选择遍历顺序，
要求公开计划、digest 和 typed 请求完全一致。采用 key 排序、分隔符 `(',', ':')` 的紧凑 UTF-8 JSON：
完整 legacy 舰船为 **7,211 bytes**，显式 assembly selection 为 **773 bytes**，
包含 **10 个选择、0 个覆盖、保留 4 个 mount**。选择文档减少 89.3%，仅衡量重复 assembly 编写规模；
可复用模块/蓝图契约、证据及原生快照仍然必需。不宣称总体存储或编辑时间下降，也不宣称该选择文档可独立运行时加载。
前文延迟实测仍仅对应原始 Air/Ground 样例，不是 Naval 性能证据。

### 发布前负向矩阵

| 控制 | 拒绝 owner / 诊断 |
| --- | --- |
| 未知必需模块引用 | resolver / `platform.module_unknown` |
| 引用模块 kind 不匹配 | resolver / `platform.module_kind_mismatch` |
| 150 kg 探针挂点上的 190 kg 载荷 | resolver / `platform.loadout_capacity_exceeded` |
| 150 kg 探针挂点上的两枚 105 kg 载荷 | resolver / `platform.loadout_capacity_exceeded` |
| 300 kg 探针挂点上的两枚 105 kg 载荷 | typed adapter / `platform.native_loadout_quantity_unsupported` |
| 缺少必需能力 | resolver / `platform.required_capability_missing` |
| 已选择但不支持的必需能力 key | typed adapter / `platform.native_capability_key_unknown` |
| 陈旧蓝图/模块/证据或快照变更 | seal/import 的 identity 或 projection mismatch（既有回归） |
| 原生能力语义漂移 | factory plan 比较 / `platform.factory_plan_capability_semantics_mismatch` |

七项 Naval 专属控制由 `test_naval_blueprint_rejects_before_typed_publication` 执行，均在返回 typed request 前抛错。
挂点探针是明确标注的合成资格契约，不向原始 Burke 虚构导轨。

### 验证与可逆回滚

指定 CPython/native build 下，必需五文件加 `tests/content/test_unit_loadout.py`：
**117 passed, 3 skipped in 15.26 s**；三项跳过均为 opt-in 延迟 benchmark（每种 parity 单位一项）。
编写规模测量：**1 passed, 58 deselected in 0.22 s**。
首次执行出现七处 pytest 临时目录 `WinError 5`；设置
`PYTEST_ADDOPTS=--basetemp=.pytest_cache/rfc236-gates` 后解决。
两个修改的 Python 文件 `ruff check` 通过。dependency policy 输出
`transition_count=1`、`states=allowed:3165, compatibility:37, transitional:1`、`findings=0`。
internal governance（`--changed-from origin/main`）输出
`files_checked: 5`、`lines_checked: 306`、`errors: 0`、`warnings: 0`；该计数仅指其治理代码表面，
不是所有测试/内容/文档变更数。未新增 architecture 测试，无需变更 suite-authority 注册。

可逆回滚步骤：

1. 对 opt-in 蓝图消费者停止发布 typed setup 请求，恢复现有 `WorldSpawnRequest(type_name=...)` 调用；
   保留原 unit JSON 及相同 seed 的 setup 基线。
2. 通过现有 facade reset/重建受影响 world，使用 `UnitDefinitionLoader` 重载已知 unit 快照，重放相同 seed/setup；
   不从 Python 修改已实例化的 ECS 实体。
3. 恢复流量前要求 ECS/RNG、observation/instrument 同样一致。三 world parity 测试实际执行回退及规范路线，
   提供有界可执行回滚检查。
4. 如需回退本门槛，将测试/文档作为一个可评审变更撤销。`r73.json` 和 Su-35S 挂点修复保持为独立的成套内容修复；
   只删除 R-73 会重新产生悬空引用。完全回退内容会恢复已知旧缺陷，须隔离 Su-35S scenario，直到恢复有效快照。
5. 必需回归通过并经 owner 评审后才重新启用 typed 发布。本次不引入生产开关、schema 替换、存量 world 迁移或第二工厂；
   Lifecycle 仍为 proposed，等待签字。

## RFC #458：实体机制绑定

[Runtime Composition 基线](runtime_composition_baseline.zh.md) 定义实现准入，
[机制端口 ADR](typed_mechanism_ports_adr.zh.md) 定义类型化依赖与状态语义。本次在 #236
基础上扩展现有 resolved spawn plan 的目标，不引入新的实体工厂或第二个内容权威。

同一 world 的不同实体组装可以选择不同的已准入机制实现。在原生发布前解析每项选择、版本、
参数集和依赖闭包。机制配置归所选实现所有，不要求所有实现填充一个通用 tuning record。
不同参数值可以共享结构执行计划，但解析后的绑定身份必须保留这些值。除非显式共享状态契约另有
声明，可变状态由各实体独立拥有。

以现有 typed spawn/materialization 契约作为扩展点；DefaultUnitFactory 仍是实例化 owner。
不得将旧 JSON converter 扩张为第二个生产机制解析器，也不得把静态 blueprint seal 当成可执行
准入证据。有界证明须覆盖同一 world 中两种非交战异构选择、独立状态、配置绑定及失败时无部分发布。
在 parity 与 caller 迁移证明足以退役旧路径前，维持旧默认行为。

### ReferencePhysicsBody owner 准入（p3d 有界交付证据已记录）

当前有界原生路径显式选择精确 generated `builtin.mechanism_reference.v1` closed plan
（101 个 component / 43 个 resolved-system / 3 个 kernel-system contribution）。维护中的
`builtin.default_compatibility` 路径保持 94/37/3，算法、database 和默认行为不变。
facade/batch/kernel 默认构造共同委托显式 generated 默认 closed-plan 路径；同一已验证
selected contribution view 拥有注册、executable graph hashing 和 facade evidence 对照的
实际 identity。不引入第二个 content resolver、factory、service builder 或 registry。

混合 profile 实例化使用统一 selected registry bootstrap：原样 default component/system、
共同 state-transfer reflection、既有 `SimObject` cleanup tag 均在 reference-only 类型之前。
`SimObject` 不是新增 component contribution。两种构造顺序与真实 motion spawn/step 均已通过
新构建直接回归；default world kinematics 检查避免隐式注册 reference 类型。episode reset
保留 composition/provider scope，即便 batch generation 推进；destroy/regrow 才创建新 scope
instance，而非仅 reset。

`ResolvedPlatformSpawnPlan.mechanism_bindings` 仍是 authoring data；结构验证、静态 blueprint
seal、wire `admitted=true` 和正确 hash 均不授予执行权。仅在所选 reference profile 下，
[`DefaultUnitFactory::admit_spawn_plan`](../../../src/models/core/default_unit_factory.h)
对照实际 factory capability 语义，将一个完整受支持 binding lowering 为不可变 owner-local
`AdmittedSpawnPlan`。kernel preflight 早于 reservation 和 stable serial 分配；工厂在同一次
composition operation 的 materialization 阶段消费 token，不把传入请求重新解析为
type-name default。通用/default validator 对非空机制绑定继续 fail-closed。

仅准入 owner 提供的 `ReferencePhysicsBody` footprint：每 entity 恰好一个 room、heated-room
或 drag binding，不可变参数、scratch 和 published state 独立。同一 world 中不同实体可以
选择不同模型，不扩大 aircraft/legacy force ownership。该 body 的 type-name-only spawn
失败；加载 definition 时禁止覆盖其 owner definition。legacy `try_set_entity_kinematics`
对 reference model entity 在 mutation 前返回 false，避免 environment sampling placement
与 model-owned motion state 分离。model/state/factory-definition 热替换尚未准入。

递归 heated-room child 静态 lowering 为固定原生 room stage 和一次 terminal publication；
parent 只允许覆盖 heater power。参数 hash 保留 author 传入字节，包括 integer/float lexical
区别；native compact ordered-unique JSON 接受面不证明符合 Python author 更严格的
canonical encoder。完整 graph SHA-256 owner pin 覆盖 port、dependency、state、clock 和
default，而非仅名称/数量。

同一 owner-selected stage catalog 保留三个 maintained default entry，为 reference 追加六个，
包括 zero-world metadata。有界 Python qualification bridge 使用既有 projector、native DTO
snapshot 及显式 native-system order；只有 terminal publisher 声明持久 business-state write，
非 publisher scratch 使用 packet/reset barrier。heated-room 仅投影 pinned room child，不新增
runtime heater system。该 projection 仍非执行；blueprint seal 和 stage qualification 仍不签发
`AdmittedSpawnPlan` token。

六个原生 reference phase node 在 `PostUpdate` 后串行运行，在自身采样 phase 新查询
`IEnvironmentModel`（不是全局 pre-update snapshot），使用 thermal 显式 Euler 和 drag
semi-implicit 更新及 timestep/stability guard。全部 reference candidate 先验证再 scalar/
vector commit；这是 reference 包 publication 事务，不是此前 default system rollback，也
不是 facade setup 全有或全无。Flecs callback 记录 `FailureState`，kernel 在 `progress`
后报告到既有 batch fault fence 和 reset 路径。预期 preflight 失败保持 batch 健康；
reservation 后 factory/observer/callback fault 沿用既有 fence。raw binding 不执行业务
机制逻辑。manual exact trace/direct-stage/clock restore 和 native snapshot/fork 尚无
reference 准入，保持 fail-closed。
native world export/restore 有显式 profile gate。scenario serialization 则检查
`factory->has_only_builtin_definitions()`（reference-enabled default factory 为 false）；
`restore_scenario_settings` 没有对应 profile gate，仅恢复自身 environment/tuning payload。
这些更窄的 surface 均不构成 reference state-complete replay。

共同 default 构造路径及未使用 registry/provider validation helper 退役支撑有界 P6 整合，
不调整算法。parity 由冻结 identity/注册、同 build 显式/隐式入口对照及 maintained 回归共同
支撑，不仅凭共同构造，更不是旧二进制差分。仍被使用的 default component fixture helper 保名并委托，
partial registration helper 留在 internal，而不是平行 factory 路径。

`2026-12-07` 的 `p3d` 构建验证了不可变 code revision
`4401e4941f99b762629b4968d821cc20b9327d80`，source tree 为
`99d640f3b019408c2a79597aad40a44713459e3f`。RFC #458 直接 native、Python binding、
owner preflight/materialization、异构/递归/环境、publication/fault 及有界默认路径回归已通过；
正式 shared-process 与 fresh-process construction/step/memory/throughput 运行均成功完成。
这些记录完成有界 P3-P6 工程交付；
[实现/证据账本](../work/issues/rfc458_native_reference_implementation.zh.md#验证与成本证据账本)
已记录 strict cost-summary 检查完成且零错误。同 build overhead 比较不是等价物理 workload
的 speedup 或任意接受阈值。

aggregate 验证**并非全绿**。隔离的实现前 baseline 与冻结源码运行在相关文件 byte-identical
的条件下复现相同 binding-quarantine 失败；归类为继承的跨 owner contract/guard 债务，未通过
放宽 guard、allowlist 或预期数量强行变绿。原始 `p3d` summary 也仍为 partial：header
selector 包含已不存在的旧输入，并非 native build 失败；补充 proof 和精确处置留在账本。
更广生产准入与显式 owner 签字分别处理，
这些 ADR 继续 `proposed`。未宣称旧二进制差分、跨平台 replay、第三方替换或广泛物理标定。
冻结 code revision 后的仅文档修改不代表重建 native artifact。此前失败/中断 HEI 尝试及失败
cost smoke 仅保留为历史记录，不是新 `p3d` metric；前文 #293/#236 benchmark 也保留原
build/fixture 范围。这项工程交付及 RFC issue closed 均不引发默认算法 retuning、生产 database
切换或更广 Runtime profile 准入。
