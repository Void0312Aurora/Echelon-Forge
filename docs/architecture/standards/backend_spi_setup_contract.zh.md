# 内部 Backend SPI 的 Setup 与 Export 契约

Language:
- English canonical contract: `backend_spi_setup_contract.md`.
- Chinese companion document.
Document kind: `standard`
Lifecycle: `maintained`
Canonical: `docs/architecture/standards/backend_spi_setup_contract.md`
Owner: `runtime/facade/internal/world_batch_backend.h`
Last verified: `2026-12-11`

内部 `IWorldBatchBackend` 接收封闭的 `SetupOperation` 类型和。调用方必须构造
`std::variant<BatchSetup, LayoutSetup, WorldSpawnSetup, TypedPlatformSpawnSetup>` 中的
一种操作。公共 `RuntimeFacade` 仍负责请求校验和公共证据；本契约只描述后端无关的
翻译层。

## Setup 操作

| 操作 | 合法载荷 | CPU 参考后端 | CUDA 常驻候选后端 |
| --- | --- | --- | --- |
| `BatchSetup` | 每个 world 的种子、生成请求、时间步，以及可选环境赋值 | 接受 | 仅接受固定空战能力：每个 world 一个种子/生成请求/时间步，且不能带动态环境赋值 |
| `LayoutSetup` | 一个 world 索引、地形、天气、区域、生成请求、时间步、太阳和大地测量锚点 | 接受 | 确定性拒绝 |
| `WorldSpawnSetup` | 一个非空的同步 `WorldSpawnRequest` | 接受 | 确定性拒绝 |
| `TypedPlatformSpawnSetup` | 一个非空的同步 `TypedPlatformSpawnRequest` | 接受 | 确定性拒绝 |

`VectorBatchView` 是同步的非拥有视图。调用方必须保证源 vector 存活到虚调用结束；
后端如果要在调用边界之后排队处理，必须显式复制数据，不能保存该视图。指针载荷也
只在调用边界内有效，空指针会被封闭式拒绝。

## Export 请求

`ExportRequest` 保持有界聚合结构，因为其标志对应 facade 已使用的独立查询族。CPU
接受受支持的查询族；world 级时间步和交战事件需要 `world_index`，运动学查询需要
`kinematics_ref`。CUDA 常驻候选仅支持固定空战的运动学、时间步、仪器和观测投影；
任务、队长意图、飞行员报告、单元消息和交战事件标志会被拒绝。观测投影必须在窗口
提交后导出，并校验常驻实体身份引用。

不支持的变体和载荷会在修改后端状态前抛出错误。上述 setup 类型翻译保持公共 facade、
Python 和 authority 契约不变；独立的 CUDA 产物身份破坏迁移见下节。

## CUDA 产物身份

当前 CUDA 产物世代使用语义化 backend 身份：
`cuda_resident.control_preparation`、`cuda_resident.flight_dynamics`、
`cuda_resident.observation_projection`。固定空战请求契约为
`cuda_resident.fixed_air_fixture.v2`；新产物的基础重建 provenance 为
`cuda_resident.explicit_device_reconstruction`。

这是破坏式替换，不设置 alias 或旧 reader。飞行动力学快照使用
`cuda_resident.fixed_air_snapshot.v4`，已提交的观测投影快照使用
`cuda_resident.fixed_air_snapshot.v5`。字段布局和数值语义保持原样，lineage 中的
backend 身份直接使用新值。CUDA SPI 没有快照 import/restore reader，也没有旧身份
翻译；没有消费者的原始基础快照 schema 声明直接退休，不再分配新版本。

Replay report 使用 `cuda_resident.replay_shadow_report.v2`，harness 身份为
`cuda_resident.replay_shadow`。rerun 在调用两条 lane 前核对当前 schema 和 harness，
stable signature 同时绑定这两个字段。旧 report 契约直接报错，不回退。
Profile、capability manifest 和 parity budget 的能力准入、字段集合、阈值均保持
原样，因此这些身份及版本不变。

飞行动力学和观测投影的独立 fixture schema，以及其各自记录重建/device-copy 来源的
历史 provenance，不在这次身份替换中改名。既有执行报告和真实历史来源保留原记录；
它们不作为当前契约接纳。
