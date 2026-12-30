# `python/` 层职责

`python/` 不是杂项脚本目录，而是 C++ runtime 之上的 Python 支撑层。它承担场景编译与落地、训练回调、RL runtime 适配、world model 支持，以及测试运行时辅助。

维护中的依赖关系示意如下（箭头从消费者指向依赖）：

```text
python/rl/runtime（显式装配 world_batch Provider）
  -> python/simulation（中立 Provider 注册表）
  -> gym_envs（基础 Gym 包装与辅助）
python/simulation/facade_batch（不依赖 RL）
  -> ef_py + python/scenario/{compiler,runtime}
```

原生运行时仍持有权威状态。训练/评估显式选择 `backend_id="world_batch"`；无 RL 场景默认 `facade_batch`。

## 允许

- 训练入口需要复用的 Python 运行时支持模块。
- 场景编译、world layout 落地、mission observation 维度约定。
- RL runtime、vec-env、policy algo、tasking glue。
- 训练时回调、benchmark helper、contract runner 支撑。
- world model / offline dataset 相关的纯 Python 组件。

## 域状态口径

- air/execution 仍是最成熟的 Python runtime 路径。
- cooperative/common 是 shared runtime、tasking 与 policy orchestration 的集成主线。
- active execution training/eval parity 以 runtime-facade / world-batch adapter 为中心；旧 raw `UniversalEnv` 兼容壳已退休。
- naval 已有受限的 tasking/profile/runtime 路径，包括 N4 stationing 与 contact-evidence plumbing；不要据此解读为完整海上仿真层。
- ground 的 `python/rl/ground/` 已提供受限单兵移动、地形效果和武器/毁伤验证所用的原生探针与 Gym adapter；这并非生产级 Ground `WorldBatch` 训练运行时，也不代表通用感知或完整陆战能力。

## 禁止

- 把一次性人工诊断脚本直接堆到 `python/` 根目录。
- 在 `python/` 根目录里重复实现 `gym_envs/` 已经维护的环境职责。
- 为了兼容旧路径，继续新增扁平单文件入口而不进入已有子域。
- 在这里放置需要长期维护的 C++ binding 逻辑；那应留在 `src/interfaces/python/`。

## 子目录约定

- `architecture/`
  - 供架构验证复用的信息层与消费者分类声明（`information_layer.py`、`consumer_classification.py`）。
- `composition/`
  - 仅依赖标准库的快照、声明元数据/owner 序号、精确引用绑定、有限依赖排序、两个固定复制域的 overlay、existing-only 路径和命名身份编码机制。领域准入、callable 存储、profile 选择及执行仍归各 owner；现有可变 host 注册表只共用私有键机制。
- `runtime_contracts/`
  - 纯标准库 Authority 和 RunReceipt 语义验证、命名身份／framing、kind/domain/media/writer 与不可变字段声明，生成受版本控制的 schema 和 native 元数据。显式 qualification 适配与生产准入分离；Experiment 拥有 input-lock 文档。
- `content/`
  - 平台蓝图、能力包与单元挂载底板辅助模块。
- `mechanisms/`
  - 类型化机制端口契约以及受限参考物理/空域感知/地面效应图定义。
