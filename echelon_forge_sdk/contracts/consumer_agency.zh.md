# 选定 Agency Member 准入证据

[English](consumer_agency.md).

SDK 提供分离后的、算法无关的
[Member Admission 与 Policy Interface 描述契约](consumer_agency.py)。
首个[本地中性记录 Adapter](../../python/simulation/consumer_agency.py)读取
真实现有 Resource-admitted、活跃的
[DecisionRuntimeRoster Member](../../python/tasking_contracts/common/decision_runtime.py)
及其[Policy Admission](../../python/tasking_contracts/policy.py)。
复用[中性记录 Journal Owner](consumer_record_journal.zh.md)的 Member、
Resource、Record Generation 实际检查，不重新建设 Agency Scheduler、
Registry、Binding 或 Admission 算法。

- Family：`agency_policy_tasking`。
- 确切契约：`ef.agency.selected_member_admission`，版本 `1`。
- 部署：可信调用方串行化的本地 Embedded Scoped Selected Read。
- 已验证 Owner：现有 Resource-backed 中性文本记录 Member，无 Decision
  Execution，不接入任意 Policy。

## Access 与 Owner 边界

可信组装方已持有独立选定的当前 `NeutralRecordEndpoint`，包含实际
Roster、Owner 签发 Member Reference、独立选择的确切 Checkpoint
Descriptor/Artifact Pin 和 Record Expectation。组装方预绑定各 Member
至明确独立的本地 Host Scope，不做 Roster Member 发现、新角色协商、
Policy Resource 加载、Owner Reset 或基于调用方 Member 名称查找。

```python
from echelon_forge_sdk.contracts.consumer_agency import AGENCY_MEMBER_ADMISSION_SERVICE
from python.simulation.consumer_agency import create_neutral_agency_admission_host

# 两者为可信组装方独立选定的实际已准入 Member。
host = create_neutral_agency_admission_host(
    (first_endpoint, second_endpoint), max_active_sessions=2,
)
route = AGENCY_MEMBER_ADMISSION_SERVICE
first, second = host.available_scoped_selections()
try:
    first_session = host.attach(first)
    first_reader = first_session.service(
        route.family, contract_ref=route.contract_ref, contract_version=route.contract_version,
    )
    reading = first_reader.read()
    print(reading.admission_state, reading.role_id, reading.observation.view_ref)
finally:
    host.close()
```

组装范围为 1..64 个不同实际 Owner Generation，显式 Session 同时存活
上限为 1..1024。每个 Scoped Attachment 复用现有 `EmbeddedReadHost`
生命周期与 Preflight Read，不回退至 Unscoped 或任意 Dispatch。同一
Member 的独立 Attachment 返回相同选定源，Host 签发独立 Local Access ID。
关闭某一 Reader 只释放其访问和容量；Preflight 拒绝不泄漏容量；已过期但
尚未关闭的 Session 继续占用其位置。Scope Revocation 仅关闭相关 Reader。
Host Close 不关闭实际 Roster 或 Record Owner。所有底层 Owner Activity
仍由可信组装方串行化。

每次 Read 中实际 Roster 校验原 Owner 签发 Member、活跃 Scheduler、
Policy Admission/Binding 与两个 Resource Pin；中性记录仍需为确切选定
Owner 及 Generation。同一 Generation 的 Record Write 不改变成员准入。
Roster Reset、Replacement、Retirement、直接 Model Reset/Close、资源
变化、外部 Member 或过期 Expectation 不会由 Consumer 输入刷新。过期 Owner
或 Assembly Preflight 通过既有 `ConsumerRefusal(OWNER_REFUSED)` 明确
拒绝；不同 Host Scope / Contract 拒绝；本地关闭拒绝访问。已返回的分离
描述只保留历史观测。

## 实际描述的意义

`AgencyMemberAdmissionEvidence` 包括：

- 明确预绑定本地 Scope、实际选定 Record Owner Generation、Agent Label、
  Member Reset Index 与两个原始 Resource Pin。不同成员的名称、Pin、Reset
  Index 可相同，但它们不能取代实际 Owner/生命周期。
- 真实已准入 Policy ID/Version、Agent Role/Domain、已校验 Admission
  Schema、声明的 Checkpoint Source/Owner Ref、Stateful Flag、Scheduler
  状态及配置的 Decision Period。`CURRENT_ADMITTED` / `running`
  说明已观测的实际成员状态，并不说明其能执行任意 Action、当前产生
  Decision 或已授权 External Participant。
- 现有 Observation View ID/Version、Required/Optional Field 描述（名称、
  Schema、Shape、Unit、Source Layer 与 Frame）、声明的 Owner-input
  Require 和存在时的实际 Admitted Owner View Ref/Version。不是观测值、
  Optional Field 存在证明或可见性权限。
- 现有声明 Action Interface ID/Version、Dimension、Timing 和
  Authority Scope Label，非 Grant、已验证 Decision Proposal、可执行
  Action Endpoint 或 Adjudicated Outcome。中性 Record Owner 不输出 Decision；
  描述其接口不改变这一事实。

通用 SDK Value Layer 无 Runtime Import、Live Admission Marker、Roster/
Member Handle、Model、Grant Scope Set、Callback、Record Text、当前
Observation Value、Command/Intent/Task/Message Payload，不从描述重建
实际已准入 Policy/Binding/Agent。该中性路线不是另一套 Observation
Projection，也不代替现有 Information View；所有状态来自实际 Owner，
不是调用方状态声明。

## 保留 WP4 验收门槛

本实现仅提供真实选定**已存在成员**的 Admission/Status 和声明接口检视。
通用 Agency/Relationship 发现、External Policy/Human Participation、
新 Role/Resource Binding、Visibility-scoped Observation Value/Decision
Context、Decision/Task/Intent/Action/Message 提交、Per-decision
Authorization、Hold/Cadence Adjudication/Effects、通用 Participant
Lifecycle、完整 State Closure、异步/Remote Participation 及跨版本兼容
尚待实现及实际 Owner 专项测试，仍保留 #636 原有范围和标准，不从该读取
路线推导任何新增执行或写入权。

测试：[SDK Contract 与隔离 Import](../../tests/architecture/runtime_contracts/test_consumer_agency_contract.py)、
[实际中性 Member 准入、Scope、容量、类型化接口及生命周期](../../tests/runtime/bindings/test_consumer_agency_admission.py)、
[原 Record Owner Commit 回归](../../tests/runtime/bindings/test_consumer_record_journal.py)。
