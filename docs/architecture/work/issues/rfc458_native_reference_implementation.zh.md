# RFC #458：有界原生 reference 实现

语言：
- 英文规范页：[rfc458_native_reference_implementation.md](rfc458_native_reference_implementation.md)
- 中文配套页：`rfc458_native_reference_implementation.zh.md`

Document kind: `implementation-checkpoint`
Lifecycle: `in-progress`
Canonical: `docs/architecture/work/issues/rfc458_native_reference_implementation.md`
Owner: `architecture/runtime-composition` 与 mechanism/content/runtime owner
源码核对：`2026-12-07` 当前 worktree；不是新构建验证日期

## 状态与权威

本记录描述 [RFC #458](https://github.com/Void0312Aurora/Echelon-Forge/issues/458)
当前源码边界，不是 P3-P6 完成准入或实测结果。HEI clean build 已针对代码源码检查点
`57067f8c2` 启动，此处尚未记录完成的新构建结果；下文原生
执行、binding、兼容性与成本均为 **pending**。RFC issue closed 不代表实现完成或 owner
签字。源码中的 test、旧二进制和历史资格测量均不自动变成本实现的证据。

交接状态：首轮 clean-build target 已产出部分结果，但 default→reference facade 顺序暴露
native reflection/component-ID 冲突，修复与源码重新 freeze 正在进行。部分 target 成功不等于
aggregate verification；须记录下一次 source/build identity 及最终 native/binding/cost 证据，
再更新 pending gate。

三份协调标准继续是权威：[runtime composition 基线](../../standards/runtime_composition_baseline.zh.md)、
[机制端口 ADR](../../standards/typed_mechanism_ports_adr.zh.md) 和
[平台蓝图 ADR](../../standards/platform_blueprint_assembly_adr.zh.md)。旧检查点、测试结果与
成本保留原有作用域。通用 authoring projection 仍为 qualification-only，ADR 仍 proposed；
本记录仅描述显式有界的原生 reference 包。

## 显式 profile 与唯一原生权威链

以下数量指 component / resolved-system / kernel-system contribution，不表示每个
contribution 恰好安装一个 Flecs node。

| 选择 | 当前源码边界 |
| --- | --- |
| `builtin.default_compatibility` | 维护中的默认值，冻结 **94/37/3**；默认算法和行为不变。 |
| `builtin.mechanism_reference.v1` | 显式有界 reference profile，当前 **101/43/3**；保留 default 前缀，追加七个 component/六个 system。 |
| Backend | 两者均复用维护中的 `cpu_exact.reference` 和现有 backend provider；不宣称 CUDA parity。 |

reference [generated closed execution plan](../../../../src/runtime/contracts/composition/mechanism_reference_execution_plan.v1.generated.h)
经 [facade constructor](../../../../src/runtime/facade/runtime_facade.cpp) 显式选择。
[authority validator](../../../../src/runtime/contracts/authority/runtime_authority_contract.cpp)
验证 closed-plan shape、canonical wrapper、hash 和 owner join；随后
[原生 profile admission](../../../../src/runtime/providers/default_simulation_provider_catalog.cpp)
将**完整**解析后 reference resolved artifact 与 generated owner artifact 比较，覆盖 provider
configuration 和 graph metadata。profile 字符串、数量、重封存 hash 或 caller `admitted`
标记都不构成 admission。
[core closed-plan bridge](../../../../src/core/engine/default_executable_composition_graph.cpp)
对 facade 显式选择的**两个** profile 都 pin 完整 generated built-in owner artifact。
既有 legacy native provider-extension seam 保持自身准入行为，不扩大 facade closed-plan 准入。

已准入 plan 走现有 facade → backend provider → `WorldBatchRuntime` → `SimulationKernel`
路径，复用 `build_default_simulation_composition` / `build_default_simulation_composition_impl`、
既有 service catalog、`IUnitFactory` / `DefaultUnitFactory` 及原生 Flecs function。
不可变 [selected contribution view](../../../../src/core/engine/system_contribution_registry.cpp)
按 native function mapping 与 resolved graph 校验；同一选择驱动注册、
[executable graph hashing/topology diagnostics](../../../../src/core/engine/simulation_kernel_systems.cpp)。
[facade evidence](../../../../src/runtime/facade/runtime_facade_composition_evidence.cpp)
将实际 world identity 与已准入 closed-plan anchor 对照，不静默替换为 default profile 常量。

batch 从 zero resize、缩减重建或 reset 时保留 reference 选择；zero-world evidence 仍报告没有
realized world。源码已包含这些边界用例，新执行证据 pending。不增加 interpreter、mechanism
dispatcher、scheduler、provider scope、schema/implementation registry 或第二执行 owner。
Python 仅 author data 并调用维护中原生 facade；raw-world binding/callback 不是业务机制执行路径。

默认 `RuntimeFacade`、`WorldBatchRuntime` 与 `SimulationKernel` constructor 均显式委托
generated default closed execution plan，与显式 default-plan caller 走共同路径。这是构造
共享路径，不是默认 physics retuning、database migration 或 Cordis production-profile cutover。

Flecs 跨 world 缓存 C++ component ID。reference bootstrap 因而先安装原样的 default
component/system 前缀和共同 reflection schema，再追加 reference-only 类型与 system。
default 注册保持既有顺序；没有固定 component ID 或平行类型注册表。两种 profile 创建顺序及
销毁后重建均有显式 regression case，此处新 HEI 执行证据仍 pending。

这是经 closed contribution metadata 和 native phase dependency 的 exact-artifact native
lowering，不表示任意 authored graph 已通过通用 mechanism-to-`StageNodeManifest`
qualification adapter，也不扩大到任意 sampling epoch、query-cache 共享或第三方模型替换。

## 实体准入与唯一 footprint

[Python author](../../../../python/mechanisms/reference_physics.py) 定义三个封闭非交战 graph：

| Graph ID | Entity-local state | 允许的参数覆盖 |
| --- | --- | --- |
| `reference_physics.room_temperature.v1` | Thermal model/state/workspace | `wall_heat_flow.conductance_w_per_k`；`thermal_integrate.thermal_capacity_j_per_k`、`initial_temperature_k`。 |
| `reference_physics.heated_room.v1` | 静态递归 lowering 后的一份 thermal model/state/workspace | 仅 `heater_source.power_w`；精确 room child default 由 graph 绑定。 |
| `reference_physics.linear_drag.v1` | Motion model/state/workspace 与现有 pose/velocity 发布投影 | `linear_drag_force.drag_coefficient_kg_per_s`；`motion_integrate.mass_kg`。初始 pose/velocity 来自 spawn placement。 |

唯一准入的 native footprint 是 owner 提供的 `ReferencePhysicsBody`，每 entity **恰好一个**
上述完整 binding。同一 world 可混合 room、heated-room 和 drag entity；不同参数可共享结构，
但不共享 mutable state、step scratch 或 binding identity。一个 entity 不组合 thermal 与
motion footprint；向 legacy aircraft 绑定 reference motion 不取得其 force/pose ownership。

[结构 DTO validation](../../../../src/runtime/contracts/platform_capability_contracts.h) 本身不
授予执行权；default/generic validation 保留对非空 mechanism binding 的否决。仅在显式
reference 选择下，[`DefaultUnitFactory::admit_spawn_plan`](../../../../src/models/core/default_unit_factory.h)
对照当前 factory capability 语义，并调用
[reference admission owner](../../../../src/models/physics/reference_physics_admission.h)。
现有 factory 签发不可变 owner-local
[`AdmittedSpawnPlan`](../../../../src/core/interfaces/unit_factory.h)，包含 lowering 后 model
参数与传入 resolved-plan evidence。[kernel](../../../../src/core/engine/simulation_kernel.cpp)
在 entity reservation/stable serial 分配前 preflight，再于同一次 composition operation
的 factory materialization 阶段消费 token。传入 binding 不会因重新解析 type-name default 而丢弃。

预期 preflight error 保持 batch 健康、不发布所请求实体。reservation/materialization 开始
后的 factory、observer、callback failure 继续走既有 batch fault fence，包括 admission-error
类型。facade setup 可能已经 reset world 或创建此前实体，并非全有或全无 setup transaction。

`ReferencePhysicsBody` 的 type-name-only spawn 失败；加载 definition 时禁止覆盖其 owner
definition。legacy [`try_set_entity_kinematics`](../../../../src/core/engine/world_batch_runtime.cpp)
对 reference model entity 在 mutation 前返回 false，避免新 environment-query pose 与旧
motion state 共存、又在 publication 时被覆盖。model/state/factory-definition 热替换尚未准入。

## 参数字节、graph 闭包与递归 lowering

[`MechanismBindingReference`](../../../../python/mechanisms/ports.py) 使用 Python author
自身的 sorted、compact UTF-8 JSON encoder，值有限且无非必要空白。native owner 在数值转换
前 hash **传入参数字节**，不 hash double roundtrip 后的重序列化。native parse 接受 compact
ordered-unique JSON object 和允许的有限数值字段；这不证明符合 Python encoder 完全相同的
lexical canonical form。integer `750`、float `750.0`、有限 exponent `7.5e+02` 可以产生
相同 model 有效值，但 parameter/binding digest **不同**。boolean、未知 model 参数、越界/
非有限值在 admission 失败。这一有界参数面不改变 composition-v1 configuration 的
integer-only canonicalization 契约。

native owner pin 完整 generated graph SHA-256 闭包，而非仅 implementation ID。闭包包括
node/edge、port、schema、单位/坐标系、freshness、previous-state feedback、state ownership、
clock、default 和 composite boundary binding。
[generated graph artifact](../../../../src/runtime/contracts/mechanisms/reference_physics.v1.generated.h)
单独不授予执行权；更改必须显式更新 native owner pin 并评审，regeneration 不自动形成原生准入。

heated-room 验证精确 room child、派生 composite ref、public input/output binding 和 native
stage mapping。不可变 heater source 折叠为 thermal 参数，room child 静态 lowering 到现有
原生 thermal stage。只有**一次 terminal publish**，不是嵌套 runtime graph interpretation
或重复发布。parent binding identity 保留 heater power，child digest 保留其 default 与依赖。

## 实际顺序、环境与数值边界

[六个原生 reference system](../../../../src/systems/physics/reference_physics_systems.cpp)
通过显式 Flecs phase dependency 串联：

`PostUpdate → EFReferenceSampleEnvironment → EFReferenceThermalFlow →
EFReferenceThermalIntegrate → EFReferenceMotionForce →
EFReferenceMotionIntegrate → EFReferencePublish`。

contribution ordinal 绑定 native factory；正常 `progress` 由实际 phase dependency 决定。
这是串行 fixed-step 执行，不从 advisory clock metadata 推导 multirate scheduling。

采样 epoch 是 `reference_package_step_start_after_post_update`：本包采样 phase 按每个
entity 当前 local-ENU placement 新调用 `IEnvironmentModel::get_atmosphere_at`；temperature
单位 Kelvin，wind 为 local-ENU m/s。这些是现有 environment service 的输入，不是配置值、
全局 pre-update environment snapshot 或新 environment owner。API 没有独立时间实参，采样
使用该 phase 可见的 service state。

令 `h = dt_seconds`，previous committed temperature 为 `T`、fresh ambient 为 `Ta`、
conductance 为 `G`、capacity 为 `C`、heater power 为 `P`：thermal explicit Euler 为
`Q = G*(Ta-T)`、`T_next = T + h*(Q+P)/C`。
drag coefficient 为 `b`、mass 为 `m`、velocity 为 `v`、wind 为 `w`、position 为 `x`：
`F = -b*(v-w)`、`v_next = v + h*F/m`、`x_next = x + h*v_next`；位置更新为
semi-implicit，不是使用旧速度的 explicit Euler。

guard 要求有限正 `h`、正 capacity/mass、非负 conductance/drag/heater、有效有限 prior/input/
candidate 和未耗尽 publication index。thermal 要求有限 `h*G/C <= 1`；drag 要求有限
`h*b/m <= 1`，即本包有界 passive/nonoscillating contract。admission 校验模型参数，runtime
按所选模型检查 `dt`；这不构成物理标定或 timestep 不变性证据。

## 发布与故障作用域

sample/compute/integrate 只改变 entity-local workspace。最终 publisher 在任何 reference
entity 提交前验证**全部 thermal 与 motion candidate**，并准备现有 state/projection pointer。
commit tail 仅赋值现有 scalar/Vec3 字段、递增 publication index；不再 child call、allocation、
query 或 structural ECS write。因此后续实体无效时，所有 reference published state/index
保持原值，未提交 scratch 则允许改变。

这是 **reference 包** publication transaction。此前 default system 可能已经提交，后续
callback/OnStore 和整个 facade setup 均在事务之外；不是 default-world、batch-wide 或任意
callback rollback。

native callback 在 Flecs 内 fence child exception 及 query/iteration error。持久 world
`FailureState` latch 首个 fault，不让 C++ exception 穿过 Flecs callback；即便 diagnostic
text 分配失败，scalar latch 仍是权威。`SimulationKernel::step` 在 retry 前及 `progress`
后检查，再抛入既有 `WorldBatchRuntime` batch fault/poison fence；latched kernel retry
不静默推进。既有 reset 删除 simulation entity、清 latch、重启 episode clock/serial
identity，不宣称回滚失败时已完成的工作。

## 显式排除的路径

- [manual exact trace、direct-stage execution 和 replay clock restore](../../../../src/core/engine/exact_stage_inventory.cpp)
  仍只准入 default compatibility，reference 保持 fail-closed。
- [native world snapshot export/restore](../../../../src/core/engine/native_world_state_codec.cpp)
  在 lazy reflection/query/state write 前显式 gate reference profile，restore 早期返回 false；
  空 reference world 也不例外。native snapshot facts/fork 不构成 reference 准入。
  [scenario/factory reproduction gate](../../../../src/core/engine/native_scenario_settings_codec.cpp)
  同样保留 default-factory 边界；不宣称 reference state-complete codec 或 fork/replay 证明。
- 不启用 raw binding 业务执行、live graph interpreter、外部 artifact distribution、新 registry、
  model/state 热替换、database cutover、默认算法 retuning 或更广 Cordis profile/provider 准入。

## 验证与成本证据账本

源码实现不等于 phase gate 完成：

| Phase | 已有源码的有界切片 | 新 HEI 证据 / phase 决策 |
| --- | --- | --- |
| P3 | 精确 profile/closed-plan 准入、factory-owned entity lowering、六个 Flecs system 与 reference publication/fault fence。 | **pending** — build、实际 topology、公式与 fault test；不宣称 P3 完成。 |
| P4 | 同 world 异构 reference entity、独立 parameter/state 与 spawn placement。 | **pending** — native/facade 执行与 owner 评审。 |
| P5 | 一次 publisher 的静态递归 heated-room lowering、第二个非交战 drag consumer、fresh environment 输入与 runtime guard。 | **pending** — 递归/consumer qualification、原生行为、成本与 owner 评审。 |
| P6 | 默认 constructor 走显式 generated default closed-plan 共同路径，selected view 驱动 registration/hash/evidence；不 retune 算法或切换 database/Cordis。 | **pending** — 新 default-path parity、maintained caller、成本比较与退役决策。 |

仅用已评审源码的新 build 更新此表，保持历史检查点完整。源码核对时每行均 **pending**，
不推断 pass count、speedup、cost 或 P3-P6 完成。

| 证据项 | 必需记录 / 源码覆盖 | 当前状态 |
| --- | --- | --- |
| Source/build identity | Commit、dirty diff/artifact digest、host/compiler/options、新 build 目录与 log。 | **pending — `57067f8c2` clean HEI build 已启动，未记录结果** |
| Generated freshness/identity | Graph、reference composition/closed-plan freshness check、default artifact diff、完整 native graph pin。 | **pending** |
| P3 精确选择/topology | [Composition test](../../../../src/tests/test_mechanism_reference_composition.cpp)：default 前缀、94/37/3 与 101/43/3、精确 manifest 否决、graph hash 与安装 topology。 | **pending — 已有 test 源码，执行未验证** |
| P3 owner preflight/materialization | [Admission test](../../../../src/tests/test_reference_physics_admission.cpp)：binding/parameter/hash fault、唯一 footprint、预期失败无 serial/entity mutation、replacement guard。 | **pending — 已有 test 源码，执行未验证** |
| P3/P4/P5 runtime 语义 | [Execution test](../../../../src/tests/test_reference_physics_execution.cpp)：fresh environment、独立 state/parameter、公式、guard、validate-all publication、child fault。 | **pending — 已有 test 源码，执行未验证** |
| P4/P5 facade/native fault fence | [Facade test](../../../../src/tests/test_reference_physics_facade.cpp)：显式 closed-plan 选择、resize/reset/evidence、default 否决、snapshot gate 与 batch failure。 | **pending — 已有 test 源码，执行未验证** |
| Python author → native facade | [Binding test](../../../../tests/runtime/bindings/test_reference_physics_facade_bindings.py)、native module 绝对路径/source-build identity 与加载新鲜度。 | **pending — 已有 test 源码，新 module 未验证** |
| P1/P2 authoring qualification | [Reference authoring test](../../../../tests/architecture/mechanisms/test_reference_physics.py)，包括完整 graph/composite/parameter identity。 | **pending，针对当前源码检查点** |
| P6 default 共同路径 parity | 默认 ctor 对比显式 generated default closed plan；identity/behavior/publication/fault contract 不变及 maintained caller regression。 | **pending** |
| Construction cost | 同 build default/reference、world/entity/parameter variant、warmup/repetition、分布及绝对时间。 | **pending — 无测量** |
| Step cost 与 throughput | 固定 scenario/dt/entity/world、backend/thread policy、分布、每步绝对成本及 entity/world throughput。 | **pending — 无测量** |
| Memory | 同 workload/build、测量方法、baseline/reference 与 model/workspace/plan 增量开销。 | **pending — 无测量** |
| Owner/phase 处置 | 经评审 evidence link 及 P3/P4/P5/P6 各 gate 决策；issue 状态不替代此项。 | **pending — 不宣称完成** |

可更新字段：`source_revision = 57067f8c2 (build target; completion pending)`、`dirty_diff_digest = pending`、
`HEI_build_identity = pending`、`native_module_path = pending`、
`commands_and_logs = pending`、`test_counts = pending`、`cost_artifacts = pending`、
`owner_decisions = pending`。验证后仅替换对应字段/行，同步英文规范页；不删除历史
Air/Ground/blueprint 或 preflight 证据。
