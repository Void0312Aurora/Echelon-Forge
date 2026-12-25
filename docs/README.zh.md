# Echelon Forge 文档索引

语言：[English](README.md) | 简体中文（`docs/README.zh.md`）

现行文档用于理解软件、已接受契约和维护中的开发任务。退休的通用报告与工作日志由 Git
历史归档；专业技术记录和必要证据按实际 owner 与消费者需要保留。

## 核心现行文档（2026-12）

1. **[架构总览](architecture/overview.md)** — C++/Python 运行时拓扑、CMake 目标边界、现行工程不变量、层级 owner 及[可用性与支持边界](architecture/overview.md#5-availability-and-support-boundaries)。
2. **[多域成熟度与路线图](domains/status_and_roadmap.md)** — 空战/飞行执行、海军/CSG、陆战/地面、联合任务、可视化与 GPU 的真实成熟度矩阵与后续研发方向。
3. **[测试与 CI 指南](guides/engineering/testing_and_ci.md)** — 依赖安装、完整 Windows Qualification、局部检查与覆盖率边界。
4. **[代码导航](reference/architecture/code_navigation.zh.md)** — 从开发问题定位实现 owner 和已有验证。
5. **[源码评估](../README.zh.md#快速构建与测试)** — 不依赖可选训练栈的有界首次运行入口；[变更说明（英文）](../CHANGELOG.md)与[发布准备](guides/engineering/release_preparation.zh.md)区分候选验证和实际发行。
6. **[贡献规范](../CONTRIBUTING.md)** — 现有先提交 Issue 再开展贡献的模式，请按情况使用[公共反馈入口](../README.zh.md)或[安全策略](../SECURITY.md)。

## 项目发展方向及 RFC

以下链接提供项目级的跨领域架构与工程工作入口；上述领域能力矩阵仍归相应领域 owner 维护。
这些方向可以并行推进，并不是发布里程碑、交付时间或实现证据。具体范围、最新处置状态和验收证据以各 Issue 为准，本索引不另行维护 Issue 状态清单。

- **世界与运行时架构：** [World and Dynamics（#545）](https://github.com/Void0312Aurora/Echelon-Forge/issues/545)、[Agency, Command, Communication and Information（#549）](https://github.com/Void0312Aurora/Echelon-Forge/issues/549)、[Asset Architecture（#564）](https://github.com/Void0312Aurora/Echelon-Forge/issues/564)。
- **组合基础层与开发者访问：** [Kernel 组合（#558）](https://github.com/Void0312Aurora/Echelon-Forge/issues/558)、[Kernel 使用示例（#611）](https://github.com/Void0312Aurora/Echelon-Forge/issues/611)、[通用 Consumer SDK（#636）](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)。SDK 设计不等同于当前文档中的同构建接口。
- **工程保障：** [CI 变更影响调度（#606）](https://github.com/Void0312Aurora/Echelon-Forge/issues/606)、[外部组件引入（#631）](https://github.com/Void0312Aurora/Echelon-Forge/issues/631)、[社区准备（#647）](https://github.com/Void0312Aurora/Echelon-Forge/issues/647)。这些工程工作不缩减原有架构目标。

## 按类型组织的通用工程文档

| 类型 | 维护文档 |
| --- | --- |
| Architecture | [系统拓扑与现行门禁](architecture/overview.md) |
| Specifications | [发布与依赖](specifications/engineering/release_and_dependency_policy.zh.md)（[English](specifications/engineering/release_and_dependency_policy.md)）、[worktree 与路径策略](specifications/engineering/worktree_and_path_policy.zh.md)（[English](specifications/engineering/worktree_and_path_policy.md)）、[binding 注册顺序](specifications/python/binding_registration_order.zh.md)（[English](specifications/python/binding_registration_order.md)；proposed） |
| Decisions | [Policy 观测/动作接纳（#238）](decisions/policy_observation_action_contract_adr.zh.md)（[English](decisions/policy_observation_action_contract_adr.md)；accepted） |
| Reference | [按开发任务定位代码](reference/architecture/code_navigation.zh.md)（[English](reference/architecture/code_navigation.md)）、[组合实现参考](reference/architecture/composition_migration.zh.md)（[English](reference/architecture/composition_migration.md)） |
| Guides | [测试与 CI](guides/engineering/testing_and_ci.md)、[发布准备](guides/engineering/release_preparation.zh.md)（[English](guides/engineering/release_preparation.md)）、[worktree 创建与修复](guides/engineering/worktree_setup_and_repair.zh.md)（[English](guides/engineering/worktree_setup_and_repair.md)） |

第一层是类型，第二层是主题。仅为独立读者任务新增 tutorial/explanation；不创建空分类、
重复规范或旧路径转发页。目录位置不代表批准 proposed 契约。源码树 README 保留简短职责
和实现入口，不复制通用规范。

## 专业材料与保留路径

以下是仿真、领域、训练、展示或研究 owner 的材料，不是平行的通用工程分类。
专业语义、数据和必要 provenance 不属于通用目录清理范围。

| Owner 区域 | 内容与保留原因 |
| --- | --- |
| [architecture/](architecture/README.zh.md) | [专业契约与提案](architecture/standards/README.md)、信息状态清单及受限原生参考证据；保留专业裁定和冻结身份。 |
| [domains/](domains/README.zh.md) | [多域成熟度与路线图](domains/status_and_roadmap.md)、[空中域](domains/air/README.zh.md)、[海军域](domains/naval/README.zh.md)、[地面域](domains/ground/README.zh.md)、[联合域](domains/joint/README.zh.md) |
| [operations/](operations/README.zh.md) | [场景配置](operations/howto/scenario_configuration_guide.zh.md)映射专业 tasking/mission 字段；[spectator 操作](operations/howto/visualization_guide.zh.md)包含 setup、native/replay 到 source capability 解读的完整任务。[引擎能力](operations/reference/engine_capabilities.zh.md)和[物理清单](operations/reference/physics_engine_inventory.zh.md)描述有界仿真行为。 |
| 固定物理契约 | [原生环境变量登记](engineering/reference/native_environment_registry.zh.md)（[English](engineering/reference/native_environment_registry.md)）拥有被禁用的物理覆写与 replay 边界，不是通用环境变量清单。 |
| [learning/](learning/README.zh.md) | [策略执行架构基线](learning/standards/policy_execution_architecture.zh.md) |
| [systems/](systems/README.zh.md) | [梯度真实性原则](systems/standards/gradient_realism_principles.zh.md)、[环境系统](systems/environment/README.zh.md) |
| [research/](research/README.zh.md) | [书籍与参考来源](research/sources/README.zh.md)、[公开数据准入标准](research/standards/public_data_source_admission.zh.md) |

OOB provenance、EW fixture、固定物理参数及 RFC458 manifest/读取记录保留原路径和 owner。
带日期不构成删除理由：先检查场景、测试、工具及人工 readback 消费者。
拆分或移动专业结论和必要证据须单独 owner 决策；本次重组不将保留的 proposed 提案升级 accepted。

## 权威顺序

区分三类权威来源，而非将代码与所有文档视为单一层级：

- **描述性权威**：当前源码、场景配置与实际执行证据用于判定软件**现在实际做什么**。
- **规范性权威**：已采纳的架构决策（ADR）、批准的技术标准与维护中的契约用于判定实现**应当满足什么要求**。
- **历史证据**：带日期的任务报告、验收记录与过往 CI 结果仅描述特定提交或运行，不代表当前状态。

当描述性来源与规范性来源冲突时，应核实冲突源于实现漂移、过时文档还是已批准的设计变更，并通过维护者评审收口：不得静默改写规范去迁就实现漂移，不得仅因文档尚存就将废弃说明当成现行事实，也不得以测试通过单方面替代完整架构一致性核验。2026-12 清理的历史过程文档可通过 `git log` / `git show <commit>:<path>` 随时找回。
