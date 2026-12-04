# Tools 目录说明

`tools/` 按职能组织现行运维、评估、基准与测试运行脚本。历史一次性几何/杀伤链探针与废弃元治理脚本已于 PR `#355`–`#357` 清理，可通过 `git log` 追溯。

## 目录布局

- **`tools/eval/`** — 策略与脚本评估入口（`eval_task.py`、`policy_execution_eval.py`、`naval_station_policy_eval.py`）。
- **`tools/diagnostics/`** — 统一基准 CLI（`benchmark.py`）、空战/电子战脚本演示、轨迹诊断、开火时机与信用头定位探针、Arma 桥接桩。见 [diagnostics/README.zh.md](diagnostics/README.zh.md)。
- **`tools/runners/`** — 现行测试、JSON 契约、CSG 回放、覆盖率与 CI 通道审计运行器（`run_pytest_suite.py`、`run_scenario_contract.py`、`run_contract_batches.py`、`run_csg_replay.py`、`audit_ci_lanes.py`、`audit_test_authority.py`、`measure_test_coverage.py`）。
- **`tools/environment/arnis/`** — 固定版本 Arnis `v3.0.0` 米制地形导出与校验工作流。见 [environment/arnis/README.md](environment/arnis/README.md)。
- **`tools/maintenance/`** — 本地环境引导脚本（`cmo_env.sh`、`cmo_env.ps1`）、DTO Schema 与运行时组合契约辅助脚本。见 [maintenance/README.zh.md](maintenance/README.zh.md)。

完整 Linux / Windows 构建与测试命令见 [docs/engineering/testing_and_ci.md](../docs/engineering/testing_and_ci.md)。
