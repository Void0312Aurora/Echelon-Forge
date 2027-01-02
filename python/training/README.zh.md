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

## 选择训练场景

`execution`、`cooperative_execution` 和 `leader` 可通过 `runtime.production_evidence.resolved_input_lock_path`
指定[实验锁投影](../../docs/architecture/standards/resolved_experiment_input_lock_adr.zh.md#方案比较与实现检查点)，
这里要传完整投影而非原生载荷。旧式 `runtime.resolved_input_lock_path` 仍可单独使用。
启用时只填一个非空路径；关闭时省略两个键。空值、重复声明或格式错误的证据对象都会中止构造。
Leader 工厂默认使用 WorldBatch。显式关闭 `runtime.execution_world_batch_runtime` 会报错，原有的直接执行路径已退役。

[World 资源消费](../../docs/systems/environment/world_resource_bundles.zh.md)也适用于执行和协同执行两条训练路线。
锁定目录与显式 `database_path` 冲突；逐世界重置只给选中的世界重新装载已保留的栅格和可选元数据。
见 [输入锁与实际重置用例](../../tests/training/test_training_input_lock.py)。

锁中的数量是世界数，而非策略槽位数。两种 WorldBatch 工厂都将准入的编译产物交给环境，
所有槽位重置时仍使用这一选择。新策略的全动作及混合动作头从编译结果取得任务代码和首个智能体的
标称高度、速度，包括从预制件和 World 产品引入的智能体。该共享初值取自每回合随机化之前，
不随场景文件后续变化而变化。独立使用 `infer_full_action_safe_defaults` 的路径接口仍只读根文件。

### 锁定 Leader 工作进程的输入

训练配置仍用 `leader_env.execution_train_config` 和 `execution_model_path` 指定文件。
构建实验投影时，在场景依赖之外向 **`input_lock.dependencies.leader_execution`** 写入下表所需的 pin。
每个 pin 的 `profile` 为 `raw-file-sha256.v1`，`digest` 为 64 位小写十六进制摘要。
应从可信生产者取得预期值，不要在加载时拿待验证文件自身的摘要作为凭据。

| 成员 | 需要且仅在此时填写 |
| --- | --- |
| `config_pin` | 指定了执行层训练配置文件；未指定文件则采用内置默认设置。 |
| `model_pin` | 后端为 `frozen_model`。使用 `prepare_sb3_checkpoint` 返回的 ZIP pin。 |
| `sidecar_pin` | 冻结模型的执行层配置启用了发射决策契约。使用同次保存返回的伴随文件 pin。 |

`frozen_model` 还可以用同格式的 `receipt_pin` **替代** `model_pin` 及 `sidecar_pin`，
不能混填。只要选择执行配置文件，`config_pin` 仍为必填。父进程核验回执及其全部成员，
把不可变的回执事实而非回执路径交给工作进程。单进程和批量预测器均按这些事实核对
各自实际读取的 ZIP 与伴随文件。回执选择只约束冻结的执行模型，不替外层训练器选输入。

没有外部文件时省略该依赖。缺少或多填 pin 都会拒绝准入。父进程先解析已核验的配置并检查检查点文件，
然后把配置与编译场景交给工作进程，后者不再按路径重选。每个模型加载者（包括批量推理）
分别核验自己实际使用的字节。重置不刷新选择，替换需发起新的训练调用。
摘要核验不授予模型反序列化权限，也不等于恢复训练会话。

## 边界

初始课程 stage 0 在环境首次 reset 前应用。未声明的覆盖字段是可选的；
已声明的字典必须成功应用（空的 randomization 字典表示清除覆盖）。非法值、
不支持的方法或部分应用失败会终止启动，并关闭环境和实验锁。成功应用的设置
写入实验目录下的 `curriculum_stage0.json`；这份记录表示环境 setter 已接受配置，
不表示后续 episode 已经执行过该配置。

- 这里可以放训练入口的参数解析、实验目录管理、运行时 bootstrap，以及入口侧编排（依赖加载、动作偏置初始化、vec-env 构造接线）。
- 算法、policy、vec-env 的*实现*仍留在 `python/rl/`；本包只负责选择、构造与摘要打印，不要把实现复制进来。
- `train.py` 对维护中的 execution 配置执行 fail-closed 的 `runtime.world_batch_vec_env=true` 校验。

## 检查点发布与选择

`train.py` 的周期、最佳 EMA、最终和中断保存只写 ZIP 和必要的发射决策伴随文件。
非有限值探针中止时另存诊断回执，拒绝用该回执续训。需要显式交接的生产者可以通过
`prepare_sb3_checkpoint(..., save_kind=...)` 请求 `<模型名>.checkpoint.json`；
已有回执仍按独立选择的摘要读取，普通保存不查找、不信任同名旧回执。

从可信生产端独立取得摘要，向 `train.py` 的 `--resume_path`、`--init_from` 或
`--test_only`、`evaluate.py` 及 `tools/eval/policy_execution_eval.py` 的单模型加载传入
`--checkpoint_receipt_sha256 <64 位小写十六进制>`。多模型用每条 `policy_models` 路线
自己的 `receipt_sha256` 字符串，不能与成员 pin 或共享模型选项混用。发射决策路线仍须
独立提供 `expected_config`。严格路径不在摘要不匹配时回退；`auto` 按回执中的算法加载，
不尝试其他算法。诊断中止回执不可用于加载。省略选项时保留原有可信路径行为，不自动
信任同目录回执。更换保存后须另选新摘要；已载入的模型不受原文件替换或失效影响。

周期、最佳 EMA、最终、用户中断和非有限值探针中止保存共用一条路径。
[SB3 所有者](../rl/policy_checkpoint.py)在内存准备 ZIP，检查 PPO 必需成员与归档完整性，
按发射决策配置生成并核对 v1 伴随清单。需为一份序列化 ZIP 预留内存。
[训练入口](../../train.py)在实验锁内调用[暂存发布工具](../../tools/maintenance/README.zh.md)。
准备失败保留旧文件；安装时发生同步 I/O 错误会尝试回滚，恢复失败时查看报错中的恢复目录。
读写需串行执行，文件对没有崩溃原子性保证。仅保存模型时，旁边已有的清单保持原样。

每次 `learn` 开始时（包括续训），最佳 EMA 选择均为空，保存成功后才记录各成员摘要。
本次没有保存最佳模型，或 `export_best_as_final` 为假时，导出当前模型。
否则按本次记录的摘要重新加载；成员丢失或被替换会在覆盖最终模型前报错。
同目录的历史最佳文件不会仅凭存在就被选中。`interrupted_model` 仍沿用原有自动续训规则，
`nonfinite_probe_abort_model` 仅作诊断证据，不参与自动续训。独立伴随文件接口仍只写元数据。

测试、续训和最佳模型重新导出都由 `load_sb3_policy` 使用同一次读取的文件内容。
`init_from` 只复制策略参数，保留新训练的优化器、计数器、回放数据与 HMoE 门值。
导入权重时，源模型和接收策略的发射决策契约及迁移信息必须一致。源配置指纹需与选定的
回执相符，但新训练可更改与契约无关的设置。续训和测试仍核对已有的完整配置指纹。
文件摘要仅标识内容，加载方仍须信任模型来源；这些文件不代表完整的环境或 World 快照。
