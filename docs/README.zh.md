# Echelon Forge 文档索引

语言：[English](README.md) | 简体中文（`docs/README.zh.md`）

历史评审包、阶段性工作日志与旧版治理台账统一由 Git 历史归档。`docs/` 仅保留**现行核心架构文档、有效技术标准/ADR、操作手册，以及被活跃测试/场景直接引用的固定数据工件**。

## 核心现行文档（2026-12）

1. **[架构总览](architecture/overview.md)** — C++/Python 运行时拓扑、CMake 目标边界、保留的硬性工程门禁与纯状态序列化编解码器说明。
2. **[多域成熟度与路线图](domains/status_and_roadmap.md)** — 空战/飞行执行、海军/CSG、陆战/地面、联合任务、可视化与 GPU 的真实成熟度矩阵与后续研发方向。
3. **[测试与 CI 指南](engineering/testing_and_ci.md)** — 5 条 CI 通道（`fast`、`qualification`、`release`、`nightly`、`research`）、CTest 标签、冒烟/契约套件及 Linux/Windows 本地验证命令。
4. **[技术标准与 ADR 索引](architecture/standards/README.md)** — 按主题归类的现行技术契约与 ADR（`#229`、`#236`、`#237`、`#238`、`#239`、`#251`）。

## 目录导航

| 目录 | 主要内容 |
| --- | --- |
| [architecture/](architecture/README.zh.md) | [架构总览](architecture/overview.md)、[技术标准与 ADR](architecture/standards/README.md)、[信息状态真值泄漏清单](architecture/reference/information_state_truth_leak_inventory.zh.md) |
| [domains/](domains/README.zh.md) | [多域成熟度与路线图](domains/status_and_roadmap.md)、[空中域](domains/air/README.zh.md)、[海军域](domains/naval/README.zh.md)、[地面域](domains/ground/README.zh.md)、[联合域](domains/joint/README.zh.md) |
| [operations/](operations/README.zh.md) | [场景配置指南](operations/howto/scenario_configuration_guide.zh.md)、[可视化指南](operations/howto/visualization_guide.zh.md)、[引擎能力说明](operations/reference/engine_capabilities.zh.md)、[物理引擎清单](operations/reference/physics_engine_inventory.zh.md)、[代码层地图](operations/reference/src_layer_map.zh.md) |
| [engineering/](engineering/README.zh.md) | [测试与 CI 指南](engineering/testing_and_ci.md)、[原生环境变量登记](engineering/reference/native_environment_registry.zh.md)、[发布政策](specifications/engineering/release_and_dependency_policy.zh.md)、[工作区策略](specifications/engineering/worktree_and_path_policy.zh.md) |
| [learning/](learning/README.zh.md) | [策略执行架构基线](learning/standards/policy_execution_architecture.zh.md) |
| [systems/](systems/README.zh.md) | [梯度真实性原则](systems/standards/gradient_realism_principles.zh.md)、[环境系统](systems/environment/README.zh.md) |
| [research/](research/README.zh.md) | [书籍与参考来源](research/sources/README.zh.md)、[公开数据准入标准](research/standards/public_data_source_admission.zh.md) |

## 权威顺序

当前代码、场景配置与通过的测试永远优先于文字说明。2026-12 清理的历史过程文档可通过 `git log` / `git show <commit>:<path>` 随时找回。
