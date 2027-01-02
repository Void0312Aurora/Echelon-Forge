# ADR：已解析实验输入锁与可比性

语言：
- 英文规范页：[resolved_experiment_input_lock_adr.md](resolved_experiment_input_lock_adr.md)
- 中文配套页：`resolved_experiment_input_lock_adr.zh.md`

Document kind: `standard`
Lifecycle: `proposed`
Canonical: `docs/architecture/standards/resolved_experiment_input_lock_adr.md`
Owner: `architecture/experiment-contracts`
Last verified: `2026-12-03`

**状态：** 可选的静态/资格验证投影；native composition 与 RunReceipt authority 仍是权威。

当前资格验证构建器通过 Experiment 的
[`resolve_experiment`](../../../python/experiment/definition.py) 计划取得已注册的 config base 和
evaluation protocol。共享声明与引用绑定返回精确的 owner ordinal，由 owner 从冻结快照组合 config。
未注册的资格验证 candidate 可在不注册定义的情况下解析。这只是静态输入投影，不创建 receipt，
也不证明普通 matrix 执行。

新增可选的 `ResolvedExperiment` 投影，只引用而不重算或替代现有 native composition identity、
realized scheduler topology evidence、RunReceipt 和 ledger。区分 experiment intent、解析后的
输入闭包、native admitted composition、run receipt 和 comparison profile。输入锁记录 scenario/
content/platform/force/mechanism/policy 引用、版本、evaluation protocol 和生效 seed policy，
并标记 claimed/admitted/observed/referenced。

生命周期分为两个证据时刻：运行前 input lock 冻结意图和依赖闭包，不能包含运行完成事实，
也不能创建 RunReceipt；运行后的 evidence join 只引用 owner 产生的 native admitted composition、
realized scheduler identity 和 RunReceipt/status。experiment 层不重算或替代这些 native hash。

规范化 identity 使用逻辑 ID、版本、规范化 JSON 和依赖闭包；键顺序及 import 遍历不应改变语义。
ScenarioCompiler 在 owner 读取边界捕获每个 source/import/selected-resource occurrence 的摘要，并保持历史依赖 profile：
按读入时 canonical target 的后缀选择历史 profile：`.json` 为语义摘要，其他后缀为原始字节摘要。
occurrence 拼写/角色与 canonical identity 分开保留；同一 canonical target 的一致事实合并投影，
摘要或 profile 冲突则报错，不覆盖旧行。root `ScenarioRef` 仍表示语义 JSON，即使 `.json`
别名指向其他后缀；root 语义摘要与 target-profile 依赖摘要都来自同一次实际读取。
lock 投影使用这些不可变事实。新鲜度检查可重读当前路径以验证选择，但不会用重读结果替换历史产物的摘要。
普通选定 World bundle 路径将实际 manifest/product snapshot 记录为 `resource` occurrence，
沿用同一 lock digest profile；独立选择的 bundle raw pin 另存为 scenario provenance，
资源解释和 native admission 仍由既有 owner 负责。
`compile_data` 的 `source_path` 仍是诊断 provenance，不会伪造文件读取事实；严格投影拒绝 inline
或仅有标签的 root。资源缺失/过期、编译事实不完整、schema 不支持和 native identity 不匹配时禁止声称完全可比。
失败或 state-unknown 批次必须与成功样本隔离；声明式 composition 不等同于 Flecs realized topology。首个证明采用
不运行的 Air experiment，保持现有 Experiment、report、matrix 和 RunReceipt 默认行为不变。

可比性矩阵如下：

| 情形 | 结果 | 原因 |
| --- | --- | --- |
| resolved lock、native identity 和完整成功 receipt 都相同 | `comparable` | 所有影响真值的输入与实际执行证据一致 |
| comparison profile 明确允许的 policy-only 或 mechanism-only 变化，其他证据相同 | `conditionally comparable` | 变化轴已声明，必须单独分析 |
| 隐藏的 content、native manifest、executable graph 或 realized topology 不同 | `incomparable` | 未声明的真值变化破坏比较 |
| 生效 seed 集合不同 | 除非 profile 明确允许，否则 `incomparable` | seed identity 改变采样实验 |
| WorldBatch 部分失败、失败或 state-unknown | 与成功样本 `incomparable` | #251/#210 不证明同步成功 |
| host mode 不同或缺失 | `incomparable` | dark/shadow 引用不证明生产执行路径 |
| 只引用锁文件，未观察到锁内语义的实际执行 | `incomparable` | 持久发布引用不等于完整实验执行 |

