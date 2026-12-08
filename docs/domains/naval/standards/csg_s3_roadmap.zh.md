# CSG-S3 迭代工作规划

文档类型：`roadmap`
生命周期：`planned`
Owner：`domains/naval`
基线：CSG-S1/S2 bounded acceptance

## 1. 目标与范围

CSG-S1 和 CSG-S2 已建立水面航渡、本地 AAW、有界 shared-track cueing、
ASuW/ASW/EW/carrier-air 基础链、commander/RL 接口以及确定性回放。
CSG-S3 的目标是从孤立或有界纵切片，升级为多平台、多威胁、持续重规划的
CSG 战术闭环。

本文严格区分可执行 runtime 证据、平台 metadata、scripted adapter 和校准假设。
本阶段不声称作战效能校准、波形级保真、完整 CEC 认证网络、完整舰载机联队规模
或大规模 RL 训练。

之前的提纲称为“九阶段”，但编号使用 S3-0 至 S3-9。为避免歧义，本文把
S3-0 定义为基础准入门，S3-1 至 S3-9 定义为九个能力门，因此总计十个门。

## 2. 统一迭代规则

每个门都按同一流程完成：

1. 冻结 contract 和最小场景；
2. 实现最小 native/runtime slice；
3. 只为受影响机制添加 focused positive/negative tests；
4. 生成确定性的事件和 replay 证据；
5. 若改变显示内容，补齐 visualization/replay projection；
6. 运行本门测试及所有低阶段回归；
7. 记录证据、限制、claim ceiling 和未解决风险；
8. 根据真实 runtime 反馈重新规划下一门。

JSON 元数据、adapter、数据库字段或未触达 native 机制的测试，不能单独证明
作战机制完成。

## 3. 依赖图

```text
S3-0 基础设施与证据冻结
  |
  v
S3-1 共享战术图与目标分配
  |
  +--> S3-2 多目标分层 AAW
  +--> S3-3 ASuW 编队作战
  +--> S3-4 ASW 编队协同
  +--> S3-5 EW/诱饵软杀伤
  +--> S3-6 航母舰载航空任务循环
          |
          +--> S3-7 损伤退化与编队重组
                         |
                         v
                  S3-8 Commander/RL 闭环
                         |
                         v
                  S3-9 统一 S3 验收
```

S3-1 完成后，S3-2 至 S3-6 可以并行推进；S3-7 必须消费 AAW、ASuW/ASW
和 carrier-air 的真实输出；S3-8 必须消费 native scheduler 和能力退化状态，
不能绕过它们。

## 4. 阶段门矩阵

| 阶段 | 能力 | 最小 runtime 结果 | 主要证据 | 退出声明 |
| --- | --- | --- | --- | --- |
| S3-0 | 构建、事件、回放、可视化冻结 | 可复现 artifact 和统一事件流 | 环境探针、事件 digest、replay equality | 基础设施就绪 |
| S3-1 | 共享战术图与分配 | 两艘以上蓝方射手维护三个以上威胁和确定性 owner | track/relay/fusion/assignment 事件 | 有界多舰协同 |
| S3-2 | 分层 AAW | 多目标 VLS/中程/CIWS/软杀伤切换并产生 leaker 后果 | 每目标防御链 | 有界分层防御 |
| S3-3 | ASuW 编队作战 | 多个水面射手分配并交战，同时保持 screen | 分配、发射、回站事件 | 有界协同 ASuW |
| S3-4 | ASW 编队协同 | 多平台潜艇航迹、射手选择、鱼雷/重新捕获链 | sonar/fusion/torpedo/screen 事件 | 有界协同 ASW |
| S3-5 | EW/诱饵软杀伤 | jammer/ECM/decoy 改变 track 或 seeker 结果并可回放 | EW/seeker/decoy 证据 | 有界、未校准 EW |
| S3-6 | 航母航空循环 | 多角色至少两轮起降并受甲板门控 | sortie/deck/turnaround 事件 | 有界多架次舰载航空 |
| S3-7 | 损伤退化/重组 | 系统损伤改变能力并触发任务重分配 | damage-to-capability 因果链 | 有界退化 CSG 行为 |
| S3-8 | Commander/RL 闭环 | intent -> task -> MissionCommand -> scheduler -> native effect | authority/action/decision trace | 有界策略控制 CSG |
| S3-9 | 统一 S3 验收 | 前述能力同场景运行且回放确定 | 持久化 acceptance artifact | 有界综合 S3 |

