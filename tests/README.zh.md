# 测试 README

`tests/` 正在围绕一组小型可复用运行程序加上 JSON 契约进行整合。

## 目标

- 减少一次性 Python 回归脚本。
- 将场景/测试意图显式以数据表示，而不是在每个文件中重新编码引导逻辑。
- 便于从 CI 或本地 shell 批量运行相关回归测试。

## 当前结构

- `runtime/`
  - 按能力域与共享 surface 分组的运行时契约测试，位于 `air_combat/`、`bindings/`、`core/`、`engagement/`、`execution/`、`facade/`、`ground/`、`link/`、`mission/`、`multi_agent/`、`naval/` 和 `navigation/` 下。
- `architecture/`
  - 聚焦结构与行为不变量，通过语义子目录标出 owner：`build_system/`、
    `causal_runtime/`、`composition/`、`governance/`、`information_state/`、
    `mechanisms/`、`policy_execution/`、`runtime_contracts/`、`runtime_facade/`、
    `runtime_profiles/`、`structural_boundaries/` 和 `tasking_contracts/`。
  - 用 pytest 直接选择所属语义目录或具体文件；没有独立的架构测试登记 manifest。
  - 文件名应优先描述架构不变量。WP/A2 等历史工作包标签只在追溯必要时保留在
    测试名、注释或任务文档中；`RES`、`TP21`、`BECO` 这类残差/来源标签若属于
    被守护的领域契约，可以继续保留。
- `eval/`
  - 维护的 evaluation CLI 契约，覆盖 policy-loading、runtime-entry 和领域基线 probe。
- `training/`
  - 训练 bootstrap/CLI 契约、active-entry gate、诊断回调契约和确定性的
    fault-localization probe。
- `policy/`
  - 策略路由、执行策略 surface、辅助训练更新、事件时序标签、
    grouped-stopping loss、引导和控制配置回归测试。
- `world_batch/`
  - 批量内核和 vec-env 适配器测试。
- `scenario/`
  - 场景编译器、环境基底/投影契约、场景生成契约和空间查询测试。
- `leader/`
  - leader tasking profile、command-field projection、phase-control 和
    runtime-control 测试。
- `runners/`
  - 用于分组 JSON 契约套件的批量运行程序。
- `support/`
  - 多个 Python 测试使用的共享假对象和帮助装置。
- `contracts/`
  - 用于契约驱动回归的维护态 JSON 规范，按类别分组。
  - 仅为追溯保留的历史规范属于 `archive/contracts/`，不属于此维护根目录。
- `archive/`
  - 仅为追溯保留的历史测试资产。
  - 这些文件不属于活跃 pytest 或 JSON contract 覆盖；只有移回维护态测试 surface 并被选中执行后，才应重新视为活跃覆盖。
- `suites/`
  - `ci_lane_manifest.json` 镜像 CI workflow/job 与原生 CTest lane 元数据；
    它不负责选择或登记全部 pytest 测试。
  - CI lane 与本地命令见 [测试与 CI 指南](../docs/engineering/testing_and_ci.md)。
- `diagnostics/`
  - 仅用于临时探索性诊断。
  - 由 diagnostics 稳定下来的回归应进入拥有该能力的测试域，例如
    `runtime/`、`training/`、`world_batch/`、`scenario/`、`leader/`、
    `bindings/`、`link/` 或 `contracts/`。
- `gpu/`
  - GPU 运行时绑定和 CUDA 集成回归测试。与 `src/gpu/` 和 Python GPU bindings 对齐。
  - GPU 测试默认通过 `EF_ENABLE_CUDA_EXPERIMENTS` 门控；CUDA 不可用时应优雅跳过。
- `scenarios/`
  - 当内联 JSON 不实用时可复用的场景装置，例如导入的预制依赖项。

独立的 Python 测试现在应是例外，而非默认。

手动的一次性探针不应位于 `tests/` 的顶层。
如果文件主要用于人工检查而非自动回归，请优先使用 `tools/diagnostics/` 存放维护的诊断脚本；仅用于参考的遗留/手动探针应直接删除（git 历史即归档）。

当需要独立测试时，优先考虑：

- 每个运行时或适配器边界一个专注的文件
- `tests/` 下小型内部支持模块用于共享假对象/构建器
- 直接包导入而非单文件兼容性垫片

## 实现入口点

- 契约执行逻辑现在位于 [python/testing/contracts/](../python/testing/contracts)。
- 测试使用的场景侧引导逻辑现在位于 `python/scenario/compiler/` 和 `python/scenario/runtime/` 中。
- raw batch 场景 setup diagnostics wrapper 已移除；测试应直接导入 `python/scenario/runtime/` 的 maintained setup helper。

