# Tools README

`tools/` groups maintained operational scripts by function. Historical one-off geometry/kill-chain probes and obsolete governance scripts were retired in PRs `#355`–`#357` and remain recoverable via `git log`.

## Layout

- **`tools/cli_args.py`** & **`tools/io_utils.py`** — Dependency-free shared CLI argument/mode-routing helpers and JSON/CSV artifact I/O reused across `evaluate.py`, `tools/eval/`, and `tools/diagnostics/`.
- **`tools/architecture/`** — Source-only Python, C++ include-direction, and CMake target dependency scanners and layer policy (`python -m tools.architecture.dependency_policy`). These stdlib scanners observe the source graph against the accepted owner policy; evaluated CMake, compiler/include, and link evidence are separate qualifications.
- **`tools/eval/`** — Maintained policy & scripted evaluators (`eval_task.py`, `policy_execution_eval.py`, `naval_station_policy_eval.py`); depends on `tools/cli_args.py` / `tools/io_utils.py` and never imports `tools/diagnostics/`.
- **`tools/diagnostics/`** — Unified benchmark CLI (`benchmark.py`), scripted air/EW demos, cooperative & flight trajectory diagnostics, fire-timing/credit-head probes, and Arma bridge stub; never imports `tools/eval/`. See [diagnostics/README.md](diagnostics/README.md).
- **`tools/benchmarks/`** — Standalone facade construction/step overhead benchmark (`benchmark_reference_physics.py`) for the bounded reference-physics profile.
- **`tools/runners/`** — Maintained test, contract, replay, and coverage runners:
  - `run_pytest_suite.py` — Thin runner for checked-in pytest selections such as `ci_smoke_suite.json`; supports directory, file, and node-ID entries.
  - `run_scenario_contract.py` — Runs JSON contract specs and `ci_contract_suite.json`.
  - `run_csg_replay.py` — Captures and verifies CSG replay artifacts via `python/rl/runtime/csg_replay.py`.
  - `run_csg_s2_acceptance.py` — Runs the integrated CSG-S2 acceptance scenario.
  - `measure_test_coverage.py` — Generates Python + C++ (`gcovr`) coverage reports.
  - `ci_coverage_sharding.py` — Manual native Coverage partitioning and strict comparison.
  - `ci_coverage_scope.py` — Proves the manual external Flecs counter experiment retains all other instrumented objects.
  - `ci_coverage_runtime_evidence.py` — Observational host/process resource evidence for manual Coverage qualification.
  - `ci_impact.py` — Stdlib smoke candidate selection, focused prose-path checks and selected-result validation; see the [Testing & CI Guide](../docs/guides/engineering/testing_and_ci.md#ordinary-pr-selection-and-evidence).
  - `ci_release_evidence.py` — Exact-candidate Linux native/wheel completion and report assembly for the stable release aggregate.
- **`tools/maintenance/`** — Local shell/PowerShell build-env bootstrap (`cmo_env.sh`, `cmo_env.ps1`), DTO schema & runtime authority/composition generators. See [maintenance/README.md](maintenance/README.md).

Historical Arnis fixture verification is source-test evidence, not a maintained
`tools/` entry point. See [Environment owner evidence](../docs/systems/environment/frozen_arnis_fixture_evidence.md).

## Common Usage

```bash
source tools/maintenance/cmo_env.sh
cmo_env_validate

# Smoke & contract suites
cmo_python tools/runners/run_pytest_suite.py --suite tests/smoke/ci_smoke_suite.json
cmo_python tools/runners/run_scenario_contract.py --suite tests/smoke/ci_contract_suite.json

# Focused architecture checks
cmo_python -m pytest tests/architecture/information_state -q

# Unified benchmark CLI
cmo_python tools/diagnostics/benchmark.py --family world_batch_vec_env --n-envs 8 --steps 128

# Scoped naval station gate
cmo_python tools/eval/naval_station_policy_eval.py \
  --scenario scenarios/naval/ddg51_take1_screen_threat_roe_v1.json \
  --train_config examples/config/training/active/naval/naval_screen_station_hold_threat_aware_smoke_v1.json \
  --steps 1200
```

See the [Testing & CI Guide](../docs/guides/engineering/testing_and_ci.md) for full Linux and Windows build/verification commands.