每个阶段的 claim ceiling 必须在相应证据通过后再提升。任何阶段都不提升
校准级或作战效能声明。

## 5. 各阶段详细规划

### S3-0：基础设施与证据冻结

**工作内容**

- 固定支持的 Python/runtime 构建和 `CMO_BUILD_DIR`；
- 启动时检查 Python 版本、`ef_py` 路径、binding 符号和必需包；
- 定义带版本的事件 envelope 和稳定 event ID；
- 定义 frame digest 与 event digest 的 canonicalization；
- acceptance artifact 统一包含 units、tracks、assignments、events、effects、
  damage、sortie、commander/RL 和 limitations；
- 增加 Unified S2 profile/replay smoke test 以及 stale-overlay reset test；
- 冻结 S3 seed、timestep、scenario identity 和 evidence schema。

**主要入口**

- `python/runtime_bootstrap.py`
- `python/testing/naval/csg_s2_acceptance.py`
- `python/scenario/runtime/csg_replay.py`
- `tools/runners/run_csg_s2_acceptance.py`
- `examples/viz/runtime/viz_session.py`
- `examples/viz/web_viz/static/js/store.js`
- `examples/viz/web_viz/static/js/session.js`

**退出条件**

- 同 seed、同 action sequence 得到相同 frame/event digest；
- artifact 可保存和重载，schema 不丢字段；
- S1/S2 回归保持通过；
- 不支持和 deferred claims 在 artifact 中明确写出。

### S3-1：共享战术图与目标分配

**工作内容**

- track identity、source、freshness、confidence、quality、usability、threat-band；
- 多传感器融合与确定性 tie-break；
- relay latency、drop、range、stale rejection 和链路恢复；
- threat assessment、assignment owner、assignment reason；
- assignment release/completion/expiry、射手失效和重新分配；
- 除非显式定义 salvo policy，禁止重复射击。

**最小场景**

- 1 CVN、2 DDG、1 SSN、1 Growler；
- 3 个空中/导弹 track、1 个水面 track、1 个水下 track；
- 至少一条 delayed relay 和一条 stale relay。

**退出条件**

- 两艘以上蓝方射手维护同一 tactical picture；
- 三个以上同时威胁获得确定性 owner；
- track 过期或射手失效后至少发生一次重分配；
- 每次分配都有可审计 reason 和 source track。

### S3-2：多目标分层 AAW

**工作内容**

- VLS/远程、中程、CIWS、soft-kill 调度；
- 每目标防御状态机与跨层 handoff；
- 弹药、ready、射程、冷却、authority、重复交战门禁；
- intercept、miss、decoyed、jammed、lost、leaker 结果；
- leaker 对 HVU/护航舰的损伤后果和重新分配。

**退出条件**

- 至少三个目标同时进入调度；
- 至少一个目标跨防御层；
- 观察到 intercept、miss/leaker 和受 EW/decoy 影响的结果；
- leaker 改变真实 defender capability 或编队决策；
- 不发生重复或未授权发射。

### S3-3：ASuW 编队作战

**工作内容**

- 水面 track 排序和多射手目标分配；
- deck gun 与反舰武器调度；
- 高价值目标优先级；
- 目标结束后的重分配；
- 交战后返回 screen station；
- ASuW 任务不能让所有护航舰离开 HVU 防区。

**退出条件**

- 两艘 DDG 不重复攻击同一目标，除非有显式 salvo policy；
- 至少一个 native deck-gun 和一个 authored anti-ship release；
- 目标摧毁/过期后发生确定性重分配；
- 至少一艘护航舰回到 screen station；
- AAW screen coverage 保持在场景约束内。

### S3-4：ASW 编队协同

**工作内容**

- SSN、DDG、helo 对同一潜艇 track 的贡献；
- track fusion、loss、reacquire、confidence decay；
- ASW shooter selection 与 torpedo scheduling；
- 发射后搜索和屏卫完整性。

**退出条件**

- 两个平台以上贡献同一水下目标 track；
- 完成一次确定性 shooter assignment 和 torpedo launch；
- 至少一次 track loss 或 reacquisition；
- ASW 机动不移除最低 HVU screen。

### S3-5：EW、诱饵与软杀伤闭环

**工作内容**

- Growler stand-off jamming 和舰载 ECM；
- track confidence、seeker lock、terminal guidance、dropout 影响；
- chaff/decoy admission、target switch、false-track；
- soft-kill 失败后转 hard-kill；
- 明确 ship authoring 与 engineering tuning 假设的边界。

**退出条件**

