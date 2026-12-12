# Check changed source files

English | [简体中文](check_changed_source.zh.md)

Run these narrow formatting and lint checks from the repository root before opening a review. Use the repository's [.clang-format](../../../.clang-format) and [Python tooling configuration](../../../pyproject.toml), and choose Ruff from the range in the [smoke constraints](../../../requirements/constraints-smoke.txt). With the intended virtual environment active, install Ruff on its own if needed; a standalone lint check does not require installing or building the project.

```bash
python -m pip install -c requirements/constraints-smoke.txt ruff
```

- For a changed C++ file, run `clang-format --dry-run -Werror -- path/to/changed.cpp`. This reports formatting differences without rewriting the file.
- For a changed Python file, run `ruff check -- path/to/changed.py`. Pass only the files you changed for this local check, rather than scanning the whole tree.
- For whitespace errors in the patch, run `git diff --check` before staging and `git diff --cached --check` after staging.

Replace the example paths with actual filenames. If a check is unavailable, say which tool or configuration was missing in the PR's validation section. These checks do not replace the tests or CI required for the change. For prose and link validation, see [changing maintained documentation](documentation_changes.md).
