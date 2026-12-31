# `src/systems/domains/naval` 边界

`systems/domains/naval` 保存舰艇、潜艇和舰载航空 token-level runtime 的每 tick 推进逻辑。这里消费 `components/domains/naval/platform`、`components/command` 与基础运动组件，但不拥有 mission/tasking 编排或 facade。

这是 active naval runtime slice，不是占位目录。它仍受限于平台运动、舰载航空
token、OTH relay 与 naval weapon-release hook；tasking/contact evidence 通过
contract/facade packet 暴露，而不是由这里持有为完整 N4 mission runtime。

## 允许

- 舰艇/潜艇运动与朝向、速度、深度更新。
- 海况、耐波、站位保持等 naval platform per-frame mutation。
- 舰载航空发收舰与 OTH relay 的 token-level runtime 调度。
- 调用共享 weapon release service 的 naval mission-command weapon-release hook。

## 禁止

- 定义 naval platform component 或 command/tasking DTO。
- mission reward、termination、scenario 编译或 episode transition。
- Python binding、facade、训练脚本或多 world owner。
- 把舰载航空 MVP runtime 扩展成未冻结的大型 mission 编排层。
- 持有 N4 contact evidence、tasking packet 或 pre-fire diagnostics export。

## 当前文件

- [ship_motion_system.h](ship_motion_system.h)
  - [实现](ship_motion_system.cpp)先为全部水面舰艇计算速度、航向、海况阻力与站位保持，再统一发布。
- [submarine_motion_system.h](submarine_motion_system.h)
  - 声明潜艇motion及native lifecycle fence；
    [实现](submarine_motion_system.cpp)通过population-private candidate更新速度、航向、深度。
- [embarked_air_ops_system.h](embarked_air_ops_system.h)
  - 舰载直升机发收舰与 OTH relay token-level runtime。
- [naval_mission_weapon_release_system.h](naval_mission_weapon_release_system.h)
  - 接入共享 weapon release service 的 naval mission-command weapon-release bridge。
- [naval_logistics_system.h](naval_logistics_system.h)
  - 抽象 stores 转运的海上航行补给推进逻辑。

## 依赖方向

本目录可以消费 `components/domains/naval/platform`、`components/command`、`components/basic` 和必要的 `core/interfaces`。它不应依赖 `runtime/facade`、`interfaces/python` 或训练/场景 glue。

## 水面舰艇运动的发布边界

`ShipMotion` 保留原有纵向阻力、Nomoto 转向和转弯减速模型，以及手动操纵、海军指令、
上一步损伤和环境海况的优先级。系统先复制本次参与的全部舰艇，再查询环境和计算运动，
最后检查所有写入目标并统一更新位置、速度和角速度。移动编队参考舰的位置来自上一次
发布，不随 ECS 表的遍历顺序变化。

物理状态缺失、非有限输入或结果、环境查询异常都会阻止本次舰艇发布。内核阻止失败后
重试、直接执行、跟踪和原生状态转移；回合重置退役旧实体后清除故障。该边界不回滚时钟、
其他系统或外部查询副作用。接收方仍需独立加载相同的外部目录，分支不会隐式获取它。
[发布测试](../../../tests/test_ship_motion_publication.cpp)覆盖跨表计算、故障恢复和独立延续。

## 潜艇 publication 边界

`SubmarineMotion`保留原bounded kinematic速度/航向/深度law、previous damage、显式optional
bathymetry policy、native interval及direct-system fallback，不替换为ship Nomoto或full
hydrodynamics。Owner在查询Environment前复制全部bound platform、physical input、consumed
intent/damage和policy，provider只观察先前完整物理及diagnostic publication，不见逐艇advance
或提前reset的policy record。

全部计算、query、string准备和target验证在publication前完成。唯一terminal pass仅复制现有
pose/velocity/diagnostic scalar并noexcept swap已准备string，不再allocation/query/callback/
structural mutation/notification。缺失physical binding、非finite consumed motion input、invalid
candidate及child抛错会latch，当前invocation不发布任何潜艇。Copy失败仍drain iterator，抑制的
callback主动finish iterator；异常不穿出Flecs。`UnknownBathymetry`、`InvalidPolicy`、
`RejectedTrajectory`仍为可观察的conservative outcome而非execution fault。Absent/disabled
policy和mobility-kill coasting保持原行为。

Latch为callback-private health，不是serialized solver state。Kernel step/direct stage和native
export/restore拦住active/failed owner，retry在clock advance前停止。现有batch owner执行quarantine，
episode reset先retire SimObject再清latch。Healthy scalar-only潜艇通过原independent native branch
继续，不新增receiver bathymetry resource/catalog获取。见[行为测试](../../../tests/test_submarine_bathymetry.cpp)。

此barrier只覆盖SubmarineMotion physical/diagnostic publication，不回滚整step：clock、ship及其他
stage可能已推进，child service side effect不compensate。Service仍是trusted serialized non-mutating
query，不是concurrent/reentrant World writer。无generic Dynamics executor、multi-owner transaction、
已校准hydrodynamics或new schema。

## Bathymetry 验证边界

`SubmarineBathymetryPolicy` 默认关闭，默认环境返回 `Unavailable`。native opt-in
测试覆盖两种独立实现的合成查询：整个步进段内的浅滩最小值，以及线性海底斜坡。
这验证消费者对不同 provider 的兼容性，不代表真实水深数据已经可用。
与其他 native 变更集成后，提升此切片前必须重新计算 state-transfer migration digest，
并在合并后的同一提交上运行默认 composition、host state-owner roundtrip 和 host/batch
parity 验证。单个 PR 的绿色检查不能代替该集成证据。
