# Runtime Composition 基线

状态：`2026-08-23` maintained architecture standard，由已接受的有界 Cordis
仿真组合计划提升而来。

语言：

- 英文规范页：[runtime_composition_baseline.md](runtime_composition_baseline.md)
- 中文配套页：`runtime_composition_baseline.zh.md`

Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/architecture/standards/runtime_composition_baseline.md`
Owner: `architecture/runtime-composition`
Last verified: `2026-12-07`（有界 RFC #458 证据更新；保留原基线范围）

相关权威：

- [仿真系统架构设计](simulation_system_architecture_design.zh.md)
- [Runtime workflow 与 contract 基线](runtime_workflow_and_contract_baseline.zh.md)
- 已归档 Cordis composition 计划（`docs/architecture/work/archive/cordis_simulation_composition_kernel/README.zh.md`，已于 PR `#355`–`#358` 归档至 Git 历史）

## 已接受边界

维护中的默认基线是仓库自有 `builtin.default_compatibility` profile 与
`cpu_exact.reference` backend，继续冻结 94 个 component、37 个 resolved system 和
3 个 kernel system contribution。Experiment intent 由仓库纯标准库 Python Runtime producer lowering，
与 owner admission join，生成 canonical requested/resolved artifact，再由原生 C++
重新校验并仅由原生 runtime 执行。Python 是该原生 runtime 的已接受 caller，不是第二个
仿真 owner。

RFC #458 的有界实现新增显式选择的 `builtin.mechanism_reference.v1` reference
profile（当前 101/43/3），不是替换维护中默认值，也不是更广生产准入。其精确 generated
closed plan 复用同一原生 owner 和 backend，详见
[原生 reference 实现记录](../work/issues/rfc458_native_reference_implementation.zh.md)。
`2026-12-07` 的 `p3d` 检查点已记录新构建直接 native/binding 验证及正式成本证据，
完成有界 P3-P6 工程交付。aggregate 验证**并非全绿**：继承的跨 owner binding-quarantine
guard 债务及原始 partial summary 仍为账本明确限制，不构成更广生产准入。
除这个有界例外外，更多 profile/provider、
CUDA parity、Node host、外部 plugin distribution 和 state-complete replay 继续 held。

## 权威链

维护中的方向只有一条：

1. Experiment Face 拥有实验意图。
2. [`python/simulation/composition/`](../../../python/simulation/composition/) 拥有已准入
   默认 profile 的高层 lowering 与仓库 package、provenance 和 contract value 语义。
3. 各 category owner 把 descriptor 准入版本化 catalog lock。Producer 不能发明或私自
   准入 model、system、backend、domain、evidence 或 security implementation。
4. requested/resolved 低层 manifest 是 producer/native 交换面；原生代码重新解析、
   校验 identity 和 owner join。
5. `build_default_simulation_composition` 是唯一维护中的 production entry，
   `build_default_simulation_composition_impl` 是唯一原生 model/service realization function；
   已记录的 test-only publication-failure wrapper 委托该 realizer。
   `materialize_default_world_batch_backend` 是维护中的 backend-provider materializer。
   有界 reference profile 在精确原生 owner 准入后也委托这些函数，不增加 service builder
   或 system/implementation registry。
6. `SimulationKernel::step` 与原生 stage/runtime owner 继续是唯一确定性执行权威。
   Producer 与 binding 不执行 semantic stage callback。

## 构造与兼容规则

- `SimulationKernel(std::string resolved_manifest_json)` 保留显式原生 manifest bridge，
  并接受验证后的 closed execution plan。
  closed-plan host 对两个 profile 都 pin 完整 generated built-in artifact；既有直接 native
  manifest/additional-provider-factory seam 保留原 service-extension admission，不扩大 facade 准入。
- `SimulationKernel()` 为既有 C++/Python diagnostics 与 compatibility caller 保留，但必须
  把 generated 默认 closed execution plan 显式交给与显式默认计划 caller 相同的构造路径。
  `RuntimeFacade` 和 `WorldBatchRuntime` 默认构造也如此。空输入不得表示“选择隐藏 default”。
