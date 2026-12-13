# 创建与修复链接 Worktree

语言：[英文规范页](worktree_setup_and_repair.md)；本页为中文配套。

要求见[worktree 与路径策略](../../specifications/engineering/worktree_and_path_policy.zh.md)。
下列 PowerShell 示例须替换为实际仓库、分支、构建目录及工作账户。

## 创建与选择

在普通 shell 中，从主仓库执行：

```powershell
git worktree add .worktrees/feature -b feature origin/main
git worktree list
git -C .worktrees/feature status --short

# 在链接检出中选择源树外构建和预期解释器。
$env:CMO_BUILD_DIR = 'D:\builds\feature'
$env:CMO_PYTHON = 'D:\project\.venv\Scripts\python.exe'
```

按[测试指南](testing_and_ci.md)配置对应源码/构建组合；设置环境变量不等于构建或验证源码身份。

## 改权限前先诊断路径

1. 用路径感知读取器确认精确文件存在并测量绝对路径。达到 260 字符时，旧 Win32 读取器
   是排查对象。
2. 从更浅检出重试同一版本；若成功，问题缩小到路径/工具行为，而非必然缺少源码。
3. 对比已知支持长路径的读取器，例如 CPython：
   `python -c "import sys; open(sys.argv[1], 'rb').read()" <path>`。
4. 长度解释不了故障时再查权限、锁和宿主工具。`\\?\` 只对接受该语法的 API 有用，
   不是所有 CLI 的修复手段；Git/注册表设置也不覆盖所有读取器。

只读检查相对路径长度：

```powershell
git ls-files | Sort-Object Length -Descending | Select-Object -First 10 |
  ForEach-Object { '{0} {1}' -f $_.Length, $_ }
```

## 修复已证实的属主错误

先在普通 shell 检查。将 `$tree` 设为**核实过的绝对路径**，使用 Git 查管理目录：

```powershell
$tree = 'D:\project\.worktrees\feature'
$admin = (git -C $tree rev-parse --absolute-git-dir).Trim()
(Get-Acl -LiteralPath $tree).Owner
(Get-Acl -LiteralPath "$tree\.git").Owner
(Get-Acl -LiteralPath $admin).Owner
```

若 Git 属主检查阻断读取，检查主检出 `.git/worktrees/` 下对应条目，核实其 `gitdir`
指针后再用作 `$admin`，避免猜条目名或重设无关树。

仅在确认错误后，使用提权 shell 将有问题路径的属主恢复为实际工作账户；勿盲目执行两行：

```powershell
icacls $tree /setowner 'DOMAIN\user' /T /C
icacls $admin /setowner 'DOMAIN\user' /T /C
```

当目标为当前账户时，也可用 `takeown /F <verified-path> /R /D Y`；勿加 `/A`，它选择
Administrators 组。之后从普通 shell 再查属主并执行 `git -C $tree status --short`。
提权 shell 成功不等于完成验证。全局 `safe.directory` 例外只抑制 Git 检查，不修复磁盘属主。

## 退休 Worktree

核实解析后的路径、分支祖先/独有提交、clean 状态，以及已无进程或会话使用。
先保留必要成果，勿以 force 绕过脏树。然后从主检出执行：

```powershell
git worktree remove .worktrees/feature
git worktree prune
```
