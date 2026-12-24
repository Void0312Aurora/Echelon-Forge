# Consumer 领域服务边界（除已选读取形状外仅为设计）

[English](consumer_services.md)

[consumer_services.py](consumer_services.py) 中按职责拆分的 Protocol
显式保留 [Consumer SDK](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)
的目标范围，不发布尚未由 owner 定义的新请求／结果 schema，也不建立第二套 runtime。
这些是**设计边界**，不是已实现的接口或稳定 API/ABI。统一的能力目录
[consumer_capabilities.py](consumer_capabilities.py) 仍负责区分目标能力族与
精确资格范围。声明、类型注解、结构类型匹配和能力目录记录均不代表服务获取、
权威、owner 准入或整个能力族已获资格。

## 边界使用

各领域职责独立。读取分离身份产物的消费者不会因此获得活动 world、资源 registry、
时间控制权、observation/decision 租约、流或可执行 checkpoint。
平台／发现及会话／生命周期属于共享 capability 与 host 合同，不在这里重复。

- `HeldServiceEndpoint` 标记命名的**尚缺可调用合同**，并非值、可选结果、
  成功 stub 或另一套 availability 状态。该标记不可构造；各 held 边界是
  不可实例化、不可用于运行时结构类型检查的 Protocol，其字段仅为不可调用的类型注解。
  不得由注解推导 payload schema、方法签名、transport operation ID、注册或 dispatch。
  EF owner 审定实际请求／结果、上下文、准入及生命周期后，才能增加可调用操作。
  不得用返回 `None` 或空集合的伪实现代替不支持的 provider。
- `DetachedIdentityReader.read(Path)` 描述已有精确选择的离线客户端读取形状。
  选择及独立 pin 由实际客户端确定，字节和值的验证仍由
  [projection owner](runtime_identity_projection.py) 与
  [有界本地文件读取器](runtime_identity_artifact_files.py) 负责。返回既有不可变
  `VerifiedRuntimeIdentityArtifact`，无需另设 DTO 或 verifier。
  此操作不授予新鲜度、权限、真实性、资源获取、回放或可执行状态；广义
  ReplayOfflineBoundary 继续 held。
- 单独取得资格的狭窄 owner 服务（例如明确选定的单室观测与经实际资源准入的固定中性文本记录）
  必须保留其精确 profile、mode 和 owner 检查。经可信串行本地 Host 连接并真实返回一个值不等于实现
  EnvironmentBoundary、WorldEntityAccessBoundary、InformationViewsBoundary
  或 AgencyPolicyTaskingBoundary 的整个能力范围。
- 不建立通用 `invoke(family, payload)` 或 provider registry。应用请求进入实际选定
  EF owner，而非 SDK 客户端；未知、不支持、陈旧或未授权的请求需由 owner 明确拒绝，
  不得静默把不可用数据当作零值或空观测。能力目录的
  `ConsumerCapabilityRefusal` 指能力选择失败，而非 host/access 拒绝
  （`ConsumerRefusal`）、领域 owner 错误或权威终态执行结果。
  离线产物不授予活动变更或 state transfer 权限。

## 领域 ownership 与剩余验收