## 契约类型

- `loader_command_chain`
  - 验证 `TaskOrder -> LeaderIntent -> PilotReport -> MissionCommand` 初始化和内核同步。
- `route_generator`
  - 验证生成的航点路线、几何形状、可达性预算、模式循环和世界偏航行为。
- `unit_regression`
  - 验证纯 Python 控制器/配置/加载器/包装器交接逻辑，无需完整场景步进。
  - 还包含参数化的领导者任务泛化检查，这些检查变异 C2 任务输入并验证发出的任务命令行为。

契约执行存在于 [python/testing/contracts/](../python/testing/contracts)。

## 契约批量失败策略

`tests/runners/test_contract_batches.py` 当前通过已签入路径的 glob 解析批量分组。如果被选中的 glob 为空，或任一被选中的契约失败，批量运行都会以非零退出。也就是说，当前 batch runner 对被选中文件执行的是操作层面的 hard-fail。

这种执行行为不同于契约本身希望表达的语义层级。`gating`、`frozen`、`supplemental`、`diagnostic` 和 `archive` 等层级仍需要 metadata 或 manifest 承接，runner 才能按不同 failure policy 执行。在该层落地前，路径位置和 README 文本只是文档说明；它们不会软化已选 batch 的失败。

对于 `unit/kernel` 契约，当前应明确区分稳定 gate 检查与 diagnostic/supplemental realism scan。`sim_kernel` batch 目前会 glob 全部 `tests/contracts/unit/kernel/*.json`，因此被选中的诊断扫描在操作上仍会 hard-fail。不要把这解读为已校准的验收决策；只有在 metadata/manifest 中明确 ownership 和 failure policy 后，扫描才应提升为 gate。

## 如何运行

直接运行一个契约：

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/runners/run_scenario_contract.py \
  --spec tests/contracts/chain/loader_command_chain_takeoff_to_landing.json
```

一次调用运行多个契约：

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/runners/run_scenario_contract.py --spec \
  tests/contracts/route_generator/route_generator_v1.json \
  tests/contracts/route_generator/route_generator_waypoint_modes.json
```

运行维护的契约 smoke 套件：

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/runners/run_scenario_contract.py --suite tests/smoke/ci_contract_suite.json
```

运行批量运行程序：

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/runners/run_contract_batches.py --group chain --group route_generator

cmo_python tools/runners/run_contract_batches.py --group unit --group same_process

cmo_python tools/runners/run_contract_batches.py --group sim_kernel

cmo_python tools/runners/run_contract_batches.py --default-group sim_kernel
```

`sim_kernel` 默认分组只是 `tests/contracts/unit/kernel/*.json` 的便利包装；它还不是能够区分 gate、supplemental 和 diagnostic 契约的语义 manifest。

运行维护的仓库 smoke 套件：

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/runners/run_pytest_suite.py --suite tests/smoke/ci_smoke_suite.json
```

Pytest suite manifest 可以列目录、文件，或
`tests/architecture/runtime_facade/test_runtime_facade_contract_boundaries.py::test_runtime_contract_headers_do_not_include_engine_headers`
这类 pytest node ID。当一个宽 guard 文件里只有少量 smoke-safe 子集应进入 CI gate 时，优先使用 node ID。
CI smoke 应优先列显式文件或 node ID，而不是目录条目，避免新增测试被意外提升进 CI。

如果某个 smoke 路径在重构中被移动，更新 `tests/smoke/ci_smoke_suite.json`。
CI smoke 与顶层 smoke 命令应引用这条 suite runner，而不是重复书写其中的单个
测试文件路径。局部本地检查直接选择 pytest 路径，不另建登记表。

Coverage 直接选择 pytest 路径，与 smoke 成员资格相互独立；既有 `--suite`
模式继续保留。留存报告须含实际执行的源码行，而非仅有工具输出。
[覆盖率证据指南](../docs/engineering/testing_and_ci.md#4-retained-coverage-evidence)
列出定时选择范围、插桩要求、空执行失败判定与本地诊断选项。

## 测试系统审计

在大范围测试清理或提升覆盖前，用审计报告辅助分诊：

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/runners/audit_test_system.py --format markdown --limit 30
```

审计会排除 `archive`/`Archive` 路径，报告活跃 pytest 文件、JSON 契约、smoke
成员、mixin 隐藏测试、源码扫描检查与过大或字面量密集的测试。报告是分诊输入：

