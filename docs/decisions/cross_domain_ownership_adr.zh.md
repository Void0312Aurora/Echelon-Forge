# ADR：跨领域的语义身份、所有权与生命周期

[English](cross_domain_ownership_adr.md)

Document kind: `decision`
Lifecycle: `accepted`
Canonical: `docs/decisions/cross_domain_ownership_adr.md`
Owner: `architecture`

维护者于 2026-12-30 确认了 [World 与 Dynamics](https://github.com/Void0312Aurora/Echelon-Forge/issues/545#issuecomment-8214015088)、[Agency](https://github.com/Void0312Aurora/Echelon-Forge/issues/549#issuecomment-8214031692) 和[资源治理](https://github.com/Void0312Aurora/Echelon-Forge/issues/564#issuecomment-8214038775)的设计选择。该决定不代表实现通过验收、接口格式冻结或内容获准发行。

## 共同决策

三个领域遵循 [23 项共同决策](https://github.com/Void0312Aurora/Echelon-Forge/issues/545#issuecomment-7915722225)。语义身份独立，本身不足以要求新增所有者、运行时对象或服务。

- 区分定义、不可变版本、可变实例、表示和活动引用。显示细节变化不能改写权威状态或扩大可见范围。恢复历史不能复活旧句柄或旧授权。
- 每个独立提交范围和窗口只有一个最终发布者。允许多个参与者贡献结果，由所有者指定如何组合、裁决或拒绝。World 仍由固定步长的原生运行时权威执行。见 [World 状态所有权](../architecture/reference/world_state_ownership.zh.md)。
- 语义一致时复用类型化契约和检查。分开声明、解析、准入、实例化和执行。有限展开要保证终止，但不能强制所有关系构成树或有向无环图。
- 每项操作分别规定依赖、生命周期和失败结果。保留影响未来的状态，包括私有历史和待办工作。不从关联关系推导连带变化。只有实际需要独立管理、持久化或恢复时才拆分所有权，并迁移写权、明确引用迁移、冲突和失败处理。

## Agency（D1–D6）

区分主体、角色、持久岗位、物理实体、通信端点和信息来源。任职连接主体和岗位，不能替代任一方的身份。隶属、指挥、委派、支援、通信、信息分发、宿主和继任八种关系不能互相推导。

指挥图是**类型化关系视图**，没有第二份组织写权。[Joint 契约](../domains/joint/standards/command_link_and_reporting_baseline.zh.md)由 `JointAgencyOwner` 管理当前岗位、任职和授权事实。静态关系本身不授予执行权。基数由领域规定：Joint 允许岗位空缺或有一位现任，主体可兼任多个岗位。独立共享组织所有者或多人同岗须有实际消费者及明确的仲裁和恢复规则。人类与自动参与者使用相同的 [Policy 观测与动作契约](policy_observation_action_contract_adr.zh.md)，编辑器特权另行管理。

## 资源与验收（D7–D10）

统一身份、精确选择、依赖、来源和生命周期，不统一格式或加载器。分别核验完整性、来源、指定用途的准入和再分发条件。权利依据不足不能授权新用途。来源与发行负责人按受影响成员处置，不阻塞无关开发。保留历史锁定记录和 K6 清单。见[资源族台账](../architecture/reference/uaa_resource_family_ledger.zh.md)和[发行门槛](../specifications/engineering/release_and_dependency_policy.md#third-party-and-asset-gate)。

没有已批准的需求，不新增通用图引擎、万能资产管理器或获取服务。围绕有意义的更改批量执行本地检查。必需的 CI、迁移证据、独立审阅、精确候选及集成主线的执行记录、最终明确验收仍分别保留。