- EW on/off 产生可观测、确定性的 track 或 seeker 变化；
- 有 dropout、reacquire 和至少一次 decoy switch；
- decoy 交战不产生平台 damage；
- soft-kill 失败进入 hard-kill；
- 不声称校准后的 EW 效能。

### S3-6：航母舰载航空任务循环

**工作内容**

- 多种舰载航空角色和 sortie queue；
- launch/recovery interval、deck occupancy、turnaround、冲突；
- CAP、AAW intercept、EW escort、CEC relay、ASW patrol；
- 损伤驱动的 sortie capacity degradation。

**退出条件**

- 至少完成两轮 sortie cycle；
- 至少两个 aircraft 同时 airborne 或 queued；
- 观察 launch/recovery queue 和 turnaround gate；
- deck conflict/delay 确定性处理；
- 航母损伤可追踪地降低 sortie capacity。

### S3-7：损伤退化与编队重组

**工作内容**

- radar、VLS、CIWS、deck、command、datalink、propulsion、sonar 损伤；
- GREEN/AMBER/RED/BREAK_CONTACT 能力状态；
- scheduler 按能力过滤；
- screen radius、速度、sortie capacity、authority fallback 变化；
- 护航舰接管、重组、撤离和恢复。

**退出条件**

- 至少一个传感器和一个武器系统损伤改变 scheduler 输出；
- HVU 损伤影响 carrier-air 或 screen；
- command/datalink 损伤触发记录明确的 fallback；
- 至少一次损伤后的任务重分配；
- artifact 中有 damage-to-behavior 因果链。

### S3-8：Commander/RL 闭环

**工作内容**

- commander intent、区域/任务分配、ROE、authority、replanning；
- RL 从 shared tactical picture 获取 observation；
- RL action 受 commander intent 和 native gates 约束；
- action、observation、reward、decision、result digest；
- commander/policy 不可用时的 fallback。

**退出条件**

```text
RL action
 -> commander intent
 -> task assignment
 -> MissionCommand
 -> native scheduler
 -> native effect
```

- RL 不能绕过 authority、ROE、ammo、range、cooldown 或 capability state；
- 每次 release 都能追溯到 intent/rule 和 assignment；
- 同 seed 加同 actions 得到相同 decision/event digest。

### S3-9：统一 S3 验收

**工作内容**

建立一个固定步长综合场景：

- Blue：1 CVN、2~3 DDG、1 SSN、Growler、战斗机、relay/AEW、ASW helo；
- Red：3 个空袭目标、2 个水面目标、1~2 个潜艇、decoy/EW contact；
- 使用 phase markers 为各能力提供因果窗口；
- 持久化 acceptance artifact 和 visualization/replay profile。

**必需证据**

```text
shared picture
track fusion/relay
assignment
layered AAW
ASuW
ASW
EW/decoy
carrier sortie
damage degradation
commander/RL
frame digest
event digest
```

**退出条件**

- 两艘以上护航舰参与同一 tactical picture；
- 三个以上威胁共存；
- 发生自动分配和重分配；
- 至少一次防御层切换；
- ASuW、ASW 协同均发生；
- EW/decoy 改变 weapon-chain 结果；
- 完成两轮 carrier-air cycle；
- 损伤造成能力退化并触发重规划；
- Commander/RL 到达 native runtime effect；
- S1/S2 回归保持通过；
- artifact 可复现且限制/deferred claims 明确。

## 6. 每阶段证据账本

每个阶段维护一份简洁记录：

- gate 与 contract version；
- scenario path 和 SHA-256；
- build/runtime identity；
- seed、timestep、max steps；
- focused test 命令和结果；
- event/frame digest；
- artifact 路径；
- warnings 与 limitations；
- claim ceiling 和 deferred claims；
- 下一阶段 blocker。

只有前一阶段 exit criteria 满足后，下一阶段才可进入正式实现。发生 runtime
失败时，保持 contract 和测试边界收敛，修复受影响组件，重跑低阶段回归，并更新
roadmap；不能静默扩大 claim。

## 7. 第一实现切片

从 S3-0 开始，然后实现最小 S3-1 纵切片：

```text
2 DDG + 1 CVN
2 inbound tracks
1 次 shared relay
1 次 automatic shooter assignment
1 次 track expiry 后 reassignment
1 个确定性 event/replay artifact
```

该切片小于最终 S3 综合场景，用来先验证 shared tactical picture 和 scheduler，
再扩展 ASuW、ASW、EW 与 carrier-air。