- `oversized_file`、`oversized_test_item`、`assert_heavy` 与 `literal_heavy`
  提示应审查快照式断言，优先用小型不变量或数据契约表达。
- `source_scan_guard` 标识结构检查；从所属架构目录运行，只有明确选中的小型
  node-ID 子集才进入 smoke。
- `hidden_mixin_tests` 与 `mixin_wrapper_file` 只有在 wrapper 让收集更清晰时
  才有保留价值；否则优先语义化 `test_*.py` 与局部 helper。
  `tests/runtime/air_combat/weapon_guidance_realism/` 是已记录的例外，在包级
  runtime expectations 对齐前继续作为局部本地选择。
- `not_smoke_gated` 本身不是缺陷；只有实际 workflow 或 smoke 选择执行的文件
  才构成相应 CI gate 证据，本地 owner 归属不等于 CI 覆盖。

## Tests、Checks 与 Audits

- **Tests（测试）**：断言运行时、适配器或契约行为，位于所属能力目录，按需要
  使用 pytest、原生 CTest 或 JSON 契约运行器。
- **Checks（检查）**：断言源码结构、依赖方向、生成 schema 新鲜度等工程不变量。
  架构检查位于 `tests/architecture/<owner 语义目录>/`，直接用 pytest 运行。
- **Audits（审计）**：汇总测试系统或 CI 元数据供评审。保留
  `tools/runners/audit_test_system.py` 用于分诊，以及
  `tools/runners/audit_ci_lanes.py` 用于 workflow/lane 一致性检查。

三类描述验证对象的用途，不是 pytest marker 分层或登记链。
根 pytest 发现范围保持 `testpaths = ["tests"]`。局部架构检查选择语义 owner：

```bash
source tools/maintenance/cmo_env.sh
cmo_python -m pytest tests/architecture/information_state -q
cmo_python -m pytest tests/architecture/runtime_facade -q
```

按所选测试使用 source-only 或 native setup。只有显式选择的文件或 node ID
进入 `tests/smoke/ci_smoke_suite.json`；runner 先检查基础文件存在，再将 node ID
交给 pytest。宽源码扫描、包生成、artifact/admission 检查属于局部本地工作，
除非 workflow 显式执行；整个架构目录不是默认 CI gate。

五条 CI lane 与完整本地验证流程见 [测试与 CI 指南](../docs/engineering/testing_and_ci.md)。

## 依赖说明

- `gymnasium` 在此工作区中是可选的。
- 活跃维护的 contract batch 应避免 raw `UniversalEnv` 构造；历史 raw-env 规范已在测试系统整合中退出工作树，可从 git 历史找回。
- 仅内核的契约（例如 `loader_command_chain`）和路线生成器检查无需 `gymnasium` 即可运行。

## 编写指南

当回归主要是以下情况时，优先使用 JSON 契约：

- 一个场景
- 一个重置/步进/检查流程
- 确定性的数值或结构断言
- 重复的 `repo_root/build/PYTHONPATH` 引导

仅在确实需要以下情况时，才优先使用独立 Python 测试：

- 自定义迭代控制流
- 大量猴子补丁
- 无法通过小型虚拟契约装置捕获的非平凡模拟
- 比契约能合理编码的更丰富的诊断信息

## 面向功能能力的测试文件规范

测试文件是能力/契约容器，不是子项目、工作包、阶段或一次性评审流程的收据。
只有当一个文件拥有稳定的功能 surface，或确实需要不同的执行模型时，才应新增
测试文件。

优先使用一个语义文件覆盖同一能力下的多个场景，并在文件内部通过测试函数、
参数化、fixture 和共享 helper 扩展覆盖面。不要因为某个任务、残差项、阶段、
候选包或归档工作包需要额外 checkpoint，就顺手创建一个新文件。

拟新增的独立文件至少应满足以下条件之一：

- 它守护一个无法自然并入现有文件的新能力边界。
- 它需要不同的 runner、环境层级、生成物生命周期或 fixture shape。
- 拆分后能避免既有文件变成 setup、失败语义互不相关的宽混合 guard。

否则，应把新场景加入既有能力文件。少于三到五个测试的小文件默认应视为合并
候选，除非它们有独立执行层级、昂贵 setup，或有意隔离的 failure policy。

当多个文件共享大部分 imports、工具入口、artifact root、retained manifest
逻辑、fail-closed 语义或 CI/local suite 层级时，应优先合并。如果能力文件
变得过大，也应按能力子面拆分，而不是按工程代号或任务编号拆分。

