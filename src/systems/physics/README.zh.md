# `src/systems/physics` 边界

`systems/physics` 保存共享物理推进逻辑。canonical air-domain runtime owner 是
`systems/domains/air`。

这里的 ground contact 支持 aircraft/terrain interaction 和通用物理约束，不是 land-domain movement model 或 full ground runtime。

## 允许

- force、instrument、movement、leapfrog、ground contact 等共享 system。
- 对 `components/physics` 和 terrain/ground-contact state 的逐帧更新。

## 禁止

- 定义物理 component。
- mission/tasking 状态机。
- Python binding、facade 或 batch runtime。
- land movement、sensing、fires 或 damage runtime ownership。

## 迁移备注

如果逻辑解释 tasking/command 并转为物理动作，应谨慎划分：DTO 在 `components/command`/`components/tasking`，任务解释在 `core/mission`，物理执行在本目录。

air-only system（aerodynamic state、aerodynamic effect、flight control、
propulsion）由 `systems/domains/air` 持有；旧 `systems/physics/*` air-system include
路径已移除。

## 普通房间温度发布与时间事实

已由 owner 准入的 reference room 仍经固定 native integration stage 产生
typed candidate；`EFReferencePublish` 是唯一的最终温度发布者。
既有 room/recursive-room 准入要求一个完整 binding footprint；不接纳第二
producer 或隐式合并策略。在实际 pipeline 中，flow/integration 拒绝已经
产生的竞争 candidate。各依赖温度 stage 检查已采样温度、publication index、
前一个 interval 和实际当前 window 与已提交状态的一致性。最终 stage
验证所有 candidates 后才一起写入温度、index 和最后发布 interval。
被拒绝的工作不发布新事实，并沿用既有 package failure latch；这不表示
对任意 native 写入或更晚执行阶段进行回滚。

`ThermalState::last_publication_interval_seconds` 在 initializer（index 为
零）时不存在，否则为最后一次成功发布实际使用的有限正 interval（秒）。
`per_second` 是已钉住的数值速率单位，native owner 仍在每个已准入的
固定步长 window 推进一次。消费者可按自身按需观察 cadence（例如每隔一次
发布）读取已提交状态，而非成为第二状态 owner；保留的 detached reading
不会随源推进。上述 metadata 不引入第二 scheduler、自适应步长、任意
writer 替换、runtime snapshot transfer 或跨无关 owner/lifetime 的有效性承诺。

Thermal 与 motion workspace 都保留采样时的 immutable model/binding、源值、native
timestamp 和 interval，作为可丢弃的前置事实。依赖 stage 与最终 publisher 拦下配置变化、
同 index 源值变化、native pose/velocity projection 变化、异窗候选和竞争贡献。
进程内 publication high-water mark 阻止同 native timestamp 的第二次提交；reset 清除该值。
采样打开窗口，仅成功发布才会关闭，reset 同时清除此标记。[原生 World codec](../../core/engine/README.zh.md)
将最近发布时间和时钟一起恢复并重建空工作区；打开或已失败的窗口不是可用检查点。
Closed v1 graph/header identity 及固定 phase/function mapping 不变；历史 `stateful` workspace
注解继续保留，实际 persistence 由 `clock_policy.state_scope`、persistent shards 与显式
one-window feedback 区分，独立于 `per_second` 数值单位。

成功 terminal publication 仅完成本 reference population。校验失败不提交本 owner candidate；
任意可信 callback 写入以及更早／更晚 owner 均在边界之外。发现外部源写入不会撤销该写入，
也不建立 whole-World rollback。

## 重力与推力贡献的发布

`ComputeForces` 不依赖指令即可计算重力，推力仍取决于主控输入。总质量无效或非正时
仍跳过该项，不补造质量或指令。系统先在本次调用中准备所有匹配对象的力，再统一写入
`ForceAccumulator`，保留原有力矩并叠加已有力。若实际使用的姿态、推力或原有力含非有限值，
或计算结果溢出，则记录失败，本系统不发布任何候选结果。

执行中或失败后，宿主阻止重试、原生状态转移及直接执行和跟踪；回合重置会清除故障并
退役旧实体。此边界不回滚已执行的 `ClearForces`、其他贡献或积分，也不涵盖升阻力、
接触、感知与毁伤。[发布测试](../../tests/test_force_publication.cpp)覆盖跨表晚期失败、
溢出、既有输出保留、重力与推力叠加、转移、重置及 facade 隔离；
[原有测试](../../tests/test_force_system.cpp)保留无指令重力与冻结力积分的兼容性检查。
这些数值检查不代表力学标定。
