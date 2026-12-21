# `src/components/command` 边界

`components/command` 是飞行员动作、任务命令、命令链路和 legacy 控制命令的归属目录。旧 `components/physics/action.h` 仍保留为 compatibility umbrella include。

和 tasking 一样，command 侧当前按 common foundation 加 domain extensions
说明，而不是 `air + ship` 二分法。`common` 承载跨域命令传输与共享执行意图，
`components/domains/<domain>/command` 承载各域扩展。ground movement、sensing、
fires、terrain 与 damage control 仍然 held。

## 允许

- `PilotAction` 及其 action-space 配置。
- `MissionCommand` 这类由上层任务或训练环境下发的执行命令 DTO。
- `MovementCommand`、`ActionCommand` 等 legacy command surface，但仅作为由显式 bridge seam 持有的 compatibility DTO。
- `CommandLink`、`CommandLag`、pending command 这类命令链路状态。

## 禁止

- `TaskOrder`、`LeaderIntent`、`PilotReport` 等 C2/tasking 状态；这些进入 `components/tasking`。
- 物理积分、控制律执行、传感器扫描或武器制导逻辑。
- JSON codec、episode transition、reward breakdown；这些属于 `core/mission`。
- Python binding 代码。

## 拆分方向

- `common command` 放跨域共享执行语义：例如 command transport、latency/drop、pending delivery，以及可复用于多个域的基础命令向量。
- `components/domains/air/command` 放当前明显航空化的执行面：现有 legacy flight control surface，以及带 route/recovery/takeoff/runway/formation 语义的 command 扩展。
- `components/domains/naval/command` 单独建模当前舰艇/海上执行 DTO slice，包括站位、舰载直升机发收舰、OTH relay 和 naval surface-engagement command code。不应把 air 的 heading/altitude/runway/recovery 组合直接泛化成 “ship command”。
- `components/domains/ground/command` 在 `MissionCommandGround` 中保存当前 static task metadata slice：objective/area 引用、static task mode、tactical commander ID 与 tactical cadence。在 ground schema/runtime owner 明确前，不要把 land movement/sensing/fires control 塞进 `common/`。

## `MissionCommand` 备注

`MissionCommand` 已完成 `common + air` 的第一阶段兼容拆分，但它仍然是 command 侧的高风险 consumer 汇聚点：

- 代码结构上，`mission_command.h` 现在只是兼容 umbrella，对外继续暴露 flat `MissionCommand`，底层已拆为 `common/mission_command_core.h` 与 `components/domains/<domain>/command/*`。
- 语义上，它依然深度耦合 air 执行面，并直接连到命令投递、mission episode 状态、mission runtime JSON codec、仪表/观测和 air control model。
- 因此后续工作应优先保持现有 flat 兼容层和 consumer 对称性，而不是在这一层贸然推进嵌套对象化或更广泛的领域执行拆分。

在代码层面，`CommandLink` 比 `MissionCommand` 更接近真正的共享核心；`MissionCommand` 目前仍更像“共享壳 + 大量 air 负载”。

## 依赖方向

command DTO 可以被 `systems/`、`core/engine`、`core/mission`、`runtime/facade` 和 `interfaces/python` 消费。它不反向依赖这些层。

maintained 的 air-control consumer 必须通过
`components/domains/air/command/control_input_resolution.h` 解析 legacy command fallback，不允许在各个
maintained system 内部继续手写 `MovementCommand`/`ActionCommand` 探测逻辑。

当前允许继续依赖 `legacy_command.h` 的显式 compatibility seam：

- `src/components/command/legacy_command_bridge.h`
- `src/systems/core/operation_system.h`
- `src/systems/systems/command_link_system.h`
- 其余由 architecture test 标注的 compatibility-only 或仍待迁移 consumer

## 迁移备注

已落地：

- `pilot_action.h`
- `mission_command.h`
- `command_link.h`
- `legacy_command.h`
- `components/domains/air/command/mission_command_air.h`
- `components/domains/naval/command/mission_command_naval.h`
- `components/domains/ground/command/mission_command_ground.h`

WP0 文档口径：

