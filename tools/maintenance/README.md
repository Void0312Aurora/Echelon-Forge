# Maintenance README

`tools/maintenance/` provides repository-local environment bootstrap helpers and schema/contract generators.

## Maintained Helpers

- **[cmo_env.sh](cmo_env.sh)** — Linux/macOS `.venv`, `CMO_BUILD_DIR`, and `PYTHONPATH` setup (`validate`, `validate-rl`, `summary`, `python`).
- **[cmo_env.ps1](cmo_env.ps1)** — Windows/PowerShell `.venv`, `CMO_BUILD_DIR`, and `ef_py*.pyd` setup (`validate`, `validate-rl`, `summary`, `python`).
- **[cmo_env_validate_rl.py](cmo_env_validate_rl.py)** — Shared RL stack import probe (`ef_py`, `gymnasium`, `stable_baselines3`, `torch`).
- **[isolate_repro_workspace.sh](isolate_repro_workspace.sh)** — Moves selected experiment/dataset directories aside for minimal repro runs.
- **[dto_schema/](dto_schema/)** & **[experiment_matrix/](experiment_matrix/)** — C++ DTO schema parser/freshness helpers and experiment matrix generators.
- `generate_runtime_authority_vectors.py`, `generate_launch_decision_fixtures.py`, `runtime_*_contract.py`, `simulation_composition_contract.py`, `generate_run_receipt_contract.py` — Maintained composition & authority contract helpers.
- [generate_runtime_authority_contracts.py](generate_runtime_authority_contracts.py)
  — Emit both Authority schemas and native owner/field metadata from the pure
  [Runtime declarations](../../python/runtime_contracts/authority_specifications.py);
  `--check` verifies exact checked-in output. Generic v2 encoding now lives in
  [composition identity](../../python/composition/identity.py), while the existing
  semantic Authority/RunReceipt helpers retain their independent owner checks.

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
