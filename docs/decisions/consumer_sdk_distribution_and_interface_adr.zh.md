# ADR 提案：Consumer SDK 分发与公开二进制边界

Language: Simplified Chinese; [English canonical](consumer_sdk_distribution_and_interface_adr.md).

Document kind: `decision`
Lifecycle: `proposed`
Canonical: `docs/decisions/consumer_sdk_distribution_and_interface_adr.md`
Owner: `architecture/runtime-contracts` 与 `engineering/release`（拟联合评审）

**状态：提案，待维护者与 owner 批准。** 这是 [Consumer SDK RFC #636](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)
范围内专门的打包与兼容决策，不声明独立 Python SDK、稳定原生 ABI、wire protocol、
Host 或 release 已具备。全部原能力 family、owner 关口和部署模式仍为目标要求。
此提案不授权新增分发、强制依赖、namespace、wire codec 或二进制 API。

**本地实施说明：** 下文源码路径与 census 对应迁移前精确候选。后续本地候选落实推荐的
namespace／产品迁移：`echelon-forge-consumer-sdk==0.2.0` 独占
[`echelon_forge_sdk`](../../echelon_forge_sdk/README.zh.md)，本地 `cmo` 元数据声明该精确第一方依赖。
这是供评审的本地实现候选，不代表上游批准或正式发布。双包归档、安装生命周期、实际 Owner
及其余产品关口仍须满足。历史收据／schema 字节不重写，下文保留原方案比较与决策。

## 1. 现状与具体冲突

[`pyproject.toml`](../../pyproject.toml) 声明 `cmo`、scikit-build-core 原生构建和
`wheel.packages = ["python", "gym_envs"]`。普通安装产品拥有广泛的 `python` 包，
包括普通 `__init__.py`、Composition、Runtime 合同与 client。
[生产 wheel 核验器](../../tests/architecture/build_system/wheel_archive_probe.py)
根据选定 Git candidate 核验全部已安装源码／资源；既有
[源码与安装行为探针](../../tests/architecture/build_system/source_only_sdist_probe.py)
核验精确模块来源、依赖、分离产物字节及篡改拒绝。这只证明实际 `cmo` 产品中有界
离线读取，不意味着 Python SDK 已脱离 `cmo` 构建／产品边界独立分发。

[同路径分发所有权探针](../../tests/architecture/build_system/consumer_distribution_ownership_probe.py)
复用已有生产 wheel/源码归档核验和 [依赖 inventory](../../tools/architecture/dependency_inventory.py)，
不导入或运行待审源码，调查真实已安装成员、隐式包初始化和可静态解析延迟／type-checking
导入。以下命令只对应历史迁移前 revision，而非当前 checkout：

```sh
python -m tests.architecture.build_system.consumer_distribution_ownership_probe \
  /path/to/cmo.whl --revision <source-commit> \
  --source-archive /path/to/cmo.tar.gz
```

报告离线闭包、额外 connected-client/domain 源码闭包、既有分发已拥有路径及保留的直接使用者；源码纳入不证明可运行服务，所选产物可包含有界实际 adapter 或 held 声明。`--require-disjoint`
要求不相交，发生同路径冲突以非零退出状态拒绝。这是同路径所有权审计，不制造候选 wheel，
不是完整未来共存安装验证器。新 namespace 仍须针对两个真实安装产品验证。静态图不证明
计算式动态导入、第三方依赖全集、运行时行为或源码开发工具闭包；既有独立导入和安装测试
继续要求。

在本地审计 revision `907a50d0c27875f2d7a97b117a35f0b2ea3df0e3` 的真实 Linux
CPython 3.12 wheel `cmo-0.2.0-cp312-cp312-linux_x86_64.whl`（SHA-256
`70870fc2fce25cfd0037208b9acba965eb0b1239c378c3f946a3d68e94861887`）通过既有生产归档
核验后，测得：

| 实际源码闭包 | `cmo` 已拥有的必需文件 |
| --- | --- |
| 顶层 `python/__init__.py` | 1 |
| `python/composition`：初始化器、`byte_facts`、`declarations`、`diagnostics`、`identity`、`values` | 6 |
| `python/runtime_contracts`：初始化器、`consumer_capabilities`、`runtime_identity_projection`、`runtime_identity_artifact_files` | 4 |
| `python/consumer_sdk`：初始化器、`offline` | 2 |
| 额外 held 声明：`consumer_sdk.transport`、`runtime_contracts.consumer_host`、`runtime_contracts.consumer_services` | 3 |
| **合计**：实际离线 13，包含 held 声明 16 | **16** |

还有 56 个保留于既有 wheel 的模块直接导入闭包，如真实 Scenario compiler、platform
blueprint/presentation resource、Experiment InputLock、Policy/resource 及选择性本地
room consumer。报告保留精确模块与边；计数仅属于该审计产物，不是永久数值关口。
`same_path_split=refused`，没有生成或安装独立 wheel。

仅包含 `python/consumer_sdk` 的 wheel 缺少 owner；带闭包则会让两个分发拥有同一安装路径，
字节相同也不解决升级／卸载覆盖或删除问题。仅改变 client namespace 却继续导入
`python.runtime_contracts` 或 `python.composition`，依然依赖 `cmo`。复制 owner 源码为两套
可导入 namespace 也会产生不同的 class/Enum/error identity：精确 `RuntimeIdentityArtifactSelection`／
`ContentPin` 校验及 owner/SDK 对接不能假定可互换。不得弱化校验或增加隐式 fallback。
当前不批准新强制依赖或破坏普通 `cmo` 产品，三个约束同时成立时独立共存库分发必须 held。

## 2. Owner、namespace 决策与迁移

| 方案 | 评估 |
| --- | --- |
| 保留 `cmo` 与源代码验证 client（现状） | 保留路径、依赖和生产归档核验；尚非独立库产品，可继续实际 client/owner 工作和独立原生值包。 |
| 当前路径新 wheel，或仅换 project 名 | 拒绝。同一安装路径所有权无法通过相同 hash、namespace 约定或要求环境互斥解决。 |
| 新包导入／重导出 `cmo` | 将来可能是可选集成便利，不符合独立 SDK 目标。 |
| 第二 namespace 复制／生成 vendor tree，或条件 fallback | 拒绝。重复规范 owner 并产生不同模块身份与准入，违反复用和迁移闭合。 |
| 可移动源码包／应用式隔离 CLI | 有具体采用者时可独立验证该离线执行程序；不是共存安装 SDK 库，不解决共享 owner identity。 |
| 独立单一纯 Python contracts/client 分发，互异 namespace，`cmo` 明确依赖它 | **推荐交由 owner 评审。** 一套导入 identity 和文件所有权；需要新第一方强制依赖及协调迁移，不得在当前限制下静默实施。 |

拟议目标是独立项目名／导入 namespace（示意，未预留：`echelon-forge-consumer-sdk` /
`echelon_forge_sdk`），内含共享 terminal Composition、经批准 public Runtime 合同和分开的
client 子包；语义 owner 保留，路径迁移不是转移 World、Agency、Content、证据或执行权威。
首个纯分发是拟议的实施顺序，不缩减 WP9 最终目标。普通 `cmo` 明确依赖兼容版本，绝不重复安装
源文件。即使不新增第三方依赖，新第一方强制依赖也是重大决策；若维护者仍禁止，独立拆分
保持 held，不绕过约束。

RFC/WP9 仍要求**分离、可独立安装的逻辑产品**：公开 contracts/codecs、client core、可选
embedded bridge/EF runtime、可选 remote transport、offline reader、binding/tools 与
schema/artifact bundles。首个纯分发亦须保留这些依赖边界。后续依实际依赖与独立采用者边界
拆分物理发布产品：公用合同 identity、schema/codecs/version owner 不依赖 engine 或 transport；
client core 不加载特定 provider 或 transport；offline 不依赖 embedded 或 remote；
remote 不要求本地 runtime；可选 provider bridge、bindings、tools、bundles 均须分别验证
安装与兼容。每次拆分核对精确传递依赖、真实采用场景、资源所有权（包括 namespace 初始化器）、
升级／版本矩阵及发布可维护性。每个逻辑产品仍须独立验证安装、实际使用和寿命，只声明已证实
的有界能力。不复制规范实现，不重新引入文件所有权冲突。首个纯 wheel 不关闭 WP9。

### 具体迁移（须批准）

1. 选择实际名称、版本关系（`cmo`／独立原生包）、Python 支持范围和发布 owner。审核全部链接、
   导入、生成工具、产物语义、直接／动态采用者，而非仅本次已安装源码 census；批准共享第一方依赖
   或另一明确产品模型。
2. 规范源码仅迁移一次。以 owner 审核的整体 terminal Composition 单元迁移，不零散复制五个机制。
   仅迁移获准 detached identity/capability/client 与审核的结构合同；Runtime-specific
   Authority/RunReceipt 不自动成为纯 SDK（`authority.py`、`contract_scalars.py` 仍依赖
   `python.simulation.composition`）。保持 canonical JSON、ContentPin、DTO 字段和所有既有
   pinned 产物语义。更新生产、工具、测试、动态导入与依赖 policy。
3. 同时完成兼容和打包。`python/__init__.py` 及剩余 EF 文件／资源继续仅由 `cmo` 拥有；
   从其安装清单删除迁移文件，添加获准精确依赖／版本选择，由同一核验源码候选生成纯产品。
   更新已有源码／生产 wheel 与安装验证的每产品 inventory。有文档化真实外部旧 import 义务时，
   仅 `cmo` 拥有有界 re-export，指向**同一**规范对象；记录采用者、弃用、升级与移除条件，
   不永久别名、不复制实现。没有真实兼容义务则直接闭合迁移，不承诺原本不受支持的版本／工具链。
4. 发布前证实所有权、依赖和既有产品兼容；旧 `cmo` 与新 SDK 即使路径互异，也可能有不同
   class identity。只对真实配对版本证明同进程 API 互操作；分离产物兼容性仍是独立 owner 轴。
   按 [release policy](../specifications/engineering/release_and_dependency_policy.md) 记录发布、
   检查表、源码、hash、许可证及支持版本。

### 验收及回退

- 由同一核验 revision 和隔离构建依赖生成两个真实产品；纯 wheel 独立安装不构建／要求 `ef_py`、
  原生库、simulation/provider、维护／学习栈或 `cmo`。核验 metadata、RECORD、实际安装路径；
  规范化 purelib/platlib/data/script 目的地及目标平台文件名大小写，**两个分发绝不拥有同一文件**，
  包括包初始化与相关 metadata；记录精确产物、许可证、源码和依赖，不跳过既有 wheel 检查。
- 清洁环境分别安装 SDK-only 和带批准依赖的 `cmo`，以两种顺序验证支持的组合；工作目录在源码外，
  验证加载模块来源、规范 type identity、`pip check`、拒绝不兼容版本。实际 owner producer
  生成分离产物，验证正确／错误 kind/profile/pin、匹配 pin 非规范拒绝、精确字节及再发布，保留
  原有 owner/consumer 测试；源码纳入或 held 声明不是运行成功，实际 connected slice 须保留适用 owner 验证。
- 从最后支持的既有版本升级，保持真实外部 public 采用者及 persisted artifacts；测试支持的新旧
  API 组合或明确拒绝。卸载 `cmo` 后独立产品仍有效且拥有其文件；强行移除 `cmo` 必需 SDK 依赖
  属于不受支持的缺依赖环境，由 `pip check` 与明确 import failure 识别，不能 vendor fallback。
  重装批准依赖并验证恢复；测试卸载／重装顺序，避免破坏无关包。
- 所有原 owner、native/runtime/authoring/wheel 行为仍须合格，离线打包不关闭整项 #636/W/A/U；
  记录真实产物、build/version/profile、支持平台／工具链，不从源码样例声称 release 资格。

发布前回退为一起撤销 namespace/metadata/caller 迁移、保持原 `cmo` 单一所有权，绝不发布中间
重复 owner。支持版本发布后，测试重装核验兼容的上一个产品组合，包含历史产物；若其他消费者
需要独立产品保留之并核验无文件冲突。发布 owner 记录迁移／回退窗口，不因模块安装路径重写既有
canonical persisted bytes。

## 3. 原生 API、ABI 与传输：分别决策

既有 [原生值包](../../native/runtime_contracts/README.md) 安装无依赖
`EchelonForge::runtime_contracts` C++20 静态库和公开 generated identity header 闭包；精确
包版本与独立 relocated C++ 消费者已验证。它不导出私有 Facade/engine 或 JSON artifact adapter，
不承诺二进制兼容。[`runtime_identity.h`](../../include/echelon_forge/runtime_contracts/runtime_identity.h)
明确禁止 native object representation 成为 wire/storage。普通 `cmo` extension 与
`ef_facade_backend` 是 same-build 产品产物，不是已安装 public C ABI 服务。现有 P3-B 规范分离
字节与 raw-file digest 是维护本地格式，不是 live protocol handshake 或授权令牌。

**拟议稳定原生面（held）：** 在实际 owner 批准的服务范围成立后，评估小型独立版本 C ABI／共享库，
以 C++/Python/其他 FFI 提供 idiomatic 封装。真实 EF Host/owner 负责调度与检查，消费者仅拥有
client handles／请求。不得增加通用 raw-pointer 入口，不对 held Protocol 冻结猜测 header。
首个 candidate 必须为实际选定服务、真实外部 C 消费者及审核的准入与生命周期，而非 inert fixture。

| 事项 | 拟议边界及验收前置 |
| --- | --- |
| ABI 身份与版本 | 区分 package/source/API、ABI/symbol、artifact schema/digest、wire encoding 与 semantic profile，显式选择并在分配／访问前拒绝不兼容。可扩展结构仅在 layout/alignment/padding/extent/overflow 评审后决定 version/size。 |
| 语言／内存 | `extern "C"`、固定宽度 C 类型、文档化调用约定／架构、opaque typed handle；不跨边界暴露 ECS／私有指针、STL、异常、nanobind/Flecs layout 或隐式 allocator。明确 caller buffer 容量／长度／结果大小，或 owner immutable buffer 与匹配 release；限定长度、单位、endian/precision，不宣称未验证 zero-copy。 |
| 生命周期／访问 | 真实 Host 准入 owner-backed scoped handle，拒绝 stale/closed/revoked/wrong-kind/generation；retain/release、callback、teardown、线程限制与并发独立审核。close 不等于销毁 world 或取消证明，无隐含 lease/authority。 |
| 错误／outcome | 区分 ABI ingress/transport/refusal 和 owner commit/outcome/status；异常不得穿越 C ABI；不得把 truncation 当零、timeout 当 rollback、readout 当新 result ID；范围、寿命、安全披露、真实 cancel/status/recovery 仍依赖 owner 证据。 |
| 验证 | 从精确安装 header/library 在源码外独立编译 C（不只 C++）消费者和支持 FFI；验证 symbol/export、私有依赖排除、错误版本、null 指针、无效长度／大小、容量不足／溢出、stale/wrong owner（文档化 caller 指针有效性与所有权；不能安全验证任意无效地址）、close/retirement、实际拒绝与结果；平台/工具链/架构/debug/release、新旧 binary 矩阵及适用的寿命/sanitizer/性能证据。source rebuild 不证明稳定 ABI。 |

**拟议 wire 边界（held）：** Embedded、Remote、Offline 共享批准 owner 语义合同和显式
selection/error/lifetime；绝不把 C/C++ 原生内存或 nanobind 对象作为 packet。公开值／schema/codec
owner 负责批准字段、版本、canonicality/precision/unit/time、兼容、跨语言 projection 与独立
conformance；实际 Host/transport owner 负责 framing、认证准入、scope、有界 decode/request/stream/
bulk、deadline、correlation/recovery、授权和披露。client 不铸造 owner identity、publication cursor、
result receipt 或 capability grant。分离历史完整性、传输信任与活动准入相互独立；offline 不要求传输
也不允许 mutation。

在真实有界 client/Host 需求形成前，不从 artifact JSON 或通用方法形状选择 universal RPC schema、codec、
provider library 或 protocol major。后续由 owner 对候选 framing/codec/transport、许可、依赖、限制、行为、
互操作、拒绝／故障、成本审查。协商显式拒绝不支持 major/profile、畸形／过大、未授权来源和不兼容 scope，
不回退 raw runtime。独立 readers/writers、跨语言 vector、兼容／不兼容 release、截断／重复／gap/resume/
disconnect、拒绝、owner 实际 effects/result/visibility、平台 bulk lifetime/性能均须验证。未实际实现并
验证前，不能声称 remote、通用 operation recovery、安全、stream 或 wire compatibility。

## 待决策

批准／修订 Python 项目、namespace、第一方依赖迁移（不增加强制依赖是实质决策），明确共享 Composition/
Runtime/client/release owners、兼容与回退义务，授权精确首个 native 服务／ABI 与 wire owner 评审。其间保留
可执行同路径所有权证据和现有发布检查。独立原生 source-level 包及实际离线 client 继续有界验证，不授予
新权限、不缩减任何 #636 范围。
