# Maintenance README

`tools/maintenance/` provides repository-local environment bootstrap helpers and schema/contract generators.

## Maintained Helpers

- **[cmo_env.sh](cmo_env.sh)** — Linux/macOS `.venv`, `CMO_BUILD_DIR`, and `PYTHONPATH` setup (`validate`, `validate-rl`, `summary`, `python`).
- **[cmo_env.ps1](cmo_env.ps1)** — Windows/PowerShell `.venv`, `CMO_BUILD_DIR`, and `ef_py*.pyd` setup (`validate`, `validate-rl`, `summary`, `python`).
- **[cmo_env_validate_rl.py](cmo_env_validate_rl.py)** — Shared RL stack import probe (`ef_py`, `gymnasium`, `stable_baselines3`, `torch`).
- **[isolate_repro_workspace.sh](isolate_repro_workspace.sh)** — Moves selected experiment/dataset directories aside for minimal repro runs.
- **[dto_schema/](dto_schema/)** & **[experiment_matrix/](experiment_matrix/)** — C++ DTO schema parser/freshness helpers and experiment matrix generators.
- [`runtime_composition_artifacts.py`](runtime_composition_artifacts.py) — Single
  dependency-ordered Runtime composition artifact graph and explicit stdlib
  producer CLI. Semantic owners are
  [`python/simulation/composition/`](../../python/simulation/composition/) and
  [`python/runtime_contracts/`](../../python/runtime_contracts/); the CLI owns
  repository reads, output publication and exact freshness checks.
- `generate_runtime_authority_vectors.py`, `generate_launch_decision_fixtures.py`
  — Independent test vector / fixture generation, not alternative production
  admission or a second Runtime artifact graph.
- [`room_temperature_report.py`](room_temperature_report.py) — Read-only
  inspection of ordinary recorded room temperatures; see the
  [recording and readout contract](../../python/mechanisms/room_temperature_readout.md).

## Runtime Composition Artifacts

Run from the repository root:

```sh
python -S -B -m tools.maintenance.runtime_composition_artifacts generate
python -S -B -m tools.maintenance.runtime_composition_artifacts check
python -S -B -m tools.maintenance.runtime_composition_artifacts produce \
  --package python/simulation/composition/packages/default-compatibility.package.json \
  --out /tmp/runtime-handoff
```

`generate` refreshes the ordered repository graph (including Engine metadata,
schemas, fixtures, generated headers and raw pins), and `check` verifies exact
bytes and compiles the actual package handoff. `produce` reads the explicitly
selected descriptor, dependencies and raw artifact pins, then publishes the
validated ten-file interchange to the specified output directory. Optional
`--resource-root` and `--repo-root` select input roots; use confined paths.
It requires no site dependencies, Node, npm, or native build. Native code still
independently admits the handoff. The read-only check is suitable for CI;
`generate` is the maintained graph writer. Independent JS and native
qualification remain separate tests, not production producer/admission paths.

## Quick Usage

### Linux / macOS

```bash
source tools/maintenance/cmo_env.sh
cmo_env_validate
cmo_python -m pytest -q tests/runtime/core/test_env_config.py
```

### Windows (PowerShell)

```powershell
$env:CMO_BUILD_DIR = "D:\workshop\Research\Echelon-Forge\build-local-win"
.\tools\maintenance\cmo_env.ps1 validate
.\tools\maintenance\cmo_env.ps1 python -m pytest -q tests\runtime\core\test_env_config.py
```

See the [Testing & CI Guide](../../docs/guides/engineering/testing_and_ci.md) for complete build and CI instructions.