边界按目标职责拆分，不重复实现相同语义层。以下列出当前 owner 接缝及待满足的验收，
不意味着源模块本身就是公共 SDK。
[#545](https://github.com/Void0312Aurora/Echelon-Forge/issues/545)、
[#549](https://github.com/Void0312Aurora/Echelon-Forge/issues/549) 和
[#564](https://github.com/Void0312Aurora/Echelon-Forge/issues/564)
的完整原始要求和依赖门槛仍需独立审查；狭窄 profile 或设计声明不等于关闭其原始工作包。

| 领域边界 | 复用既有 owner 接缝 | 广义可调用服务仍需的验收 |
| --- | --- | --- |
| WorldAuthoring | [Scenario compiler](../../python/scenario/compiler/service.py)、[环境 substrate](../../python/scenario/environment_substrate/)、[World setup](../../python/scenario/runtime/world_setup.py) | W4/U3-W 实际准入 World owner 消费精确锁定源、计划／产物、来源及依赖闭包，拒绝错误／变更／缺失输入；区分定义、编译产物、活动 World materialization receipt。mtime/existence 不是精确 UAA 闭包。 |
| WorldEntityAccess | [RuntimeFacade](../../src/runtime/facade/README.zh.md#native-public-owner-identity-p4)、World representation/lifecycle owner、[身份 projection](runtime_identity_projection.py) | W1/W2 scope 和 identity/currentness，准入表示／视图／区域查询／分页与快照一致性、实际缺失／可用性、单位／坐标系／datum／时间，reset、删除、branch 和陈旧拒绝。现有 P4 单室选择不意味着通用实体查询。 |
| Environment | [Environment model](../../src/core/interfaces/environment_model.h)、layer/provider 与环境创作 owner | 实际支持的环境层、点／批量／区域／瓦片／分辨率／时间查询，覆盖范围、source、质量、单位和坐标系；明确拒绝不支持的默认接缝。空默认值与纯元数据产物不是运行时事实。 |
| DynamicsTime | [原生 facade](../../src/runtime/facade/runtime_facade.h)、Window 及 World Dynamics/time owner | W3 有界固定步长、消费者控制权、输入准入、唯一最终提交边界、cadence/barrier、不同发布节奏及竞争输入拒绝；单独验证实际支持的调度／暂停／恢复／速率。不新增 SDK 调度器，不假定 adaptive/multi-rate 执行。 |
| InformationViews | [Policy 合同](../../python/tasking_contracts/policy.py)、[Spectator 边界](../../docs/architecture/standards/spectator_presentation_boundary_adr.zh.md)、owner projection | W2/W3 一致源及 A1 owner binding；实际 role/visibility/metadata 准入且无真值泄漏，区分 observation、organization information、truth、presentation 与 diagnostics。 |
| AgencyPolicyTasking | [Decision registry](../../python/tasking_contracts/common/decision_registry.py)、[Decision runtime](../../python/tasking_contracts/common/decision_runtime.py)、[Policy 合同](../../python/tasking_contracts/policy.py)、[checkpoint-resource](../../python/tasking_contracts/policy_checkpoint_resource.py) | A1 owner/source/validity 与 A2/U3-A 实际 pin 选定 Policy resource 准入；外部／人工参与者 lifecycle、带精确 context/window 的类型化 decision、实际 owner authorization/cadence/hold/outcome，以及陈旧、撤销、不兼容、迟到拒绝。保留通信、tasking、Policy 替换／状态闭包和 A3/A4 出口，不建立第二套 decision runtime。 |
| ResourcesContent | [Composition declarations](../composition/declarations.py)、[引用绑定](../composition/references.py)、[原始字节事实](../composition/byte_facts.py)、[静态 presentation resource](../../python/content/presentation_resource.md) 与 Content owner | U2 范围内精确字节证据，分别验证 U3-W/U3-A 的 owner 解释／准入、获取／range／字节验证／依赖／权限／rights／cache／availability，区分精确选择、读取许可及实际 owner 准入。U4 包／分发决策仍以实际消费者、可用性或发布需要为条件，不预设 store 或通用 asset 格式。 |
| SnapshotEventsStreaming | Runtime/World 实际发布与 [Viz session/source](../../examples/viz/app/session_manager.py)、scoped Information owner | W2/W3 每个 view/generation 的一致快照＋source cursor、实际 tombstone/delta base、可靠 vs 有损流保证、expiry/resume/overflow/resync、有界队列、跨 scope／visibility 拒绝。引用数和仿真 step 不是通用 revision/cursor。 |
| ReplayOffline | [Experiment observation replay](../../python/experiment/observation_replay.py)、[Viz](../../examples/viz/app/session_manager.py)、实际录制 owner | 选择／校验录制 manifest 和精确资源闭包、source/time/epoch/provenance、不可变视图、seek/gap/source-switch 失效。可执行 replay/branch 需独立准入与资格；presentation history 不是可执行回放。分离身份读取不证明这些能力。 |
| StateTransfer | [Native world state codec](../../src/core/engine/native_world_state_codec.h)、[Native owner](../../src/runtime/facade/runtime_facade_native_owner.cpp)、Agency/UAA 闭包 owner | W5/A3 state/RNG/time/pending work/plan/resources/policy 闭包、明确兼容性与 identity remap、准入 profile 的确定性往返和 baseline 隔离、缺失／不支持／陈旧拒绝及实际 partial/unknown failure；不假设 rollback。 |
| ExperimentResearch | [Experiment resolved input lock](../../python/experiment/resolved_input_lock.py)、[Runtime session adapter](../../python/experiment/runtime_session_adapter.py)、[RunReceipt 验证](../../python/runtime_contracts/run_receipt.py) | 实际准入 definition/input/seed/run、status/cancel/recovery、可比较指标／trace／artifact 及 receipt binding，区分本地执行与重启后持久执行资格。静态 input lock/receipt 验证不是持久 job 服务。 |
| BatchLearning | [WorldBatch](../../src/core/engine/world_batch_runtime.h)、[failure domains](../../python/tasking_contracts/failure_domains.py)、[neutral simulation backend 声明](../../python/simulation/backend.py) | 精确预期 member scope，类型化 order/masks/time/validity/outcome、混合故障／健康成员／reset fences；buffer/layout/lifetime 与准入 device 路径、实际吞吐证据。学习算法仍为可选消费者／适配器。 |
| DiagnosticsEvidence | [Authority](../../python/runtime_contracts/authority.py)、[RunReceipt](../../python/runtime_contracts/run_receipt.py)、实际 runtime 诊断／operation owner | 精确准入的 source/plan/config/build identity、分 scope 故障与结果、授权 artifact/receipt 获取；不得由客户端产生权威 receipt、推断 commit 或广域披露诊断。 |
| AdministrationSecurity | 共享 Host 与实际 permission/visibility/resource owner | embedded/remote/offline 独立信任合同、重新核验权威、撤销 session/scope、配额、审计／去敏、cancel/service health 与隔离；本地身份不意味着安全远程服务或身份认证。 |
| ExtensibilityTooling | 既有 [DTO generator](../../tools/maintenance/dto_schema/)、[composition contract](../composition/)、审定 provider SPI 与 SDK tooling | 仅由 owner 批准的公共 schema/versioned extensions 及实际 conformance/install/tooling 证据；consumer 不能隐式注入 provider/mechanism 代码。 |

实际 owner 与能力目录负责可用性和状态提升。引入已审定且取得资格的操作时，仅将
对应 held 设计接缝替换为精确合同或独立狭窄服务，保留其他 held 职责和原始范围。
不因存在一个精确资格操作而推断整个广义能力族已支持。
