# Work with linked checkouts

English | [简体中文](linked_worktrees.zh.md)

Use a linked checkout when you need an isolated branch without moving your main checkout. The [worktree and path standard](../../specifications/engineering/worktree_and_path_policy.md) defines where linked checkouts belong.

## Create and inspect

From the root of the main checkout, in a normal shell, choose a new branch name:

```text
git worktree add -b docs-edit .worktrees/docs-edit
git worktree list
git -C .worktrees/docs-edit status --short
```

For an existing branch, omit `-b`: `git worktree add .worktrees/docs-edit docs-edit`. Git may refuse if the branch is already checked out. Use `git worktree list` to locate that checkout rather than forcing a duplicate.

## Inspect placement and path length

Use `git worktree list` to compare linked checkout locations with the standard. With Python available, run the following from the main checkout to print tracked repository-relative paths over 200 characters. It reads Git's tracked paths and does not modify the checkout.

```text
python -c "import os, subprocess; paths = subprocess.check_output(['git', 'ls-files', '-z']).split(bytes(1)); print(chr(10).join(f'{len(p)} {p}' for p in map(os.fsdecode, paths) if len(p) > 200))"
```

This is a manual inspection, not a gate. Compare any results with your patch; unchanged paths may predate the budget.

## Troubleshoot or remove

- If a tool reports that an existing file cannot be opened on Windows, check the absolute path length and retry from a shorter checkout. A Git setting does not change another program's limit.
- If Git reports dubious ownership, check who owns the linked checkout before changing configuration. On Windows, use `(Get-Acl -LiteralPath '.worktrees/docs-edit').Owner` with the actual checkout path. Correct ownership using the workstation's approved process and verify from a normal shell; do not broadly trust every checkout.
- Before removing a linked checkout, inspect its status and preserve any work you want to keep. Run `git worktree remove .worktrees/docs-edit` from the main checkout. If the directory was already removed outside Git, use `git worktree prune --dry-run` before pruning stale registrations.
