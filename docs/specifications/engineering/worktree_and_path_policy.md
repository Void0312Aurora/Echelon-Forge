# Worktree and path policy

English (canonical) | [简体中文](worktree_and_path_policy.zh.md)

This standard governs the placement, ownership, lifetime, and tracked path length of linked checkouts. See [Work with linked checkouts](../../guides/engineering/linked_worktrees.md) for the procedure.

## Placement and ownership

- Keep linked checkouts at `<repo>/.worktrees/<name>`, on the same volume as the main checkout. A temporary exception to placement needs a specific reason; document it before handoff. Give each worktree one branch and one purpose.
- Use a short, descriptive directory name; roughly twelve characters fits the intended checkout depth. Create the worktree from a normal, non-elevated shell so the regular development account owns it.
- Keep scratch state and generated output outside the source checkout or in already ignored locations. If an outside-checkout build directory is needed, use the established `CMO_BUILD_DIR` setting rather than treating the worktree as a build root.
- Remove the worktree once its branch is merged or abandoned, after reviewing and preserving any local work. Do not bypass Git's ownership check as a substitute for correct ownership.

## Path budget

New tracked repository-relative paths must be at most 200 characters. Existing over-budget paths are not a precedent for new ones; shorten them when it is safe and within scope. Avoid repeating the same label across multiple directory levels.

The actual Windows path length includes the checkout prefix and tool-specific limits still apply. Git's `core.longpaths` setting does not give other applications long-path support. The budget is a repository policy, not a claim that every tool opens every path. Review new paths directly: the old worktree audit script and path-length ratchet are not present on main.