- 完整注册使用 `register_selected_contributions`。reference bootstrap 保留 default 的
  94-component/40-system 前缀，随后注册共同 state-transfer reflection 与既有 `SimObject`
  cleanup tag，再注册七个 reference component 类型。tag 不是新增 manifest contribution，
  default 注册顺序及 94/37/3 identity 保持不变。raw reference fixture 使用同一 bootstrap；
  default world 操作不得通过未加 profile guard 的 `has<T>` 隐式注册 reference 类型。
- `WorldBatchRuntime` 是内部 native-backend wrapper。维护中的 host 代码通过
  `RuntimeFacade` 进入，concrete backend 只能由已准入 backend-provider catalog 选择。
- constructor、setter、binding、package 或环境变量不得成为另一条 model/service/system/
  backend composition truth source。
- facade 显式选择先验证 closed plan 及 owner join，再准入 resolved manifest，然后才实例化
  world。同一份已校验的不可变 selected contribution view 决定注册及 executable graph
  hashing；facade evidence 将实际 identity 与准入计划 anchor 对照。profile 名称或自洽的
  caller hash 都不构成 admission。
- test-only publication-failure seam 必须使用 generated 默认 artifact 与共享 native realizer；
  它只能注入具名 staged publication failure，不能成为 runtime configuration surface。
- 已退场 model replacement setter 必须保持不存在。未来 replacement protocol 需要
  owner 批准的 lifecycle/rebuild contract；禁止重新引入临时 setter。

## Graph、Lifecycle 与 Evidence 规则

- owner-derived contribution registry 与 admitted catalog lock 拥有 component/system/provider
  membership；文件或 package discovery 不授予 admission。Engine [声明行](../../../src/core/engine/system_contribution_registry_rows.inc)
  同时供实际 native 注册与 generated Python 结构元数据使用，原生独立准入不变。
- realization 必须确定、transactional、generation-checked 且逆序 disposal；失败构造不得
  发布部分 service。
- truth-affecting rebuild 只能在声明 barrier 执行；raw-world exposure 或 world mutation 后，
  按原生 lifecycle contract fail closed。
- 维护中 evidence 绑定 request、catalog lock、profile projection、requested/resolved
  manifest、provider version、executable graph、backend、world/scope 与原生执行 owner；
  replay/comparison 对无法解释的 mismatch fail closed。
- host parity 用冻结 semantics 和独立批准的 performance budget 比较 native-direct 与本地
  Python caller；caller language 不改变 execution ownership。

## Security 与 Extension 规则

已接受 security 边界是仓库构建且由 owner 准入的代码与封存 package provenance。
本基线不准入外部 native artifact。签名、distribution、ABI trust、sandbox、remote catalog
与 marketplace policy 需要独立批准的 security program。

## Held 残余

| 残余 | Owner | 激活 gate |
| --- | --- | --- |
| Node host adapter | `interfaces/node` | 明确批准的 host use case 与 dispatch 准入 |
| 更广 profile/provider | `architecture/runtime-composition` 加 category owner | owner admission 与 profile/provider parity evidence |
| CUDA backend parity | `runtime/backend` | 独立 exact-runtime CUDA admission 与 parity gate |
| 外部 plugin distribution/signing | `owner.security` | authenticity、ABI、distribution 与 trust policy |
| 完整 state replay | `runtime/evidence` | 超出 composition compatibility 的 state-complete replay contract |

held 残余不得削弱默认 producer/native 路径，也不会因未来使用“plugin”或“Cordis”字样而
被隐式接受。

## 当前验证与历史证据

