# Maintenance 目录说明

`tools/maintenance/` 提供本地构建环境引导脚本以及 DTO Schema / 运行时组合契约辅助工具。

## 现行脚本

- **[cmo_env.sh](cmo_env.sh)** — Linux/macOS 的 `.venv`、`CMO_BUILD_DIR` 与 `PYTHONPATH` 引导脚本（`validate`、`validate-rl`、`summary`、`python`）。
- **[cmo_env.ps1](cmo_env.ps1)** — Windows/PowerShell 的 `.venv`、`CMO_BUILD_DIR` 与 `ef_py*.pyd` 引导脚本。
- **[cmo_env_validate_rl.py](cmo_env_validate_rl.py)** — 共享 RL 依赖导入检查（`ef_py`、`gymnasium`、`stable_baselines3`、`torch`）。
- **[isolate_repro_workspace.sh](isolate_repro_workspace.sh)** — 隔离实验/数据集目录以便最小化复现。
- **[dto_schema/](dto_schema/)** 与 **[experiment_matrix/](experiment_matrix/)** — C++ DTO Schema 解析与实验矩阵生成辅助工具。
- [`runtime_composition_artifacts.py`](runtime_composition_artifacts.py) — 唯一按依赖顺序维护 Runtime composition 产物图及显式纯标准库 producer CLI。
  语义 owner 在 [`python/simulation/composition/`](../../python/simulation/composition/) 与
  [`python/runtime_contracts/`](../../python/runtime_contracts/)；CLI 负责仓库读取、产物发布和精确 freshness 检查。
- [`world_resource_bundle.py`](world_resource_bundle.py) — 按明确请求发布本地 World 选择，或只读检查静态索引，不在读取时重建。
  见[请求、复用与发布契约](../../docs/systems/environment/world_resource_bundles.zh.md)。
