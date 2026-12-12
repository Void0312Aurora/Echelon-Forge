Handle the requested Codex task from a manually dispatched GitHub Actions run.

Work from the provided prompt. Inspect the repository before changing files.
Follow the semantic naming policy in `CONTRIBUTING.md`; delete obsolete task
assets before naming survivors, and update consumers with internal renames.
Follow the compatibility lifecycle in `CONTRIBUTING.md`: migrate verified
generic callers to the authoritative owner before retiring an old internal path.
Preserve supported public, data, and optional-dependency contracts.
Keep edits focused on the requested task. Run practical validation when the task changes code or workflow behavior.

In the final response, summarize:

- what changed;
- what validation ran;
- any remaining risks or follow-up work.
