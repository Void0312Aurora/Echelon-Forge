# `src/runtime/contracts` 边界

`src/runtime/contracts` 保存 runtime/facade 与 lower-level runtime owner 之间共享的仓库内部维护 DTO，以及明确标识的兼容 DTO。这里的类型可被 facade、engine、Python bindings 和测试引用，但不持有 world state、ECS registry 或系统调度逻辑。P3-A 仅将裸 `WorldEntityRef` 身份前身列为过渡类型，不改变本目录中无关 command、tasking、composition、policy 或 evidence contract 的生命周期。

P3-A public identity 家族位于 `include/echelon_forge/runtime_contracts/`，由独立的 `ef_runtime_contracts` target 负责。其 `v1` value contract 区分稳定 host identity 与 published incarnation，并携带各层所属作用域的 generation。它们仍是 same-build/in-process 类型，native bytes 不是 wire/storage format；P3-B 的仓库内分离产物合同支持唯一的 v1 canonical JSON projection。当前已准入实际原生 facade 所有者（既有 static 与 shared backend 构建路径），为
host/incarnation/world、ordinary-room entity、一个选定单 world 普通房间 episode
及其最新成功完成的 request/result 提供实际发布与当前性核验，详见
[native owner identity](../facade/README.zh.md#native-public-owner-identity-p4)。
P4 仅准入 caller-serialized、operation-scoped 的 actual owner 核验。值或分离产物
不赋予 runtime truth 访问权、当前性或 active lease。retained/concurrent access 及
其它 episode/request/result 生命周期的实际 owner 准入仍需独立约定；其它 production
caller 及 install/SDK graph 未由 DTO target 准入。

当前 contract surface 是 multi-domain/common-first。`world_batch_contracts.h`
承载 typed platform setup、terrain/wind/zones，以及带 shared、air、naval
slice 的 maintained mission-command 与 tasking batch contract。
`engagement_contracts.h` 承载 N4 pre-fire/contact 加受限 engagement-evidence
路径使用的 track/contact evidence、launch request/event、munition lifecycle、
effects、damage 和 diagnostics trace DTO。ground 在这里仅是
setup/evidence-aware；full ground movement、sensing、fires、damage 或 runtime
contract 尚未维护。

`simulation_composition_contract.h` 与生成的
`composition/simulation_composition_manifest.v1.schema.json` 与
`composition/resolved_simulation_composition.v1.schema.json` 定义 host-neutral composition
value contract。它们命名 version、scope、service、provider/system contribution、backend
request、evidence policy 与 stable validation error；不构造 provider、不持有 scope resource、
不解析 host producer object，也不注册 Flecs system。Executable schema source 与 canonical fixture
位于 [`python/simulation/composition/manifest.py`](../../../python/simulation/composition/manifest.py) 和
`tests/architecture/composition/fixtures/`。Runtime artifact graph CLI
[`runtime_composition_artifacts.py`](../../../tools/maintenance/runtime_composition_artifacts.py)
统筹生成与精确字节 freshness 检查。

只读原生 composition 实现位于 `composition/`，归 `ef_runtime_composition_contracts`
目标：closed DTO ingestion、独立于 factory 的 value validation、Runtime 自有规范配置/
identity、projection 与 evidence。真实 kernel declaration 和 explicit binding 提供唯一性、
引用和 required-slot 机制；领域 owner 映射诊断词汇并选择依赖边。
该目标消费 kernel core 与可选结构 JSON reader（backend 私有），不依赖 lifecycle adapter、
engine 或 provider publisher。authority 直接消费这些只读合同。它与前述只含 public identity
的 `ef_runtime_contracts` 不同；Runtime factory/session 适配留在 `runtime/composition`。
Authority 生产准入与显式测试 qualification 分离，Python 语义 owner 是
[authority.py](../../../python/runtime_contracts/authority.py)；qualification 适配不能作为生产准入。

原生 closed-plan 消费者需要同时准入并取得 resolved manifest 时，使用
`resolved_manifest_from_execution_plan_json`。该入口完整执行一次现有验证，再返回
kernel `Result<std::string>`；失败时保留相同 code/detail，全部检查成功后才提取结果。
这里没有验证缓存或未经检查的提取路径；仅需验证的调用者仍可单独验证。
直接原生 Runtime v1 manifest 准入保持独立。

## 允许

- `WorldEntityRef` 这类轻量引用。
- batch setup / command / tasking / episode step request DTO。
- 只由 value types、component DTO 和 mission runtime DTO 组成的 request/result 类型。
- 保持纯 contract、不执行业务逻辑的 engagement/tasking evidence DTO。
- Host-neutral composition manifest、stable service key 与纯 validation/result value。

## 禁止

- `SimulationKernel`、`WorldBatchRuntime` 或其他 owner class。
- Flecs system 注册、step 调度、GPU helper 实现。
- Python/nanobind 绑定逻辑。
- 为了方便 include 而引入 `core/engine/*`。
- 在维护中的 ground owner 与 schema 存在前扩张 ground-specific runtime 语义。
- Provider construction、lifecycle effect、service locator state 或 composition-time Flecs registration。

## 生成 detail 布局

`src/runtime/contracts/detail/` 下生成的 X-macro 列表按 contract 领域放入 `damage`、
`engagement`、`kill_chain`、`learning`、`platform`、`scenario` 与 `tasking`。
`include/echelon_forge/runtime_contracts/detail/` 下的 public identity 字段列表
由 `runtime_contracts` schema package 生成。新增列表必须进入对应 contract 目录，并同步维护
`tools/maintenance/dto_schema/schemas/<domain>/` 下的声明源；schema 领域名与
输出领域名不要求完全相同。不得再向 `detail/` 根层直接添加 `.inc` 文件。

## 迁移备注

新增 engine-independent host/world/entity/episode/request/result identity 类型归属版本化 public target 及其既有 schema 家族。现有维护 contract 保持当前生命周期，除非后续经评审的 P3/P5 决定明确指定后继类型及 adapter/退役 gate。新增领域字段时，优先采用 `common` 加显式 domain slice，而不是把 air/naval/ground-only 语义扩进共享 contract。

## 被动身份产物适配器（P3-B）

`identity_artifacts/` 的独立、不安装目标 `ef_runtime_identity_artifacts` 拥有
P3-B 已维护的八种值形状原生规范投影及字节读取，与 Runtime Python contract owner
和仓库维护发布器协作，复用 Kernel JSON 与原始摘要所有者。支持格式为
`ef.runtime-identity-projection.v1` 和基于完整精确规范产物字节的
`raw-file-sha256.v1`。保留闭合 v1 字段及完整 uint64 十进制文本；
拒绝其他版本或 profile，不从输入中选择新格式。维护 owner、文件对兼容及拒绝合同
详见 [公开身份投影](../../../python/runtime_contracts/README.zh.md#公开身份投影p3-b-已维护的分离-v1-合同)。
唯一使用者为独立维护检查器及定向资格测试。公开 DTO 目标依然无依赖；实际原生 facade owner 对 public identity 的有限准入不消费此被动适配器。产物摘要亦不构成 P4 有效性或运行时准入证明。

该适配器还通过相同字段访问逻辑读取独立 pin 指定的 bare JSON 整数值；
原生工具输出规范字节，既有 Python 暂存发布工具可独立核验后消费。Kernel JSON
实现要求保持 private，公开依赖仅 neutral Kernel 与原 DTO；不改变原运行时身份语义。

既有分离产物维护读取者支持显式 `IdentityArtifactSelection`（kind、投影 schema
version 与 Kernel `ContentPin`）及持有所选精确字节和被动值的
`VerifiedIdentityArtifact`。`read_verified_runtime_identity_artifact` 拒绝其他版本／
profile 以及不一致的 pin、形状或规范字节。相同独立检查器的 `read-pair` 将持有的
确切字节输出到 stdout，不重读文件或序列化；`project-source` 的显式选择重载在
创作之前验证 version 与源 pin profile。既有 Python 维护发布器可直接消费经独立验证
的原始字节，见 [显式选定的不可变分离产物交接](../../../python/runtime_contracts/README.zh.md#显式选定的不可变分离产物交接)。
批准的发布范围仅为仓库内维护文件对。原生 facade 对 public identity DTO 的实际使用不消费
该适配器，也不要求活动 owner 发布此类产物。产物路径不赋予 P4 有效性、活动权威、
facade/engine 产物迁移、已安装 ABI/wire/storage 支持或跨版本兼容保证。

### 精确评估的适用范围

`admit_fidelity_profile_request` 仅核对 CPU 基线与比较预算。`P0-P10 semantic lifecycle`、
`observation_packet`、`diagnostics_trace` 分别约束事件和快照、观测封套及数值、结构化追溯。
证据不得重复、虚构或超出所选范围；诊断文字和 `validation_gate` 不是模型正确性的证明。
实际 `RuntimeFacade.admit_fidelity_request` 还要求健康批次、已认证且已实例化的 World、
匹配的后端和当前实施配置的提交后导出阶段。它不切换模型、不授予观察权限，也不决定渲染精度。