维护中的纯标准库 CLI 是 [runtime_composition_artifacts.py](../../../tools/maintenance/runtime_composition_artifacts.py)。
在仓库根目录运行 `python -S -B -m tools.maintenance.runtime_composition_artifacts generate`
可按依赖顺序刷新 checked-in 产物图；`check` 比对精确产物字节及实际 package handoff；
`produce` 需要显式 package descriptor 和 output directory，输出十文件 native handoff。
详见[维护说明](../../../tools/maintenance/README.zh.md)。前七个交换产物保留原合同字节／值，
三个 package provenance／diagnostics／producer metadata 产物记录实际 Python 源码及解释器，
使用 `dependency_lock: null`，不伪造 npm provenance。生产 Node/Cordis package 已退役；
独立 Node authority oracle 仅留测试域，native Authority qualification 不代替生产 admission。
按照既有合同要求保留历史序列化 host token 与 fixture 值。

上述实装入口本身不授予新生产准入。[实现参考](../../reference/architecture/composition_migration.zh.md)
分别关联 #558 的已接受迁移裁决及现行 owner 合同。

聚合 host-parity 与 migration-closure 生成器已在 #356 退休。原 Windows 测量、预算、
语义参考及封存 closure 按原字节保存在 Git 历史提交
`4960c26978f5084ec7aa3f08e1677f1df3bb7413`：

