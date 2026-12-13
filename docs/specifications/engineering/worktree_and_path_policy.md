# Worktree and Path Policy

Language: English canonical; [Chinese companion](worktree_and_path_policy.zh.md).

Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/specifications/engineering/worktree_and_path_policy.md`
Owner: `engineering`

This policy governs checkout placement and path length, not the contents owned by
each module. Operational steps belong in the
[worktree setup and repair guide](../../guides/engineering/worktree_setup_and_repair.md).

## Placement and ownership

- Put linked worktrees under `<repo>/.worktrees/<name>` unless a specific temporary
  exception is warranted. Keep the name short (roughly twelve characters), on the
  same volume as the main checkout, and inspect placement with `git worktree list`.
- Create worktrees from an ordinary, non-elevated shell. Check the actual directory
  owner before repairing an ownership error; an elevated shell can leave files
  owned by `BUILTIN\Administrators` instead of the working account.
- Each worktree serves one branch and piece of work. Scratch reports and probes
  stay outside the source tree or use repository ignore rules; do not commit them
  merely to obtain a clean status.
- Put linked-worktree build output outside the checkout and select it explicitly
  with `CMO_BUILD_DIR`. Use the interpreter and build belonging to the tested source
  identity; a shared environment does not make an old native module current.
- Remove a merged or abandoned worktree only after verifying its exact path,
  branch/commit, clean state, retained work, and absence of active consumers.
  Remove stale administration entries with Git rather than deleting directories
  behind its back.

## Path length budget

**New tracked repository-relative paths must not exceed 200 characters.** Shorten
older over-budget paths opportunistically when touching them, subject to the
owner's data/provenance obligations. Avoid repeated package names and dates in
ancestor directories; put distinguishing tokens in leaf names.

The budget constrains the part controlled by the repository. Legacy Win32 tools
allow 259 usable characters including the checkout prefix but excluding the
terminating null. A 200-character relative path leaves 59 characters for that
prefix, including separators. Measure the actual prefix: a short worktree name
alone does not guarantee compatibility with every checkout location or tool.

Git's `core.longpaths` and Windows `LongPathsEnabled` do not establish support in
all compilers, archive tools, or other readers. Confirm the failing tool's behavior
instead of treating an OS setting as a guarantee.

## Maintenance

Apply this policy through ordinary authoring and review, using `git status`,
`git worktree list`, path-length inspection and, when relevant, Windows `Get-Acl`.
No standalone audit registry, numerical cleanup quota, or path-baseline meta-test
is required. Recheck the guide when supported host/tool behavior changes.
