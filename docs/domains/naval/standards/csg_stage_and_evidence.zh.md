# CSG 阶段与证据标准

Language:
- English canonical: [csg_stage_and_evidence.md](csg_stage_and_evidence.md)
- Chinese companion: `csg_stage_and_evidence.zh.md`

文档类型：`standard`
生命周期：`maintained`
Canonical：`docs/domains/naval/standards/csg_stage_and_evidence.md`
Owner：`domains/naval`
最后核验：`2026-12-08`

## 目的

本文冻结当前维护中的 CSG 阶段边界，以及提升阶段声明前必须具备的证据。它区分：

- 可执行 runtime 闭环；
- 平台 metadata；
- 历史规划记录；
- scripted/diagnostic adapter。

当前开发基线是 `main@5e7d0306c`，后续隔离开发分支是
`work/csg-s2-aaw`。

## 证据规则

阶段声明必须同时满足：

1. 阶段定义 named/mirror variant 时，两者都在维护中的 runtime 上运行；
2. focused tests 覆盖该阶段引入的每项机制；
3. 场景使用声明的 CPU canonical path 和 fixed-step 设置；
4. 指定 seed 下 replay 或 event evidence 确定性一致；
5. 每个 named-platform 参数都有 provenance 和 claim ceiling；
6. 低阶段 contracts 保持通过；
7. metadata、adapter、diagnostic 和 executable mechanism 分开标注。

数据库字段、OOB 行、replay projection 或 scripted adapter 本身，不能证明
weapon、sensor、carrier aviation 或 learned-policy mechanism 已经存在。

## 维护中的阶段矩阵

| 阶段 | Claim ceiling | 维护中的证据 | 边界 |
| --- | --- | --- | --- |
| CSG-S0 | G0 | group composition、geodetic placement、hull identity、embarked inventory、agent-free deterministic replay | aircraft inventory 不是 live flight deck；OOB 仍为 research-grade/non-authoritative |
| CSG-S1 | G1-G2 | bounded surface transit、guide waypoint、escort station offset、settling/stop、replay/live spectator equality | 潜艇保持 S0 行为；air wing 保持 stowed；不发 combat authority |
| N4 station/screen | bounded tasking gate | `naval_station3`、`naval_screen_station_v1`、contact/report-chain、assignment、ROE 和 station geometry | scripted/diagnostic policy surface；不声明 weapon、damage、kill 或 learned-policy |
| CSG-S2-A/AAW | provisional G3-A | 一个 HVU、一个 DDG、inbound air/missile target；真实 contact/track、authority、mission release、launch/effect、damage、deterministic replay，以及有界 CEC-like shared-track relay 与单脉冲 ASuW (`35`) / ASW 鱼雷 (`37`) / 单架舰载直升机起降周转基础门禁 | 本地因果 AAW 纵切片、一跳 shared-track cueing 及隔离式 ASuW/ASW/helo 基础门禁；完整多平台 CSG-S3 闭环（多舰仲裁、多机甲板周期、损伤驱动重组、校准级 EW/毁伤、RL 训练）仍在当前 claim ceiling 之外 |

`CSG-S2-A/AAW` 是当前 DDG/HVU combat vertical slice 的开发标签。历史
archive 文档也曾使用 `S2-A` 表示 carrier deck-cycle planning；该历史标签
不代表当前已经存在 deck-cycle runtime。

## 当前阶段证据

### S0

- [CSG S0 named scenario](../../../../scenarios/naval/csg/csg_s0_ford_vs_fujian_named_v1.json)
- [CSG S0 mirror scenario](../../../../scenarios/naval/csg/csg_s0_ford_mirror_v1.json)
- [CSG composition test](../../../../tests/scenario/test_csg_group_composition.py)
- `tests/smoke/ci_contract_suite.json` 中的 S0 composition/replay contracts

### S1

- [CSG S1 named scenario](../../../../scenarios/naval/csg/csg_s1_ford_vs_fujian_named_v1.json)
- [CSG S1 transit controller](../../../../python/scenario/runtime/csg_transit.py)
- [CSG S1 transit test](../../../../tests/scenario/test_csg_surface_transit.py)
- [CSG replay runtime](../../../../python/scenario/runtime/csg_replay.py)
- [CSG replay profile test](../../../../tests/viz/test_csg_replay_profiles.py)

S1 是 long-running/nightly surface。相关 Python 测试列在
`tests/smoke/ci_naval_long_suite.json`，由 coverage nightly workflow 执行，
有意与短时 release smoke lane 分离。

### N4

- [Naval observation contract](observation_contract.zh.md)
- [Naval station policy surface test](../../../../tests/runtime/naval/test_naval_station_policy_surface.py)
- [Naval scripted execution test](../../../../tests/runtime/naval/test_naval_scripted_execution.py)
- [Naval station evaluator](../../../../tools/eval/naval_station_policy_eval.py)

### S2-A/AAW 初始纵切片

