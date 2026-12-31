# `src/systems/systems` 边界

本目录是平台系统 runtime 的历史目录，包含 command link、data link、EW、navigation、sensor、sonar、track manager、logistics 等系统逻辑。目录名较宽，后续应重命名，但在冻结前不做行为性移动。

当前 platform-system runtime 支持 air/naval contact 与通信 flow，但不提供 full ground sensing、fires 或 land C2 runtime。

## 传感器扫描发布

[`sensor_system.cpp`](sensor_system.cpp) 拥有 SensorSystem 完整匹配 population 的
inline/mounted 扫描时钟及 ContactList 记忆。先捕获局部输入和原目标，再调用配置的
ISensorModel，私下准备 cadence、合并 detections 及 expiry，复核 model pointer 和局部
输入/目标后，以 clock scalar 和 contact vector swap 发布，期间无后续分配或 callback。
保留 missing-model skip、inline/mounted 顺序、range/radar/strength/recency 优先级和
memory 方程；已消费的扫描配置和产出 detections 必须为有限值。

Callback 失败或局部源过期会锁存 owner failure，同时允许 Flecs 完成清理。Kernel retry、
native state export/restore 和已准入 direct/trace 入口保持隔离，直至 episode reset；
扫描期间 reset 被阻止。健康 clock/contact history 通过既有 native component codec
延续到独立 receiver。本变更未将 SensorSystem 加入 manual exact-trace inventory，
也未转移 model 私有状态。

这并非覆盖任意 model 副作用、target-world 输入、RWR/ESM emission records、environment
services、sonar、track management 或 damage 的事务。Default model 既有 RWR/ESM 副作用
在后续 scan 失败时仍可见，不做回滚。有限值及 currentness 检查不授予额外 sensor fidelity、
权限、空间分区或通用 State 保证。

## 允许

- 平台系统的 Flecs tick/update 逻辑。
- 对 `components/systems` 中状态组件的读写。
- 与 sensor/data-link/track-management 模型有关的 per-frame 状态推进。
- 在仍属于本历史平台系统边界时，sonar/acoustic 等 naval-aware platform-system tick。

## 禁止

- 新增物理、战斗、视觉或 mission episode 逻辑。
- 定义 component 或 DTO。
- 拥有 batch runtime、facade 或 Python binding。
- split 明确前的 native ground-domain platform runtime ownership。

## 迁移备注

后续重命名候选：

- `src/systems/platform`
- `src/systems/avionics`
- `src/systems/mission_systems`

在重命名前，新增文件必须在文件名中表达具体业务域，避免继续使用泛化命名。
