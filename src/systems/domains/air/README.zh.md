# `src/systems/domains/air` 边界

`systems/domains/air` 拥有 air-domain flight control、aerodynamic state、propulsion
state 以及 aerodynamic force/moment effect 的逐 tick runtime system。这里消费共享物理组件、
command bridge state 与 air-specific tuning/damage state，但这些系统本身不是共享物理 primitive。

## 允许

- 飞行器控制、推进、气动状态、升阻力和气动力矩更新。
- 消费 `components/domains/air/platform`、`components/physics` 以及维护中的 air command bridge。
- 直接影响飞行动力学的 air-specific damage effect。

## 禁止

- force clear、leapfrog integration、ground contact 等共享积分 primitive。
- naval 或 ground platform movement、sensing、fires、damage ownership。
- 定义 ECS component、command/tasking DTO、Python binding、facade 或 batch runtime owner。

## 当前文件

- [aero_state_system.h](aero_state_system.h)
  - 计算 air-relative AoA、sideslip、dynamic pressure 和 Mach state。
  - [实现](aero_state_system.cpp)先准备完整 matched population，再唯一 scalar 发布 AeroState；
    atmosphere callback 只见 prior row，失败/非法输入不发布 candidate。
- [aerodynamics_system.h](aerodynamics_system.h)
  - 施加 air-domain lift、drag、aero moment、stall 和 aircraft damage effect。
- [control_system.h](control_system.h)
  - 将 flight command state 接入可替换 air control model。
- [propulsion_system.h](propulsion_system.h)
  - 推进 jet propulsion spool、thrust、afterburner 和 fuel-basis helper state。

## 已移除旧入口

旧的 `systems/physics/{aero_state,aerodynamics,control,propulsion}_system.h`
include 路径已移除。需要 air runtime system 的代码必须直接 include 本目录。

## 气动状态发布与生命周期

`ComputeAeroState` 保留既有方程、low-speed angle history、canonicalization、stage identity
及 fixed-step cadence。先 snapshot 各匹配 Transform/Velocity/AeroState，再采样选定 atmosphere
provider（缺省仍用既有 standard atmosphere），clipping 前验证实际消费值，发布前复核完整
source/target 原样。Provider exception、nonfinite/invalid consumed input 或 source 变化锁存
owner failure；Flecs iterator 完整 drain，exception 留在 callback 内，native host 在 progress
后报告失败。不 rollback 其他 system 或 trusted callback 副作用；这是 AeroState-only barrier，
不是完整 flight/force-contribution/whole-step transaction。Environment 支持既有 typed wind
State reference 时，实际 Air consumer 在采样前选择、发布前重查同一 source/revision；revision/
epoch 变化或 reference 退休均失败。Legacy provider 无此 optional reference 时不宣称 wind
currentness proof；source identity 不是 grant 或完整 atmosphere-revision contract。

Kernel retry、native export/restore、direct/exact-stage trace 阻断 active/failed owner；episode
reset 退休旧 entity 并清除 health，batch 沿原 quarantine，不宣称 rollback 或 host recreation。
健康 AoA/sideslip/previous-angle history 留在既有 AeroState/codec，private per-call candidate
可丢弃。此 stage 不消费 pressure/temperature，也不新增 weather validity 声明。
[行为测试](../../../tests/test_aero_state_publication.cpp)覆盖多 table、late exception、invalid input、
callback-time source change、failure fence 和独立 reset。更广 Air force/sensing/
damage publication 与 validity 仍各自归原 owner。Direct/trace 首次失败与 callback-time reset
也有独立门禁；zero/low/high-speed history 经原 native codec 到独立 receiver 后比较 future
AeroState，不新增 private solver serializer。

## 推进发布与生命周期

`ComputePropulsion` 先私下准备完整匹配 engine population 的 spool、dry-thrust、afterburner
state，复用原 control precedence、damage-scaled tuning、atmosphere resolver、transient law，
保留 negative independent-lag sentinel、finite command clipping、zero-capacity unmodelled fuel、
empty-reserve cutoff/relight。Stage 在这些有界操作前验证 raw consumed value；density 非负、
temperature 正数。Nonfinite AeroState Mach 仍走显式 finite ground-speed/sound fallback；
pressure/wind 不属此推进 law 的输入，选择 finite AeroState Mach 时也不消费 sound speed。

全部 provider call 完成、重查选定 provider 与 consumed command/config/fuel/kinematic input、
prior Propulsion target 后，才唯一 scalar-copy publication。Source 变化、standard/allocation/
unknown fault 均锁存失败，本 owner 不发布 candidate；其他 stage/trusted callback 效果不回滚。
此处 atmosphere 没有完整 revision 合同，provider identity 不冒充该证明。

Kernel retry、native export/restore、direct/exact-stage trace 阻断 active/failed propulsion。
Episode reset 在退休 entity 前拦 callback-time invocation，再清除 health；facade 沿原可 reset
quarantine。Future spool/AB state 仍在既有 component/native codec，per-call candidate 可丢弃。
[Publication/lifecycle 测试](../../../tests/test_propulsion_publication.cpp)覆盖 late failure、current
inputs、native/facade fence 与独立 future；[数值/damage/fuel 回归](../../../tests/test_propulsion_logistics.cpp)
保持既有兼容证据。这不是 force-sum/full-flight/sensor/damage/whole-step atomicity 或已校准 engine。

## 气动效果发布与生命周期

`ComputeAerodynamics` 现 snapshot 全部匹配 force/AeroState/stall history，以及实际消费的 tuning、
physical surface、damage、gear、pilot、kinematic input；原 coefficient/stall-memory/ground-effect/
air-relative direction/moment 方程在 private candidate 上执行。低 dynamic pressure 与 invalid
reference area 保留原 skip，缺少 optional StallState 仍保持缺少；其余 consumed raw value 在
clipping 前验证，全部 force/coefficient/stall result 必须 finite 后才发布。

Terrain/atmosphere query 只见 prior publication，不见较早 candidate。重查 provider、optional
wind/elevation Field source、consumed input/prior target 后，一次 scalar-copy 发布 force、
AeroState 与原有 StallState。Late provider fault、invalid input、source 变化或 overflow 锁存
failure，candidate 不 partial publish。无 optional reference 的 legacy provider 不证明 Field
revision，更不推导完整 atmosphere revision/物理校准；trusted callback 与其他 stage 效果不回滚。

Kernel retry/codec/direct/trace/callback-time reset 共用门禁，episode reset 退休 entity 并清 health，
facade 沿原可 reset quarantine。Stall duration/progress 仍在原 component/native codec。
[行为测试](../../../tests/test_aerodynamics_publication.cpp)覆盖 prior output、late fault、invalid/
current input、typed source 退休、native/facade lifetime 和独立 stall/recovery future；原 additive
coefficient、wind invariance、surface-damage 回归保留，不代表 full-flight/contact/sensor/damage atomicity。