- [Windows native/Python parity 测量](https://github.com/Void0312Aurora/Echelon-Forge/blob/4960c26978f5084ec7aa3f08e1677f1df3bb7413/tests/architecture/composition/fixtures/default_runtime_host_batch_parity.windows_msvc.v1.json)
- [原测量预算](https://github.com/Void0312Aurora/Echelon-Forge/blob/4960c26978f5084ec7aa3f08e1677f1df3bb7413/tests/architecture/composition/fixtures/default_runtime_host_batch_parity_budget.v1.json)
- [原语义参考](https://github.com/Void0312Aurora/Echelon-Forge/blob/4960c26978f5084ec7aa3f08e1677f1df3bb7413/tests/architecture/composition/fixtures/default_runtime_host_batch_semantic_reference.v1.json)
- [原封存 migration closure](https://github.com/Void0312Aurora/Echelon-Forge/blob/4960c26978f5084ec7aa3f08e1677f1df3bb7413/tests/architecture/composition/fixtures/default_runtime_composition_migration_closure.v1.json)

这些是历史记录，不再作为当前 fixture 或受支持的报告格式；无消费者的聚合 schema
随之退休。历史测量不会重新封存为新一轮验证，维护树不另建日期归档副本。

维护中的原生 composition test 在 `EF_COMPOSITION_PARITY_REPORT_PATH` 指定输出路径时，
生成 `echelon_forge.runtime_host_batch_native_probe.v3`。该 native-only 报告将两 world 的
action／window 见证与真实 32-world 测量工作负载的 `measurement_semantic` 分开：使用相同
seed、setup、单 worker、3 次 warmup step、无显式 pilot action 的 20 次测量 step 和 5 次
reset。丢弃计时的 preflight 在正式测量之前运行；两次执行必须对齐 setup 后、warmup 后、
step 后及每次 reset 前后全部 32 个运动／health 投影观测。仅 reset 比较省去 entity ID，
因为 reset 会改变 incarnation。观测采集在计时区域之外。跨版本成本结论须先比较这些完整
投影值，小型见证本身不证明实测 workload 等价。原 v2 报告及其限制保持不变。这不等于
完整状态／传感器等价证明、重新完成 Python/native 聚合测量或预算判定。

修改本基线需要相关 owner、由当前生产者生成的 composition evidence、
Runtime producer/native vertical conformance、聚焦 native/Python test 与 documentation/link validation。

## RFC #458：实体级机制组合（有界实现检查点）

[RFC #458](https://github.com/Void0312Aurora/Echelon-Forge/issues/458) 将实体级异构
机制选择确定为目标架构。本节保留迁移方向，并记录上文有界 reference 例外；不启用更广生产
profile，不 retune 既有算法，不切换 unit database，也不扩大生产 profile 准入。
有界 P3-P6 工程交付依据新构建直接验证及已记录成本证据完成，而非依据 issue closed。
[双语实现/证据记录](../work/issues/rfc458_native_reference_implementation.zh.md)负责详细结果
及继承的 aggregate guard 处置；更广生产准入仍是独立 owner 决策。

- Runtime Composition 准入带版本的实现及共享资源；实体实例化从已准入集合选择解析后的机制计划。
  Profile 是预设组合，不是所有合法计划的穷举。
- 分离 provider/service 生命周期、实体绑定和可变状态。执行契约允许时共享不可变实现资源和
  结构相同的解析计划；没有具体资源生命周期需求时不增加 entity provider scope。
- 在发布前完成解析和绑定。原生 owner 校验实现、参数、依赖及后端兼容性；requested/resolved
  identity 绑定实际选择及依赖。Producer 不得代替 owner 准入 descriptor。
- 原生 runtime 与实际 Flecs topology 保持权威。保留冻结默认 profile 的证据及 generation/rollback
  规则；不引入 replacement setter、第二调度器或未准入机制图的解释执行。

实体实例化遵循[平台蓝图 ADR](platform_blueprint_assembly_adr.zh.md)，端口、状态及时钟遵循
[机制端口 ADR](typed_mechanism_ports_adr.zh.md)。贡献清单变更与 #392 协调；从准入注册表推导
结构不变量，同时保留冻结 profile 的身份校验。

### 类型化实例化预检（保留的历史 P3 前置切片）

两个类型化 facade setup surface 与直接原生类型化入口均将传入的解析计划送达现有工厂。
序列化的 `admitted` 标记和内容摘要是声明，不是原生执行权威。工厂将完整 capability 语义
与实际选择的 definition 对照，签发 owner-local 不可变快照；预检与消费位于同一次 kernel
composition operation 内。内容 definition reference 保留 P2 的 provenance 含义；这项
capability 对照不证明内容摘要对应当前已加载的原生 definition。

预期的类型化预检失败发生在实体预留和 stable serial 分配前，batch 保持健康。实例化开始后，
工厂、observer 与 callback 故障继续沿用现有 batch fault fence；在该阶段抛出 admission-error
类型也按故障处理。Facade setup 在逐项检查类型化请求前可能已经 reset 或创建其他实体，
因此这不是整个 world setup 的全有或全无保证。

该预检检查点的非空机制绑定保持 fail-closed。默认/通用 validator 仍保留此边界；只有精确选择
的 reference owner 现按下文 lowering 其封闭包。历史预检证据不是原生机制执行或 P3 完成证据。

### 有界 reference 交付（2026-12-07；p3d 直接验证已记录）

- 显式 `builtin.mechanism_reference.v1` closed plan 选择未改变的默认 contribution 前缀，
  追加七个 reference component 和六个 system；三个 kernel system 和 `cpu_exact.reference`
  backend 共享。原生准入 pin 完整 reference resolved artifact，而非只检查名称、数量或重封存
  的 caller identity。
- 既有 `StageNodeManifest` catalog 增加 profile-selected maintained view：无参数/default
  保持三个 entry，reference 追加六个，共九个；zero-world batch 也保留已准入 profile。
  有界 owner projector 复用现有非执行 qualification adapter，使用 native DTO snapshot 及
  显式 realized-order mapping，不授予执行准入。scratch flow 用 packet/reset obligation
  表达，只有 terminal reference publisher 声明持久 business-state write。clock metadata
  继续 advisory，不成为第二 scheduler。
- 现有工厂负责 `ReferencePhysicsBody` 的准入与实例化。每个 entity footprint 恰好一个 room、
  heated-room 或 drag binding；同一 world 中实体可以异构，参数和状态独立。raw-world Python
  binding/callback 不执行业务机制逻辑。
- heated-room 静态递归 lowering pin 完整 child/parent graph identity，只产生一次 terminal
  publication。六个原生 system 以 phase chain 在 `PostUpdate` 后串行运行；每步新鲜环境输入
  来自 `IEnvironmentModel`。thermal 显式 Euler 和 drag semi-implicit Euler 均有显式有限/正
  timestep 及有界 stability guard。
- 所有 reference candidate 验证完成后才提交现有 scalar/vector 字段；事务仅覆盖 reference 包，
  不是此前 default system、后续 callback 或整个 world setup 的 rollback。`FailureState` 在
  Flecs callback 内记录故障，由 kernel 在 `progress` 后报告，复用既有 batch fault fence
  和 reset 契约。
- batch reset 推进 episode/batch generation，但不重建 world composition/provider scope；
  composition evidence 与 world-instance 记录保持相同是预期行为。shrink/destroy 后 regrow
  才创建新 scope instance。
- 源码清理退役五个无 caller 的 default registry API 和无 caller 的 provider-side
  `validate_default_simulation_composition_manifest` validator。partial registration 保持
  internal；13 个 native fixture 文件仍使用的 component helper 保名并委托 selected default
  helper。此项移除未使用的重复表面，不调整算法或移除 maintained caller；共同 default
  构造路径本身不是 P6 parity/cost 判定。
- manual exact trace/direct-stage/replay-clock 路径与 native snapshot/fork 尚无 reference
  准入，保持 fail-closed。model/state 热替换尚未准入。默认兼容行为及历史证据保持冻结；新的
  native、binding、有界默认路径 parity 和成本记录在实现账本中保留各自 build/workload 范围。

`2026-12-07` 的 `p3d` 构建验证了不可变 code revision
`4401e4941f99b762629b4968d821cc20b9327d80`，source tree 为
`99d640f3b019408c2a79597aad40a44713459e3f`。RFC #458 直接 gate 已通过：native 正常/随机
回归、composition/admission/execution/facade 与 binding 检查、实际 topology/qualification
以及所选 CTest gate。正式 shared-process 和 fresh-process 成本运行均成功完成；construction、
step、memory、throughput 记录比较同 build 基线，不表示等价物理 workload 的 speedup 或任意
接受阈值。strict cost-summary 检查已完成且零错误；详细输入与结果归入
[实现账本](../work/issues/rfc458_native_reference_implementation.zh.md#验证与成本证据账本)。

这完成有界 P3-P6 工程交付，不表示 aggregate pipeline 全绿。隔离的实现前 baseline 与冻结
源码运行在相关文件 byte-identical 的条件下复现相同 binding-quarantine 失败；归类为继承的
跨 owner contract/guard 债务，不以放宽 guard、allowlist 或预期数量来修成全绿。原始 `p3d`
summary 仍为 partial，其中 header selector 引用了已不存在的旧输入，并非 native build
失败；补充 proof 和精确处置由账本记录，不概括为全局通过。default parity 由冻结的 94/37/3
identity 与注册前缀、同 build 显式/隐式入口对照及 maintained 回归共同支撑；未执行或暗示旧二进制差分、跨平台
replay、第三方替换或广泛物理标定。后续仅文档修改不构成新的 native build。此前 `p3b` 失败、
`p3c` 部分检查/中断及失败 cost smoke 保留为历史尝试，不作为此 code revision 的结果。
更广生产签字仍单独处理。

### 迁移与准入顺序

1. 评审三份协调修订的标准（P0）。
2. 准入一个有界的 CPU reference 替代组合，并在现有实例化路径定义实体绑定（P1/P2）。
3. 将所选类型化契约 lowering 到原生执行图（P3），证明实际顺序、发布及故障语义。
4. 使用通用非交战合成 fixture 验证异构实体、参数/状态隔离、递归组合和环境输入（P4/P5）；
   泛化前验证第二个非交战 consumer，并相对基线测量构造成本、步进成本、内存与吞吐量。
5. 仅在具备 parity 证据时迁移默认路径，待 consumer 迁移后退役被替代的 adapter（P6）。

更广泛的生产准入仍需独立 owner 决策。静态 frontend 或本实施方向不改变 CUDA、外部 artifact
信任、运行中热替换或现有生产模型行为。若第二个 consumer 不足以证明抽象价值，保留有界证明，
不增加通用执行框架。
