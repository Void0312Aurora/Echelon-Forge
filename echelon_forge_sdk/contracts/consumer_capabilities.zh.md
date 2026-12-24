# Consumer 能力清单与精确兼容性选择

[`consumer_capabilities.py`](consumer_capabilities.py) 为完整 Consumer SDK 目标范围
定义稳定名称。这是只读的合同职责与 owner 前置条件清单，**不是活动 Runtime
能力通告、provider registry、权限、端点发现服务或已安装 SDK 产品的支持声明**。
唯一实际分离读取器的 descriptor 来自既有 Runtime 身份投影 owner，不新建身份
schema、wire protocol 或读取器。

## 完整目标与当前可用性分离

已验证的[本地 World 读取服务](../../python/simulation/consumer_room.md)仅提供一个具体 embedded
切片：可信本地调用者串行化访问、明确视图/版本、实际 Owner 当前性校验与不可变结果。
该适配器不是 Host 会话，也不代表已协商通用 embedded 服务；整类 World 访问及相关
Owner、安全和生命周期义务仍保留。

目标仍包含 embedded、remote 与 offline 三种部署方式。没有任何 family 达到整体
完成。每个条目完整范围状态为 `HELD`，记录目标职责、owner 源码参考、所需 owner
决策／证据及 held 原因。`qualified_slices` 仅引用此前实际有界验证，既不关闭整项
family，也不意味着另一部署方式、owner、provider、build、ABI、平台或 release
同等合格。仅值合同的原生分发证据不属于任何部署方式。清单无法发现活动 Host，
也不授予 scope 权限。

