# 运行时工作流与合同基线

Language:
- English canonical: `docs/architecture/standards/runtime_workflow_and_contract_baseline.md`
- Chinese companion: [runtime_workflow_and_contract_baseline.zh.md](runtime_workflow_and_contract_baseline.zh.md)

Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/architecture/standards/runtime_workflow_and_contract_baseline.md`
Owner: `architecture/runtime-workflow`
Last verified: `2026-10-09`

状态：维护中的 runtime workflow 与 contract 基线，服从
[严格仿真架构基线](simulation_system_architecture_design.zh.md)。

本文档固定下面几层之间的边界：

- Python 侧的 scenario/task 输入编排
- `ScenarioLoader` 内的 command/behavior bridge
- C++ mission runtime 的纯计算层
- Python 所有的 episode 状态、reward/status 回写与 autoreset

当“当前代码实际怎么工作”会影响命名、归属或合同设计时，应以本文档为标准入口。

## 本文档负责什么

当前仓库已经不适合再把 runtime 看成一个不可分解的“环境一步”。维护中的工作流已经有明确分层，
标准化工作必须尊重这些分层。

本文档回答：

1. 哪个阶段拥有哪类数据？
2. 哪些 seam 已经稳定到可以标准化？
3. 哪些职责绝不能跨越 Python/C++ 边界混写？

## 当前维护中的工作流

高层链路如下：

`scenario JSON -> load/compile -> normalize task + mission command -> behavior/command-chain update -> runtime step inputs -> C++ mission/runtime products -> Python product 回写/autoreset`

在仓库里的主要阶段可以概括为：

1. 场景加载与规范化
2. command-chain 与 behavior 更新
3. step-evaluation 输入装配
4. C++ mission/runtime 纯计算
5. product 回写、状态追踪与 episode roundtrip

## 执行路径

上面的五个阶段描述共享的语义边界；实际进入这些阶段时，维护中的仓库存在两条
编排 owner 不同的 adapter 路径：

| 路径 | 入口表面 | 场景与 command owner | step product 与 episode owner | 证据与状态 |
| --- | --- | --- | --- | --- |
| RL/Gym/WorldBatch | `python.rl.runtime.simulation_provider.create_single_backend(backend_id="world_batch")`、`WorldBatchVecEnv` 与 cooperative WorldBatch adapter | `ScenarioLoader` 与 Python RL runtime 组装 batch request 和 command chain | Python environment adapter 回写 C++ mission/runtime product、reward、termination 与 autoreset | `tests/world_batch/` 与 `tests/architecture/simulation/test_backend_boundary.py`；维护中的 RL 路径 |
| 直接 facade / simulation-owned scenario | `create_scenario_backend()`（默认 `facade_batch`）与 `FacadeBatchBackend` | `ScenarioCompiler` 和 `load_compiled_scenario_for_setup_target` 物化 setup；`python/simulation/air/scenario_runtime.py` 负责脚本化 Air command/action/step/replay 顺序 | `RuntimeFacade` 与选定的 scenario runner 暴露 snapshot 和 step result；与 RL 路径的 reward/termination 等价性尚未建立 | `python/README.md`、`python/simulation/` 与 facade/scenario 重点测试；维护中的 no-RL 路径，但等价性仍保持 held |

两条路径在 native runtime truth boundary 汇合：C++ facade/engine 在选定 adapter
暴露的范围内拥有权威的 setup、状态变更与 runtime product。Python 侧拥有 provider
选择、场景物化、command 顺序，以及路径特有的 product 回写。因此，直接 facade
scenario 不是第二套 C++ truth 实现；共享 protocol 也不自动建立两条 adapter 在
reward 或 termination 上的相同语义。

路径归属保持为以下窄边界：

- 场景物化归属于选定的 Python provider 及其 compiler/setup seam；
- command 顺序归属于驱动 scenario 或 environment 的 adapter；
- native observation、step、reward 与 termination product 在实现它们的范围内归属于 C++ mission/runtime owner；
- episode bookkeeping、autoreset 与 replay record 归属于消费它们的 Python 路径，除非重点 contract 明确另有归属。

candidate snapshot、fork、restore 与跨路径 replay 等价性，在出现命名 contract
和重点证据前继续保持 held。

## 阶段 1：场景加载与规范化

主要代码入口：

- [gym_envs/scenario_loader/loading.py](../../../gym_envs/scenario_loader/loading.py)
- [gym_envs/scenario_loader/core.py](../../../gym_envs/scenario_loader/core.py)

本阶段负责：

- scenario JSON 加载与编译 handoff
- randomization seed 准备
- active roster 与 world layout 建立
- `task_order` 与 `mission_command` 规范化
- waypoint cache 物化
- 初始目标解析与场景侧 metadata 准备

本阶段不负责：

- command delivery semantics
- 纯 reward/termination 计算
- 字段命名的 doctrine ownership

## 阶段 2：Behavior 与 Command-Chain 更新

主要代码入口：

- [gym_envs/scenario_loader/behavior_runtime/command_chain.py](../../../gym_envs/scenario_loader/behavior_runtime/command_chain.py)
- [gym_envs/scenario_loader/behavior_runtime/command_chain_owner.py](../../../gym_envs/scenario_loader/behavior_runtime/command_chain_owner.py)
- [gym_envs/scenario_loader/behavior_runtime/behavior_phase_owner.py](../../../gym_envs/scenario_loader/behavior_runtime/behavior_phase_owner.py)
- [gym_envs/scenario_loader/behavior_runtime/post_waypoint_transition.py](../../../gym_envs/scenario_loader/behavior_runtime/post_waypoint_transition.py)

本阶段负责：

- `MissionCommand` 与 `CommandLink` 的桥接行为
- phase transition 与 command-chain ownership
- 将 mission-command state 同步到 kernel/runtime 边界
- pending post-waypoint / landing transition 的激活

它对应的稳定合同含义是：

- behavior phase ownership 和 command-chain ownership 都是一级 seam
- command generation 不等于 command execution
- command 替换时，旧状态应当显式清理或显式保留，不能靠偶然行为

## 阶段 3：Step-Evaluation 输入装配

主要代码入口：

- [gym_envs/scenario_loader/mission_observation.py](../../../gym_envs/scenario_loader/mission_observation.py)
- [gym_envs/scenario_loader/step_evaluation.py](../../../gym_envs/scenario_loader/step_evaluation.py)
- [gym_envs/scenario_loader/navigation_runtime/](../../../gym_envs/scenario_loader/navigation_runtime)

本阶段负责：

- mission-observation 输入装配
- route / waypoint / nav products
- step-info 输入装配
- 进入纯 runtime 计算前的 safety 与 shaping 输入准备

本阶段仍然是 bridge layer。它可能同时消费 truth、instrument、runway、route、
mission-command 等数据，但这不代表这些词全部都是 common-core ontology。

## 阶段 4：C++ Mission/Runtime 纯计算

主要代码入口：

- [src/core/mission/README.md](../../../src/core/mission/README.md)
- [src/core/mission/runtime/mission_runtime.cpp](../../../src/core/mission/runtime/mission_runtime.cpp)
- [src/core/mission/runtime/execution_step_runtime.cpp](../../../src/core/mission/runtime/execution_step_runtime.cpp)
- Frame 契约 [execution_frame_runtime.h](../../../src/core/mission/runtime/execution_frame_runtime.h)；实现 owner [execution_episode_runtime.cpp](../../../src/core/mission/runtime/execution_episode_runtime.cpp)
- [src/core/mission/runtime/execution_observation_runtime.cpp](../../../src/core/mission/runtime/execution_observation_runtime.cpp)
- [src/core/mission/runtime/termination_runtime.h](../../../src/core/mission/runtime/termination_runtime.h)

本阶段负责：

- mission observation products
- step-info products
- reward / termination / objective products
- execution-frame 与 execution-step runtime products
- 对准备好的输入执行确定性的纯计算

本阶段必须保持不包含：

- Python binding 关注点
- scenario JSON 解析
- 有状态 episode 编排
- loader 侧 command/phase ownership 的临时逻辑

## 阶段 5：Product 回写与 Episode 状态

主要代码入口：

- [gym_envs/scenario_loader/execution_runtime/mainline.py](../../../gym_envs/scenario_loader/execution_runtime/mainline.py)
- [src/core/mission/episode/](../../../src/core/mission/episode)
- [tests/runtime/exact/test_execution_mainline_behavior_snapshot.py](../../../tests/runtime/exact/test_execution_mainline_behavior_snapshot.py)
- [tests/runtime/execution/test_execution_episode_state.py](../../../tests/runtime/execution/test_execution_episode_state.py)

本阶段负责：

- 将 runtime product 回写到 Python 维护的 episode state
- reward breakdown 持久化
- termination/status tracking
- autoreset 与 episode 边界 transition
- `ExecutionEpisodeState` 兼容 DTO 的 import/export roundtrip

这些逻辑不应再被塞回纯 runtime kernel。

## 当前已稳定的合同对象

以下对象已经稳定到可以作为维护中的 workflow contract：

- `TaskOrder`
- `LeaderIntent`
- `MissionCommand`
- `CommandLink`
- `DataLink`
- mission observation mode contracts
- execution-step/frame runtime products
- termination-reason 与 reward-breakdown 输出

`[tests/runtime/](../../../tests/runtime/README.md)` 下的回归测试是当前主要守门面。

## 字段可见性规则

并不是每个 runtime field 都会在每种 observation mode 下暴露。

当前维护中的 mission-observation contract 区分了：

- `basic`
- `nav_v1`
- `nav_v2`
- `nav_v2_formation_v1`
- `nav_v2_formation_role_v1`
- `nav_v2_cooperative_takeoff_v1`
- `air_combat_c2_roe_v1`
- `air_combat_c2_roe_v2`
- `naval_screen_station_v1`

标准含义：

- 字段可见性是 mode-dependent 的
- formation fields 不是自动变成 common fields
- takeoff/runway 语义即使出现在通用 runtime 对象里，归属仍是 air specialization
- air-combat C2/ROE 字段即使复用 shared command-context identifier，也属于 air specialization
- naval screen/station 字段属于 naval specialization

## 非目标

本文档不定义：

- 完整的 sensor/track/IFF 合同
- 完整的 weapon/seeker/fuze/damage 合同
- 平台物理实现细节

这些内容应在仓库进一步收敛后，由各自的共享标准或特化标准单独承接。

## 相关文档

- [场景配置指南](../../operations/howto/scenario_configuration_guide.zh.md)
- [联合指挥与建模基线](../../domains/joint/standards/command_and_modeling_baseline.zh.md)
- [联合命令链与汇报基线](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md)
- [仿真约定](simulation_conventions.zh.md)
- [src/core/mission/README.md](../../../src/core/mission/README.md)
- [Python runtime 入口](../../../python/README.md)
- [Simulation backend boundary](../../../python/simulation/backend.py)
- [WorldBatch 场景测试](../../../tests/world_batch/test_batch_scenario_runtime.py)