- `tasking_contracts/`
  - [决策调度器](tasking_contracts/common/decision_runtime.py) 的 `clock_s`、`observation_version` 是本次轮询的时间和输入标签；`decision_clock_s`、`decision_observation_version` 才是产生所用动作的那次决策。沿用动作不会刷新后两者，同一时刻重新决策则产生新的 `decision_index`。原始标签和时钟随受支持的 Air/Joint 交接保存；Joint 意图必须与它们一致，接收方仍在当前时间独立授权。缺少原始标签的旧缓存须重置或重新决策，不能借用本轮观察补写历史。
  - Air 执行报告将决策、步进前和步进完成的时钟分开。报告角色可显式选取 `decision_clock_s` 数值字段；未授权的字段和原始观察版本字符串不会通过 Policy 投影。报告时效仍以实际完成观察为准，不保证动作有效或命令获准。
  - 实际投递限定的读取：在信息授权中指定 `delivery_owner=runtime`，只使用该接收实例 `admit_delivered_report` 返回的原始准入对象。每次检查实际 World 时钟和当前权限；副本、另一子 World 的回执或历史接收端都不能代替。省略此选项保留独立的受信历史读取。
  - `AirAgencyTaskRuntime` 只接纳本次执行实际发布的报告，或完整历史中逐序号保留的原始报告。复制字段、重贴来源或将旧报告当新消息重发均不能证明本地执行。授权可独立设置 `max_observation_age_s`、`minimum_confidence`；投递与读取均按观察时间和发布者声明的置信度复核，不推导传感器精度。
  - [Joint 主体所有者](tasking_contracts/joint/agency_lifecycle.py) 的 `has_command_authority` 区分组织权利与端点可用性，`authorize_command` 另查端点。仅脚本 `commands` 边要求无环；支持关系和可达性不授权。主体收件箱拒绝多个来源的冲突，不按到达顺序裁决。排队、待消费和原生路由回调不能用同编号重签替换原授权。历史仅保留失效序号，不转交权利；其余流量由接收端重新准入。已接受任务由领域所有者决定寿命。
  - 跨领域共享的 stdlib-first 指令、任务下达、决策运行时与故障域协议层。
- `simulation/`
  - 中立的 Provider 协议/选择、`facade_batch`、Air/Joint 脚本场景与重放。RL 入口通过实际 owner `python.rl.runtime.simulation_provider` 显式装配 `world_batch`。
  - [`simulation/composition/`](simulation/composition/) 拥有纯标准库 Runtime manifest、request/catalog lock、profile、plan、evidence、package/provenance 及 producer。Native 独立准入并执行 handoff；[artifact graph CLI](../tools/maintenance/runtime_composition_artifacts.py) 负责仓库 I/O，而非领域准入。
- `scenario/`
  - 打包后的场景编译与运行时主实现，按 `compiler/` 与 `runtime/` 子域维护（另含 `environment_substrate/` 与 `force_package*`）。
- `rl/`
  - Python RL 主线，含 `runtime/`（规范实现 `world_batch/vec_env.py` 与 `cooperative_world_batch_vec_env.py`）、`policy_algo/`、`tasking/`、`planning/`、`profile/`、`ground/` 与 `support/`。
- `training/`
  - `train.py` 主线入口复用的 CLI、bootstrap、实验目录、输入锁、课程与运行时 orchestration 支撑。
- `experiment/`
  - 实验定义契约、矩阵、已解析输入锁与报告信封。
- `testing/`
  - 测试运行时支撑（`suite_manifest.py`、`naval/csg_s2_acceptance.py`），以及 `contracts/` 下的 contract runner 主实现。
- `world_model/`
  - Dreamer、replay、feature、network 等 world model 支撑。
- `models/`
  - Python 侧模型组件，目前主要是特征提取器等训练模型辅助。

## 当前阅读入口

- [scenario/compiler/](scenario/compiler)
- [scenario/runtime/](scenario/runtime)
- [simulation/__init__.py](simulation/__init__.py)
- [tasking_contracts/__init__.py](tasking_contracts/__init__.py)
- [rl/__init__.py](rl/__init__.py)
- [testing/contracts/](testing/contracts)
- [runtime_bootstrap.py](runtime_bootstrap.py)
- [world_model/dreamer.py](world_model/dreamer.py)
- [models/transformer.py](models/transformer.py)

## 当前文件落点

- 根目录
  - [angles.py](angles.py)
    - 无上层依赖的规范角度/航向/方位辅助函数。
  - [artifact_paths.py](artifact_paths.py)
    - artifact 路径解析和 contract / eval 路径归一化。
  - [coercion.py](coercion.py)
    - 无上层依赖的规范标量转换辅助。
  - [env_config.py](env_config.py)
    - 训练配置到 env 设置的解析入口与确定性无随机化覆盖辅助。
  - [composition/values.py](composition/values.py)
    - 共享 JSON 校验/快照及 Tasking 元数据容器遍历；opaque 叶仍为 owner 值，不是任意载荷的深复制。
  - [mission_obs_taxonomy.py](mission_obs_taxonomy.py)
    - mission observation 维度、字段索引、模式枚举。
  - [runtime_bootstrap.py](runtime_bootstrap.py)
    - 规范的 `ef_py` 构建发现与 `sys.path` 导入引导。
  - [training_callbacks.py](training_callbacks.py)
    - SB3 训练诊断、curriculum 与训练期统计回调。
