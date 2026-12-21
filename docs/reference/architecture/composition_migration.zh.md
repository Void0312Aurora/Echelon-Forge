# 组合迁移状态与 TODO

语言：[英文规范页](composition_migration.md) | 简体中文配套

Document kind: `reference`
Lifecycle: `maintained`
Canonical: `docs/reference/architecture/composition_migration.md`
Owner: `architecture/composition`

## 用途与权威

本页是 [#558](https://github.com/Void0312Aurora/Echelon-Forge/issues/558) 组合迁移的现行交接与
可执行 TODO，不新增架构裁决、例外台账或发布框架，也不表示全部迁移完成。切片实际闭合时，
同步更新勾选、实现入口与验证边界；Git 历史保留旧状态。

[已接受的范围冻结](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7704666608)
及 [K3 接受／K4 实施裁决](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7737812420)
继续有效。132 个责任族、260 项问题决议、56 项保留机制处置及 supplemental 持久化 reader
责任仍全部适用；不重开 K0–K3。分支推送、局部测试通过不等于迁移验收，#558 继续开放。

**检查点：K4 已验收并集成。**
[维护者裁决](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7793182113)
接受十层有序集成，main 为 `9d75aa3b313f4171ab5bfd3e0a4546ae4cc5cac0`，
tree 为 `d82160dc38819279eac746d4689fe9bebf144e5f`。
[最终集成与 CI 回执](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7792807761)
记录精确 main 的 smoke 9/9、coverage 1/1、CUDA 编译与链接 1/1，
[不可变证据](https://github.com/Void0312Aurora/Echelon-Forge/blob/28dcfda186025acb1805b51b26ae60f09fef971f/K4-MAIN-INTEGRATION.json)
保留两项 P1 修正。外部专用规范及原有跳过项不计执行通过，CUDA 不代表 GPU 运行资格。

**检查点：K5 实现、范围及合并前资格验证已获裁决接受。**
[K5 维护者裁决](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7805247566)
接受五个 PR 的有序集成，main 为 `6fd3e06787b938a32bd2c6f9713c9c4bb846266f`，
tree 为 `c52d6c5e3a0b4514c7d0ab47bba027d17949c7fa`。两个正常消费者及适用于 K5 的
冻结邻接通用职责在该范围内获接受；下文早期本地候选记录为历史证据，不是并列的现行状态。
原精确集成版本具有独立的最终 main 验证条件：
[smoke](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50047002706)、
[coverage](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50047002847)、
[CUDA 编译与链接](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50047003192)。
原 Windows native smoke 因依赖时间戳的资格测试夹具失败，不计作通过或 K6 豁免。
此后测试专用修复 [#588](https://github.com/Void0312Aurora/Echelon-Forge/pull/588) 普通合入 main
`c1bc1f116a5b3ad964ab471ac21f74ac1549cb18`，tree
`9431c54260701ba53c5b413c0a5d335a0c81412b`。
[最终 main 回执](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7837242738)
记录 smoke 9/9、coverage 1/1、CUDA 编译链接 1/1 成功，满足 K6 有界实施的 K5 final-main 前置；
这不代表 GPU 运行、K6 验收、K7 或 RFC 关闭。

**检查点：K6 已接受并集成；完整 K7 已获实施许可。**
[维护者裁决](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7866038586)
接受 #591/#592/#593/#595/#596/#597 顺序集成，main 为
`d15139661defa72722f06596f8a63c8f55469472`，tree
`7c89dc8ae10ccf58c0a6f831b1f178af1c870e42`。
[已发布闭合证据](https://github.com/Void0312Aurora/Echelon-Forge/tree/338dfe8f3b4ed20131bbeb48c8f903ba68429a88/evidence/k6)
及精确 main 的 [smoke](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50478222496)、
[coverage](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50478222572)、
[CUDA 编译链接](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/50478248139)
关闭下文较早检查点的独立／最终集成条件，完成 job 分别为 10/10、1/1、1/1；不代表 CUDA 运行资格。
K6 勾选依据该明确裁决，而非本次自验收。全部冻结 family、问题、保留处置及 supplemental
population 仍为 K7 基线。K7 成本、实测缺陷修复的独立审阅及精确 resulting-main 验证、
最终 RFC 验收仍分别成立，#558 保持开放。

[K6 有界实施／资格进展记录](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7838616887)
保留原候选整树相等的分层提取、未变的冻结输入及剩余七个具体端点的源码切换。
源码覆盖不等于整个责任族通过。记录按实际版本区分 Linux native、authoring、清洁安装 wheel
证据及此前失败。当时开放的 Windows 工作先由下列本地实测补充，再由上述明确 K6 裁决闭合；
不是进展记录本身授予勾选。

**历史 K6 本地实现检查点（2026-12-18）。**
`8c5f308878adaa74df652eb82fc3752ab565812b`、tree
`c33adde7479801cc948788fd00c3276edcdd0398` 的实现覆盖此前七个未解决的具体端点。
冻结对账仍为 **90 accepted-prior + 42 implemented-unqualified**，不是 132 个新获接受的
K6 责任族。132 个 family record、260 项问题及 56 项保留处置均未变化；supplement 仍为
一个义务、两个 population，31 个原始文件身份、12 个 artifact pin 和 14 个 checksum-envelope
member 全部保持。

同一份 Linux 生成的 backend sdist，SHA-256
`65c8b69435ad2d09b811f31a4fa6a8d6992c3a2f180b9c6e6f64b76d9f8121dd`，
现已在 Linux、Windows 完成严格 handoff。两端从各自独立校验的新鲜解包目录构建生产 wheel，
通过仓库外 common、native、Runtime、lifecycle 和 authoring consumer。全部安装源码／资源字节
及 native pair 已核对，33 个获准 repository-only 遗漏仍逐项列明。Authoring 比较 wheel、安装
内容与 canonical extraction，不比较经 OS 换行转换的 checkout。两端安装后的 facade branch／
checkpoint 与 WorldBatch reset/step/close 也在未安装 Torch、SB3 时通过。安装的 content bundle
与 reference database 逐字段一致，既有 typed／reference spawn 路径在 setup 与三个 native step
后的观测完全相等；未加入 startup-hook 豁免、executable mode 改写或更宽的资源排除。

Linux 当前版本的源码 smoke 和 55 个现存冻结 owner 文件通过，显式复用生产源码不变、Python ABI
相同的 fresh `a3ad0a599` native build，不将其重新标为 fresh `8c5f3088` build。Windows 已完成
精确当前版本的新 MSVC 源码构建，release 9/9、aggregate 1/1、Environment/Kernel 3/3 通过；
两端源码 smoke 均为 968 passed、12 skipped，55 文件冻结 owner 选集均为 1,103 passed、
4 skipped。完整 authoring 选集在已说明的 Linux 基础版本／Windows 当前版本均为 1,384 passed、
6 skipped。两端独立重建的 standalone core／JSON 均为 1/1、2/2，仓库外 separate-source
consumer 均为 5/5、6/6，包含真实 include/link 负向构建；跨语言 common 选集两端均为
444 passed。独立 optional-renderer 环境的 20 项保留预览检查全通过，含 PNG 输出；原最小环境
的 skip 记录不变。源码 static 为 143 passed，配置后边界／启动控制为 95 passed。重叠选集不
累加为独立覆盖；opt-in 成本、Torch/SB3 及平台专用 skip 保留精确身份和原因。这些完整选集
构成本地验证边界，不以两个 K5 示例替代；现行命令见
[测试指南](../../guides/engineering/testing_and_ci.md)。原始本地回执留在版本控制外；旧失败及
不可变 qualification index 保留原版本与状态。这是实现和本地执行状态，不是独立批准、托管资格、
最终 main 集成、K7 成本验收或 RFC 关闭。

## 前置基础实装（已验收并集成）

- [x] **共享值快照与元数据遍历。**
  [values.py](../../../python/composition/values.py) 用一个私有遍历承载原 JSON、Tasking
  两个固定策略域；Experiment、Content、Mechanism、Force/CSG、Tasking 实际调用者已迁入。
  旧 JSON-value 模块、Tasking 重复遍历与偶然导出已退役；opaque leaves、键转换／冲突顺序、
  tuple 适配与 owner 准入各自保留。
- [x] **声明／索引／引用与依赖机制。**
  [声明](../../../python/composition/declarations.py)、
  [引用](../../../python/composition/references.py)、
  [图](../../../python/composition/graph.py) 具有独立 native/Python 交集验证。
  Content family 注册、现有可变注册表键操作和 Runtime authoring 排序已实际使用。
  binder 落地不等于 Experiment、Scenario 正常消费者已迁移。
- [x] **固定 overlay 与 existing-only 路径。**
  [overlay](../../../python/composition/overlay.py) 和
  [路径](../../../python/composition/paths.py) 已迁移 Contract extends/case patch、
  Experiment composition、Scenario generation 与 platform 路径调用。JSON 与 dict/deepcopy
  拷贝策略仍分离；不以递归 overlay 替换 prefab 的 append／occurrence 语义。
- [x] **命名 v2 身份与 Authority 声明／native 准入。**
  [Python identity](../../../python/composition/identity.py) 服务真实 Authority、Experiment
  调用，重复 generic encoder 已退役。
  [Authority 声明](../../../python/runtime_contracts/authority_specifications.py) 生成两份
  schema 及实际 native owner／field 表，包含既有第五种 execution-plan selector。
  可选 [native 整数 writer](../../../native/kernel/src/identity.cpp) 已用于实际 Authority
  字节比较，具备 UTF-16 排序、递归 safe integer 与 DOM 前 decoded duplicate 检查。
  include 负向、独立 probe、CI 强制 Node oracle 与文档同步完成；尚不等于完整 Python
  semantic owner 迁出 tools 或 Cordis 生产退役。

## 后续每片共同保持的边界

- 领域准入、不可变元数据、opaque owner payload 与执行权分离；不新增通用 service/event host
  或领域行为。
- Python full v2 是 Unicode scalar／no-NFC／UTF-16／safe-number；Experiment 保留
  float-free 准入与独立 framing／错误。native Authority 是 integer-token 子域，不是完整
  binary64 writer。
- InputLock、receipt-file 的 code-point／finite-Python 编码、Force ASCII-escaped、
  direct Runtime v1 ASCII／int64／nofloat、outer closed-plan sorted-UTF8 身份继续分离；
  不静默重封持久化产物。
- 有意义的独立准入与 oracle 保留；领域 wrapper 不构成重复 generic walker/index/encoder
  的保留理由。迁移时同步 caller、exports、生成物、包装、CI 与现行文档。
- 结构相似或 helper 复用不授予新 authority、trust、plugin、reader population 或正常
  Force/CSG 执行能力。具体范围冲突交回维护者作有界裁决，不隐式加入例外。

## Runtime 切换实装入口

当前 Runtime 实装将语义 owner 迁入
[`python/simulation/composition/`](../../../python/simulation/composition/) 与
[`python/runtime_contracts/`](../../../python/runtime_contracts/)。
Experiment 的 [InputLock owner](../../../python/experiment/resolved_input_lock.py)
保留原 binding reader 职责；Native 注册展开同一份
[Engine 声明行](../../../src/core/engine/system_contribution_registry_rows.inc)，并由其生成 Python 结构元数据。
唯一 [artifact graph CLI](../../../tools/maintenance/runtime_composition_artifacts.py)
提供 `generate`、`check` 与显式路径的 `produce` 命令；
[producer](../../../python/simulation/composition/producer.py) 用纯标准库 handoff 至独立原生验证。
生产 Cordis package 已退役，[独立 JS oracle](../../../tests/composition/authority_oracle.test.mjs)
仅留测试域。[原生 Authority 生产测试](../../../src/tests/test_runtime_authority_production.cpp)
与[独立 qualification 测试](../../../src/tests/test_runtime_authority_contract.cpp)
不授予额外准入。

### 历史 K4 本地资格证据（正式集成之前）

[独立、不可变的审阅证据记录](https://github.com/Void0312Aurora/Echelon-Forge/tree/80e0be4c2141c8a4e333d9017ec1d89ae0c6e089) 提供 132 个责任族、260 项问题、56 项保留机制、
supplemental reader、实际测试身份及结果、重开问题修复、旧 producer 退役及后续门禁的逐项对账。
它将实际本地执行与产物锚定到 `b6337d7` 及原 stack tree，而非后续仅修改审阅状态的文档提交。

- 本地 Linux：完整 configured native 309 项构建动作、14 项主 CTest 与四项独立 owner CTest 通过，
  聚合 doctest 543 项及独立 child probe 三项。实际受影响 owner 选集、独立 native handoff／源码对照、
  生产 wheel 安装与 extracted sdist 源码检查均有该记录；重叠选集不相加。
- 此前托管结果：[Linux release 与 kernel matrix](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832)
  在 `3314431` 通过，[Windows native 与生产 wheel 资格验证](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49812817539)
  在 `c6827d44` 通过，且均获维护者认可。原结果保留各自源码来源；跳过不计通过，旧版本的结果不验证新版本。
- [两项剩余 P1 条件](https://github.com/Void0312Aurora/Echelon-Forge/pull/571#issuecomment-7790138400)
  须主动整改而非延期。能力归属修正 `5341484` 明确 `ef_runtime_candidate_py` 不受现行构建／导出表面支持；
  14 项原外部 native 节点完整保留为显式选择的独立测试规范（不计通过），48 项不变纯契约节点和新增七项
  负向／选择节点的源码选集已通过。首次纯净 wheel 发现提前导入 numeric adapter 会因未安装 NumPy 而掩盖
  真实缺失；`fd6490b` 将该导入延后到显式执行，新增不加载 site-packages 的回归并保留严格安装探针。
  不增加 backend、alias 或依赖。
- 绑定修正 `62ad18c` 将真实冷导入和 mock 测试隔离，在 native 绑定 owner 明确主解释器内每个已装载库映像
  仅初始化一次的合同。固定 nanobind 1.9.2 的单阶段模块可能由 CPython 缓存字典重建而不进入 native 注册；
  多阶段 execution slot 在再次尝试注册前拒绝强制重复初始化。但此修正本身未消除真实退出诊断，两组独立
  检查定位到既有绑定方法默认值未被遍历的 heap type 引用环。`494e44c` 为既有值类型增加 GC 遍历，保留
  方法签名、默认值、构造及数据成员。两个真实本地 native 模块的冷／普通导入、强制重复初始化拒绝和
  仅移除缓存后的实际回收探针均通过（六个独立子进程，退出 0、stderr 为空）。保留原 223 项组合测试身份
  并新增负向回归；实际源码及 wheel 门禁同时验证强制拒绝与仅移除缓存的回收。
  [本次整改证据](https://github.com/Void0312Aurora/Echelon-Forge/blob/k4/review-evidence/local-qualification-b6337d7/P1-CORRECTION.md)
  提供精确执行结果。不主张普遍无泄漏，不屏蔽诊断、不恢复缓存、不新增 backend。
- 该历史检查点的托管资格验证及两项修正审阅尚开放，后续已由上述精确 main 资格验证及裁决关闭。
  完整 extracted-sdist 编译安装及 K5–K7 义务是该历史 K4 检查点的未完成项，不是当前 K5／K6
  状态；上文已接受的 K5、K6 结果取代这些检查点待办。当前 K7 与 #558 仍保持开放。

### 此前的 K4 本地交付证据（历史；当前范围以上述对账为准）

以实际分支基线 `4c671f1` 对重建源码 `ccbc7c7` 进行了本地验证。以下是该版本的
选定检查证据，不代表当前 K4 闭合。独立审阅发现 Runtime 通用绑定／索引机制尚未完整迁移，
Python 消费者仍接受重新密封的非法顺序／owner 输入，且此前生产 wheel 包含仅限 qualification
的兼容代码。原生准入独立拒绝错误执行计划。撤回 K4 完成判断，保留旧检查点作为历史证据。

- 真实旧 Cordis 与替代 stdlib CLI 生成十项产物，七项保留产物字节相同，后三项为明确的
  producer-specific 变更，统一产物图检查 43 项。
- `bf85e17` 的选定 Python 集成回归 1,323 项通过，无失败或跳过；原有 1,111 项通过节点
  （含 17 项明确替换）全部保留结果。两项依赖未构建 `ef_test_all` 聚合可执行文件的
  CTest 清单检查明确排除，不计作通过。
- 实际原生 CTest：基线 11/11、重建 12/12；`ccbc7c7` 修复静态 include-direction
  后独立复建 Authority 生产、qualification 与边界检查，3/3 通过。完整 CI 静态选择 139 项
  通过，无失败或跳过。
- `ccbc7c7` 的真实 Linux CPython 3.12 生产 wheel：隔离直接原生导入、owned branch/checkpoint、
  安装后 Runtime owner 产物、evidence、receipt 与原 InputLock 文件/摘要读回通过。

该历史检查点由上述本地对账取代；后续正式 K4 审阅及资格验证现已通过。K4–K6 重叠责任仍按既定端点约束，
不因 K4 汇总判断而闭合。

## 实施与消费者 TODO——16 个规划单元

### Runtime 合同与 producer——K4 实装已验收

- [x] **Runtime Python 语义合同所有权。**
  将 manifest/request/catalog-lock/profile/closed-plan/evidence/Authority 的可导入 owner
  从 [maintenance tools](../../../tools/maintenance/README.md) 迁到对应 Runtime Python
  合同 owner；工具保留 CLI I/O。合并匹配的字段、shape、diagnostic 机制，保持独立语义验证。
  完成条件：实际 imports/callers、schema/generation、native joins、package exports 与文档
  全部切换，旧 generic 实现退役。
- [x] **InputLock、RunReceipt 与剩余命名编码 profile。**
  保留原 binding reader（现位于 [InputLock owner](../../../python/experiment/resolved_input_lock.py)）的实际
  支持职责，区分 Experiment 文档所有权与 Runtime receipt 所有权。收拢匹配的
  code-point／finite encoder 和 receipt 字段声明，不把文件序列化切成 v2 payload hash。
  完成条件：精确旧 file/digest 事实、joined/unjoined lock、artifact/completion/corruption/
  world-association 负向和安装后读取验证。
- [x] **Engine 注册元数据单一来源。**
  从实际 [registrar](../../../src/core/engine/system_contribution_registry.cpp) 抽出
  engine-owned component/system 声明，同时供 native 注册和 producer 使用；删除 producer
  重复成员表。保留真实函数、拓扑、顺序与领域 owner 映射；以实际 registry 观测和
  default/reference 产物等价验收，而非只比数量。
- [x] **中立 stdlib Runtime producer 与显式 CLI。**
  依赖前述合同／元数据切换，由
  [Runtime producer](../../../python/simulation/composition/producer.py) 接管 descriptor、raw pin、
  provenance、scalar overlay、lowering、六输入 join、generation、文件输出与 native handoff。
  按既定处置保持前七项产物 bytes／逻辑；后三项 producer-specific 合同明确变更，记录真实
  Python source/interpreter 与 `dependency_lock: null`，不伪造 npm 事实。验收含真实 CLI、
  malformed pin／overlay／join／cleanup 负向。
- [x] **生产 Cordis 完整退役。**
  替代 producer 可用后，同步 root/glob-subpath SDK、CLI、npm dependency/lock、raw-pin
  graph、生成 header、native handoff、CMake/CTest 名称、包装、CI 与 EN/ZH 文档，再删除
  原生产 Cordis package 及重复 producer。
  有价值的 dependency-free JS 验证仅留测试域。legacy-authority 生产适配在真实 caller
  切换后退役，独立有用的 qualification／负向 fixture 保留。

### 正常消费者与邻接机制

- [x] **Experiment matrix 正常消费者——K5 第一端点（K5 实现已获接受）。**
  [Air](../../../python/experiment/air_combat_matrix.py) 与
  [cooperative](../../../python/experiment/cooperative_flight_matrix.py) 两套 generator 的
  check/write/manifest 均通过共同声明索引、显式 binder、选定 overlay 解析 owner snapshot。
  复用资格验证 InputLock builder 已引入的 [共同绑定 Experiment owner plan](../../../python/experiment/definition.py)，
  删除剩余的独立 matrix binding 实现。
  验收全部生成训练 bytes/types、stale/negative controls、mutation/order/config 和正常训练
  readback；两套 matrix 合计只算 **一个** 正常端点。
  K5 初始 authoring 候选已将两套 matrix 的 check/write 迁入共用 owner plan，manifest 同样绑定后投影，
  不再直接反映未经绑定的引用。44 项原有局部测试身份与结果保持，新增六项中性配置绑定／投影测试通过，
  两份 manifest 和全部 36 个生成文件在隔离 check/write 中与验收基线字节一致。使用同一 provisioned
  K4 native 产物的既有 100 项 InputLock／训练配置读回用例身份与结果亦保持（非新 K5 构建）。
  在该早期版本仅为本地有界证据，尚非 K5 消费者验收。
  后续 comparison 层将原 generator-local exact JSON comparison 迁入共用 values，补充嵌套 literal
  与显式 JSON owned-union 控制。实际 typed vocabulary union 保留其不同的 owner equality 策略，
  不声称已迁移额外 JSON union owner。
- [x] **Scenario prefab 正常消费者——K5 第二端点（K5 实现已获接受）。**
  迁移 [compiler](../../../python/scenario/compiler/merge.py) 的实质 source/entity/
  reference/occurrence 机制，不仅迁 hash。保留 lexical path、每 occurrence 读与验证、
  append 顺序、重复实例、空名字豁免、编译阶段与 freshness。验收真实 airport prefab→
  ScenarioCompiler→facade/setup，以及 missing/malformed/duplicate/repeated include、
  mtime/semantic freshness。
  Resource-bookkeeping 候选现通过共用 declaration metadata 绑定每个 import occurrence，
  每次读取后仍验证并 append，以共用 entity index 保留 owner 原有重复名称诊断。
  Source、import、existence observation 合为一个 owner dependency tuple；旧 imported-file／mtime
  访问器改为投影，InputLock 直接读取该 tuple。原有 134 项 compiler/lock 和七项
  dependency-freshness 控制结果保持，新增七项中性 occurrence／阶段／freshness 用例通过。
  后续补充六项 dependency-role invariant 与 existence-only 读回控制，避免不完整 observation
  静默绕过 timestamp projection。
  上述早期本地测试使用同一 provisioned K4 native 产物；后续 K5 裁决记录独立审阅的资格验证，
  最终 main 验证仍为独立条件。
- [x] **Experiment 邻接结构机制（K6 范围已接受）。**
  完成 [Experiment](../../../python/experiment/) 剩余 branch/trace/projection/stage
  结构、type-exact comparison 与匹配 Git revision 机制迁移。保留 lineage/state transition、
  kind-specific framing、owner 错误处理与独立验证。验收实际 caller 和 trace/session/report/
  replay/export 回归，不用 alias 对 alias 等式或新执行注册表代替。Runtime candidate 发布与
  lookup 现与 reference session 共用 private keyed mechanics；owner state map 仍为唯一可变 branch
  存储，trace parent 使用共用绑定，capture/replay 与 allocation 前 duplicate 检查保持。138 项
  source-only branch/session/trace 用例（含独立 allocation 前重复控制）前后通过；
  native/installed 本地执行记录于上方，独立审阅及最终集成条件已由上述 K6 裁决闭合。
- [x] **Mechanism／Force／CSG 通用索引、引用与 cycle 机制（K6 范围已接受）。**
  迁移 [ports](../../../python/mechanisms/ports.py) 和
  [Force package](../../../python/scenario/force_package.py) 中匹配机制。
  共用 selected-edge DFS/cycle facts 时保留 root-reachable 分析和 scoped occurrence；
  不把 Kahn residual 当 SCC，也不去重重复 child instance。保留 typed port legality、
  独立 native admission、weak issuing receipt、seal、qualification-only 边界。
  验收物理/native parity、独立负向和精确产物，不启用生产执行。
- [x] **World/content 元数据与 native content preflight（K6 范围已接受）。**
  完成 [content](../../../python/content/) 和
  [Environment substrate](../../../python/scenario/environment_substrate/) 的 Catalog、
  Manifest、reference/provenance/projection、blueprint/capability/loadout、native hardpoint
  immutable preflight 机制。保留各 owner 的 first/last/equal-coalescing、物理约束、
  false/zero/held、rich attributes 与 seal。K5 两示例不替代这些责任族；验收完整受影响
  suite 及实际安装后 resource/database 消费。
  Serialized Environment ingestion 候选通过共用引用绑定每个 manifest evidence 及精确字符串
  profile evidence occurrence，以共用 index 记录已有与新增 zone 名称冲突。
  Source-object 顺序、历史非字符串 profile 的相等规则及首个拒绝仍属于 owner 策略；
  payload digest 直接使用具名 finite ASCII identity encoder。九项独立中性序列化控制、
  40 项既有 Environment 测试与新增十项 profile 兼容性控制在各自迁移前后均通过，
  不新增投影权限。
  Content native/legacy bridge 三处 module-reference coalescing body 现采用一个基于共用
  owned union 的 owner projection，保留不透明 serialized ref、后出现的相等 typed record、
  两种 owner 错误文本。五项中性 module-index 与六项既有 source-only owner 控制通过；
  Assembly resolver 已将 slot/hardpoint metadata 投影至共用 immutable index；实际 module
  mapping occurrence 使用共用 exact-reference 与 kind binding。成功 occurrence 的 coverage
  与 constraint 顺序仍由 owner 持有，missing/wrong-kind 不占用 slot。Content identity 调用方
  共用 raw-byte hash。中性 owner 用例保留 public identity 与 private seal；上方本地
  native/安装检查点补充历史执行证据，退役审查及最终集成条件已由上述 K6 裁决闭合。
  既有 Environment resource inventory、checksum 与 preview reader 共用 raw file byte facts
  及 portable lexical path facts。严格路径解析、regular-file policy、失败映射与长度准入仍由
  各 owner 保留。不新增 reader population 或 generator 支持；历史 reader 与 generator 的
  退役端点继续分别追踪。
  Generator request catalogue admission、realization 与 manifest/object catalogue admission
  已使用显式 request/manifest key 绑定实际资源 occurrence。可选空 inventory、排序后 unknown ID、
  effective occurrence 选择与 generator v2 document/seed/projection identity 保留。无供应声明
  population 的 evidence label 仍由 owner 校验 metadata，不构造虚假 evidence registry。
  Native content loader 正常加载不再复制 raw entry 或计算后丢弃 warning/tally report；
  两项有意义的 explicit observability helper 保留。Default factory preflight 将 station
  identity 与 owner ordinal 投影到 native 共用 immutable index，保留既有 early validation、
  first-error phase 与全部 owner constraint。上方按真实版本记录 fresh native 构建及回归证据，
  不以此代替独立审阅或最终集成。
- [x] **Environment finite profile 与 generator 版本切换（K6 范围已接受）。**
  在 [generator](../../../python/scenario/environment_substrate/generator.py) 实装既定
  finite-only 编码与显式版本切换，先盘点 persisted population。比较完整 request seed、
  六位小数几何、manifest、provenance、projection 与 lock，finite 输入也在比较内。
  保留历史 v1 bytes/provenance，不同版本明示，不保留无限期旧 producer；验收明确的
  old/new version 和 fixture 事实。当前本地候选显式使用
  `environment_substrate.generator_catalog.v2`，request shape/version 1 不变，共用 finite ASCII profile。
  拒绝旧／未知 producer token 与嵌套非有限 request 值；完整标准化 request/evidence 仍参与 seed。
  旧 v1 token 没有已发现的 tracked serialized production population。中性 fixture 前后对照记录
  seed、geometry、provenance、identity 变化；既有 static projection 字节不变，无 projection
  profile 的 generated fixture 仍拒绝。lock 对照将中性文档作为测试 metadata，不新增产品路径。
  新增七项版本／字节／finite 控制通过，既有 Environment 用例保留；上方安装检查点现执行
  当前 owner module，独立批准及最终集成条件已由上述 K6 裁决闭合。
- [x] **Policy v1 reader 结束支持（K6 范围已接受）。**
  同步处理 [registry](../../../python/tasking_contracts/common/decision_registry.py) 的
  已知消费者、adapter/alias exports、已接受 [Policy 裁决](../../decisions/policy_observation_action_contract_adr.md)
  及中文配套支持说明，完成后删旧 reader。正常领域 registry 和运行行为保留；未知外部
  用户不是永久兼容义务。本地退役候选移除四个旧 reader/alias export，将原九项 reader-specific
  用例对应到当前 identity/owner 路径和旧 wire 格式表面缺失。101 项 registry/Policy contract
  与九项通用 runtime lifecycle 测试前后通过，当前 registry/admission/runtime 实现未改变；
  本地完整 owner 与安装证据补充上述历史局部结果，独立／最终集成条件已由 K6 裁决闭合；开销评估属于
  K7，不是尚未实现的 reader 迁移。

### Arnis 退役与有界持久化 reader 切换

- [x] **Arnis 生产工具链退役（K6 范围已接受）。**
  历史 bootstrap/build/pins/patch/export/CLI 及 Python 生产 importer 已退役，
  见 [保留的工件证据](../../systems/environment/frozen_arnis_fixture_evidence.zh.md)。
  保留历史输入、来源权利、attribution 与必要证据，不新增 Arnis 输入或宽化集成。
  generator 退役与下列三个 owner reader 是独立义务；上述 K6 裁决已分别确认独立证据条件。
  命名 Chicago/Eastern 源码证据将全部 31 个原始文件 pin、checksum envelope 绑定到同一份
  已验证字节快照。通用测试 importer 和序列化合成 bundle writer 已退役，受控内存数学及
  原件来源断言保留；仅摘要校验仍采用流式读取。可移植路径组件检查在两个
  平台上均于路径解析前拒绝 Windows 数据流、设备名与名称规范化别名。
  这些检查保留源码证据，不构成通用生产 reader API；独立 fixed owner 端点及分发检查见下文
  与上方本地实现检查点。
- [x] **Native Environment 冻结资源 reader（K6 范围已接受）。**
  将精确命名的冻结 population 迁至 Environment-owned decoded-data／fixed-resource
  入口，再删旧 bundle-schema decoder。保留 native interpolation、terrain、LOS、vector/
  overlay、失败 candidate、原子状态语义。验收原始 bytes/hash/provenance、实际 native
  parity，以及独立 admission/lineage/checksum 负向。
  实现现使用 Eastern-only literal table，以及 `load_eastern_plain_terrain_fixture` /
  `load_eastern_plain_field_overlay`。迁移根目录须保持原长度与摘要 pin；terrain 与 companion
  overlay 独立提交，失败 candidate 保留 active state。通用 bundle/vector decoder 已退役；
  编译态 test-only table probe、typed candidate 负向及仅源码测试的合成 cells 已具备。
  上方按实际 Linux／Windows 版本记录本地 native／table、清洁生产 wheel 排除与生命周期证据；
  独立批准及最终精确集成条件已由上述 K6 裁决闭合。
- [x] **Ground 冻结资源 reader 与独立 oracle（K6 范围已接受）。**
  将已支持 fixture map、native probe/env bounds、proxy、curriculum readback 迁到
  Ground-owned frozen-data 入口。保留原始 raster/overlay、独立预期、quarantine、
  diagnostic-only 限制；不以生产 helper 等式替换 oracle，不暗示新增维护中 Ground runtime。
  现有独立 overlay-source provenance 检查通过解析后的路径限定 fixture 根目录，采用流式
  原始字节摘要；这不新增资源准入，本身也不意味着 bundle decoder 已退役。
  Ground 既有 owner 现共用默认 fixture 位置、精确 literal pin 与持有的 raster 快照；descriptor/
  vector 解码和 memmap 重新打开已退役，独立数学与有序 26-case population 保持。
  固定 bounds 缺失抛出 owner ProbeError，不回退任意宽范围。上述 Linux authoring 回执使用明确
  标识的 fresh native build 验证 reset/step、acceptance matrix、curriculum 与 replay；上方本地
  检查点补充 Windows native 与安装分发证据，最终独立／集成条件已由上述 K6 裁决闭合。
- [x] **Viz 冻结场景 reader（K6 范围已接受）。**
  实际 Chicago normal profile 转用选定 fixed scene snapshot，删除运行期对退休 tools
  decoder 的依赖。验收完整 geometry/profile/transport parity、held/source 绑定与原子替换，
  保留 display-only/no-release 语义；不批准通用 World 格式或把源真值移入展示。
  固定 Chicago snapshot 与真实 normal-profile/session caller 现已实装；既有独立完整 payload、
  detached read 和失败替换控制留在维护中的 authoring 选集。本地结果本身不授予接受；
  后续 K6 裁决接受该 fixed-reader 切换，不批准通用 World 格式。

## 闭合 gate——K6 已接受，K7 仍开放

- [x] **全树退役、包装与持久化支持闭合——K6。**
  各实施切换完成后逐项核对所有责任族和 supplemental population 的实际 caller、动态／
  序列化引用、includes/imports、lazy exports/`__all__`、generated pins、CMake/install、
  workflow/test selector、EN/ZH 文档，删无实际义务的过渡体。
  构建并检查真实 wheel **及 sdist**，在仓库外消费，核对支持的资源与退休模块、依赖、SDK
  消失。临时 Patuxent GLB 与其 frontend 特殊分支按 owner 裁决退役，辅助舰使用现有 procedural
  fallback；DDG51 独立 attribution 保留。归档或 wheel 成功不是 sdist 闭合。精简 Linux producer
  向两个 wheel workflow 提供同一份未经改写、严格校验的 backend sdist；两端分别核对 Git
  revision/tree 与归档 SHA-256，再从新鲜解包目录构建，核对全部安装源码／资源与 native pair，
    并由仓库外 runtime consumer 消费。上方本地实现检查点记录 Linux 与 Windows 真实产物执行；
    后续独立／最终集成条件已由 K6 裁决闭合。不为适配 Windows checkout 改写或豁免 executable mode。
  基线盘点发现 31 个 tracked 文档记录未进入源码归档；两份已打包的研究配置明确引用其中
  一份缺失的历史记录。核查维护中的发布规范、资源安装规则、文档及源码与安装产物的
  验收边界后，未发现针对这两份文件的明确安装后使用承诺。据维护者裁决将其界定为仅限
  源码仓库使用的研究配置：CMake install 与 `sdist.exclude` 精确排除的两条路径在源码
  仓库内原样保留，包括历史记录引用；历史记录仍保留在仓库内，不进入两种分发产物。
  原有源码级维护与 freshness 检查继续有效；矩阵注册元数据不等同于每项生成物的安装
  后使用承诺。不排除其他受支持资源。基线 31 个文档遗漏中，30 份 review-packet JSON
  （含上述指定历史记录）已逐项裁决为仅限仓库的历史记录。保持原始 Git 身份、历史引用与
  源码研究义务；同名维护中数据库资源的分发范围不变。以维护中的 owner 与发布规范、实际
  归档成员及源码路径证据核对该区别；仅文件名相同不是依赖或再分发裁决。另 1 项
  [保留验证工件](../../domains/air/README.zh.md#保留测试工件)经资源 owner 与分发维护者
  共同裁决，为必须保留的 repository-only verification fixture，不是安装资源或可丢弃普通
  归档。其源码来源验证及现有源码 CI 不变；浅克隆不足以认定 Git 祖先关系失败。
  两份研究配置、30 份历史记录和 1 份验证工件组成 33 个精确获准遗漏，由真实归档探针逐项
  校验，不作宽泛模式豁免。通用盘点仍报告遗漏；本裁决仅解除该缺失资源分发处置阻塞，
  不等同于完整源码分发或集成验收通过。
  不引入数字删除配额。
- [ ] **集成回归、成本与迁移验收——K7。**
  在最终实施版本上复核 static/shared 两种 native host、fresh standalone core/JSON
  消费者、K5 两个正常端点、独立语言/profile、安装消费与完整受影响回归。
  先证语义输出等价再计时；记录 source/toolchain/flags、cold/warm/cache/concurrency、
  memory、native init/fork/teardown、process/import、build time、binary size。
  显式 warmup，至少五次独立 warm run，报告 median/range。已披露 12–14% init/fork
  成本增加须评估，不预设接受。列出 failure、skip、未执行项，取得实际迁移验收。
  当前 K7 观测不等于接受：精确 main 的 standalone／安装消费及回归证据按冻结字段与具名
  witness 对账，不以绿色总数代替。同机 pre-K3／pre-K6／d151 矩阵发现提取前重复验证
  closed plan。有界候选每次调用完整验证并提取一次，保留原准入诊断，不新增缓存或未检查
  路径；static/shared 资格和配对成本／资源观测与未修改 d151 分别标识。K7 验收前仍须独立
  审阅及精确 resulting-main 验证；不设通用数值阈值，也不预设历史 12–14% 样本可获接受。
  候选本地受影响回归与直接构建 production wheel 的安装消费者已完成；这既不是候选远端
  CI，也不是从候选 sdist 派生的 wheel。相对 pre-K3 仍不利的 timing／allocation 观测继续
  明列为评估项，相对未修改 d151 的成本下降不等于这些残余观测已经解决。
  Matrix 注册／resolve 与正常 prefab 成本也保留绝对时间差和观测范围；候选 Python 源码
  未变不代表分开重复的测量构成配对提速证明。冻结 ledger 具名 witness、已接受 K6 的七个
  owner 函数清单、历史节点处置及 supplemental population 字段保持为分别标识的证据集。
  345 项已接受 K6 字段明细也逐项保留原始引用及候选 pass／skip／复用绑定，与原 ledger 的
  1,074 项字段分开。被选中但跳过的 witness 不计作候选通过；Windows 上 GCC 专用
  standalone-header witness 保留缺少编译器的明确 skip，以及分别标识的精确 main Linux 证据。
  另行记录的候选
  [Linux standalone／语言／Authority 补充](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7885563976)
  和 [Linux full-host／安装补充](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7887064959)
  提供候选通过见证，不改写该 Windows skip。full-host 选集覆盖原始具名要求的 85/88；与独立
  standalone 补充合并后，Linux 见证覆盖为 88/88。该要求集与已接受 K6 的七个 owner、88 个
  函数清单是不同证据总体。这些本地观测及直接构建的候选 wheel 不是 resulting-main、
  canonical-sdist 派生 wheel 或托管资格验证。
  选定的五轮配对 fresh／incremental build 和体积测量、独立 terrain-point body，以及
  public／profile／quarantine／Viz／scenario 窄补测已在本地完成。pre-K6→候选的构建比较
  同时跨越 K6 和本次修复；不利 build／size 观测仍明确保留，命令完成或样本范围重叠不等于
  豁免。这仍不是 resulting-main 或候选 canonical source distribution 资格验证。

## 顺序与每片完成规则

已验收 K4 实装包含 **Runtime Python 语义合同所有权**、命名 InputLock/RunReceipt profile 与
engine metadata、中立 producer 切换和 Cordis 生产链退役。K5 已按 Experiment 先、Scenario 后的顺序
集成两个共同层上的独立正常消费者；修复后 main 的前置资格已在上文记录，不是待实施项。
World/Environment/reader 单元按各自 owner 依赖推进，不自动排到全部 producer 工作之后；
K6 已经上述明确裁决关闭；K7 保持独立 gate，不以计划替代实施证据。

每个 checkbox 必须把真实消费者与旧实现退役共同审阅，明示仍支持的持久化合同或已批准
版本切换，运行完整受影响 owner 选集及独立负向。比较完整前后 node 身份／结果与 artifact
bytes，不只比 passed 数。只有实际闭合才同步勾选英文与中文配套；这些是既有范围的执行
标准，不新增架构审批门。

## 历史第四片验证与开放基线债务

以下是 **第四片源码已记录的本地执行**，不是本次文档提交的新 CI，也不是全 K4 完成证据。
此前专用 build/environment 已在留存证据后清理；未来 native 执行重建必要实物，命令见
[现行测试指南](../../guides/engineering/testing_and_ci.md)。

| 已记录表面 | 实际结果／限制 |
| --- | --- |
| Windows/MSVC、WSL/GCC 独立 source probes＋强制 builtin-only Node | 两个平台各 418 个 composition tests 通过，该显式选集无 skip。 |
| 独立 binary64 oracle | 24,293 distinct bits：12,763 exact bytes、11,525 finite unsafe-integral 排除、5 nonfinite 排除，0 mismatch；有限证据不是全 binary64 证明。 |
| 五种 Authority＋actual default/reference schema | 69 passed；schema shape 仍弱于 owner 语义／digest 验证。 |
| native Authority 与 standalone Kernel | Windows/GCC Authority 各 25 cases／713 assertions；GCC core 50 cases、JSON/identity 18 cases；native 仍是整数子域。 |
| 真实产物与 profile | 57 份 retained/generated byte facts 一致；原档 public Authority／Experiment 编码各 1,526 输入，观测差分 0。 |
| 扩大 owner 选集 | before 2,340 nodes：2,291 pass／25 skip／14 fail／10 error；after 2,531 nodes：2,481 pass／26 skip／14 fail／10 error。原 2,340 node 身份／结果全保，无新增 failure。 |
| 扩大选集的缺件 | 6 个 coverage failure 与 10 个 missing native fault-probe error 在补齐真实前置条件后另跑：before16 passed／after16 passed。原完整 XML 仍红，不重写成全套新计数。 |
| 剩余基线失败 | 同样 8 个旧 node：2 个 air launch acceptance、1 个 approach/phase expectation、5 个旧 `air_adapter.ef_py` mock 假设。与迁移完成分开跟踪，无生产 workaround 或削弱测试。 |
| build/governance | 153 passed，7 个明确 opt-in pinned-fmt-source qualification skip；include gate19 passed、dependency findings空。 |
| 包装 | 实际 facade-only Windows wheel 构建安装，仓库外隔离合同与 native-facade 消费通过；full-sdist 义务仍开放。 |

原 native UTF-8-order helper testcase 按已批准的 UTF-16 integer-profile 预期明确替换，
不宣称原 native expectation 全未变。lexical BOM/fraction/exponent/negative-zero 保持
first-error 优先；结构 preflight 后 detail 可变化，owner 错误类别保持。

机器路径、raw logs、恢复脚本与本地 archive 不进入产品源码；提交执行证据时沿用既有
issue/PR 审阅流程保留来源，与本现行 TODO 分离。
