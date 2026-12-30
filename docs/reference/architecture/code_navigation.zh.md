# 按开发任务定位代码

语言：[英文规范页](code_navigation.md)；本页为中文配套。

本查询表将问题路由到实际 owner 和已有测试，不构成第二套分层规范。拓扑见
[架构总览](../../architecture/overview.md)，实现与已接受契约冲突时遵循
[权威规则](../../README.zh.md#权威顺序)。

| 问题 | 起点 | 已有验证 / 边界 |
| --- | --- | --- |
| 组件或命令字段由谁定义？ | [components](../../../src/components/README.md)、[runtime contracts](../../../src/runtime/contracts/README.md) | 区分 internal DTO 与版本化[公共身份类型](../../../include/echelon_forge/runtime_contracts/runtime_identity.h)；原生字节不是 wire 格式。 |
| 每 tick 行为为何变化？ | [systems](../../../src/systems/README.md)、[可替换模型](../../../src/models/README.md) | [runtime tests](../../../tests/runtime/) 的领域行为测试；交领域 owner，而非绑定层绕行。 |
| 水面舰艇物理在哪里发布或锁存 step failure？ | [ShipMotion 实现](../../../src/systems/domains/naval/ship_motion_system.cpp)、[naval owner 边界](../../../src/systems/domains/naval/README.md#surface-ship-publication-boundary) | [Publication/lifecycle tests](../../../src/tests/test_ship_motion_publication.cpp)、[操纵回归](../../../src/tests/test_ship_maneuvering.cpp)；全船 private candidate、既有 native clock、fail-stop/reset 与 owner-specific continuation，不代表全 World rollback 或隐式 catalog transfer。 |
| mission 目标、奖励和终止在哪计算？ | [mission](../../../src/core/mission/README.md)、[episode](../../../src/core/mission/episode/README.md) | [mission 测试](../../../tests/runtime/mission/)与[场景契约处理器](../../../python/testing/contracts/)。 |
| JSON 为什么变成当前 runtime setup？ | [scenario compiler](../../../python/scenario/compiler/)、[runtime](../../../python/scenario/runtime/)、[loader](../../../gym_envs/scenario_loader/) | [scenario 测试](../../../tests/scenario/)；专业字段语义仍由[场景指南](../../operations/howto/scenario_configuration_guide.zh.md)维护。 |
| Python 为何收到该观测或 step 结果？ | [observation view](../../../gym_envs/observation_view.py)、[WorldBatch adapter](../../../python/rl/runtime/world_batch/adapter.py)、[环境 owner](../../../gym_envs/README.md) | [信息状态检查](../../../tests/architecture/information_state/)；勿由历史 prose 台账推断当前行为。 |
| 新前端能力应加在哪？ | [runtime facade](../../../src/runtime/facade/README.md)、[Python 绑定与构建模式](../../../src/interfaces/python/README.md) | [facade 架构检查](../../../tests/architecture/runtime_facade/)、[binding 测试](../../../tests/runtime/bindings/)；维护中消费者使用 facade request/result。 |
| CLI helper 应从哪复用？ | [training bootstrap/owner](../../../python/training/README.md)、[tools owner](../../../tools/README.md) | [training 测试](../../../tests/training/)、[runner 测试](../../../tests/runners/)；CLI launcher 不是 helper 重导出模块。 |
| batch rollout 为何慢？ | [engine](../../../src/core/engine/README.md)、[RL runtime](../../../python/rl/runtime/)、[diagnostics](../../../tools/diagnostics/README.md) | 测量真实负载并记录源码/构建/宿主身份；GPU helper 不替代 CPU 真值。 |
| Joint Agency identity、delegation、current information access 与 continuation 在哪里校验？ | [Joint Agency owner](../../../python/tasking_contracts/joint/agency_lifecycle.py)、[Joint runtime](../../../python/tasking_contracts/joint/runtime.py) | [Agency lifecycle tests](../../../tests/runtime/tasking/test_joint_agency_lifecycle.py)；显式 exact-target/scope delegation 重查 live ancestor 并级联 revoke；organization history 不恢复 grant，Joint continuation 要求独立兼容的 current Agency owner。 |
| Native Air step 如何成为 Agency information？ | [Air scenario owner](../../../python/simulation/air/scenario_runtime.py)、[显式 Air/source adapter](../../../python/simulation/joint/air_reporting.py) | [Native reporting tests](../../../tests/runtime/simulation/test_joint_air_reporting.py)；预选 assignment、post-step 历史 status（含选定 native sensor contacts）、reverse transport 与 current information grant 保持独立门禁。 |
| Agency report 如何只进入选定 role 的 Policy 字段？ | [Air report observation owner](../../../python/tasking_contracts/joint/air_report_observation.py)、[既有 Policy input gate](../../../python/tasking_contracts/policy.py) | [Role-field/current-access tests](../../../tests/runtime/tasking/test_air_report_observation.py)；显式 source/recipient assignment、binding/field ceiling 与 current information grant。可选 contact count，但 contact payload 不进入 injected context；role 名称不授予权限，不新增 subscription/fusion。 |
| 如何安装、构建、测试和 lint？ | [测试与 CI 指南](../../guides/engineering/testing_and_ci.md)、[依赖输入](../../../requirements/README.md) | 选择实际 workflow/CTest lane 或具体 owner；标记和目录名本身不代表 CI 覆盖。 |

本地目录 README 保留贴近代码的职责说明。移动实现时一并更新 owner 入口和受影响查询，
避免为了延续历史路径另建 API 包装或重复 prose 清单。