首个证明只证明静态 lock 构造，不证明运行重现性、native receipt 等价性或 host 持久发布。

## 方案比较与实现检查点

方案比较以英文规范页的 Option comparison 为准。

[训练入口](../../../python/training/README.zh.md#选择训练场景)可通过 `runtime.production_evidence.resolved_input_lock_path`
或原有的 `runtime.resolved_input_lock_path` 选择完整投影。证据对象中的其他字段不会遮蔽直接路径。
两个路径同时出现、显式空值或非对象证据均报错；两者都省略时沿用普通路径选择。
[Leader 工厂](../../../python/training/README.zh.md#锁定-leader-工作进程的输入)通过既有的依赖映射读取
`leader_execution`，向工作进程交接准入的场景和独立的执行配置。共享 WorldBatch 要求同一份准入编译产物。
父进程启动前检查冻结 ZIP 及所需伴随文件，各加载者再核验实际消费的字节。
该路径不改变 v1 锁格式，也不替外层学习器选择检查点。

预检核对有效配置、种子、世界数（非槽位数）、环境设置、根场景及完整的场景依赖子集。
未启用发射决策迁移时保留原配置的字段形状，其他所有者的引用仍由各自负责。
`execution` 和 `cooperative_execution` 工厂分别将准入的同一份 `CompiledScenario` 交给
`WorldBatchVecEnv` 和 `CooperativeWorldBatchVecEnv`；二者都在原生构造前核对来源与新鲜度。
场景建立、各槽位重置及初始动作偏置共用该选择。预检比较规范目标，但编译时保留调用方传入的根路径，
以便发现别名重新指向。预检与构造之间，时间戳或所选内容变化都会使交接失效。即使时间戳相同，
按路径新选择或训练准入也会在 v1 依赖检查之外逐项核对 World 清单与载荷的原始字节。
仅增删 JSON 空白可能保持历史语义投影相等，却使 World 精确选择失效。v1 文件格式和仅检查存在性的
前置条件保持原样。见[训练工厂交接用例](../../../tests/training/test_training_input_lock.py)。这不是文件 lease、
RunReceipt 绑定或完整 continuation；其他只接收路径的 runtime 入口没有因此自动获得该准入。

输入身份已深冻结，并与后续 native 证据分开；场景依赖复用 ScenarioCompiler，并在文件依赖时间戳之外校验已编译语义快照。已实现 topology 与声明 graph 身份分开。evidence join 会保留 host receipt identity、backend system-graph digest、native validator evidence digest 和 durable acknowledgement；native adapter 提供同一绑定时，冲突会 fail closed。新增的 file-bound helper 会先读取 host 发布的 canonical RunReceipt，拒绝非 canonical bytes 后再调用现有 validator，不会合成 receipt。可比性要求绑定的已校验 RunReceipt 和完整 outcome；合成 receipt 契约夹具仍保留；下面的 native receipt-reference 检查点只证明本地发布及重新读取，完整实验执行与生产 wiring 仍待验收。

> **当前支持边界：** 以下检查点记录的是 dark host 搭建层退役前的历史执行，参见
> [架构概览](../overview.md)。当前受维护的 CMake 构建图及生产 wheel 均不提供
> `ef_runtime_candidate_py`，不能将其视为当前可运行的 receipt-reference 或训练入口。
> 保留历史证据及 Receipt / association 契约要求，不得由旧扩展名称推断当前 native 执行支持。

native provenance source 新增可选的 `resolved_input_lock_path`，按 experiment owner
提供的 JSON 原始字节计算 digest，不重定义其 canonicalization，也不据此准入 scenario。
文件 ledger 在 admission、finalization 和 receipt 读取时验证可选锁 blob；缺失时拒绝
admission，运行中 source 变化时将宿主 receipt 标为 failed，后续 blob 丢失也会拒绝读取。

受限子进程复用 dark `RuntimeKernelCandidate`、native RunRecorder 和文件 ledger，引用
第一个 Air matrix 的编译输入锁，生成 native Aircraft、推进三步、关闭宿主，然后由只读
ledger owner 重新读取真实发布的 receipt。release/rollout 输入仍是资格夹具，不证明生产
信任或签名。此探针没有执行完整 Air 实验；明确
报告 `input_lock_semantics_executed=false`，因此比较会拒绝它。完整可比性还要求 owner
观察到语义执行为 true，且双方 `host_mode` 非空并一致；intentional input axes 不能越过
这些执行边界。

candidate 新增默认关闭的 topology 持久化选项：在关闭前调用现有 kernel owner，保存该次
运行的 realized CPU topology 原始 JSON，作为 run-retained 输出 artifact 由 receipt 引用。
它与不可变 composition seal 分开。ledger 重新读取时拒绝缺失或篡改的 topology bytes；
file-bound evidence join 在声明 topology artifact 时要求提供对应文件，核对 receipt 中的
digest、size、media、retention 及 native topology identity。这证明该单世界探针的同次
运行证据。完整 Air 执行准入、生产 wiring 和外部持久可用性仍待验收。

第一个 Air matrix smoke 要求 CUDA；Windows 开发环境仍为无 CUDA build，但维护中的
HEI checkout 有 RTX 3090 和声明配置所需的 PyTorch CUDA runtime。2026-10-22，HEI
通过现有 Python `WorldBatchVecEnv`/`RuntimeFacade` 路径，完整执行了注册的
`air_combat_1v1_f16c_scripted_red_world_batch_smoke_v1` 512-step smoke 配置。这是实际
Air 训练执行证据，但该运行尚未在现有 native RunReceipt 边界绑定 resolved input-lock
digest，也尚未重新打开该训练运行的 durable RunReceipt。因此它只能证明执行链可运行，
不能满足 #239 可比性门槛。历史 dark candidate 是独立的 receipt-reference 探针，不能替代
维护中的训练路径。

同一 HEI 环境也补充了 #239 要求的首轮 repeat/A-B 证据：使用 seed `239` 再次执行同一
注册配置并完成 512 steps；随后只替换 policy 为现有的
`SquashedMultiInputPolicy`，完成同样的 512-step 预算。两次运行都生成了正常训练
checkpoint 和 final model，但都没有在 native RunReceipt 上绑定，也没有重新打开 durable
receipt。因此它们证明了执行可重复性和可执行的 policy-only 对照面，仍不能证明可比性或
生产验收。

### 世界身份关联

世界数量相同不能证明 outcome 的 index 对应 receipt 中的世界。默认关闭的
`persist_world_scope_binding` 选项在关闭前读取实际 `RuntimeWorldRef`，沿用 native
candidate 向 RunRecorder 绑定身份的同一个 formatter，保存
`runtime-world-scope-binding` 输出 artifact。保留原有 boot、incarnation、world ID 和
world generation 含义，不用 composition instance ID 替代 receipt ID。启动前取消的
candidate 不声称存在已发布世界。

join 要求每个 expected outcome index 都有明确关联、世界身份唯一且与 receipt 一致，
并核对 host boot、incarnation 和 world epoch。关联缺失时，即使 receipt 与汇总 outcome
都为 completed，也保持 `unknown`。file-bound 关联声明还必须提供 receipt 所引用的
artifact bytes 及其匹配的 metadata。比较会重新检查保存的 scope 和逐世界完成覆盖；
不会按 receipt ID 排列顺序推导 index。已验证真实 native 单世界发布及新进程中的
blob 丢失/篡改；双世界映射测试仍是合成 owner 契约夹具。这不证明 batch 逐世界 commit、
生产信任或生产多世界准入。

历史原型资格验证记录（`docs/architecture/work/issues/rfc_qualified_composition_implementation.md`，已于 PR `#355`–`#358` 归档至 Git 历史）可通过 `git log` 查阅。Lifecycle 仍为 proposed；此检查点不代表 owner 批准或生产准入。


### 显式启用的原生训练 RunRecorder

`EF_ENABLE_TRAINING_RUN_RECORDER` 默认 `OFF`。静态 `ef_facade` 和共享
`ef_facade_backend` 使用相同的 facade 钩子，仅 `ON` 链接现有原生
RunRecorder。默认构造、RunReceipt v1 字段、规范化与普通执行行为保持原有契约。
`RuntimeFacade.training_run_recorder_enabled()` 返回构建能力；关闭构建中显式
构造或重开 recorder 会抛出 `training_recorder.disabled`。

启用构建下，执行型 WorldBatch 训练工厂通过
`runtime.run_recorder.enabled=true` 选择原生录制。配置提供 `run_id`、
`writer_id`、`ledger_root`、`header_path`、`receipt_template_path`、
`resolved_input_lock_path`、`run_receipt_path` 与 `execution_sources`。
投影路径保存完整的预运行实验文档；
`execution_sources.resolved_input_lock_path` 保存独立的规范 input-lock payload，
其原始字节 SHA-256 等于锁身份。两种路径必须不同。其余 execution sources
沿用现有 plan、request、package、wheel 与 build/ABI owner facts。
模板提供 authority 绑定，当前进程测量、生命周期、结果和终态由原生 owner 填写；
测试 authority fixture 不构成生产信任。

Python 在构造运行时前验证有效配置、依赖闭包、环境、世界数量、种子与两种锁文件。
`run_recorder` 和 `production_evidence` 是不参与执行配置比较的传输设置。
原生构造再次检查摘要、配置、种子、世界数量与正数 `total_timesteps`，使用现有
PlanCompiler ledger 角色持久化输入，并在创建世界前准入 journal。
各世界种子为所选种子加索引，拒绝 uint32 溢出。原生观测保存真实 episode seed、
世界/episode generation、state/RNG 摘要与 batch generation。
步数预算为 `ceil(total_timesteps / n_envs)`；算法 rollout 取整或现有评估步骤造成的
额外已提交步骤也会记录。这不表示优化器收敛。

facade 负责进程 boot 身份、唯一 incarnation 以及世界索引到 receipt 世界的显式关联。
composition instance ID 仍属于 composition 证据。`bind_runtime_scope` 要求有序、
唯一、非空的 world/episode/request 身份，允许空 entity 集，只接受身份单调增加和
十进制 epoch 不回退。owner 改变、身份丢失、generation 缺失以及 shrink/regrow ABA
替换均会阻止完成。现有单世界绑定方法保留原有契约。

每次 step 前后检查完整健康的世界覆盖、composition、实际 CPU topology 和 episode
generation。完成前重测输入与进程来源，核对已提交预算，持久化
`runtime-cpu-scheduler-topology`、`runtime-world-scope-binding`、
`runtime-training-observation` 与 `runtime-training-validation`，随后记录原生结果、
drain、shutdown、reclamation 及既有 durable RunReceipt。executable graph 和
system-contribution 摘要分别保留各自含义。reset/setup、投影、generation、输入或
module 漂移、预算不足和放弃运行均不能产生 completed receipt。成功终结后的 finish
幂等；不确定的终结写入不能宣称成功。

`WorldBatchVecEnv.close()` 原生终结后使用 `ReadOnlyAuditor` 重开 ledger，将原生
规范 receipt 的原字节原子导出到 `run_receipt_path`，再验证 observation，并经
`join_run_receipt_path` 关联实际 topology 与 scope artifact。Python 不生成 receipt
或完成事实。receipt/input/artifact 缺失或损坏、失败终态、run/lock 身份和 topology
不符都会拒绝关联；清理逻辑仍会执行。结果位于 `resolved_training_run`。

重复比较要求完整的原生身份与世界覆盖。显式 `policy` 比较轴只允许配置中的
`policy`、`policy_kwargs` 差异，其余配置仍必须一致。测试覆盖有界 CPU WorldBatch
执行、两种构建和证据拒绝；生产 release 授权与外部持久可用性仍需独立门禁。

### 已注册 Air CUDA 矩阵实测、重复与策略 A/B 对比及开销度量（2026-12-03，Issue #239）

为避免 Python/PyTorch/SB3 训练进程在构造 `RuntimeFacade` 之后才延迟 `dlopen` CUDA/NVML、
Triton、NumPy FFT、TensorBoard 与标准库 C 扩展从而在结束校验触发 `training_recorder.input_drift`，
`build_execution_world_batch_vec_env()` 仅在启用 `runtime.run_recorder.enabled` 时、且严格先于
`RuntimeFacade` 构造调用 `warm_training_recorder_process_modules(deps)`；原生
`RuntimeTrainingRunRecorder::prepare_finish()` 中的 `observed == admitted` 闭环校验完全保留，
并在 RunReceipt 中如实记录实际加载的 CUDA/运行时依赖集合。

在 CUDA GPU 主机（`HEI`，NVIDIA RTX 3090，PyTorch `2.5.1+cu121`，Python 3.13.5，
`-DEF_ENABLE_TRAINING_RUN_RECORDER=ON`，基于合入 PR #344 序列化修复后的 `main`）上，通过既有
`train.py` 入口运行已注册矩阵项 `air_combat_1v1_f16c_scripted_red_world_batch_smoke_v1`
（512 步，seed `239`，CUDA）完成 4 组实测：

- `baseline_unrecorded`（`HierarchicalMoEExecutionPolicy`，未录制）：耗时 **18.304 s**。
- `recorded_repeat1` / `recorded_repeat2`（`HierarchicalMoEExecutionPolicy`，启用录制）：
  均以 `terminal_state="completed"` / `joined_status="completed"` 终结，输入锁摘要一致
  （`50cda138558d5cde...`），耗时 **122.077 s / 122.713 s**（均值 **122.395 s**），ledger 体积
  **1,584,955 B / 1,584,987 B**（均值 **1,584,971 B**），只读 reopen+join 延迟 **114.14 / 124.89 ms**
  （均值 **119.52 ms**）；`repeat_vs_repeat` 比较结果 `comparable=True`、`differences=[]`。
- `recorded_policy_ab`（`SquashedMultiInputPolicy`，启用录制）：`terminal_state="completed"`，
  输入锁摘要 `8459a1576920b699...`，耗时 **120.149 s**，ledger **1,590,066 B**，reopen+join
  **113.13 ms**；严格对比 `comparable=False`（`["config", "policy"]`），声明
  `intentional_axes={"policy"}` 后 `comparable=True`、`differences=[]`。
- **开销与可逆回退**：开启逐 step 世界序列化摘要与持久日志写入后，相对 512 步未录制基线增加
  **+104.091 s**（约 **203 ms/step**）与均值 **1.51 MiB** ledger 存储（约 **3.1 KiB/step**）；
  功能保持默认关闭（`-DEF_ENABLE_TRAINING_RUN_RECORDER=OFF` 与 `runtime.run_recorder.enabled: false`），
  常规训练路径零额外开销且可随时回退。

### Receipt 投影字段所有权、信任边界与开销审计（Issue #296）

围绕 Issue #296 完成了字段级所有权盘点、单源收敛、信任边界分层以及开销与对抗矩阵验证，
全程不放宽 #251 的 fail-closed 未知状态语义：

- **字段级单源收敛**：`input_lock` 仅表达运行前规范输入身份；`native_runtime` 仅保留原生
  composition/topology 摘要与观测事实，新生成的关联投影不再重复拷贝 `receipt_binding`、
  扁平 receipt 字段或 `receipt_world_bindings`（仅在旧适配器输入存在时经
  `_validate_native_receipt_projection` 交叉核验一致性）；全部 receipt 绑定、world 作用域与
  #251 outcome 单源存于 `completion_evidence`。
Experiment 的 `load_resolved_input_lock_path` 只读取 canonical、未 join 的 v1
projection，要求恰好七个字段（`schema_version`、`status`、`experiment_ref`、
`intent`、`input_lock`、`native_runtime`、`provenance`）。历史 joined 值仍可通过
`ResolvedInputLock` 领域构造器和输入摘要读取，但未 join 文件读取器不接收额外的
`completion_evidence` 字段；反序列化不会恢复进程内 receipt 校验标记。
InputLock 和 RunReceipt 文件传输保留紧凑 UTF-8、码点键排序、有限 Python 数值拼写和
未经归一化的文本；Runtime receipt 校验器独立验证 Authority-v2 带 framing 的 payload
身份。两种编码不可互相替换。

- **信任边界分层与防伪造**：文件读取统一经 `_load_canonical_receipt` 执行规范字节校验；
  `ResolvedInputLock` 增加非序列化的进程内 `_validated_receipt_sha256` 来源标记，任何直接构造
  或反序列化伪造的 `status="completed"` 对象若未经 owner `join_run_receipt` 校验，均在
  `compare_resolved_input_locks` 被拒绝。
- **实测存储与延迟（2026-12-03，Windows 11 / CPython 3.12，注册 Air 矩阵锁 + 5,986 字节规范 receipt）**：
  - 规范投影体积由 **4,795 B 降至 3,975 B（减少 820 B / -17.1%）**；
  - `join_run_receipt` 中位延迟 **1.6476 ms**（含完整 `validate_run_receipt`）；
  - `compare_resolved_input_locks` 中位延迟 **0.0327 ms**（直接读取不可变 `document`，避免深拷贝解冻）；
  - `project_native_composition_evidence` 通过 `dict.fromkeys` 对重复世界 topology JSON 去重校验
    （保持完整世界数量覆盖），在 4 / 16 / 64 世界下中位耗时分别由 0.2809 / 1.1122 / 4.9074 ms
    降至 **0.0715 / 0.0732 / 0.0893 ms（加速 3.9x / 15.2x / 55.0x）**。
- **对抗拒绝矩阵**：`tests/experiment/test_resolved_input_lock.py` 完整覆盖伪造 `completed`、
  篡改世界身份/顺序、篡改 topology 摘要、缺失/损坏 artifact、部分失败 batch、receipt 与锁摘要不符
  以及陈旧 host boot/incarnation/world-epoch 代次等负例。英文完整所有权表见
  [resolved_experiment_input_lock_adr.md](resolved_experiment_input_lock_adr.md)。

ADR 生命周期保持 proposed。
