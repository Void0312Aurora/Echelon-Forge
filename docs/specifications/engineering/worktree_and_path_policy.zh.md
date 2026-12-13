# Worktree 与路径策略

语言：[英文规范页](worktree_and_path_policy.md)；本页为中文配套。

Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/specifications/engineering/worktree_and_path_policy.md`
Owner: `engineering`

本策略规定检出位置和路径长度，不决定模块内容。具体操作见
[worktree 创建与修复指南](../../guides/engineering/worktree_setup_and_repair.zh.md)。

## 放置与属主

- 链接 worktree 放在 `<repo>/.worktrees/<name>`，明确的临时例外除外。名称约十二字符，
  与主检出同卷，使用 `git worktree list` 核对实际位置。
- 从普通、非提权 shell 创建。修复属主错误前先核实目录属主；提权 shell 可能让目录归
  `BUILTIN\Administrators` 而非日常工作账户所有。
- 一棵 worktree 服务一个分支和任务。临时报告、探针写到源树外或使用仓库忽略规则，
  不为获得 clean 状态而提交临时产物。
- 链接 worktree 的构建输出位于检出之外，通过 `CMO_BUILD_DIR` 显式选择。解释器和原生
  构建须对应被测源码身份；共享环境不代表旧原生模块就是当前版本。
- 删除已合入或废弃 worktree 前，核实精确路径、分支/提交、clean 状态、待保留成果及
  活跃消费者。通过 Git 清理管理记录，而非直接删除它管理的目录。

## 路径长度预算

**新增已跟踪仓库相对路径最多 200 字符。** 修改旧超限路径时，在遵守 owner 数据和
provenance 合同的前提下顺势缩短。避免祖先目录重复包名和日期，把区分信息放到叶名。

预算约束仓库可控的部分。旧 Win32 工具的可用绝对路径为 259 字符（不含结尾 null），
200 字符相对路径为检出前缀及分隔符留下 59 字符。应测量实际前缀，短 worktree 名称
本身不保证所有位置和工具都可用。

Git `core.longpaths` 与 Windows `LongPathsEnabled` 不代表编译器、压缩工具和其他读取器
都支持长路径。应验证故障工具的实际行为，而非把系统设置当作保证。

## 维护

通过日常编写与评审落实，使用 `git status`、`git worktree list`、路径测量，必要时使用
Windows `Get-Acl`。无需独立审计登记表、清理数量配额或路径基线元测试。
受支持的宿主/工具行为变化时复核操作指南。
