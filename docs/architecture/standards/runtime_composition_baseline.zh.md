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
Last verified: `2026-08-23`

相关权威：

- [仿真系统架构设计](simulation_system_architecture_design.zh.md)
- [Runtime workflow 与 contract 基线](runtime_workflow_and_contract_baseline.zh.md)
- [已归档 Cordis composition 计划](../work/archive/cordis_simulation_composition_kernel/README.zh.md)

## 已接受边界

维护中基线只接受仓库自有 `builtin.default_compatibility` profile 与
`cpu_exact.reference` backend。Experiment intent 由仓库 Cordis producer lowering，
与 owner admission join，生成 canonical requested/resolved artifact，再由原生 C++
重新校验并仅由原生 runtime 执行。Python 是该原生 runtime 的已接受 caller，不是第二个
仿真 owner。

本标准不准入更多 profile/provider、CUDA parity、Node host、外部 plugin distribution
或 state-complete replay。

## 权威链

维护中的方向只有一条：

1. Experiment Face 拥有实验意图。
2. `@echelon-forge/cordis-runtime` 拥有已准入默认 profile 的高层 lowering 与仓库
   package/provenance layer。
3. 各 category owner 把 descriptor 准入版本化 catalog lock。Cordis 不能发明或私自
   准入 model、system、backend、domain、evidence 或 security implementation。
4. requested/resolved 低层 manifest 是 producer/native 交换面；原生代码重新解析、
   校验 identity 和 owner join。
5. `build_default_simulation_composition` 是唯一准入的 production entry，
   `build_default_simulation_composition_impl` 是唯一原生 model/service realization function；
   已记录的 test-only publication-failure wrapper 委托该 realizer。
   `materialize_default_world_batch_backend` 是维护中的 backend-provider materializer。
6. `SimulationKernel::step` 与原生 stage/runtime owner 继续是唯一确定性执行权威。
   Cordis 与 binding 不执行 semantic stage callback。

## 构造与兼容规则

- `SimulationKernel(std::string resolved_manifest_json)` 是显式原生 manifest bridge。
- `SimulationKernel()` 为既有 C++/Python diagnostics 与 compatibility caller 保留，但必须
  把生成的默认 resolved artifact 显式交给同一个原生 builder。空输入不得表示“选择隐藏
  default”。
- `WorldBatchRuntime` 是内部 native-backend wrapper。维护中的 host 代码通过
  `RuntimeFacade` 进入，concrete backend 只能由已准入 backend-provider catalog 选择。
- constructor、setter、binding、package 或环境变量不得成为另一条 model/service/system/
  backend composition truth source。
- test-only publication-failure seam 必须使用 generated 默认 artifact 与共享 native realizer；
  它只能注入具名 staged publication failure，不能成为 runtime configuration surface。
- 已退场 model replacement setter 必须保持不存在。未来 replacement protocol 需要
  owner 批准的 lifecycle/rebuild contract；禁止重新引入临时 setter。

## Graph、Lifecycle 与 Evidence 规则

- owner-derived contribution registry 与 admitted catalog lock 拥有 component/system/provider
  membership；文件发现和 Cordis package discovery 不授予 admission。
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
| Node host adapter | `interfaces/node` | 明确批准的 host use case 与 P6-B dispatch |
| 更广 profile/provider | `architecture/runtime-composition` 加 category owner | owner admission 与 profile/provider parity evidence |
| CUDA backend parity | `runtime/backend` | 独立 exact-runtime CUDA admission 与 parity gate |
| 外部 plugin distribution/signing | `owner.security` | authenticity、ABI、distribution 与 trust policy |
| 完整 state replay | `runtime/evidence` | 超出 composition compatibility 的 state-complete replay contract |

held 残余不得削弱默认 producer/native 路径，也不会因未来使用“plugin”或“Cordis”字样而
被隐式接受。

## 可执行治理

P8 closure record 是
[`default_runtime_composition_migration_closure.v1.json`](../../../tests/architecture/composition/fixtures/default_runtime_composition_migration_closure.v1.json)，
由
[`runtime_composition_migration_closure.py`](../../../tools/maintenance/runtime_composition_migration_closure.py)
生成和校验。guard 清点维护中 caller，绑定已接受 authority hash，证明退场 surface 不存在，
并拒绝重新封存的 authority、caller、setter、residual owner 或 Node-admission forgery。

修改本基线需要相关 owner、重生成 closure evidence、Cordis/native vertical conformance、
聚焦 native/Python test 与 documentation/link validation。

## RFC #458：实体级机制组合（实施方向）

[RFC #458](https://github.com/Void0312Aurora/Echelon-Forge/issues/458) 将实体级异构
机制选择确定为目标架构。本节规定迁移边界，不启用其他生产 profile，也不改变上文已接受边界。

- Runtime Composition 准入带版本的实现及共享资源；实体实例化从已准入集合选择解析后的机制计划。
  Profile 是预设组合，不是所有合法计划的穷举。
- 分离 provider/service 生命周期、实体绑定和可变状态。执行契约允许时共享不可变实现资源和
  结构相同的解析计划；没有具体资源生命周期需求时不增加 entity provider scope。
- 在发布前完成解析和绑定。原生 owner 校验实现、参数、依赖及后端兼容性；requested/resolved
  identity 绑定实际选择及依赖。Cordis 不得代替 owner 准入 descriptor。
- 原生 runtime 与实际 Flecs topology 保持权威。保留冻结默认 profile 的证据及 generation/rollback
  规则；不引入 replacement setter、第二调度器或未准入机制图的解释执行。

实体实例化遵循[平台蓝图 ADR](platform_blueprint_assembly_adr.zh.md)，端口、状态及时钟遵循
[机制端口 ADR](typed_mechanism_ports_adr.zh.md)。贡献清单变更与 #392 协调；从准入注册表推导
结构不变量，同时保留冻结 profile 的身份校验。

### 类型化实例化预检（P3 前置切片）

两个类型化 facade setup surface 与直接原生类型化入口均将传入的解析计划送达现有工厂。
序列化的 `admitted` 标记和内容摘要是声明，不是原生执行权威。工厂将完整 capability 语义
与实际选择的 definition 对照，签发 owner-local 不可变快照；预检与消费位于同一次 kernel
composition operation 内。内容 definition reference 保留 P2 的 provenance 含义；这项
capability 对照不证明内容摘要对应当前已加载的原生 definition。

预期的类型化预检失败发生在实体预留和 stable serial 分配前，batch 保持健康。实例化开始后，
工厂、observer 与 callback 故障继续沿用现有 batch fault fence；在该阶段抛出 admission-error
类型也按故障处理。Facade setup 在逐项检查类型化请求前可能已经 reset 或创建其他实体，
因此这不是整个 world setup 的全有或全无保证。

非空机制绑定继续 fail-closed，直至实现、参数、依赖、scheduler lowering 与 publication 获得
owner 准入。此项前置切片不构成原生机制执行或 P3 完成的证据。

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
