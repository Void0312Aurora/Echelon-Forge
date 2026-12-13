# Set Up and Repair a Linked Worktree

Language: English canonical; [Chinese companion](worktree_setup_and_repair.zh.md).

Use the [worktree and path policy](../../specifications/engineering/worktree_and_path_policy.md)
for requirements. The commands below are examples for PowerShell; substitute the
actual repository, branch, build directory and working account.

## Create and select

Run in an ordinary shell from the main repository:

```powershell
git worktree add .worktrees/feature -b feature origin/main
git worktree list
git -C .worktrees/feature status --short

# In the linked checkout, select an external build and the intended interpreter.
$env:CMO_BUILD_DIR = 'D:\builds\feature'
$env:CMO_PYTHON = 'D:\project\.venv\Scripts\python.exe'
```

Use the [testing guide](testing_and_ci.md) to configure that source/build pair;
environment variables do not create a build or validate its source identity.

## Diagnose paths before changing permissions

1. Confirm that the exact file exists with a path-aware reader and measure its
   absolute path. At or past 260 characters, legacy Win32 readers are suspects.
2. Retry the same revision from a shallower checkout. Success there narrows the
   problem to path/tool behavior, not necessarily missing source.
3. Compare with a reader known to support long paths, for example CPython:
   `python -c "import sys; open(sys.argv[1], 'rb').read()" <path>`.
4. Inspect permissions, locks, and host tools when length does not explain the
   failure. `\\?\` only helps APIs accepting that syntax; it is not a universal CLI
   repair. Do not assume Git or registry long-path settings cover every reader.

Check repository-relative lengths without changing files:

```powershell
git ls-files | Sort-Object Length -Descending | Select-Object -First 10 |
  ForEach-Object { '{0} {1}' -f $_.Length, $_ }
```

## Repair a proven ownership mismatch

First inspect from an ordinary shell. Set `$tree` to the **verified absolute**
linked-worktree path and use Git to locate its administration directory:

```powershell
$tree = 'D:\project\.worktrees\feature'
$admin = (git -C $tree rev-parse --absolute-git-dir).Trim()
(Get-Acl -LiteralPath $tree).Owner
(Get-Acl -LiteralPath "$tree\.git").Owner
(Get-Acl -LiteralPath $admin).Owner
```

If Git's ownership check blocks that read, inspect the corresponding linked entry
under the main checkout's `.git/worktrees/` and verify its `gitdir` pointer before
using it as `$admin`. Do not guess the entry name or reset unrelated trees.

Only after establishing the mismatch, use an elevated shell to reset the owner of
the affected path to the actual working account. Do not run both lines blindly:

```powershell
icacls $tree /setowner 'DOMAIN\user' /T /C
icacls $admin /setowner 'DOMAIN\user' /T /C
```

When assigning ownership to the invoking account, `takeown /F <verified-path> /R /D Y`
is another option. Do not add `/A`, which selects the Administrators group.
Verify the owner and `git -C $tree status --short` again from an ordinary shell.
An elevated-shell success is not that verification. A global `safe.directory`
exception suppresses Git's check but does not repair filesystem ownership.

## Retire a worktree

Verify the resolved path, branch ancestry/unique commits, clean state, and that no
process or session still uses it. Preserve required work before removal; never use
force merely to bypass a dirty tree. Then, from the main checkout:

```powershell
git worktree remove .worktrees/feature
git worktree prune
```