- [S2-A 场景元数据](../../../../scenarios/naval/csg/csg_s2_a_aaw_ciws_v1.json)
- [S2-A native probe](../../../../python/scenario/runtime/csg_s2_aaw.py)
- [S2-A 场景测试](../../../../tests/scenario/test_csg_s2_aaw.py)
- [S2-A contract](../../../../tests/contracts/unit/naval/csg/csg_s2_a_aaw_ciws_v1.json)
- [CEC-like shared-track relay test](../../../../tests/runtime/naval/test_naval_cec_track_relay.py)

### S2-A/AAW 准入条件

首个 combat slice 必须产生可审计的链条：

```text
contact/track
  -> report and assignment
  -> ROE and engagement authority
  -> MissionCommand pulse
  -> NavalMissionWeaponRelease
  -> actual launch/intercept effect
  -> target or defender damage
  -> deterministic replay and termination reason
```

当前维护的 S2-A 行为检查覆盖 release gates、accepted CIWS intercept、
bounded two-inbound raid、一次 deterministic miss 后的 native leaker damage，
以及 same-seed replay。`NavalCecLikeTrackRelayTests` 另覆盖一跳 Blue DDG
shared-track relay：sensor DDG 报告 confirmed tactical inbound missile track，
第二艘 DDG 无本地 contact 仍在显式 ROE/authority mission pulse 下消耗一枚
VLS；负向门禁覆盖 stale/advisory track、错误 authority、hold/无授权 ROE、
空仓或冷却中的 mount，以及超出数据链范围的 relay；同 seed 下 report timing、
track identity/source/usability 和 mount count 保持一致。Area-AAW 的自动 assignment
现在按 threat band、confidence、range、quality 和稳定 track id 对 eligible tactical
hostile tracks 排序；显式 assignment 仍优先；若请求轨迹缺失、过期、友方或类型不兼容，
则拒绝该 pulse，不静默改派。一个有界的 multi-tick trace 还会在 miss-through 分支抵达 native
nearest-approach、fuze、effects 和 damage-report 事件，同时保持远端射手存活；
这属于 outcome/evidence closure，不声明 intercept probability 或经过校准的
remote-engagement 能力。该证据仅为 CEC-like/shared-track substrate，不声明通用 CEC 模型、
认证网络、多射手仲裁、波形保真或作战级 remote-engagement 校准。MissionCommand
weapon release 是有界 pulse：成功 release 会一直锁存到新的 command 到达，
避免 persistent active command 重复发射，同时允许显式 re-arm pulse。CommandLink
latency 会先于 Naval projection 生效；被 drop 的 command 保持 weapon inventory
不变，也不会产生 release。Area-AAW VLS 选择会跳过射程无法覆盖
当前 tactical track 的 ready layer；authoring 顺序仍是确定性的 layer priority，
非 Area-AAW 的 legacy missile 路径保持原有 mount selection。focused evidence
同时覆盖 short-range-first 时回退到后续 VLS layer，以及所有 layer 超距时拒绝
release 的路径。VLS release 还会把 authoring 中的 seeker lock range、guidance cadence
以及 terminal-seeker runtime state 传入实际创建的 native missile entity；同一个
native launch 还暴露 resolved fuze trigger radius/reliability、fuze type 与 warhead
 damage scalar，供后续 lethality evidence 使用。未 author `ew_suite_ref` 的 Naval
 hull 保持 uninstalled jammer，因此 ECM cockpit command 保持 inert，不虚构舰艇 EW
 capability。Surface-engage mission code 35 现在沿用 tactical-track scheduler：hostile surface track
 与 explicit authority pulse 会消耗一个 authored deck-gun mount，并产生 native
 `naval:deck_gun` launch event。Submarine ASW command code 37 现在也会通过同一 scheduler
 接纳 hostile submarine tactical track，消耗 authored `torpedo` mount，并投影 native
 `naval:torpedo` release path。Carrier embarked-air operations 现在执行 authored sortie budget、launch interval、recovery interval 与 turnaround gate，同时保持现有 helo launch/relay/recovery 闭环。另有
native-only Naval-tagged EW slice 覆盖
`naval:vls_sam` 发射选择、显式 radar seeker tuning、target-owned chaff 在
resolution cell 内的 admission、deterministic seeker target switch，以及
被诱导的 decoy 不进入 fuze/damage target；DDG 数据库尚未声明 EW suite/
countermeasure inventory，因此该测试不等同于 ship authoring 或校准后的
作战效能。更广泛的 layered raid 以及完整多平台 CSG-S3 闭环级的 ASuW、ASW 与
carrier-air 协同运行仍在当前 claim ceiling 之外。

## 历史引用

已退役的 active-package 记录保存在 2026-12-04 创建的 archive refs 中：

- `archive/naval-csg-s1-20261204`
- `archive/naval-mechanisms-20261204`
- `archive/pr86-ci-20261001-20261204`
- `archive/pr87-ci-20261001-20261204`

它们是 provenance 和 planning evidence，不是当前 runtime owner。main 的
slim living docs 才是当前行为的权威入口。