- `scenario/`
  - `compiler/`
    - 场景 JSON 编译、prefab 合并、route / objective / layout 预处理的主实现。
  - `runtime/`
    - compiled scenario 到 kernel/world-batch 的运行时落地、随机化、CSG 回放捕获/校验与 roster 映射主实现。
  - `environment_substrate/`
    - 地形/环境底板导入与投影辅助。
- `rl/`
  - `control/`
    - scripted takeoff / landing / stable-flight 控制器与 wrapper。
  - `tasking/`
    - leader/tasking bridge、air/naval/ground adapter、common-core profile glue。
  - `runtime/`
    - single-world、规范 `world_batch/vec_env.py`、leader-window、cooperative runtime 与 vec-env 适配。
  - `policy_algo/`
    - PPO adaptive KL、custom rollout buffer、policy、HMoE routing。
  - `planning/`
    - coarse route propagation 等规划辅助。
  - `profile/`
    - common 以及 air、naval、ground profile 默认值与推断；ground 仍是 bootstrap 级别。
  - `support/`
    - benchmark、nonfinite probe、SB3 vec-env 兼容支撑。
- `testing/`
  - `suite_manifest.py`
    - 共享的 pytest 与 contract suite manifest 加载及路径解析。
  - `contracts/`
    - JSON contract 执行器主实现，按 `loader_command_chain`、`route_generator`、`unit` 等子模块维护。
  - `naval/`
    - 集成 CSG-S2 验收辅助。
- `training/`
  - `cli.py`、`bootstrap.py`、`deps.py`、`action_bias.py`、`vec_env_factory.py`、`curriculum.py`、`input_lock.py`、`cooperative_policy_dispatch.py`
    - `train.py` 入口侧编排与 bootstrap 支撑。见 [training/README.zh.md](training/README.zh.md)。
- `world_model/`
  - `dreamer.py`, `networks.py`, `features.py`, `replay.py`, `utils.py`
    - world model 训练、网络、特征和数据集支持。
- `models/`
  - `transformer.py`
    - 训练时可复用的 Transformer 特征提取器与观测预处理。

## 问题定位建议

如果你遇到的是：

- “训练配置为什么映射成这个 observation/action/env 设置”
  - 先看 [env_config.py](env_config.py)
- “场景为什么被编译成这种 route / objective / roster”
  - 先看 `python/scenario/compiler/`
- “batch runtime 怎么把 compiled scenario 应用到 kernel”
  - 先看 `python/scenario/runtime/`
- “leader/tasking/HMoE 训练逻辑在哪里”
  - 先看 `python/rl/tasking/` 与 `python/rl/policy_algo/`
- “train.py 为什么进入这个 run 目录、为什么自动 resume、torch 线程怎么定”
  - 先看 `python/training/`
- “训练日志、退化、termination 统计从哪来”
  - 先看 [training_callbacks.py](training_callbacks.py)
- “contract runner 或 eval 为什么解析不到 artifact”
  - 先看 [artifact_paths.py](artifact_paths.py) 与 `python/testing/contracts/`

## 迁移备注

- `python/rl/` 已经按子域收敛，新增 RL 相关逻辑应优先进入对应子包，不要恢复扁平文件布局。
- `python/scenario/compiler/` 与 `python/scenario/runtime/` 是当前主实现入口；旧 `python/scenario/diagnostics/` setup wrapper 已移除，maintained runtime path 应直接导入 `python/scenario/runtime/`。
- `python/testing/contracts/` 是 contract runner 主实现入口。
- 如果后续 `world_model/` 或 `testing/` 继续膨胀，应优先在各自目录内再拆子包，而不是回退到根级兼容文件。