`A2`、`WP`、`RES`、`TP21`、`BEC-O`、`Stage B/C` 等历史标识只应在追溯
必要时放入测试名、参数 ID、注释、fixture 或任务文档。文件名应保持语义化，
优先使用
`test_<capability>_<contract|governance|admission|guardrails|validation|artifacts>.py`
这类形式。

进入 CI 应通过显式 workflow 选择或维护态 smoke manifest 完成。局部本地运行
直接选择 owner 目录、文件或 node ID。不要为了方便 promotion/exclusion 而
新建一个物理测试文件。

## 命名约定

- `tests/contracts/route_generator/*.json`
  - 路线生成和路线几何回归。
- `tests/contracts/chain/*.json`
  - 命令链和内核同步回归，测试维护的加载器/运行时连接。
- `tests/contracts/unit/**/*.json`
  - 纯逻辑、控制器、加载器和配置回归。
- `tests/contracts/unit/comm/*.json`
  - 命令链路、任务指令、领导者意图和领导者阶段管理器回归。
  - 包含通用核心基线契约以及兼容的空域特定通信/任务分配契约。
- `tests/contracts/unit/kernel/*.json`
  - 内核驱动的飞行回归，直接使用脚本化飞行员输入步进 `SimulationKernel`。
  - 还包含模拟护栏，用于可重复性、符号一致性、粗略物理合理性以及小型参数扫描真实性检查。
  - 在 metadata/manifest failure policy 明确前，将稳定护栏视为 gate 候选，将紧凑 realism scan 视为 supplemental 或 diagnostic。
- `tests/contracts/unit/env/*.json`
  - 环境辅助与 leader-training-env 契约，用于验证 env-side setup、randomization、scripted/frozen model guard、phase 与 curriculum 行为，而不放入完整 scenario env tree。
- `tests/contracts/unit/ground/*.json`
  - 早期 ground tasking/bootstrap 线的 ground profile、common-core、task-order 与 support-relationship 契约。
- `tests/contracts/unit/scenarios/*.json`
  - 场景模板和几何回归，验证静态 JSON 内容，无需步进环境。
- `tests/contracts/unit/training/*.json`
  - 训练/引导回归，例如安全动作偏置初始化。
- `tests/contracts/unit/wrappers/*.json`
  - 脚本化包装器模式选择、控制器交接和剩余容量回归。
- `tests/contracts/unit/world_model/*.json`
  - 回放缓冲区和世界模型数据集回归。

## 当前契约文件夹

- `tests/contracts/chain/`
  - 命令链和内核同步契约。
- `tests/contracts/route_generator/`
  - 路线生成几何和预算契约。
- `tests/contracts/unit/controllers/`
  - 脚本化控制器逻辑契约。
- `tests/contracts/unit/comm/`
  - 针对任务指令、领导者意图、飞行员报告和领导者阶段转换的 C2/任务分配/命令链路契约。
  - 通用核心基线现在与此处遗留的空域特定契约并存，同时该目录正在拆分为以通用优先的系列。
- `tests/contracts/unit/config/`
  - 配置解析契约。
- `tests/contracts/unit/env/`
  - 环境辅助与 leader-training-env 单元契约。
- `tests/contracts/unit/ground/`
  - 早期 ground 线的 ground-specific profile/tasking/common-core 契约。
- `tests/contracts/unit/kernel/`
  - 直接 `SimulationKernel` 飞行回归，用于起飞、地面滑跑和稳定飞行控制律。
  - 还包含核心模拟护栏，用于可重复性、符号一致性、粗略物理合理性检查以及紧凑的现实参数扫描。
  - 当前 batch 执行不区分 gate 与 diagnostic 语义；被 `sim_kernel` 选中的契约仍会 hard-fail，直到 metadata/manifest 层落地。
- `tests/contracts/unit/naval/`
  - 海军特定单元/运行时契约，验证舰船/领域语义，无需依赖单独的环境契约树。
- `tests/contracts/unit/scenarios/`
  - 静态场景/模板几何检查，验证任务 JSON 假设。
- `tests/contracts/unit/training/`
  - 训练时辅助契约，无需完整的场景步进。
  - 包括领导者任务参数泛化契约，这些契约变化 CAP 任务输入并检查任务代码的合理性。
- `tests/contracts/unit/wrappers/`
  - 由虚拟观察和加载器阶段驱动的包装器/控制器交接契约。
- `tests/contracts/unit/world_model/`
  - 用于离线或模仿学习支持代码的回放/数据集契约。
