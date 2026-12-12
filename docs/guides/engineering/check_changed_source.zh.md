# 检查改动过的源文件

[English](check_changed_source.md) | 简体中文

提交评审前，在仓库根目录执行这些针对改动文件的格式与静态检查。使用仓库的 [.clang-format](../../../.clang-format) 和 [Python 工具配置](../../../pyproject.toml)，并从 [smoke 依赖约束](../../../requirements/constraints-smoke.txt) 中选择支持的 Ruff 版本。激活所需的虚拟环境后，必要时可单独安装 Ruff；独立静态检查不需要安装或构建项目本体。

```bash
python -m pip install -c requirements/constraints-smoke.txt ruff
```

- 对改动过的 C++ 文件，运行 `clang-format --dry-run -Werror -- path/to/changed.cpp`。该命令会报告格式差异，不会改写文件。
- 对改动过的 Python 文件，运行 `ruff check -- path/to/changed.py`。这项本地检查只传入改过的文件，不扫描整个仓库。
- 检查补丁中的空白问题时，暂存前运行 `git diff --check`，暂存后运行 `git diff --cached --check`。

请将占位路径换成实际文件名。若缺少工具或配置，注明哪项检查未能执行。这些检查不替代改动所需的测试或 CI。文档和链接校验见[修改维护中的文档](documentation_changes.zh.md)。
