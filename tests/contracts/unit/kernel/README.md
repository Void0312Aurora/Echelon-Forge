# Simulation Kernel Contracts

This directory contains `unit_regression` contracts that step `SimulationKernel` directly with scripted pilot inputs.

## Current Failure Policy

Run all selected kernel contracts with:

```bash
cmo_python tools/runners/run_scenario_contract.py --isolation subprocess --spec tests/contracts/unit/kernel
```

Every selected failure is non-zero. For a narrower repeatability or sign check,
select the corresponding JSON files explicitly. Compact scans remain diagnostic
inputs; selecting one does not establish calibrated physical acceptance.