- [`runtime_identity_artifacts.py`](runtime_identity_artifacts.py) — P3-B 已维护的仓库内分离 v1 身份文件对生产、检查与逐字节相同的暂存再发布；不是活动运行时身份发布器。
  参见 [本地身份交接](../../python/runtime_contracts/README.zh.md#显式选定的不可变分离产物交接)。
- `generate_runtime_authority_vectors.py`、`generate_launch_decision_fixtures.py` — 独立测试 vector／fixture 生成，不作为其他生产准入路径或第二个 Runtime 产物图。
- [`room_temperature_report.py`](room_temperature_report.py) — 普通室温记录的只读报表；参见
  [记录与报表契约](../../python/mechanisms/room_temperature_readout.md)。
- [`room_temperature_recording.py`](room_temperature_recording.py) — 保存、恢复、复制和比较
  显式固定摘要的普通记录；报表可直接消费已独立验证的已保存记录。
- [`policy_checkpoint_resource.py`](policy_checkpoint_resource.py) — 显式固定元数据及不透明资源字节的默认只读检查、可选暂存复制；参见
  [静态资源交接契约](../../python/tasking_contracts/policy_checkpoint_resource.md)。

## 普通室温静态定义身份产物

既有 reference identity generator 提供独立显式的普通室温定义维护路径；
该模式不生成组合的原生 header，也不执行 graph。

```sh
python -S -B -m tools.maintenance.generate_reference_physics --room-artifact-dir /tmp/room-definition
python -S -B -m tools.maintenance.generate_reference_physics --room-artifact-dir /tmp/room-definition --check
```

发布成功会输出收据原始字节的 SHA-256。需脱离当时的源文件读取时，使用独立保存的摘要，在上述
`--check`（可加 `--check-room-header`）或 `--room-header-out` 命令中加入
`--room-receipt-sha256 <digest>`。`read_pinned_room_artifact` 核对固定源清单、精确收据、格式、
图身份和产品字节，不重编译、不开收据中的路径。该检查不证明当前源码可复现、来源可信或取得分发许可。
不传摘要的 `--check` 仍执行下述当前源码检查，两条路径都不能代替原生准入。

第一条指令编译既有仓库 owner 的 `room_temperature_graph` 定义，
使用其现有精确身份 JSON 和维护中的产物发布器，一同发布
`room-temperature.graph.json` 与 `room-temperature.graph.receipt.json`。
收据的本地版本化格式 `ef.room-temperature-definition-artifact.v1` 记录固定定义 key、
owner、graph identity、兼容版本、精确产物摘要／字节数及显式的 authoring/compiler 源文件清单。
source pin 对整体原始文件测量，不将重序列化 graph 声称为独立 source data。
`--check` 读取者独立选定两份文件与预期 key/version，不以已发布文件作为编译输入，
重新编译当前定义并拒绝过期的源文件清单、不兼容元数据、变化或缺失的产物字节，
验证过程不重写产物。

已验证的不可变室温产物也可直接交给既有 header 维护 owner，使用以下两个命令：

```sh
python -S -B -m tools.maintenance.generate_reference_physics --room-artifact-dir /tmp/room-definition --check --check-room-header
python -S -B -m tools.maintenance.generate_reference_physics --room-artifact-dir /tmp/room-definition --room-header-out /tmp/room-identity.inc
```

二者首先独立验证所选 receipt/product，然后使用既有 generated-header literal 格式化设施
消费同一份已验不可变 JSON 字节、选定 identity 和 digest；验证后不重新读取产物或再次编译。
它们比较仓库现有 generated header 中指定位置的 room id、digest 和 JSON 三项常量的精确字节，
拒绝缺失、位置错误或重复的声明及混用换行符。第一个命令只读检查 room 区块；第二个命令将这三项
常量直接渲染至**新的** review fragment 文件。沿用维护命令的串行写入要求，
先拒绝已存在的目标，再使用同一 staged artifact publisher 及同步 I/O 回滚。
成功结果与既有 header 的 room 区块逐字节相同（保留 LF/CRLF），不改写仓库 header 或其他定义。
该流程不验收 header 其余内容、不生成新的组合 header、也不建立原生导入准入，原有完整生成／`--check` 独立保留。

对于已明确选用的既有原生室温 reference owner，调用者亦可将分离的产物交入既有 typed
spawn plan：`read_verified_room_artifact(path).to_native_artifact(ef_py)` 构造可选的
`MechanismBindingDescriptor.compiled_definition_artifact` DTO，复制原始不可变字节、精确选择、
pin 与格式；它不导入 `ef_py`、不发起 spawn，也不授予准入。既有
`DefaultUnitFactory::admit_spawn_plan` 在 preflight 中独立要求室温 key/version、
compiled-definition kind、owner、media/format/profile 和固定的原生室温 digest，再对传入
字节检查精确相等性和既有封闭原生包契约。拒绝的显式 artifact 不会回退至 embedded graph。
无 artifact 的原路径及其 binding identity 不变。只有 maintained typed setup plan 接受该可选
DTO；旧 type-name projection 与 content-face identity mapping 显式拒绝而不是丢弃它。
其他定义和默认 profile 不准入此交接；它既非外部分发格式，也非解释器或原生 owner 的替代。

源文件清单只测量维护时刻明确选定的仓库文件，不代表完整依赖／环境锁、
当前解释器的可信证明、签名、原生导入准入或运行时有效性。
在稳定 checkout 中串行执行生成与维护命令；本地维护产物不替换原有组合 header 工作流，
也不发布运行时定义格式。

## Runtime Composition 产物

`produce` 可在已有目录更新自己的十个文件，但输出与实际选定的包描述符、配置定义、
包清单、叠加配置、载荷或执行端源文件清单须相互独立。即使内容相同，或通过迁移路径、
硬链接指向同一文件，也在安装前报错。允许共用父目录；其他文件保留。独立身份文件对、
房间定义与来源回执也遵守此约束。`generate` 仍是显式的原地产物图写入入口；
录制副本与 `--verified-out` 仍要求新目标。

[本地发布工具](artifact_publication.py)只选取一次待发布文件及其字节，先检查写入长度，
再逐块核对全部暂存文件。短写、内容不符或尾随字节都会中止安装。替换失败时尝试恢复旧文件；
恢复未完成会报告恢复目录。安装完成后清理失败会单独报告，应先检查已安装内容再重试。
读写需串行执行；不保证崩溃恢复或并发读取的一致视图。本地发布与运行中实例替换、
[发行资格](../../docs/specifications/engineering/release_and_dependency_policy.md#third-party-and-asset-gate)分开处理。

在仓库根目录运行：

```sh
python -S -B -m tools.maintenance.runtime_composition_artifacts generate
python -S -B -m tools.maintenance.runtime_composition_artifacts check
python -S -B -m tools.maintenance.runtime_composition_artifacts produce \
  --package python/simulation/composition/packages/default-compatibility.package.json \
  --out /tmp/runtime-handoff
```

`generate` 按依赖顺序刷新仓库产物（含 Engine 元数据、schema、fixture、生成 header 和 raw pin）。
`check` 检查精确字节并编译实际 package handoff。
`produce` 读取显式选择的 descriptor、依赖和 raw artifact pin，验证后将十文件交换产物发布到指定目录。
可用 `--resource-root`、`--repo-root` 指定输入根，路径必须受根目录约束。
不要求 site 依赖、Node、npm 或原生构建；原生独立准入 handoff。
只读 `check` 适用于 CI，`generate` 是维护中的产物图 writer。
独立 JS 与原生 qualification 仍为单独测试，不作为生产 producer／admission 路径。

完整构建与 CI 验证流程见[测试与 CI 指南](../../docs/guides/engineering/testing_and_ci.md)。
