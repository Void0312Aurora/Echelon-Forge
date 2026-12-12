# Echelon Forge 文档索引

语言：[English](README.md) | 简体中文（`docs/README.zh.md`）

从本索引查找现行资料。带日期的记录保存在 Git 历史、原 Issue 或 PR 中。必需证据、固定数据工件与机器消费文件继续保留在受支持的位置。

## 从这里开始

1. **[架构总览](architecture/overview.md)** — C++/Python 运行时拓扑、CMake 目标边界、保留的硬性工程门禁与纯状态序列化编解码器说明。
2. **[多域成熟度与路线图](domains/status_and_roadmap.md)** — 空战/飞行执行、海军/CSG、陆战/地面、联合任务、可视化与 GPU 的真实成熟度矩阵与后续研发方向。
3. **[修改现行文档](guides/engineering/documentation_changes.zh.md)**和**[使用链接检出](guides/engineering/linked_worktrees.zh.md)**，或**[检查改动过的源文件](guides/engineering/check_changed_source.zh.md)**。
4. **[技术标准与 ADR 索引](architecture/standards/README.md)** — 按主题归类的现行技术契约与 ADR（`#229`、`#236`、`#237`、`#238`、`#239`、`#251`）。

## 通用工程文档的归属

每份文档只设一个主要用途与规范位置。将仍维护的语言配套版本放在一起，不要为已退役的路径新增转发页。

| 用途 | 规范位置 | 现有示例 |
| --- | --- | --- |
| 系统结构、职责与边界 | `architecture/` | [架构总览](architecture/overview.md) |
| 规范性标准与契约 | `specifications/` | [发布与依赖政策](specifications/engineering/release_and_dependency_policy.zh.md)、[Worktree 与路径策略](specifications/engineering/worktree_and_path_policy.zh.md) |
| 已接受的决策与理由 | `decisions/` | |
| 供查阅的描述性资料 | `reference/` | |
| 完成任务的操作步骤 | `guides/` | [文档变更](guides/engineering/documentation_changes.zh.md)、[使用链接检出](guides/engineering/linked_worktrees.zh.md) |
| 循序渐进的学习材料 | `tutorials/` | |
| 概念与背景 | `explanations/` | |

仅在需要时添加主题子目录，不创建空类别。`CONTRIBUTING.md` 等仓库根目录的惯用入口不移动。

## 保留原路径的专题导航

专业资料及机器消费记录保留原路径。下表只用于查找这些资料，不是新增通用文档的放置规则。

| 目录 | 主要内容 |
| --- | --- |
| [architecture/](architecture/README.zh.md) | [架构总览](architecture/overview.md)、[技术标准与 ADR](architecture/standards/README.md)、[信息状态真值泄漏清单](architecture/reference/information_state_truth_leak_inventory.zh.md) |
| [domains/](domains/README.zh.md) | [多域成熟度与路线图](domains/status_and_roadmap.md)、[空中域](domains/air/README.zh.md)、[海军域](domains/naval/README.zh.md)、[地面域](domains/ground/README.zh.md)、[联合域](domains/joint/README.zh.md) |
| [operations/](operations/README.zh.md) | [场景配置指南](operations/howto/scenario_configuration_guide.zh.md)、[可视化指南](operations/howto/visualization_guide.zh.md)、[引擎能力说明](operations/reference/engine_capabilities.zh.md)、[物理引擎清单](operations/reference/physics_engine_inventory.zh.md)、[代码层地图](operations/reference/src_layer_map.zh.md) |
| 保留原路径的工程资料 | [混合用途的测试与 CI 指南](engineering/testing_and_ci.md)、[原生环境变量登记](engineering/reference/native_environment_registry.zh.md) |
| [learning/](learning/README.zh.md) | [策略执行架构基线](learning/standards/policy_execution_architecture.zh.md) |
| [systems/](systems/README.zh.md) | [梯度真实性原则](systems/standards/gradient_realism_principles.zh.md)、[环境系统](systems/environment/README.zh.md) |
| [research/](research/README.zh.md) | [书籍与参考来源](research/sources/README.zh.md)、[公开数据准入标准](research/standards/public_data_source_admission.zh.md) |

## 按来源类型解决冲突

- **描述性来源**：现行代码、配置和直接观察到的结果说明软件实际怎么做。
- **规范性来源**：已接受的决策、现行标准和受支持的契约规定软件应该怎么做。
- **历史来源**：带日期的任务报告、验收记录和 CI 结果只说明所记录的版本，不代表当前状态。

当实现与现行要求不一致时，先核实是代码漂移、文档过时，还是已批准的变更取代了原要求。未能解决的差异交由现有责任方和维护者评审。不要仅为了迁就实现漂移而改写规范，也不要因为 Git 中仍有旧说明就把它当成现行规则。检查通过不能取代已采纳的要求。

可用 `git log -- <旧路径>` 查找退役文档的历史版本，再用 `git show <提交>:<旧路径>` 查看指定版本。历史记录说明当时写了什么，不是新增指南的归属。
