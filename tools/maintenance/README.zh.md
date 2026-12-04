# Maintenance 目录说明

`tools/maintenance/` 提供本地构建环境引导脚本以及 DTO Schema / 运行时组合契约辅助工具。

## 现行脚本

- **[cmo_env.sh](cmo_env.sh)** — Linux/macOS 的 `.venv`、`CMO_BUILD_DIR` 与 `PYTHONPATH` 引导脚本（`validate`、`validate-rl`、`summary`、`python`）。
- **[cmo_env.ps1](cmo_env.ps1)** — Windows/PowerShell 的 `.venv`、`CMO_BUILD_DIR` 与 `ef_py*.pyd` 引导脚本。
- **[cmo_env_validate_rl.py](cmo_env_validate_rl.py)** — 共享 RL 依赖导入检查（`ef_py`、`gymnasium`、`stable_baselines3`、`torch`）。
- **[isolate_repro_workspace.sh](isolate_repro_workspace.sh)** — 隔离实验/数据集目录以便最小化复现。
- **[dto_schema/](dto_schema/)** 与 **[experiment_matrix/](experiment_matrix/)** — C++ DTO Schema 解析与实验矩阵生成辅助工具。
- `generate_runtime_authority_vectors.py`、`generate_launch_decision_fixtures.py`、`runtime_*_contract.py`、`simulation_composition_contract.py`、`runtime_run_receipt.py` — 现行运行时组合与权威向量契约脚本。

完整构建与 CI 验证流程见 [docs/engineering/testing_and_ci.md](../../docs/engineering/testing_and_ci.md)。
