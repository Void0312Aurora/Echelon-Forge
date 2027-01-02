# Tools 目录说明

`tools/` 按职能组织现行运维、评估、基准与测试运行脚本。历史一次性几何/杀伤链探针与废弃元治理脚本已于 PR `#355`–`#357` 清理，可通过 `git log` 追溯。

## 目录布局

- **`tools/cli_args.py`** 与 **`tools/io_utils.py`** — 无上层依赖的共享 CLI 参数/模式分发辅助与 JSON/CSV 产物读写模块，供 `evaluate.py`、`tools/eval/` 与 `tools/diagnostics/` 复用。
- **`tools/architecture/`** — 仅读源码的 Python、C++ `#include` 方向与 CMake 目标依赖扫描器及分层策略（`python -m tools.architecture.dependency_policy`）。这些仅依赖标准库的扫描器依据已接受的 owner 策略观测源码图；实际配置的 CMake、编译器/include 与 link 证据另行验收。
- **`tools/eval/`** — 策略与脚本评估入口（`eval_task.py`、`policy_execution_eval.py`、`naval_station_policy_eval.py`）；仅依赖共享模块与维护中运行时，不反向依赖 `tools/diagnostics/`。
- **`tools/diagnostics/`** — 统一基准 CLI（`benchmark.py`）、空战/电子战脚本演示、轨迹诊断、开火时机与信用头定位探针、Arma 桥接桩；不反向依赖 `tools/eval/`。见 [diagnostics/README.zh.md](diagnostics/README.zh.md)。
- **`tools/benchmarks/`** — 受限参考物理配置（reference-physics）的独立 Facade 构造/步进开销基准（`benchmark_reference_physics.py`）。 计时后，使用同一门面的阶段清单与逐 World 调度顺序核对已实例化的图；加热房间同时记录父图和实际投影的子图。
- **`tools/runners/`** — 现行测试、JSON 契约、CSG 回放与覆盖率工具：
  - `run_pytest_suite.py` — 运行 `ci_smoke_suite.json` 等签入的 pytest 选择，支持目录、文件与 node ID 的 thin runner。
  - `run_scenario_contract.py` — 运行 JSON 契约与 `ci_contract_suite.json`。
  - `run_csg_replay.py` — 通过 `python/rl/runtime/csg_replay.py` 捕获并校验 CSG 回放产物。
  - `run_csg_s2_acceptance.py` — 运行集成 CSG-S2 验收场景。
  - `measure_test_coverage.py` — 生成 Python 与 C++（`gcovr`）覆盖率报告。
  - `ci_impact.py` — 标准库 Smoke 任务选择与所选任务结果验收，见[测试与 CI 指南](../docs/guides/engineering/testing_and_ci.md#ordinary-pr-selection-and-evidence)。
- **`tools/maintenance/`** — 本地环境引导脚本（`cmo_env.sh`、`cmo_env.ps1`）、DTO Schema 与运行时组合契约辅助脚本。见 [maintenance/README.zh.md](maintenance/README.zh.md)。

历史 Arnis 工件验证属于源码测试证据，不是现行 `tools/` 入口。
见 [Environment owner 证据](../docs/systems/environment/frozen_arnis_fixture_evidence.zh.md)。

## 局部检查

```bash
source tools/maintenance/cmo_env.sh
cmo_python -m pytest tests/architecture/information_state -q
```

完整 Linux / Windows 构建与测试命令见[测试与 CI 指南](../docs/guides/engineering/testing_and_ci.md)。
