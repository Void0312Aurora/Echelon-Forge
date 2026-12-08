# Simulation Kernel 契约

本目录包含直接用脚本化 pilot 输入步进 `SimulationKernel` 的 `unit_regression` 契约。

## 当前失败策略

执行显式选集：

```bash
cmo_python tools/runners/run_scenario_contract.py --isolation subprocess --spec tests/contracts/unit/kernel
```

任一被选中契约失败均非零退出；需要更窄的重复性或符号检查时直接选择相应 JSON 文件。
参数扫描仍是诊断输入，执行选择本身不代表经过校准的物理验收。
