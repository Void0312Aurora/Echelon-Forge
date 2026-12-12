# Workspace Engineering

Language:
- English canonical: `README.md`
- Chinese companion: [README.zh.md](README.zh.md)

Document kind: `reference`
Lifecycle: `maintained`
Canonical: `docs/engineering/workspace/README.md`
Owner: `engineering`
Last verified: `2026-08-13`

This owner covers the shape of a checkout rather than its contents: where linked
worktrees live, which account owns their files, and how long a path may get
before host tooling stops being able to open it. Build configuration, CI lanes,
and test organization belong to other engineering owners.

## Current Authority

- [Worktree and Path Policy](worktree_and_path_policy.md): worktree placement
  and lifecycle, the elevated-shell ownership trap, the 200-character
  repository-relative path budget, and the repair runbooks for both.

## Enforcement

This policy is applied through ordinary developer workflow and review (`git worktree list`, `git status`, `Get-Acl` on Windows, and keeping new tracked repository-relative paths within the 200-character budget). The earlier standalone worktree-audit script (`tools/maintenance/audit_worktrees.py`) and path-length meta-tests were retired in the `#477` / `#494` cleanup and remain in Git history only.

## Routing Boundary

- This owner defines where a checkout may sit and how long its paths may be.
- Content owners still decide what files exist; the path budget only constrains
  how deeply they may be nested.
- Host-level configuration (registry long-path support, account ownership) is
  documented here as diagnosis material, not owned here.

## Reverification Triggers

Update this index when the worktree layout policy changes, when the path-length
budget or its baseline is regenerated, or when an enforcement surface listed
above moves or is retired.
