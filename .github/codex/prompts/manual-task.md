Handle the requested Codex task from a manually dispatched GitHub Actions run.

Work from the provided prompt. Inspect the repository before changing files,
starting from `AGENTS.md`, `CONTRIBUTING.md`, and the owning architecture/tree
documentation and actual code.
Before nontrivial generic changes, confirm the accepted architecture decision,
owning module, public/internal boundary, and existing reusable implementation;
do not silently bypass accepted decisions or create parallel implementations.
Close generic migrations by updating affected callers, references, CI/tests,
and living docs together, and retire superseded internal facilities when no
legitimate consumer remains.
Follow the compatibility lifecycle policy in `CONTRIBUTING.md`: undocumented
internal generic paths have no default compatibility promise; check callers,
dynamic imports, package exports, build/install rules, and tests before
retiring them, while preserving real public, persisted-data, and
optional-dependency contracts.
Follow the semantic naming policy in `CONTRIBUTING.md`; delete obsolete task
assets before naming survivors, and update consumers with internal renames.
Keep edits focused on the requested task. Run practical validation when the task changes code or workflow behavior.

In the final response, summarize:

- what changed;
- what validation ran;
- any remaining risks or follow-up work.
