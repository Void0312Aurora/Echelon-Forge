# 使用链接检出

[English](linked_worktrees.md) | 简体中文

如果需要在不切换主检出的情况下独立处理一个分支，可以使用链接检出。目录位置要求见 [Worktree 与路径策略](../../specifications/engineering/worktree_and_path_policy.zh.md)。

## 创建与检查

在主检出根目录的普通 shell 中，选用一个新分支名：

```text
git worktree add -b docs-edit .worktrees/docs-edit
git worktree list
git -C .worktrees/docs-edit status --short
```

检出已有分支时，省略 `-b`：`git worktree add .worktrees/docs-edit docs-edit`。若该分支已在其他 worktree 中检出，Git 可能拒绝；用 `git worktree list` 找到现有检出，不要强制创建副本。

## 检查位置和路径长度

使用 `git worktree list` 查看各个链接检出是否位于规范规定的位置。安装 Python 后，可从主检出运行下列命令，列出超过 200 字符的已跟踪仓库相对路径。它只读取 Git 的跟踪路径，不会修改检出。

```text
python -c "import os, subprocess; paths = subprocess.check_output(['git', 'ls-files', '-z']).split(bytes(1)); print(chr(10).join(f'{len(p)} {p}' for p in map(os.fsdecode, paths) if len(p) > 200))"
```

这项检查用于人工核对，不是自动门禁。请将结果与补丁比较；未修改的超长路径可能早于此预算。

## 排障与移除

- 在 Windows 上遇到已有文件无法打开时，检查绝对路径长度，并从路径较短的检出重试。Git 设置不会改变其他程序的路径限制。
- 若 Git 提示属主可疑，先检查链接检出目录的属主。Windows 下将实际路径代入 `(Get-Acl -LiteralPath '.worktrees/docs-edit').Owner`。按工作站批准的流程修复后，在普通 shell 中复核；不要全局信任所有检出。
- 移除前先检查工作区，保留仍需使用的修改。然后从主检出运行 `git worktree remove .worktrees/docs-edit`。若目录早已在 Git 外删除，先用 `git worktree prune --dry-run` 检查过时登记，再清理。
