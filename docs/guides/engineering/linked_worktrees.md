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

## Troubleshoot or remove

- If a tool reports that an existing file cannot be opened on Windows, check the absolute path length and retry from a shorter checkout. A Git setting does not change another program's limit.
- If Git reports dubious ownership, check who owns the linked checkout before changing configuration. Correct ownership using the workstation's approved process and verify from a normal shell; do not broadly trust every checkout.
- Before removing a linked checkout, inspect its status and preserve any work you want to keep. Run `git worktree remove .worktrees/docs-edit` from the main checkout. If the directory was already removed outside Git, use `git worktree prune --dry-run` before pruning stale registrations.
