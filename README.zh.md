# Echelon Forge

语言：[English](README.md) | 简体中文（`README.zh.md`）

Echelon Forge 是一个基于 C++ ECS（`flecs`）的多域仿真平台，提供强类型 `RuntimeFacade`、`nanobind` Python 绑定（`ef_py`）、场景编译器以及可选的强化学习 / 策略研究层。

**项目状态：活跃的预发布开发阶段。** 目前请通过源码检出评估 EF。架构、API 和数据格式仍会随版本变化，
尚无受支持的正式发行版；[Releases](https://github.com/Void0312Aurora/Echelon-Forge/releases)
页面只存放评审证据。

- **了解 EF：** [架构总览](docs/architecture/overview.md)、[多域成熟度](docs/domains/status_and_roadmap.md)与[项目发展方向及 RFC](docs/README.zh.md#项目发展方向及-rfc)。
- **评估或集成：** [快速开始](#快速构建与测试)、[可用性与支持边界](docs/architecture/overview.md#5-availability-and-support-boundaries)、[变更说明（英文）](CHANGELOG.md)。
- **讨论或贡献：** 问题与想法可在 [Discussions](https://github.com/Void0312Aurora/Echelon-Forge/discussions) 交流；缺陷和范围明确的变更请求使用 [Issue 表单](https://github.com/Void0312Aurora/Echelon-Forge/issues/new/choose)。项目采用[维护者主导](CONTRIBUTING.md#current-collaboration-model)的模式，较大外部 PR 应先取得范围确认；敏感问题按[安全策略](SECURITY.md)报告。

## 核心能力

- **权威 CPU ECS 仿真内核（`src/core/`、`src/systems/`、`src/models/`、`src/content/`）：** 固定步长确定性 C++ 运行时（`SimulationKernel`、`WorldBatchRuntime`）、纯状态序列化编解码器（`native_world_state_codec`）、气动与飞控、雷达/RWR/电子战、被动声呐、武器制导与毁伤链路、操纵面/结构解体耦合。
- **强类型门面与 Python 绑定（`src/runtime/facade/`、`src/interfaces/python/`）：** 通过 `ef_py` 暴露 `RuntimeFacade`，统一支撑无 RL 依赖的直接仿真路线（`facade_batch`）和向量化 RL 训练路线（`WorldBatchVecEnv`、`CooperativeWorldBatchVecEnv`）。
- **多域场景与数据库（`scenarios/`、`examples/config/`）：**
  - **空中 / 飞行执行与空战：** 当前端到端覆盖最深的主线（起飞、巡航、着陆、协同编队、BVR/WVR 空战、电子战终端验收、可选空战策略检查点消费端）。
  - **海军 / 航母打击群（CSG）：** 航母打击群 S0/S1 兵力编成（福特级 CVN-78 / 福建舰 003 型、驱护编队、弗吉尼亚/093B 攻击核潜艇、舰载机令牌）、N4 开火前护卫阵位/ROE/接触上报门禁、CSG 确定性回放契约、海军策略一致性验证。
  - **地面 / 陆战：** 原生步兵运动模型、保留的 Arnis 历史工件及采样、目标追踪步枪射击与渐进毁伤契约、静态地面任务结构。
- **Runtime 组合值：** [纯标准库 Runtime producer 与合同 owner](python/simulation/composition/README.zh.md)，由[统一产物图 CLI](tools/maintenance/README.zh.md)维护，原生独立准入。
- **验证与工具链（`tests/`、`tools/`）：** 5 条 CI 通道（`fast`、`qualification`、`release`、`nightly`、`research`）、JSON 契约运行器、精简核心架构门禁、性能基准工具与 Web 可视化回放（`examples/viz/`）。

各任务域的真实成熟度与后续开发路线图见 **[docs/domains/status_and_roadmap.md](docs/domains/status_and_roadmap.md)**。

## 架构速览

仿真真值层与学习策略层保持严格分离，两条路线汇聚在同一个原生 `RuntimeFacade` 边界上：

```text
直接仿真路线（无需 RL 依赖）
  场景 JSON -> python/scenario -> facade_batch -> ef_py -> RuntimeFacade -> ef_core（CPU ECS）

RL / 策略实验路线（可选消费端）
  场景 + 训练配置 -> WorldBatchVecEnv / CooperativeWorldBatchVecEnv -> ef_py -> RuntimeFacade -> ef_core
```

C++ 内部保持严格单向依赖（`interfaces/python -> runtime/facade -> core/{mission,engine} -> systems -> {models, components, content}`）。可选 CUDA 核函数位于 `src/gpu/`（需显式开启 `-DEF_ENABLE_CUDA_EXPERIMENTS=ON`），不会静默替代权威 CPU 步进。

完整架构说明见 **[docs/architecture/overview.md](docs/architecture/overview.md)**。

## 快速构建与测试

```bash
git clone https://github.com/Void0312Aurora/Echelon-Forge.git
cd Echelon-Forge
```

CI 覆盖 Linux 与 Windows，不覆盖 macOS。安装依赖需要联网，但不需要 GPU、训练依赖、检查点或额外数据。
在 4 核 Linux 机器上，首次构建加测试约需 10 分钟。

### Linux

安装 Git、Python 3.11 或更新版本（含 `venv` 与开发头文件）、CMake 3.20 或更新版本、Ninja 及 C++20 编译器。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt

cmake -S . -B build-workshop -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -U 'Python*' \
  -DPython_EXECUTABLE="$(pwd)/.venv/bin/python" \
  -DPython_FIND_VIRTUALENV=ONLY
cmake --build build-workshop --target ef_py ef_test --parallel 2
ctest --test-dir build-workshop -R '^ef_test_all$' --output-on-failure --no-tests=error

export CMO_BUILD_DIR="$PWD/build-workshop"
python -m pytest -q tests/runtime/facade/test_runtime_facade_core.py::RuntimeFacadeCoreTests::test_explicit_scenario_provider_runs_empty_native_batch_lifecycle
```

### Windows（PowerShell）

在 Visual Studio 2022 的 x64 Developer PowerShell 中执行，需安装“使用 C++ 的桌面开发”工作负载、
Windows SDK、CMake、Git 与 Python 3.12：

```powershell
py -3.12 -m venv .venv
$python = (Resolve-Path .venv\Scripts\python.exe).Path
& $python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt

cmake -S . -B build-local-win -G "Visual Studio 17 2022" -A x64 `
  -DBUILD_TESTING=ON "-DPython_EXECUTABLE=$python" -DPython_FIND_VIRTUALENV=ONLY `
  "-DCMAKE_POLICY_VERSION_MINIMUM=3.5"
cmake --build build-local-win --config Release --target ef_py ef_test --parallel 2
ctest --test-dir build-local-win -C Release -R '^ef_test_all$' --output-on-failure --no-tests=error

$env:CMO_BUILD_DIR = (Resolve-Path build-local-win).Path
& $python -m pytest -q tests/runtime/facade/test_runtime_facade_core.py::RuntimeFacadeCoreTests::test_explicit_scenario_provider_runs_empty_native_batch_lifecycle
```

`ctest` 与最后的 `1 passed` 都必须成功；测试被跳过说明没有找到绑定。此时请检查 `CMO_BUILD_DIR`
是否指向构建目录，以及 `ef_py` 是否针对 `.venv` 解释器构建（可用
[Linux](tools/maintenance/cmo_env.sh) 与 [Windows](tools/maintenance/cmo_env.ps1) 辅助脚本检查）。
更多构建目标与排障见[测试与 CI 指南](docs/guides/engineering/testing_and_ci.md)。

### 看它跑起来

在同一个终端里运行一场脚本控制的 F-16 交战，目标为一架不机动的飞机。它不需要训练好的模型，结果以 JSON 输出，
其中 `release_executed_steps` 是发射导弹的步数。

```bash
python tools/diagnostics/air_combat_scripted_demo.py
```

要在浏览器中观看录制好的航母编队场景，启动查看器，打开 <http://localhost:5000> 并点击 **START**。
查看器会监听所有网络接口，请在可信网络中运行。

```bash
python -m pip install flask flask-socketio
python examples/viz/run_viz.py --profile examples/viz/profiles/naval_csg_s0_ford_vs_fujian_replay.json
```

Windows 用户请把 `python` 换成 `& $python`。更多数据源与操作见[查看器指南](docs/operations/howto/visualization_guide.zh.md)。

若只使用独立的 C++ 基础层，见 [native Kernel](native/kernel/README.md)。

`pyproject.toml` 中的可选依赖分组：`.[test]`、`.[rl]`（Gymnasium、Stable-Baselines3、PyTorch）、`.[train]`（含 TensorBoard）、`.[world-model]`、`.[dev]`。

> **命名说明：** `Echelon Forge` 为项目名称，`EchelonForge` 为 CMake 工程标识，`cmo` 为沿用的历史 Python 分发包与脚本前缀（`cmo_env.sh`、`CMO_BUILD_DIR`），为兼容既有工具链而保留。

## 常用工作流

以下 Bash 示例需要先完成源码构建。Windows 用户可通过 `tools/maintenance/cmo_env.ps1` 运行相同的 Python 命令。

### RL 训练与策略评估

先按[依赖说明](requirements/README.md)安装训练依赖。训练示例需要 execution-policy 检查点，评估示例需要模型文件，
仓库均未附带。

```bash
source tools/maintenance/cmo_env.sh
cmo_env_validate_rl

cmo_python train.py \
  --scenario scenarios/combined/takeoff_to_landing_c2_task_only_train_v1.json \
  --train_config examples/config/training/frozen/leader_task_only_retrain_smoke_v1.json \
  --run_name local_smoke \
  --output_base /tmp/cmo_smoke

cmo_python tools/eval/policy_execution_eval.py \
  --mode single \
  --scenario scenarios/combined/takeoff_to_landing_continuous_eval_v1.json \
  --train_config examples/config/training/frozen/execution/p5_continuous_retrain_v1.json \
  --model path/to/model.zip \
  --episodes 8
```

### 基准测试与核心架构门禁

基准测试需要 RL 依赖，架构检查不需要。

```bash
source tools/maintenance/cmo_env.sh
cmo_python tools/diagnostics/benchmark.py --family world_batch_vec_env --n-envs 8 --steps 128
cmo_python -m pytest tests/architecture/information_state -q
```

## 仓库目录速览

- [src/](src/README.md) — C++ ECS 内核、任务运行时、`RuntimeFacade`、`ef_py` 绑定与可选 CUDA 辅助模块。
- [python/](python/README.md) — 场景编译器/运行时、仿真后端选择、通用任务契约、RL 向量环境、训练与实验工具。
- [gym_envs/](gym_envs/README.md) — G4 `observation_view`、`scenario_loader`、长机/执行层环境封装。
- [scenarios/](scenarios/README.md) — 现行场景定义（`takeoff`、`cruise`、`landing`、`combined`、`air_combat`、`naval`、`ground`）。
- [examples/](examples/README.md) — 活跃/冻结训练配置、平台/武器/传感器数据库、Web 可视化（`examples/viz/`）。
- [tests/](tests/README.md) — C++/Python 冒烟套件、JSON 契约规格与核心架构门禁。
- [tools/](tools/README.md) — 评估工具（`eval/`）、基准与演示（`diagnostics/`）、测试运行器（`runners/`）、环境引导脚本（`maintenance/`）。
- [docs/](docs/README.zh.md) — 现行核心架构文档、多域路线图、测试与 CI 指南、技术标准与 ADR。

## 现行核心文档

- **[架构总览](docs/architecture/overview.md)**
- **[多域成熟度与路线图](docs/domains/status_and_roadmap.md)**
- **[测试与 CI 指南](docs/guides/engineering/testing_and_ci.md)**
- **[按开发任务定位代码](docs/reference/architecture/code_navigation.zh.md)**
- **[专业仿真契约与提案](docs/architecture/standards/README.md)**
- **[文档总索引](docs/README.zh.md)**

## 许可与贡献

本项目采用 [Apache License 2.0](LICENSE) 开源许可。第三方声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)，贡献规范见 [CONTRIBUTING.md](CONTRIBUTING.md)。
