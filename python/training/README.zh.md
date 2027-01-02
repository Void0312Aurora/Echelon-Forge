# `python/training/` 层职责

`python/training/` 保存主线训练入口的 bootstrap 和 orchestration 支撑。

它的定位不是替代 `python/rl/` 中的算法、policy 或 vec-env 逻辑，而是把
顶层脚本里与“入口协调”强相关的职责收口起来，例如：

- CLI 参数表与默认值
- 训练配置和场景路径校验
- 实验目录、resume / init-from 目录约定
- seed 与 PyTorch runtime bootstrap
- 训练开始前的统一运行时摘要打印

## CLI 入口与可复用 owner

- [train.py](../../train.py) 负责 CLI 执行，参数表位于 [cli.py](cli.py)。可复用入口 helper 归属下列模块，调用方应直接导入 owner，而非顶层脚本。
- [world_model_train.py](../../world_model_train.py) 已是薄 CLI，委派给 [_world_model_train_impl/cli.py](../../_world_model_train_impl/cli.py)。该私有包负责命令编排；可复用 world-model 算法、网络和 replay 位于 [python/world_model/](../world_model/)。

## 已实现的训练表面

- `agent_layer="execution"` 是单策略 air/execution 路径。维护中的 production setup 使用 `runtime.world_batch_vec_env=true` 和 `python.rl.runtime.world_batch.vec_env.WorldBatchVecEnv`；raw `UniversalEnv` / SB3 vec-env compatibility 不再通过维护中的 training config 接受。
- `agent_layer="cooperative_execution"` 是 cooperative/common 集成主线。它构建 `python.rl.runtime.cooperative_world_batch_vec_env.CooperativeWorldBatchVecEnv`，支持维护中的 multi-timescale wrapper，是当前 active cooperative training surface。
- `agent_layer="leader"` 构建 `python.rl.runtime.leader_env.LeaderTrainingEnv`，用于 leader-layer policy 工作。单进程 batched leader inference 仍是 opt-in experimental；默认使用常规多进程 vec-env。
- naval N4 训练配置可以声明 `naval_entry`；bootstrap 会校验声明的 scenario/contract 路径，并要求 `action_mode="naval_station3"` 与 `mission_obs_mode="naval_screen_station_v1"`。这是受限的 pre-fire/tasking/contact gate，不是 learned naval weapon-outcome acceptance。
- ground 当前只有 tasking/profile/schema bootstrap。这里没有 maintained full ground runtime，也没有 active ground RL training 入口。

## Helper owner

- [cli.py](cli.py)
  - `train.py` 复用的 argparse 定义。
- [bootstrap.py](bootstrap.py)
  - 路径校验、配置装载、实验目录准备、锁文件、seed / torch runtime 初始化。
- [deps.py](deps.py)
  - 训练入口使用的 SB3/torch/policy/vec-env 重量级依赖的延迟加载器，以及 `get_policy_kwargs`。
- [action_bias.py](action_bias.py)
  - 安全动作偏置初始化（`apply_safe_action_bias`、`apply_leader_action_bias`、`infer_full_action_safe_defaults`）与 HMoE 共享头 bootstrap（`maybe_initialize_hmoe_from_shared`）。调用方应直接从 `python.training.action_bias` 导入，不再依赖 `train.py` 的历史重导出。
- [vec_env_factory.py](vec_env_factory.py)
  - vec-env 后端选型（`resolve_vec_env_spec`）与按 agent layer 的 vec-env 构造 / 运行时摘要打印，供 `train.py` 调用。
- [curriculum.py](curriculum.py) 负责初始课程 admission；[input_lock.py](input_lock.py) 在构建 runtime 前检查显式启用的冻结实验输入。

## 边界

初始课程 stage 0 在环境首次 reset 前应用。未声明的覆盖字段是可选的；
已声明的字典必须成功应用（空的 randomization 字典表示清除覆盖）。非法值、
不支持的方法或部分应用失败会终止启动，并关闭环境和实验锁。成功应用的设置
写入实验目录下的 `curriculum_stage0.json`；这份记录表示环境 setter 已接受配置，
不表示后续 episode 已经执行过该配置。

- 这里可以放训练入口的参数解析、实验目录管理、运行时 bootstrap，以及入口侧编排（依赖加载、动作偏置初始化、vec-env 构造接线）。
- 算法、policy、vec-env 的*实现*仍留在 `python/rl/`；本包只负责选择、构造与摘要打印，不要把实现复制进来。
- `train.py` 对维护中的 execution 配置执行 fail-closed 的 `runtime.world_batch_vec_env=true` 校验。

## 选择训练场景

`execution` 和 `cooperative_execution` 可通过 `runtime.production_evidence.resolved_input_lock_path`
指定[实验锁投影](../../docs/architecture/standards/resolved_experiment_input_lock_adr.zh.md#方案比较与实现检查点)，
这里要传完整投影而非原生载荷。旧式 `runtime.resolved_input_lock_path` 仍可单独使用。
启用时只填一个非空路径；关闭时省略两个键。空值、重复声明或格式错误的证据对象都会中止构造。

[World 资源消费](../../docs/systems/environment/world_resource_bundles.zh.md)也适用于执行和协同执行两条训练路线。
锁定目录与显式 `database_path` 冲突；逐世界重置只给选中的世界重新装载已保留的栅格和可选元数据。
见 [输入锁与实际重置用例](../../tests/training/test_training_input_lock.py)。

锁中的数量是世界数，而非策略槽位数。两种 WorldBatch 工厂都将准入的编译产物交给环境，
所有槽位重置时仍使用这一选择。新策略的全动作及混合动作头从编译结果取得任务代码和首个智能体的
标称高度、速度，包括从预制件和 World 产品引入的智能体。该共享初值取自每回合随机化之前，
不随场景文件后续变化而变化。独立使用 `infer_full_action_safe_defaults` 的路径接口仍只读根文件。
