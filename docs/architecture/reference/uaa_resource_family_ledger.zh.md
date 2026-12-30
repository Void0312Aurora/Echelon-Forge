# Unified Asset Architecture——维护中的资源族台账

更新于 2026-12-30。本文记录 #564 的实现与缺口，规范以已接受的 #558 决策、各模块契约和 #564 原始要求为准。

## 原审计十三族对照

按 [#564 原审计](https://github.com/Void0312Aurora/Echelon-Forge/issues/564#issuecomment-7989048786)的顺序记录现有路径和缺口。F01–F13 只是索引，不是新增类型、准入流程或发行清单。资格只针对表中的具体消费者。

| 资源族 | 从哪里产生、由谁使用 | 已有行为与限制 |
| --- | --- | --- |
| F01 身份、引用和字节 | `python/composition/{declarations,references,byte_facts}.py` 和原生内核 → 装备、World、策略、表现和打包模块 | 共用精确声明、带类型的引用和摘要格式。各模块自行解释内容，无需统一加载器。 |
| F02 场景、预制件和导入 | `compiler/merge.py`、`world_resource.py` → `ScenarioCompiler` → 场景实例 | 按 K5 区分源文件、导入及仅须存在的依赖，保留每次引用。严格路径锁定清单和载荷，旧锁仍可读。见 `test_prefab_source_bookkeeping.py` 和 `test_world_resource_bundle.py`。 |
| F03 实验配置、输入锁和来源 | `resolved_input_lock.py::project_compiled_scenario_dependencies` → `training/input_lock.py` → 训练预检 | 记录编译器实际读取的语义和原始字节。即使时间戳不变，换源后也不能沿用旧结果。保留 v1 摘要及仅检查存在性的依赖。输入锁不能证明实际训练完成。 |
| F04 研究、装备和语义定义 | 研究记录与蓝图 → 原生目录 → `DefaultUnitFactory`；四个脚本诊断查询各自的执行工厂 | [来源引用](#来源引用与发布)保留在原记录。目录核对引擎、传感器、电子战、挂载及搭载关系。#236 的 `resolve_default_loadout_station` 复用原生定义，兼容旧路径和严格选择；离线 `unit_loadout.py` 和测试可指定根目录。更广的 F-16/RCS 支持尚未覆盖。 |
| F05 固定地形、栅格、规则和覆盖层 | `fixture_resources.py` 的 `read_fixture_snapshot`、`read_terrain_snapshots` → Ground 的 `fixture_map`、`infantry_proxy`、`native_env`；原生环境独立解码 | 核对大小和摘要后解码同一份字节。`SelectedGroundFixture` 从已选 World 读取地形、元数据和独立验收报告，供预测、代理、原生预检、课程与回放使用。缓存按 World 清单区分；这不是生产 Ground WorldBatch。 |
| F06 环境生成物、几何和建筑 | `tools.maintenance.world_resource_bundle build` → `compile_world_resources` → `read_world_bundle_selection` / `read_compiled_world_bundle` → `inspect` 或 `ingest_selected_world_bundle` 与原生装载 | `publish_composed_environment` 将递归组合的配方和来源随产物交给发布工具、历史查询和实验锁。普通存储清单不证明生成过程。保留输入、目录、配置、来源、产物关联；更广的建筑几何语义和跨域递归生成尚未覆盖。 |
| F07 房间源文件与产物 | `publish_room_artifact` → `read_verified_room_artifact` 或 `read_pinned_room_artifact` → `VerifiedRoomArtifact.to_native_artifact` → 原生生成预检 | 前者按当前源码重现，后者按独立保存的回执摘要核对 v1 源清单和产物字节。两条路径都能用于生成头文件和原生装载。 |
| F08 不透明策略与私有状态 | `verify_checkpoint_resource` → `PolicyRuntimeBinding.from_checkpoint_resource`、`NeutralTextRecord` 或 Joint 协调模型 | 描述符摘要和 UTF-8 解析使用同一份字节。载荷取缓冲区快照，模型状态不共享。Joint 接续时重新核对资源摘要和当前授权。`--verified-out` 只复制到新目录，不执行策略。 |
| F09 Air 模型与训练检查点 | `create_air_execution_policy_agent` → Air 加载器；`train.py` 和 bootstrap → SB3 加载或初始化 | Air 分别锁定发行描述符和正文，保留显式的仅正文模式。[协同推理](../../../python/training/README.md#cooperative-test-and-evaluation-models)按配置目录选择各路线 ZIP、生产配置和摘要；Leader 在单独和批量加载时核对摘要与运行空间。普通保存只写 ZIP 和必要的伴随文件。显式交接或诊断中止才写回执。续训、初始化、测试、评估、协同路线和 Leader 均可显式指定回执摘要；不接受诊断回执。 |
| F10 表现资源静态检查 | `verify_presentation_resource` 或 `verify_selected_presentation_resource` → GLB/PNG 导入 | 区分调用者信任的描述符和独立锁定的描述符。许可文本是声明；字节一致不代表网格成功解码，也不定义物理几何。 |
| F11 Viz 选择与渲染 | `asset_registry.load_asset_registry` → `SessionManager` → HTTP → [模型解码](../../../examples/viz/web_viz/static/js/registry-model.js) → WebGL | 应用锁定随附注册表。自定义配置可用 `asset_registry_pin` 锁定相对配置目录的文件，清除或更换前不能降级为预览。无锁模式由调用者信任所选注册表。同一精确键只选一种描述符，来源按条目保留。严格模式核对并解码同一响应；单位变换独立，几何和纹理共享。[浏览器测试](../../../tests/viz/test_spectator_browser.py)覆盖六个随附模型和内嵌 PNG 解码成败，不支持外部纹理链。 |
| F12 运行时组合包与样本 | `package.bind_bundle_artifacts` → `package_provenance.prepare_runtime_package_handoff` → 模块验证器和原生生成端 | 复用现有包依赖、覆盖层、元数据与来源信息。语义仍由各模块检查，不扩展为全仓解析或发布服务。 |
| F13 发行、仓内材料和离线使用 | 源码包与 wheel 清单 → 源码及安装环境中的消费者 | 沿用 K6 逐项排除清单和现行发行流程。各类本地交接见 U4，当前不需要远程仓库、拆包或 #636 SDK。 |

**与运行状态的边界**

- [World](../../systems/environment/world_resource_bundles.zh.md) 和[原生装备目录](../../systems/content/unit_catalog_admission.md#publication-and-lifetime)：普通导入和保留的 CSG 编组共用合并、坐标系与冲突检查；OOB 只检查存在性。装备目录按整套替换，旧目录读取仍独立。挂点查询返回配置，不是实时库存。地形由原生环境统一提交；Air 使用的风场有独立写入者，不是地形分区。
- [训练场景](../../../python/training/README.zh.md#选择训练场景)与[锁定的 Leader](../../../python/training/README.zh.md#锁定-leader-工作进程的输入)：两个 WorldBatch 工厂复用已准入快照。周期、最佳 EMA、最终及中断保存共用一条路径，`interrupted_model` 可由 bootstrap 选择续训。`nonfinite_probe_abort_model` 只用于诊断。[安装探针](../../../tests/runtime/bindings/sb3_policy_install_probe.py)覆盖独立加载和参数初始化，不证明训练器、优化器、随机数与 World 联合恢复。
- [组织与岗位](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md#维护中组织组合与-owner-对照)：[组织场景](../../../tests/runtime/simulation/test_joint_organization_replay.py)覆盖导航执行、完成回报、反向传递、当前信息授权与继任。仅获准查看数量的策略不能读取联系人正文。[Air/Joint 接续](../../../tests/runtime/tasking/test_air_joint_continuation.py)按[现有决策](../../decisions/policy_observation_action_contract_adr.zh.md#选定-native--air--joint-continuation)恢复私有状态，不继承写入权或旧授权。区分[同一 World 的任务交接](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md#显式已接受任务执行交接)、[新 World 的导航恢复](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md#在新-world-上恢复已接受的导航任务)和[队列与收件箱](../../domains/joint/standards/command_link_and_reporting_baseline.zh.md#接续导航队列与收件箱)。继任者须重新接受任务。
- [状态与提交清单](../../reference/architecture/composition_migration.zh.md#实际-state-权限commit-与-cache-清单)和[转移边界](world_state_ownership.zh.md)记录 CPU 批次、服务、分区、通信与缓存。ChildOf 索引是只读投影，ShipMotion 私有候选不跨提交保留，CUDA 元数据不证明设备执行。未支持通用跨后端检查点。

## 调用者如何处理装载、替换和失效

首次选择时找不到源文件，与保留快照后源文件消失，是两种不同情况。

| 调用者 | 首次选择与装载 | 已选内容、替换与失败 | 证据与限制 |
| --- | --- | --- | --- |
| World compiler/reader | 检查工具、Ground 和地形预览用 `read_world_publication` 读取指定文件，与编译器共用清单、产物和索引读取器 | 默认保留消费载荷，显式外部引用要求原文件；不可变同名异内容拒绝，选择最后安装，不自动重建。原生实例仍须 Scenario/native 准入 | `test_world_resource_bundle.py`、[本地发布](../../../tests/scenario/test_world_resource_publication.py)；广义递归接收仍开放 |
| World catalog → facade/factory | Retain exact manifest/member，operation-private 临时文件后 native Content admission | 成败清理临时 locator；retained bytes 经源修改/reset/resize 保持；进程内 native branch 显式向 fresh factory/cache/World 再准入同一 immutable snapshot，不作 durable/cross-process export | Catalog native/World/Air-Joint tests 与 isolated install probe |
| 训练 WorldBatch 目录和地形 | Execution / Cooperative 工厂把锁定的编译快照直接交给 adapter；原生目录准入在生成之前，地形在每次对应 World 装载后准入 | 禁止显式数据库与已选目录混用。新选择失败不替换旧环境。检查各 World 覆盖后才开始批量重置 | `test_training_input_lock.py`；原生时钟、状态和准入不归训练层 |
| World terrain → facade/Environment/native branch | 保留 exact descriptor、九个 member 和可选 `terrain_overlay`；setup 使用 current elevation precondition 和原 native decoder | Setup 后清理临时文件，reset 从 retained bytes 重准入；完整 native snapshot 配对 settings/terrain，不依赖 locator 地重建，复核 frozen raster/feature pins 并重新导出 private child。失败保留 receiver；成功不恢复源 epoch/writer | `test_world_resource_bundle.py`、native `environment_fixture_transactions`/`NativeSnapshotExpectation`；仅固定的 Eastern 元数据层可随完整 World 历史迁移 |
| Compiler → lock → training | 同时保留调用路径和规范目标。缓存复用、训练准入、原生构造前均核对 World 清单和载荷原始字节，与 v1 语义投影区分 | 新选择失败后，已有执行和协同环境的各槽位仍以原准入产物重置。新 PPO 策略从该产物读取标称初始条件。历史锁不是当前路径的租约 | [World 选择](../../../tests/scenario/test_world_resource_bundle.py)与[原生训练交接](../../../tests/training/test_training_input_lock.py)；完整训练与运行回执独立 |
| Scripted combat loadout selection | 四个真实 diagnostic 向执行中的 `RuntimeFacade` 查询 exact platform/store | Native factory 提供 normalized default，不 reopen source；lowest matching station 不是 live inventory/release grant | Native/binding catalog tests、`test_air_demo_loadout_owner.py`；strict F-16/RCS 仍 open |
| Offline Python loadout query | Shipped database 或显式 root，unique authored-name query，不是 strict catalog | 每次 reread JSON，不承诺 immutable admitted snapshot/strict replacement | Loadout/authored-record tests；保留 offline/test contract，已无执行中的 diagnostic caller |
| Ground frozen fixture | Confined member 一次读取，size/raw hash 后 decode | 返回 owned byte 不跟随源变化；新 read 缺失/变化失败；无 acquirer/hot replacement | Ground fixture tests；alternate root 只重定位固定 population |
| Room maintenance reader | 当前编译核对或显式 `--room-receipt-sha256` | 原源文件缺失时仅后者可用，收据或产品替换后须重新选择；已读字节不变 | `test_room_temperature_artifact.py`, `test_reference_physics_facade_bindings.py` |
| Air admitted Policy factory | Release-pinned metadata/body，owner loader 后 binding | Loaded private controller 独立；候选源替换不改变旧实例，新 admission 须 release pin；close 不销毁 shared bytes | Air resource/continuation/install probe；body-only 显式保留 |
| 显式 Joint resource/model-state receiver | Registry 选择 Policy、verified resource、independent descriptor pin/current callback；Joint 拥有零 domain-field/typed-intent compatibility | Capture 存 detached model-owner value/exact consumed pin，不存 callback/factory。Receiver 通过 fresh factory 重新准入 resource，restore/recapture private state、重新授权 held intent、签发 fresh epoch；有效的新 descriptor/body 也不匹配旧 history，失败关闭新 model | `test_joint_resource_continuation.py`，含真实 native/Air 与 prepublication failure/cleanup；无 inferred codec/publisher-rights approval |
| Gym leader scripted executive | 既有 Air registry；显式 action dimension、timestep、transition altitude、selected runway length 与 agent/model identity | Explicit reset 重选当前配置：等值时复用并重置 runtime；变化时 fresh candidate 构造/reset 成功后替换并关闭旧 owner。候选失败传播且不替换原选择；失败 reset 不代表新 episode 已成功 | `test_air_scripted_execution.py`；保留 configured adapter，不强配不兼容的 release-pinned four-action profile，不新增 resource reader、permission 或 native/leader checkpoint |
| SB3 resume/test/init/final reload | 一次读取 ZIP 与伴随文件，可独立固定两者。发射决策先核对版本、成员唯一性与所有者声明，返回模型前核对实际策略合约与有类型的清单。仅恢复明确记录的 HMoE 进度 | [训练保存](../../../python/training/README.zh.md#检查点发布与选择)先暂存全部选定成员。最佳 EMA 重新导出按本次训练成功保存的摘要选取，已选文件缺失或变更时停止导出。文件对没有崩溃原子性保证，中止证据不自动升级为续训输入 | [实际训练与重载](../../../tests/training/test_sb3_checkpoint_loading.py)、轻量资源测试和安装探针；可执行信任与完整训练状态独立 |
| Viz registry/session | 准备完整严格注册表，核对描述符、正文与封闭 GLB 后才替换 | 服务端加载失败保留原选择。显式重载递增 `load_generation`，`snapshot_id` 可保持相同，独立重试失败和等待中的模型。清除恢复默认，卸下退役模型、停止提供未选正文，迟到的响应不重新发布模型 | 注册表测试及浏览器实际绘制、暂停替换、失败重试、共享资源释放与发现 |
| Static checkpoint publisher | Independent expected metadata/descriptor/body，新 non-overlap directory | 不覆盖 active input；static output 不自动 admission/rights/trainer publication | Checkpoint resource tests；publisher rights 决定独立 |
| Runtime 包生成与交接 | 先核对整套选定字节，再验证所有者、模式、计划与来源 | [本地替换](../../../tools/maintenance/README.zh.md)保护实际选定的输入和生成端源文件；十项产物全部暂存核对后才安装。无跨所有者事务 | [生成与原生交接](../../../tests/architecture/composition/test_runtime_producer_vertical_slice.py)、[暂存与恢复](../../../tests/architecture/composition/test_artifact_publication.py)；独立分发有条件另议 |
| 独立身份文件对与房间录制 | 身份源与原始录制各自按独立摘要选择 | 身份替换保留已读快照，后续读取需匹配新选择。录制复制失败后原件仍可用，可重试新目标。二者均不恢复运行中的 World | [身份文件对](../../../tests/architecture/runtime_contracts/test_runtime_identity_artifacts.py)、[房间录制](../../../tests/architecture/mechanisms/test_room_temperature_recording.py)；仅为本地证据 |

## U4 当前内部触发与备选处置

| 使用场景 | 现有选择与未采用的方案 |
| --- | --- |
| Air | 已安装的两个锁定文件支持离线加载。没有独立版本消费者，不另拆模型包，也不静默降级。 |
| Scenario / World | 本地清单和载荷足以交接。原生临时文件只负责传输，不需要远程服务或共享缓存。 |
| Ground / Room | 固定样本与历史产物分别选择。缺失时明确报错，不自动重建历史工具链。 |
| Viz | 严格模式保留字节，显式预览才读可变文件。不自动下载外部依赖。 |
| SB3 | 训练产物留在运行目录，显式交接与反序列化信任分开。不把诊断输出当成模型发行包。 |
| 运行时组合 | 现有产物图与原生消费者配套，不扩展为跨域仓库或 SDK 前置。 |
| 发行 | 按[现有发行流程](../../specifications/engineering/release_and_dependency_policy.md#third-party-and-asset-gate)和 K6 逐项清单区分仓内材料与发行物，不自动纳入研究材料。 |

## 来源引用与发布

[源码暂存](../../../tests/architecture/build_system/sdist_wheel_stage.py)用同一份压缩字节清点并解压。两个生产 CI 消费端均把核验后的摘要交给 [wheel 核验入口](../../../tests/architecture/build_system/wheel_archive_probe.py)。即使 Git 成员相同，重新打包也不再匹配该选择。通用和生产检查从同一份 wheel 快照读出 RECORD、元数据、原生文件、源码和整包摘要。没有指定生产者摘要的单独比较不证明交接成功。

[安装验证](../../../tests/architecture/composition/authoring_owner_consumer.py)只比对源码包、wheel 与安装目录中的装备文件字节。记录级 `sources` 和参数级 `source_ids` 由[研究来源规范](../../research/standards/public_data_source_admission.zh.md)管理，不在安装时重新解释。参考事实和复制第三方材料应区分，适用的发行条件由[现有发行流程](../../specifications/engineering/release_and_dependency_policy.zh.md)处理。

- [R-73](../../../examples/config/database/weapons/air_to_air/r73.json) 的两条记录级引用见[研究记录](../../../database/research/equipment/catalog/weapon/air-to-air/r-73/r-73/README.md)；[F-35C](../../../examples/config/database/aircraft/units/csg/us/f35c_lightning2.json) 的 `default_loadout` 参数引用见[来源清单](../../../database/research/equipment/raw/sources/lockheed_martin/p5-us-air-f35c-lockheed/manifest.md)。[记录查询](../../../tests/content/test_authored_record_query.py)与[跨域职责决策](../../decisions/cross_domain_ownership_adr.zh.md)沿用原有分工。[YJ-9](../../../examples/config/database/weapons/csg/cn/yj_9_family_light_asm.json) 的工作站引用缺少仓内证据，保留这一事实，不读取本机笔记或替换出处。
- [ModuleRecord](../../../python/content/platform_blueprint.py)接收非空有序列表或元组，
  保留精确文本并复制为元组。装配时合并核对选定的槽位和挂载，同一序列化标识只允许
  等价别名。私有校验摘要覆盖证据，公开 v1 摘要不是研究回执。
  [适配器](../../../python/content/platform_blueprint_adapter.py)传递各能力自己的引用，
  不解析 URL，也不把研究草稿转成新运行时定义。
- [六个活动模型的署名检查](../../../tests/viz/test_visual_asset_references.py)核对 GLB 内嵌声明、
  描述符、目录署名和第三方公告。[两项 UAV 修订](../../../python/content/presentation_resource.md#actual-viz-consumption)
  只更新描述符及其选择，模型字节保持原样。历史包、本地预览、程序化标记与发行物分别处置；
  一致性检查不代表再分发批准，也不扩大 K6 安装清单。

## 七个原始问题——按原顺序回答

| 原问题 | 当前答案 | 剩余范围 |
| --- | --- | --- |
| 1 哪些职责可以共享，哪些路径保留或退役？ | 共用身份、引用和字节处理，各领域自行解释。四个战斗诊断复用执行工厂；离线查询、旧目录、固定样本和按当前源码重建仍有独立用途。 | 只有调用者已迁移且行为等价时才删除旧入口，不引入万能加载器。 |
| 2 描述符最少需要什么，版本由谁判断？ | 逻辑键、版本、类型、所属模块、预期摘要和载荷角色由现有契约表达。 | 各模块判断版本兼容性，拒绝错误类型、摘要或缺失成员，不强推统一基类。 |
| 3 外部文件、清单、离线获取和缓存如何处理？ | 本地文件和已安装包足以支持现有消费者。缺少指定输入时明确失败，不暗中换源。 | U4 列出现有选择，目前不需要新的获取服务或共享缓存。 |
| 4 如何记录生成过程，何时发布？ | 环境配方、房间回执、检查点和运行时组合包都保留各自的输入、版本与来源。派生视图和运行状态不自动发布。 | 由生成端明确选择可复用产物，区分当前源码可重现和历史产物仍可读取。 |
| 5 创作、初始化与运行中的替换有何区别？ | 上表列出装载、保留、重置和失败行为。不可变输入可以共享，可变状态由接收端独立持有。 | 更广的接续与清理由相应模块处理，描述符变化不直接修改运行状态。 |
| 6 研究数据、语义定义和表现资源如何关联？ | 研究记录保留引用，蓝图提供构造输入，原生工厂创建实体，表现注册表选择模型。名称或摘要不能替代物理定义。 | 新增 RCS 和表现层关联须有明确引用和实际消费者。 |
| 7 哪些留在核心仓库，哪些独立发行？ | 沿用现有发行清单、K6 仓内材料清单和本地训练目录，不新增拆库或 SDK 前置。 | 实际拆包时再按现有发行流程核对清单、使用条件、安装和离线行为，保留 K5 读取器与历史摘要。 |

台账只描述已实现的路径及其限制，不代表 #545、#549、#564 或 G4 已整体验收。
