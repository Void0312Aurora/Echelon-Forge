# RFC #458：有界原生 reference 实现

语言：
- 英文规范页：[rfc458_native_reference_implementation.md](rfc458_native_reference_implementation.md)
- 中文配套页：`rfc458_native_reference_implementation.zh.md`

Document kind: `implementation-checkpoint`
Lifecycle: `implementation-complete`
Canonical: `docs/architecture/work/issues/rfc458_native_reference_implementation.md`
Owner: `architecture/runtime-composition` 与 mechanism/content/runtime owner
源码核对与有界 HEI 证据：`2026-12-07`；实际构建源码身份见下文

## 状态与权威

[RFC #458](https://github.com/Void0312Aurora/Echelon-Forge/issues/458) 的有界 P3-P6
工程交付已完成：显式准入 reference 包具备新 native/binding 执行、maintained default-path
回归及 construction、step、memory、throughput 实测记录。这**不是 broader production
准入或 owner 签字**，也不宣称 aggregate qualification 全绿。原 `p3d` runner exit 1：
120 个 stage 中 119 个 rc 0，guard 52 保留两个继承的 Ground binding failure；header selector
另请求了不存在的 object，只读补证记录正确 TU。两项均在下文及未修改 raw archive 中保留。

[可移植证据 manifest](rfc458_native_reference_evidence_manifest.json) 保存冻结身份、command/log
hash、stage observation 与全部 38 行成本。实际 native build 源码为
`4401e4941f99b762629b4968d821cc20b9327d80`，不是后续 doc-only commit。RFC issue closed、
静态 validator 或 agent report 均不替代独立的 broader-production owner 决策。

历史尝试单独保留：`p3b` 失败；`p3c` 在 `BrokenPipe` 中断前记录 77 项 staged check，
其中 70 green、7 red。其 cost smoke 也失败，没有形成被接受的正式 metric。这些部分记录
不验证当前源码，也不关闭 phase。`57067f8c2` 保留为历史 build target；仅单独标明身份的
`p3d` 证据支撑本记录的有界工程结论。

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

batch 从 zero resize、缩减重建或 reset 时保留 reference 选择。`reset_batch` 推进 batch
generation，但保留各 world 的 composition/provider scope；reset 前后 composition evidence
hash 与 `world_instances` 相同是预期行为。shrink/destroy 后 regrow 才创建新的 provider-scope
instance ID。zero-world evidence 仍报告没有 realized world；这些边界在新 reference facade
及 full composition-evidence run 中通过。不增加 interpreter、mechanism
dispatcher、scheduler、provider scope、schema/implementation registry 或第二执行 owner。
Python 仅 author data 并调用维护中原生 facade；raw-world binding/callback 不是业务机制执行路径。

默认 `RuntimeFacade`、`WorldBatchRuntime` 与 `SimulationKernel` constructor 均显式委托
generated default closed execution plan，与显式 default-plan caller 走共同路径。这是构造
共享路径，不是默认 physics retuning、database migration 或 Runtime production-profile cutover。

Flecs 跨 world 缓存 C++ component ID。统一
[`register_selected_contributions`](../../../../src/core/engine/system_contribution_registry.cpp)
bootstrap 依次安装原样的 94-component/40-system default 前缀、共同 state-transfer reflection
schema、`ecs.component<SimObject>()`，再追加七个 reference 类型与六个 system。`SimObject`
是既有 lifecycle cleanup tag，不是新增 manifest contribution，也不改变 default 注册顺序。
先收回其共享 ID，避免后续 world 中 motion entity 的 cleanup tag 与 `ThermalModel` 别名冲突。
raw execution fixture 使用同一完整 bootstrap，禁用无关 installed task，同时保留真实 phase 链。
混合 profile 测试覆盖两种创建顺序、销毁重建及真实 typed motion spawn/step。default world
kinematics 在 reference `has<T>` 查询前先检查已准入 profile，避免隐式注册 reference 类型。
这些回归在 normal/randomized full composition-evidence run 均通过；独立继承的 architecture
failure 保留，不伪装成 native 通过或将其隐藏。

P6 源码清理移除五个无 caller 的 default registry helper：`default_component_contributions`、
`default_system_contributions`、`kernel_system_contributions`、`validate_default_contribution_graph`
和 `register_default_system_contributions`，并移除无 caller 的 provider-side
`validate_default_simulation_composition_manifest` validator。partial registration helper 留在
implementation 内部。13 个 native fixture 文件仍使用的 `register_default_component_contributions`
保名并委托 selected default component helper，不维护重复注册循环。该清理和共同 default
构造路径不调整算法。共同入口 parity、新 maintained normal/randomized 回归及同 build 成本
记录共同支撑有界 P6 consolidation；不宣称 old-binary differential 或 production cutover。

这仍是 exact-artifact native lowering。下文有界六节点 qualification bridge 不准入任意 authored
graph、任意 sampling epoch、query-cache 共享或第三方模型替换。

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

现有 [StageNodeManifest catalog](../../../../src/runtime/contracts/stage_node_manifest_registry.h)
新增 owner-selected profile view：无参数/default 枚举继续保留同样三个 maintained entry；
reference 追加六个，共九个 maintained entry。`WorldBatchRuntime` 保存已准入 profile，
即使 zero world 也导出对应 catalog；metadata 不等于 realized-world evidence。内部 wrapper
的 Python closed-plan constructor overload 用于 metadata inspection，不替代维护中的 facade
业务路径。

[owner-specific Python projector](../../../../python/mechanisms/reference_physics.py) 复用
`project_stage_manifest_qualification`，消费 native manifest DTO snapshot 及单独显式传入的
native-system pipeline order。它 pin closed graph 并检查 owner/packet/publication 契约；
结果保持 `qualification_only=true, executable=false`。只有 `reference.publish.v1` 声明持久
business state/projection write；五个非 publisher 用 typed packet/read snapshot 描述 scratch，
采样在 `reference_step_reset` 重置 entity-local workspace。failure latch 是 diagnostic control
state，不是另一个 business publisher。heated-room 在静态折叠 heater 后仅投影精确 pinned
room child，不虚构第七个 runtime system 或已执行的 parent graph。绑定测试和[基准](../../../../tools/benchmarks/benchmark_reference_physics.py)
从同一已步进的 `RuntimeFacade` 读取所选清单和逐 World 实际流水线顺序。对每个已准入
绑定的图，投影器核对读分片、同窗口依赖边、延迟反馈、屏障、时延和失败证据。基准在
计时外分别记录原图与投影图的身份；空 World 不凭注册信息获得图资格。零 World 的
原始目录仅用于验证元数据边界。

源码测试在 seed-42 reset、反序 entity allocation 和 fresh kernel 下比较逐步变风的 16 个
fixed step，按 binding 而非 numeric entity ID 对齐，精确比较 published thermal/motion
state、publication index 及 pose/velocity projection。独立 selected-kernel test 将 resolved
六节点 owner mapping 对照 unique installed node 与过滤后的 candidate/active pipeline order。
raw execution test 在 `PostUpdate` 修改环境，并在 publish 前观察 candidate ready、prior state
仍可见。这些 oracle 已在冻结 build 的 native suite 执行通过，属于有界同 build 确定性证据，
不证明跨平台浮点 replay，也不代表全部 architecture stage 全绿。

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
  空 reference world 也不例外。native snapshot facts/fork 不构成 reference 准入：snapshot
  facts 抛错，而 valid-horizon facade fork 路径捕获 clone failure，返回空 branch（`nullptr`）。
  另一个 [scenario serialization](../../../../src/core/engine/native_scenario_settings_codec.cpp)
  边界检查 `factory->has_only_builtin_definitions()`；启用 reference 的 `DefaultUnitFactory`
  返回 false。`restore_scenario_settings` 没有对应的显式 profile gate，而是 decode/apply
  environment settings/tuning；这个更窄的 restore function 不是 reference state-complete
  world codec 或 fork/replay 证明。
- 不启用 raw binding 业务执行、live graph interpreter、外部 artifact distribution、新 registry、
  model/state 热替换、database cutover、默认算法 retuning 或更广 Runtime profile/provider 准入。

## 验证与成本证据账本

### 冻结构建与 artifact identity

[tracked manifest](rfc458_native_reference_evidence_manifest.json) 是可移植记录；原 raw log 和
allowlist 后置补证已保存在[固定摘要的 Release 附件](https://github.com/Void0312Aurora/Echelon-Forge/releases/tag/rfc458-hei-evidence-20261207)，
不作为大批数据提交入库。该取回入口不改变历史 build 身份，也不把 partial qualification 变成通过。

| Anchor | 记录值 |
| --- | --- |
| 实际构建 source / tree | `4401e4941f99b762629b4968d821cc20b9327d80` / `99d640f3b019408c2a79597aad40a44713459e3f` |
| Source manifest | 3,302 个 tracked file；重算 SHA-256 `fe5303a09e231d3f645e2ac40d3d4f27e4c7318a2e3c4da1bd315c077a21c16b`，before/after 相同 |
| Source/main checkout integrity | before/after source status 为空；main-checkout status 未变（不表示无关 main checkout 原本 clean） |
| Build | Linux x86-64、GNU C++ 15.2.0、CMake 4.2.3、Ninja、Release，12 个 requested target 全部 `--clean-first` 构建 |
| Native module | `/home/void0312/Workshop/CMO/.worktrees/458-p3-p6/build-hei-p3-p6/ef_py.cpython-313-x86_64-linux-gnu.so` |
| Native module SHA-256 | `83ec3f4053cb71b6a875d27afacbd585cf3ebc704b91db57f3d66c5cfd3d58c6`，provenance 与全部正式 cost report 相同 |
| 原 run archive SHA-256 | `4a8d09a011409486f5a4b772d5aaf9f96c71745e3d518688e119bf77e7686f19` |
| 原 run 结果 | 120 stage、119 rc 0、1 nonzero，completion exit 1、无 fatal exception；strict qualification summary **partial**，独立 formal-cost summary **complete** |

post-run host record 为双路 Xeon E5-2696 v4、44 physical core / 88 logical CPU；它是之后的
metadata snapshot，不是测量时 load、frequency 或 affinity 证据。后续 doc-only revision 不改变
实际构建和测量的 source/module 身份。

### 持久取回与独立完整性校验

证据 Release tag 指向含 frozen manifest 的文档提交 `5e9e917dc`；实际 native build 仍为
`4401e4941`，不是 tag 对应提交。三份附件均已从公开 URL 再次下载并核对字节数及摘要：

| Asset | Bytes | SHA-256 |
| --- | ---: | --- |
| `ef458-hei-p3d-logs-20261207.tar.gz` | 459,818 | `4a8d09a011409486f5a4b772d5aaf9f96c71745e3d518688e119bf77e7686f19` |
| `ef458-hei-p3d-postrun-supplement-20261207.zip` | 83,458 | `2b06f32625887be32061c61fd6b1e287b9ae396be0a306bcaff186ce5926fcba` |
| `SHA256SUMS.txt` | 215 | `16851becb445d707fcd2cec43bf0f248f6ddc851e6ed5fcb2813c7db9706be03` |

原包保持原字节，包含全部 20 份正式 cost 原始报告（shared/isolated 各 19 行）、isolated
索引、smoke 报告、阶段日志、source manifest 及实际 run script。独立的 15-file 补证包仅加入
四份 strict summary、checker、Guard 52 比较/重放日志、后置 header proof 及主机/编译器记录。
不分发 native binary、展开的源码 bundle 或 pytest 临时目录；module 路径/摘要只记录身份，
不承诺提供可下载二进制。取回校验无需 synthetic checker fixture，因此未包含它们。后续审阅
修复或 diagnostic metadata 新字段不重写原 manifest 和归档字节。

在含本文 manifest 的 checkout 根目录，用全新的临时目录执行：

```bash
set -euo pipefail
repo="$PWD"
scratch="$(mktemp -d)"
cd "$scratch"
base=https://github.com/Void0312Aurora/Echelon-Forge/releases/download/rfc458-hei-evidence-20261207
for asset in ef458-hei-p3d-logs-20261207.tar.gz ef458-hei-p3d-postrun-supplement-20261207.zip SHA256SUMS.txt; do
  curl --fail --location --output "$asset" "$base/$asset"
done
echo '16851becb445d707fcd2cec43bf0f248f6ddc851e6ed5fcb2813c7db9706be03  SHA256SUMS.txt' | sha256sum --check -
sha256sum --check SHA256SUMS.txt
mkdir -p artifacts/hei-preflight
cp ef458-hei-p3d-logs-20261207.tar.gz artifacts/hei-preflight/
tar -xzf ef458-hei-p3d-logs-20261207.tar.gz -C artifacts/hei-preflight
python -m zipfile -e ef458-hei-p3d-postrun-supplement-20261207.zip .
python - "$repo/docs/architecture/work/issues/rfc458_native_reference_evidence_manifest.json" <<'PY'
import hashlib, json, pathlib, sys
m = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
rows = m["artifacts"] + m["cost"]["raw_report_files"]
for row in rows:
    data = pathlib.Path(row["path"]).read_bytes()
    assert len(data) == row["bytes"] and hashlib.sha256(data).hexdigest() == row["sha256"], row["path"]
for row in m["qualification"]["stage_observations"]:
    data = (pathlib.Path("artifacts/hei-preflight/hei-p3d") / row["log"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == row["log_sha256"], row["log"]
print(len(rows), "artifact/report references and", len(m["qualification"]["stage_observations"]), "stage logs verified")
PY
```

以上恢复并核对全部 **39** 条 artifact/report 路径、大小、摘要及 **120** 份阶段日志，
不执行归档脚本或导入 native module。若需重算 strict summary，仅在解压树的可丢弃副本中
运行 `summarize_p3d.py`：其 CLI 会写 summary，并因保留的四项 qualification finding 返回
exit 1；cost 校验仍为 complete。

保留由仓库 owner 管理：继续保留上述名称和字节，需要时镜像固定摘要的文件；后续新增证据
使用新附件名，不替换本次证据。不宣称 GitHub 平台提供不可变性保证。该 Release 只是证据
保留，不是 runtime artifact distribution、准入 token 或更广 owner acceptance。

### 已观察执行与重复计数边界

| Stage | 实际结果 |
| --- | --- |
| Native reference admission | 11 test case / 1,350 assertion passed |
| Native reference execution | 11 / 141 passed |
| Native reference facade | 7 / 263 passed |
| Full composition evidence，normal 与 randomized | 各 22 / 1,043 passed |
| Whole native suite，normal 与 seed-458 randomized | 各 527 / 237,025 passed，另各 1 test case skipped |
| Native world batch | 36 / 697 passed |
| CTest fast / qualification / release | 3 / 8 / 8 passed，release executable preflight 完整 |
| Reference Python binding / typed binding | 6 / 22 passed |
| Qualified composition / typed platform parity / blueprint / facade evidence | 22 / 4 / 58 / 5 passed；blueprint 有 3 项 opt-in skip |
| Generator 与 architecture guard | 两个 freshness command rc 0；64 guard stage 中 63 个 rc 0，包括 reference authoring 与 native manifest qualification |
| Suite/CI/test-system regression 与 audit | 三个 runner-test stage 与三个 audit 均 rc 0 |

这些是**重复 stage observation，不是 unique test 总量**。normal/random、filtered/full、
standalone/CTest 与 pytest selection 存在有意重叠；native assertion 也受 fixture repetition
影响。原 stage command 与 parsed count 保留在 manifest，不制造 aggregate coverage 分数。

### 保留的失败与独立 audit 补证

guard 52 为 **2 failed、7 passed**：maintained binding surface 含
`get_ground_infantry_endurance_state`、`get_ground_infantry_work_sample`、
`has_ground_infantry_endurance`，broad-surface count 因此比 pin 多三项。该债来自 Ground change
`b4eb9a1cc90b1f6c03630aa76505dc58b7f9fd7e`，不是本 reference slice。
隔离 baseline replay（`rfc458-hei-evidence-20261207` 补证归档中的
`artifacts/hei-preflight/guard52-baseline/comparison.json`）
使用 `b84d717c1737ce06543b2b88b6ac3c080695774c` 与 frozen `4401e4941…` source-only bundle，
在同 Python 3.12.4 / pytest 7.4.3 环境均复现相同 2 failure / 7 pass；guard、helper、被解析
binding source 三份输入 byte-identical。maintained binding TU 本轮也无 diff。Ground owner
boundary/allowlist 评审由 [issue #490](https://github.com/Void0312Aurora/Echelon-Forge/issues/490)
跟踪；在该历史 checkpoint 仍 **pending**，当时未禁用 guard，也未宣布 owner 接受该债。
下述后续分类决定不重写 frozen failure。

### #490 后续决定：完整查询闭环归入 native-probe-only

2026-12-10，三个 Ground Endurance 查询整体判定为 **quarantine /
`native_probe_only`**，暂不属于 maintained API：

| 查询 | 有界职责 |
| --- | --- |
| `has_ground_infantry_endurance` | 能力准入判断；Ground 类型或 getter 返回的默认值不代表已准入。 |
| `get_ground_infantry_endurance_state` | Native Endurance 状态的只读值快照。 |
| `get_ground_infantry_work_sample` | 最新 native movement/work sample 的只读值快照。 |

现有调用方为 native/binding 测试及 RFC458 证据，没有生产调用方。三者组成完整的
能力/状态/样本查询闭环，整体收回边界，避免留下语义不完整的半维护接口。binding 只在
`bind_simulation_kernel_diagnostics_ground_native_probe_surface` 中注册，各自在精确
allowlist 中且仅注册一次。C++ `SimulationKernel` 实现和 native Endurance 执行保留；
迁移不删功能，也不承诺公共 API 稳定性，不向 `RuntimeFacade`/`WorldBatchRuntime`
增加这三个查询。

原有 Ground/Arnis 不得进入 maintained surface 的 guard 继续生效，不增加 skip/xfail，
也不恢复数值 count。验证须在记录的候选 SHA 上运行精确 allowlist、仅一次注册边界、
真实编译 binding 的能力/状态/样本闭环（含未配置实体与只读副本），以及 Ground native
movement/endurance 行为。候选新通过证据独立记录，原 guard 52 失败及归档保持原样。
**Native-probe 可用不等于 maintained Ground facade 已批准**；晋升仍须经过审查的
Ground owner package 提供明确 facade/contract 和独立准入证据。

原 header selector 选了不存在的 `bindings_runtime_contracts_platform.cpp.o`；12 份实际
selected object dependency record 存在，两份关键 world-batch/runtime-engine 的
`stage_node_manifest_registry.h` proof 均通过。
`2026-12-07T08:27:50Z` 的只读补证（`rfc458-hei-evidence-20261207` 补证归档中的
`artifacts/hei-preflight/hei-p3d-supplement/objects-existing.json`）
检查真实 `bindings_runtime_platform.cpp.o`，确认其 `platform_capability_contracts.h` 依赖
存在（`ninja -t deps` rc 0）；它本就不直接 include reference admission header。不宣称额外检查
另一 platform TU。source 保持 frozen SHA/clean，module hash 未变；没有 rebuild、benchmark
重跑或 raw archive 重写。strict summary 仍保留原 missing-object finding。

### RFC §5 验收矩阵与有界 phase 结论

| §5 项 | 有界证据与结论 |
| --- | --- |
| 1 — 同 world 异构与独立实例 | thermal room、parameter variant、heated-room 与 drag 同 world 执行，native 数值/隔离及 facade 测试通过。**已交付。** |
| 2 — 递归 boundary/state/effect/clock | 精确 child/hash closure、单 publisher、package sampling epoch、既有 manifest qualification 通过；clock 仍 advisory。**已交付。** |
| 3 — 发布前准入及 fault lifecycle | binding/closure/ownership 负例、预期失败无 reservation/serial mutation、validate-all commit 与 fault/reset 测试通过。**已交付。** |
| 4 — default behavior/provenance 与 identity | 冻结 default artifact/prefix、同 build implicit/explicit entry parity、完整 maintained normal/randomized 回归通过，不宣称旧二进制差分。**在 supported fixture 内已交付。** |
| 5 — authored 与 realized 证据 | 六节点 installed/candidate/active order、native DTO qualification、16-step reset/反序 allocation/fresh-kernel determinism、publish 前 state/epoch probe 通过。Python graph valid 不单独构成 native proof。**已交付。** |
| 6 — construction/step/memory/throughput | 19 shared-process 加 19 fresh-case-process 测量，保留 identity/settings 与 untimed memory observation。**已记录**，diagnostic、无 threshold。 |
| 7 — 唯一 authority/factory 及退役 | 既有 factory/kernel/catalog 保持 owner，共同 default path 与无 consumer API 退役已核对，live fixture delegate 保留。**已交付。** |
| 8 — broader production admission | 仅精确有界 profile，不扩大通用 graph dispatch、第三方替换、replay/snapshot、database/Runtime-profile cutover 或 CUDA parity。**Owner 签字仍 pending。** |

| Phase | 由本证据支持的工程结论 |
| --- | --- |
| P3 | **有界完成**：native lowering/admission、installed/active order、publication 与 fault behavior 已执行。 |
| P4 | **有界完成**：thermal 与 drag 是两个真实不同的非交战模型/领域，包含同 world 异构、独立 variant 与 composite；不虚构同 port 第二 solver 要求。 |
| P5 | **有界完成**：显式 fresh environment dependency、package sampling epoch 与 configuration/state ownership 已执行并记录。 |
| P6 | **有界完成**：同一已准入 default 构造路径、冻结 identity/prefix、maintained normal/randomized 回归、冗余 helper 退役及成本 baseline 已记录。 |

此工程结论不把原 exit-1 run 变成 aggregate qualification 全绿，也不代 production owner
签字。broader admission、Ground 债处置及正式 performance acceptance 仍为独立 owner 决策。

### 已记录 diagnostic cost

全部 38 行均为一 world、一 requested/effective worker thread，
`cpu_exact.reference` / `builtin.backend.flecs_cpu`、seed 458、`dt=0.05 s`。
每 case 三 repeat，每 repeat 20 warmup 和 200 次 timed `step_batch`（共 600 次/case）；
之后单独运行五个 memory-only step。每 mode 19 组包括两种 empty profile，Facility/room/
room-variants/drag/heated-room 的 1/32/256 entity per world，以及 mixed room/drag 的 32/256。

下表为已有 repeat statistic 的 median，不是 pooled quantile；construction/setup/step 单位
均为微秒。完整 settings、repeat anchor、report SHA-256 和全部行见
[tracked manifest](rfc458_native_reference_evidence_manifest.json)。

| Process | Case | Entities/world | Construct µs | Typed setup µs | Step p50 µs | Step p95 µs | World steps/s | Entity steps/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| shared | default.empty | 0 | 134710.452 | 10.657 | 1.002 | 1.026 | 992851.469 | — |
| shared | reference.empty | 0 | 149035.943 | 9.556 | 15.444 | 16.646 | 62260.046 | — |
| shared | default.facility | 256 | 132887.419 | 14142.571 | 372.747 | 390.587 | 2064.598 | 528537.058 |
| shared | reference.room | 256 | 148914.303 | 8843.093 | 150.158 | 156.749 | 6593.418 | 1687914.944 |
| shared | reference.room_variants | 256 | 148611.134 | 10182.744 | 150.506 | 157.710 | 6570.542 | 1682058.764 |
| shared | reference.drag | 256 | 148816.979 | 8718.126 | 194.071 | 200.658 | 5108.688 | 1307824.021 |
| shared | reference.mixed | 256 | 148896.792 | 8985.445 | 174.816 | 181.857 | 5671.043 | 1451786.936 |
| shared | reference.heated_room | 256 | 149062.441 | 8464.002 | 149.553 | 156.133 | 6636.289 | 1698889.941 |
| fresh case | default.empty | 0 | 134591.365 | 10.469 | 1.012 | 1.081 | 976266.950 | — |
| fresh case | reference.empty | 0 | 151045.213 | 9.495 | 15.381 | 15.616 | 64648.366 | — |
| fresh case | reference.mixed | 256 | 162010.963 | 9919.541 | 176.844 | 195.437 | 5560.932 | 1423598.684 |

Facility 既有 sensor/data-link/health component 与 ReferencePhysicsBody 不同；这是同 build
construction/system-overhead baseline，不是等价 physics workload、old/new binary 对比或
算法 speedup；不施加 threshold。

memory pass 不计时，含 allocator/page/cache effect；fresh case 是每 case/count 独立 invocation，
不是每 repeat/memory pass 都 cold process。256 entity 的 shared/isolated typed-setup RSS delta
记录均为 0 B，**不表示 native allocation 或 entity memory 为零**。Python-traced setup delta
在 room/drag/mixed/heated-room 为 29,043 B，Facility 为 875 B；room-variants 为 shared
29,955 B / isolated 29,896 B。isolated heated-room/mixed construction RSS delta 分别为
286,720 / 344,064 B。tracemalloc 仅描述 Python，RSS 是 inclusive process memory，
`ru_maxrss` 为 process-cumulative；这些观察不分离精确 native model/workspace allocation 大小。

全部 cost report 声明 `diagnostic_non_authoritative`、`thresholds=null`，使用同一 frozen
source/module/plan/source-file digest，timed repeat 全部 healthy。pinned benchmark 也在 untimed
memory 路径检查健康；该事实由成功 report/stage completion 支持，不虚构独立记录的 Boolean。
历史 Air/Ground/blueprint 及 `p3b`/`p3c` 记录保持原 scope，不被本账本覆盖。