以下把原 [Consumer SDK RFC #636](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)
能力 family 映射至已讨论的工作包；实现中的清单保留每个 ID 的完整职责。前置关系
按具体范围成立，不新设整项 RFC 的全局阻塞。经审计的既有 owner 与前置语义可经
`consumer_capability_family` 查阅。共享合同、Host、SDK、安全、发布和实际采用
验证在适用范围内独立要求。

本轮新增的有界 Embedded 证据：显式连接端点的精确预绑定 selector inventory；选定 detached read 的有界尝试留存及实际取消/状态；[实际 inline ScenarioCompiler 编译检视与展示资源读取](../../python/simulation/consumer_authoring_resources.zh.md)；[实际 Experiment InputLock 和选定 recorded trace manifest](consumer_evidence.zh.md)。仍要求可信串行调用。它们不建立通用发现、准入、依赖闭包/物化、资源权益、真实历史播放或执行及持久结果。全部 17 个完整能力族仍为 `HELD`。

| 稳定 family ID | 原始能力 family | 主要工作包 |
| --- | --- | --- |
| `platform_discovery` | 平台、Host 与发现 | 1, 2, 8, 9 |
| `session_lifecycle` | Session 与生命周期 | 1, 2, 9 |
| `world_authoring` | World 创作与物化 | 3, 5 |
| `world_entity_access` | World 与 Entity 访问 | 1, 3, 6 |
| `environment` | 环境 | 3, 5, 6 |
| `dynamics_time` | Dynamics 与时间 | 2, 3, 7 |
| `information_views` | 信息与视图 | 4, 6, 9 |
| `agency_policy_tasking` | Agency、Policy 与 Tasking | 4, 5, 7 |
| `resources_content` | 资源与内容 | 5, 8, 9 |
| `snapshot_events_streaming` | 快照、事件与流 | 6, 8 |
| `state_transfer` | 状态转移 | 3, 4, 5, 7 |
| `replay_offline` | 回放与离线 | 6, 7, 8 |
| `experiment_research` | 实验与科研 | 7, 8 |
| `batch_learning` | 批量、高吞吐与学习 | 2, 7, 8 |
| `diagnostics_evidence` | 诊断与证据 | 1, 2, 6, 7, 9 |
| `administration_security` | 管理与安全 | 2, 5, 8, 9 |
| `extensibility_tooling` | 可扩展性与开发工具 | 1, 2, 8, 9, 10 |

World/Dynamics（#545）、Agency/Information（#549）、UAA（#564）、身份当前性、
实际 owner 准入、生命周期和 outcome 仍保留各自义务。有界的已选房间 owner、
同步完成以及分离身份产物不等于通用活动访问、多客户端 lease、并发权威、相干
流/cursor、状态转移闭包或全域支持。既有 owner 特定路径继续拥有原语义及实际验证。
缺失能力明确 held，不因当前消费者需求删除 family、目标模式或 owner 路径。

新增的[中性记录读取](../../python/simulation/consumer_record.zh.md)限定于实际 resource/member 准入、
固定记录版本与 World attachment；客户端不推断最新记录。预绑定多个具体 owner（每个 session 限定一个精确服务、拒绝重复或歧义 selector）
的本地 read Host 与[嵌入式客户端](../client/README.zh.md)仅验证可信串行调用、
精确服务选择、session/connection/reader 独立关闭与 World 保留。静态清单不能开启端点、
授予角色权限、分配租约或控制，通用发现、并发、远端及 operation 恢复仍 held。

## 合同发现与精确本地选择

```python
from echelon_forge_sdk.contracts.consumer_capabilities import (
    RUNTIME_IDENTITY_READ_OPERATION,
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
    consumer_capability_catalog,
    consumer_capability_family,
    detached_identity_capability,
    negotiate_detached_identity_capability,
)

ledger = consumer_capability_catalog()
environment_target = consumer_capability_family(ConsumerCapabilityFamily.ENVIRONMENT)
local_reader = detached_identity_capability()
selected_contract = negotiate_detached_identity_capability(
    family=ConsumerCapabilityFamily.REPLAY_OFFLINE,
    operation=RUNTIME_IDENTITY_READ_OPERATION,
    mode=ConsumerDeploymentMode.OFFLINE,
    kind="runtime_identity_128",
    schema_version="ef.runtime-identity-projection.v1",
    digest_profile="raw-file-sha256.v1",
)
```

消费者独立于待验产物选择 kind、version 与 profile；示例要求精确已知版本。
`detached_identity_capability()` 从
[`runtime_identity_projection.py`](runtime_identity_projection.py) 获取受支持的
descriptor（实际 kind 集合和字节上限）。选择器拒绝未知 family／部署方式、held
family、不同操作或部署方式，以及不兼容的身份 kind/schema/profile。返回既有
不可变 `RuntimeIdentityReadContract`，不自动升级、回退或接收调用者构造的 offer。
`ConsumerCapabilityRefusal.code` 识别选择拒绝；不兼容的分离格式保留规范 owner
错误作为 cause。这**不是**授权、产物核验、pin 的选择、活动 owner receipt 或当前性
证据。实际消费者仍须独立选择 content pin，使用
[有界文件对读取器](runtime_identity_artifact_files.py) 与规范校验器；格式匹配不代表
接受字节。

Family 与 mode 为精确 typed enum 成员，本层拒绝未知值及裸字符串；解析用户文本的
client 在构造 enum 前显式验证文本。能力证据和 descriptor 都是被动数据，非 bearer
token。此清单无法把有效离线操作协商为 embedded 或 remote。唯一精确离线读取器
消费调用者选定的本地普通文件，不承诺 symlink confinement、并发文件系统快照、
认证或跨 release 支持。独立可安装的
[原生身份值合同包](../../native/runtime_contracts/README.md) 仍仅提供值合同；
包版本匹配或 v1 字段形状不赋予跨 release ABI 或运行时准入。

## 演进与验证

精准能力通过 owner 特定合同、实际 owner／消费者证据扩展，公共 API source
version、原生 ABI、传输编码、产物兼容性与语义资格分开。未来活动通告必须由真实
已准入 Host／composition 计算，并检查调用者 scope、当前可用性、限制；不能枚举
本设计清单作为成功端点列表。静态清单不导入 native provider，不执行 owner reference
命名的代码。不另建通用 service registry，也不使用一个产物形状 schema 遮蔽未来领域。

定向测试 `tests/architecture/runtime_contracts/test_consumer_capabilities.py` 核实
独立原始 17-family 列表、有效的维护源码参考、held 状态、所有受支持身份 kind 的
精确 descriptor 一致性、错误 family/mode/operation/version/profile 拒绝，以及
兼容性选择后独立的字节核验。真实产物、源代码隔离离线消费者及原生包资格验证仍由
引用的 owner 测试负责；不能用清单测试或全局 pass flag 替代。安装、传输、安全、
受支持 release/version 矩阵仍为独立 owner／采用者验证关口。

### 新增限定验收切片

同契约显式 Owner scope 及独立访问撤销、实际 native 最新 publication 游标与缺口、实际选定 Checkpoint 独立 pin 的 metadata 检视，以及[选定资源私有管道互操作候选](../client/process_read.zh.md)。最后一项不绑定部署模式，未验收 Remote Host。所有原定目标、Owner 前置依赖及完整能力族 HELD 状态继续保留；不将局部只读证据解释为通用状态转移、可靠流、principal 准入或权威操作生命周期。

### 第八轮实际 Owner 证据

原目标清单保持不变。新增证据为[选定 Native 完成状态](consumer_completion.zh.md)、
[Owner 控制的采样发布保留](consumer_sampled_publication.zh.md)、
[独立读取的选定 Checkpoint 元数据文件](../../python/simulation/consumer_checkpoint.zh.md)、
[精确二进制 profile 与 TLS 路由候选](../client/process_read.zh.md)。
这些仅验收明示的范围；相关完整能力族仍为 HELD，Remote 未获得资格。

### 第九轮实际 Owner 基础设施

新增 [Native 效果前准入及保留状态](consumer_admitted_step.zh.md)、
[实际中性记录提交日志与一致快照](consumer_record_journal.zh.md)、
[独立选定中性文本状态制品导出/导入](../../python/simulation/consumer_checkpoint.zh.md)
及 [证书主体作用域读取准入](../client/process_read.zh.md)。
保留旧成功结果状态、采样观察及仅元数据契约的独立语义；选定安全
机制不代表通用 Remote 资格。完整能力族目标和前置条件不变。

## 新增实际 Owner 实证（WP2、WP3、WP4、WP7、WP8）

- [实际持久记录历史](consumer_record_journal.zh.md)：相同真实 Owner 提交边界、有界持久历史和明确退役标记。
- [仅 SDK 的读取尝试元数据恢复](consumer_read_journal_recovery.zh.md)：实际选定 Host 元数据历史，不含结果值或 Native 附接。
- [持久化选定准入和恢复](consumer_durable_steps.zh.md)：实际效果前准入、已提交的执行意图、释放 Native 槽之前提交真实终态，以及中断后明确不确定性的独立离线恢复。
- [选定时间事实与固定步控制](consumer_time.zh.md)：实际配置步长、选定 World elapsed clock 及发布事实；不同组装的控制共享真实 Native 预留槽；不声称通用时钟或调度。
- [选定 Agency 成员准入](consumer_agency.zh.md)：实际当前成员、角色、Policy 资源 pin 和已声明接口，并非可执行 Policy 或通用参与授权。
- [选定 CPU 批量观测](consumer_batch.zh.md)：实际有序多 World 观测、明确单元有效性及可独立 pin 验证的脱离 Owner 的 CPU 缓冲区。

以上实证不改变完整能力家族状态或取消原定验收条件。
