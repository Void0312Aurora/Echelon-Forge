# Maintenance 目录说明

`tools/maintenance/` 提供本地构建环境引导脚本以及 DTO Schema / 运行时组合契约辅助工具。

## 现行脚本

- **[cmo_env.sh](cmo_env.sh)** — Linux/macOS 的 `.venv`、`CMO_BUILD_DIR` 与 `PYTHONPATH` 引导脚本（`validate`、`validate-rl`、`summary`、`python`）。
- **[cmo_env.ps1](cmo_env.ps1)** — Windows/PowerShell 的 `.venv`、`CMO_BUILD_DIR` 与 `ef_py*.pyd` 引导脚本。
- **[cmo_env_validate_rl.py](cmo_env_validate_rl.py)** — 共享 RL 依赖导入检查（`ef_py`、`gymnasium`、`stable_baselines3`、`torch`）。
- **[isolate_repro_workspace.sh](isolate_repro_workspace.sh)** — 隔离实验/数据集目录以便最小化复现。
- **[dto_schema/](dto_schema/)** 与 **[experiment_matrix/](experiment_matrix/)** — C++ DTO Schema 解析与实验矩阵生成辅助工具。
- [`runtime_composition_artifacts.py`](runtime_composition_artifacts.py) — 唯一按依赖顺序维护 Runtime composition 产物图及显式纯标准库 producer CLI。
  语义 owner 在 [`python/simulation/composition/`](../../python/simulation/composition/) 与
  [`python/runtime_contracts/`](../../python/runtime_contracts/)；CLI 负责仓库读取、产物发布和精确 freshness 检查。
- `generate_runtime_authority_vectors.py`、`generate_launch_decision_fixtures.py` — 独立测试 vector／fixture 生成，不作为其他生产准入路径或第二个 Runtime 产物图。
- [`room_temperature_report.py`](room_temperature_report.py) — 普通室温记录的只读报表；参见
  [记录与报表契约](../../python/mechanisms/room_temperature_readout.md)。

## Runtime Composition 产物

在仓库根目录运行：

```sh
python -S -B -m tools.maintenance.runtime_composition_artifacts generate
python -S -B -m tools.maintenance.runtime_composition_artifacts check
python -S -B -m tools.maintenance.runtime_composition_artifacts produce \
  --package python/simulation/composition/packages/default-compatibility.package.json \
  --out /tmp/runtime-handoff
```

`generate` 按依赖顺序刷新仓库产物（含 Engine 元数据、schema、fixture、生成 header 和 raw pin）。
`check` 检查精确字节并编译实际 package handoff。
`produce` 读取显式选择的 descriptor、依赖和 raw artifact pin，验证后将十文件交换产物发布到指定目录。
可用 `--resource-root`、`--repo-root` 指定输入根，路径必须受根目录约束。
不要求 site 依赖、Node、npm 或原生构建；原生独立准入 handoff。
只读 `check` 适用于 CI，`generate` 是维护中的产物图 writer。
独立 JS 与原生 qualification 仍为单独测试，不作为生产 producer／admission 路径。

完整构建与 CI 验证流程见[测试与 CI 指南](../../docs/guides/engineering/testing_and_ci.md)。