- 优先把真正共享的 command transport / base intent 识别出来。
- air 特有语义已从共享层中剥离到 `MissionCommandAir`，但当前仍保持 flat 兼容外壳。
- naval-specific command 语义已落到 `MissionCommandNaval`，不使用 “air + ship” 二分法。
- ground command 现在已有维护中的 static task metadata owner slice；route movement、terrain、sensing、fires、damage 与 combat command 语义仍 held。

新代码应 include 具体头文件，不应继续依赖 `components/physics/action.h`。

## `legacy_command_bridge.h` 消费者盘点与分阶段退场计划

截至 #390 审计，直接依赖 `src/components/command/legacy_command_bridge.h` 的 C++ 消费者清单如下：

| 消费者 | 使用的桥接函数 | 退场前置条件 | 目标阶段 |
| --- | --- | --- | --- |
| `src/systems/systems/ew_system.h` | `resolve_jammer_command`（仅消费 `PilotAction`）、`resolve_compatibility_countermeasure_command` | 清理 `ActionCommand` 干扰弹回退，并将 `resolve_jammer_command` 移入强类型 EW 命令头 | 阶段 1 |
| `src/tests/test_air_ew_decoy.cpp` | `resolve_jammer_command` | 随 `resolve_jammer_command` 迁出 `legacy_command_bridge.h` 同步切换 | 阶段 1 |
| `src/systems/systems/logistics_system.h` | `resolved_compatibility_jettison_tanks` | 确认全部调用方改为 `PilotAction::jettison_emergency` 后移除 `ActionCommand::jettison_tanks` 回退 | 阶段 1 |
| `src/systems/systems/data_link_system.cpp` | `resolve_compatibility_message_command` | 引入强类型 `DataLinkTransmitRequest` 组件替代 `ActionCommand::send_msg`/`msg_*` | 阶段 2 |
| `src/systems/domains/naval/embarked_air_ops_system.h` | `set_compatibility_autopilot_movement_command`、`deactivate_compatibility_movement_command` | 下游舰载直升机控制不再读取 `MovementCommand` 镜像后改为直接写入 `MissionCommandControlState` | 阶段 2 |
| `src/systems/systems/command_link_system.h` | `refresh_optional_compatibility_autopilot_movement_command_from_control_state`、`refresh_optional_compatibility_lagged_command_mirror_from_control_state` | 下游彻底移除 `MovementCommand`/`LaggedCommand` 镜像读取后清理镜像回写 | 阶段 3 |
| `src/systems/core/operation_system.h` | `make_compatibility_control_state_seed`、`refresh_compatibility_typed_air_control_from_legacy_action`、`refresh_optional_compatibility_*` | 场景与回放基线不再依赖 `ActionCommand`/`MovementCommand` 镜像同步后退场 | 阶段 3 |
| `src/core/engine/simulation_kernel_command_api.cpp` | `set_compatibility_autopilot_control_target`、`set_quarantined_compatibility_stick_movement_command`、`refresh_compatibility_typed_air_control_from_action_command` | 外部与 Python 调用方完成迁移后退场旧命令兼容入口 | 阶段 4 |
| `src/interfaces/python/bindings_core_kernel_legacy.cpp` | `set_compatibility_autopilot_movement_command`、`deactivate_compatibility_movement_command` | 随阶段 4 一并退场隔离中的 Python 调试写入缝 | 阶段 4 |

分阶段退场检查清单：
1. **阶段 1（低风险强类型面）：** 将已只消费 `PilotAction` 的 `resolve_jammer_command` 迁出桥接层，并移除干扰弹与抛副油箱对 `ActionCommand` 的回退。
2. **阶段 2（独立强类型命令组件）：** 引入数据链发送请求组件，并将舰载直升机自动驾控直接迁至 `MissionCommandControlState`。
3. **阶段 3（移除镜像回写）：** 停止在 `operation_system.h` 与 `command_link_system.h` 中向 `MovementCommand`/`LaggedCommand` 回写镜像，确保 `ef_test_all` 与 `architecture_guard_suite.json` 全绿。
4. **阶段 4（内核与绑定退场）：** 移除 `simulation_kernel_command_api.cpp` 与 `bindings_core_kernel_legacy.cpp` 中的隔离兼容入口，最终删除 `legacy_command_bridge.h`。
