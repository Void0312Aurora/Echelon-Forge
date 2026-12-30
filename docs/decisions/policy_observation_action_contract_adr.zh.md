# ADR：策略观测与动作字段级接纳

语言：
- 英文规范页：[policy_observation_action_contract_adr.md](policy_observation_action_contract_adr.md)
- 中文配套页：`policy_observation_action_contract_adr.zh.md`

Document kind: `decision`
Lifecycle: `accepted`
Canonical: `docs/decisions/policy_observation_action_contract_adr.md`
Owner: `architecture/agent-contracts`
Last verified: `2026-12-03`

**状态：** 维护者于 2026-12-04 通过 RFC #365 批准。目标架构是一个算法无关的统一 Policy 协议。下文较早的资格验证记录属于有界消费者和旧版迁移的历史证据，不代表目标架构继续保留算法类型。

## 决策：统一 Policy 抽象

Policy 是唯一的一等决策组件：接收由 owner 接纳的 observation 和 decision context，产生符合声明的 action/output 契约的结果。其内部可以采用任意算法、模型、程序、人类输入适配器、框架、语言或外部服务。核心运行时不按实现技术分类、分派、授权，也不要求实现者提供算法类别元数据。

规范生命周期采用现有运行时已经使用的结构化协议：`reset(context)`、`decide(observation, context, dt)` 和 `close()`。实现不需要继承特定框架的基类。用户自定义实现只要满足协议，并通过相同的 admission 和 owner endpoint 检查，就可以接入。local/native/remote 托管、同步/异步传输、取消和进程隔离属于明确的执行适配器或能力，不属于算法类型。

## Descriptor 与身份

`PolicyDescriptor` 只描述稳定的 `policy_id`、`version`、observation 契约、output/action 契约、生命周期/时序要求、可选 checkpoint provenance 和可选的不透明 metadata。规范描述符不包含 `categories`、`kind`、`model_kind` 或算法类型参数。算法、框架、语言、provider、作者标签可以作为任意 metadata，用于发现、诊断和评估；核心选择、接纳、分派和授权必须忽略这些 metadata。

Registry 根据稳定 Policy 身份/版本，以及 owner 批准的 domain、role 和契约兼容约束进行解析。Registry 可以在边界内保留实现 factory，但 Agent runtime 只消费统一 Policy 协议。Registry 查询本身不授予权限。

## Admission 与权限

Admission 验证输入/输出兼容性：字段身份/版本、shape、dtype、单位、坐标系、时序、provenance、可选字段投影、受支持的输出 endpoint，以及 owner 签发的 Agent/Role grants。Descriptor 不是权限声明。metadata、实现 provider、artifact digest 或 registry status 都不能授予信息可见性或动作权限。

静态兼容性必须在 binding 或副作用前检查。每次产生的 action/output 都必须在 owner endpoint 根据当前 mask、authorization、expiry、timing 和领域约束进行验证，之后才能改变仿真世界。Native 和 domain owner 始终拥有命令校验及世界状态修改的最终权威。

维护中的 Air `create_air_execution_input_agent` 是同一协议上的 host-input adapter，
不是获得特权的 human Policy 类别。Host 提供
`read_input(admitted_observation, context, dt)`；已有 binding 只投影所选字段，应用同一
action bounds 和当前 owner authorization，再构建同一 PilotAction 交给正常 native
提交路径。它不打开 UI、不认证人员，也不把 scripted configuration checkpoint 当作
input provenance。Policy id 仅是身份，不授予 visibility 或 action rights。确定性的
recorded input trace 可在相同合同下复现自动策略 output/native trajectory；callback/model
private continuation 仍未支持。Reset/context 仍是可信 host 输入，并非 filtered observation
接口；host 负责控制其中的数据，adapter 不构成进程隔离。

两个 Air 工厂均支持调度器的 `decision_period_s`，默认零表示每次轮询都决策。
宿主可用 `DecisionRuntimeRoster.replace_member` 在固定资源的控制器与独立准入的
输入适配器间切换。周期不同会在旧成员退出前报错。显式重置后，即使仍处在旧动作的
保持期内，新成员也以零时间差完成自己的首次决策。后续命中缓存时既不读取输入、
也不产生回执或重新授权提交；端点当前有效性仍由宿主负责。切回自动控制需要重新
准入资源和创建控制器。两个方向都不转移动作缓存、输入游标、控制器历史或成员引用。

可选 `AirExecutionInputRecorder` 包装该 callback，保留 detached input-returned receipt：
host 显式选择的 source label、连续 sequence、已知 scalar Policy/scheduler facts、按序
admitted float32 field bytes、dt 与 action validation 前保留原类型/精度的 scalar candidate。
任意 host context 与额外 raw observation field 不入档。Callback exception 不发布 sample；
可记录的 returned candidate 即使被后续 bounds/current authorization/native projection
校验拦下也保留，因此 receipt 不证明 action acceptance、execution 或 source authenticity。
`AirExecutionInputReplay` 显式选择完整 same-build receipt sequence/source label，逐次比较
精确 admitted request，再经正常 binding/native path 和独立 current rights 提供 candidate。
Mismatch/exhaustion 保持 cursor 不变且没有 live fallback；提供 candidate 后，即使后续 gate
拦下也推进 cursor。Host 串行访问并拥有 retention/cursor lifetime：Agent reset 既不删除
history 也不 rewind input；显式创建新 cursor 才重新开始。这不是 callback private-state
transfer、持久化 wire format 或 World checkpoint。

## 职责分离

- **Agent/Role：** 身份、角色、观察可见性、authority 和动作权限。
- **Policy：** 将已接纳的输入/context 转换为声明的输出，不拥有 grants 或世界修改权限。
- **Orchestration：** 多 Agent 调度、协同、仲裁、优先级和冲突处理；这些职责不由 `CompositePolicy` 类别暗示。
- **Runtime/domain owners：** 生命周期调度、endpoint 校验，以及对仿真世界的权威执行。

## 兼容与迁移决策

维护者已批准从目标 Policy/Registry/Runtime 契约中移除实现类型参数，包括 `categories`、`legacy_model_kind`、`DECISION_MODEL_KINDS` 和 `model_kind`。现有 v1 格式、adapter、report 字段和 scenario 字段只可暂时作为读取兼容或迁移垫片保留。它们不得影响目标 Policy 的选择、分派、接纳或授权；待消费者和序列化读取器迁移后必须退役。

迁移分阶段进行：(1) 使规范 descriptor 和协议算法无关；(2) Registry 注册/选择改为身份和 owner 批准的约束；(3) 迁移 Agent Runtime 与 reports；(4) 迁移 Air/Naval/Joint 及外部消费者；(5) 移除 v1 writer，再在 parity、生命周期和 report/config 兼容门槛通过后退役 v1 reader。任何阶段都不得悄然改变维护中的领域行为。

任意可执行实现不会自动获得信任或沙箱。当前同进程 Python 信任边界仍按下文记录；敌对代码需要单独的隔离设计。

## Admission receipt 威胁模型与验证分工（#295）

`_AdmissionValidationToken` / `PolicyAdmission._validation_marker` 是进程内一致性
receipt，不是密码学凭证、秘密、签名或沙箱。快照绑定完整 `PolicyDescriptor`、签发时的
`AgentBinding`、admission schema version 以及全部公开 admission 字段。`as_dict()` 只输出
证据，不输出 marker；从序列化证据重建对象不会恢复接纳资格。

| 输入或行为方 | 边界与保证 |
| --- | --- |
| 调用方意外错误 | 拒绝手工 `admitted=True`、篡改字段、将拒绝结果改成通过，以及把旧 receipt 用于变更后的 descriptor/version/checkpoint owner。Agent binding 改变必须重新接纳；与新 binding 比较时拒绝旧 receipt。runtime 同时拒绝不同角色或显式不兼容的 authority scope。 |
| 外部 checkpoint 字节 | 字节不能提供 receipt 或权限。binding gate 在 checkpoint seam 和 owner loader 之前执行；不可变字节副本的 SHA-256 通过后才交给 owner。digest 只证明内容身份，不证明发布者可信或可执行反序列化安全；metadata 来源、loader 选择与模型协议仍由可信 owner 负责。 |
| 同进程 Python 代码 | 属于可信代码，不在隔离威胁模型内。它可以导入私有 token 类型、制造匹配 receipt、故意修改 frozen 对象或替换 validator；下划线和 frozen dataclass 不能阻止这些操作。敌对可执行 Policy 需要另行设计进程隔离，本试点不提供该能力。 |

`PolicyCheckpoint.from_dict()` 读取 `as_dict()` 导出的封闭静态元数据结构，要求显式 schema
version，并复用 descriptor 的字段校验。重建或修改这些元数据均不证明来源可信、恢复 receipt
或获得替换权限。`PolicyCheckpoint.verified_artifact_bytes()` 独立核对声明的内容身份并返回不可变
字节，不调用 owner callback。既有字节入口复用这一静态检查；元数据读取和字节身份仍与 owner
接纳分离。静态 checkpoint 元数据和 resource verifier 同属 `policy_checkpoint_resource.py`；
`policy.py` 现有公开 checkpoint 类型和 schema version 不变。

共享 `validate_policy_admission` 检查 receipt 一致性，不重复 catalogue 协商，也不联系撤权服务。
静态 descriptor、catalogue 或 grants 改变时，owner 必须重新接纳；receipt 无法自行发现外部
owner 状态已经变化。

验证分三层：`admit_policy` 使用 owner 证据检查字段语义和来源、观测与动作 major/minor
version、动作接口/维度/时序、Agent 权限和 checkpoint metadata 一致性；binding 构造函数检查
receipt 与参数；artifact factory 将私有 `_CheckpointModelSource` 构造数据交给该构造函数，
统一在任何 loader 前执行一次 gate，检查有限有序 bounds 和全部可选 callback，并在 owner
代码运行前冻结 bounds/defaults。loader 独立检查外部 digest 和返回模型的生命周期协议，
各一次；可信 owner callback 后不再重复相同输入的 gate，也不重新协商 catalogue。
source 对象仅承载构造数据，不转发 reset/decide/close。

`from_checkpoint_resource()` 复用同一构造函数和 loader。owner 必须独立提供选定的 descriptor
pin 以及完整的 `AgentBinding`；resource 值不能自行选择期望值，也不能恢复 admission receipt。
receipt／角色／权限及绑定参数校验通过后，已有静态 verifier 从原始 descriptor 字节重新导出
精确 checkpoint descriptor 和 declaration，并依据已接纳的 checkpoint 检查 pin 和 artifact
digest，任何不合法、不一致的 resource 值均在 checkpoint loader seam 调用之前拒绝。已接纳
的 checkpoint 标识、owner、policy version、观测及动作兼容性保持权威；成功加载后，
binding 持有只读的选定 pin。loader 仍执行原有 digest 和返回模型协议检查。原直接模型和原始
字节入口保留，不新增隐式 loader 或第二套 admission engine。

每次 `decide` 继续校验 observation 值与 provenance、动作维度/bounds/timing，再由配置的 owner
authorizer 检查当前 mask、权限和 expiry，通过后才能投影。receipt 不缓存动态授权；held output
的有效性继续由现有 action-hold/endpoint owner 管理。

已有 binding 负责一个已接纳模型引用的生命周期；公开的 policy、admission、model、resource
pin（若有）及 closed 状态只读。开放状态下 reset 仍由 owner 负责，允许重复执行；binding
不新增使用前必须 reset 的约束，不承诺回滚 owner 内部失败。close 为终态且最多调用 owner
一次；即使 owner close 抛出异常也向上传播异常并保持终态，不隐式重试可能部分释放的
resource。重复 close 无操作；关闭状态下 reset、decide 和 role/scope 校验在任何 owner
callback 前拒绝。binding 不允许复制或序列化以转移状态；替换 owner model 需要构造带有
有效 admission 的新 binding；descriptor 或 owner binding 变更时必须重新接纳。
恢复 resource 静态值不是状态转移。以上属于进程内一致性和生命周期契约，不构成隔离边界、
独占租约、撤权服务、一般 callback 重入／并发同步机制或运行时 owner 替换／状态迁移协议。调度和 endpoint
有效性仍由现有 owner 负责。

维护中的 `DecisionRuntimeAgent` 在自身调度状态中反映这一特定 binding 的 close 终态。
由 agent 发起 close 时，在委托 owner 前置为关闭并清除自己的 held-output cache，
即使 owner close 失败也不会再返回调度器持有的输出。直接关闭 binding 时，agent 在下次
公开 status 查询或 reset、step（含 held poll）、terminate、close 入口同步观察终态，而非通过 callback 订阅或
并发撤权。若 reset／decision callback 同步关闭 binding，agent 不会重新进入运行状态或缓存／
发布返回输出；原 callback 异常（若有）仍向上传播。这些约束只检查终态，不提供一般性重入执行、
owner 部分操作恢复，也不会收回已返回给独立持有者的输出。既有评估 cadence、hold 有效性、
endpoint 权威及非 binding model 的 close／失败语义均保持不变。

### 已接纳调度器的生命周期及持久状态边界

对于构造时采用 `PolicyRuntimeBinding` 的调度器，成员查询所依据的同一 owner
已完成 reset token 同时约束调度器的输出 cache。reset 在调用 model 前使原 assignment
失效并进入 ready（非 running）；reset 失败不能重新确认旧 assignment。直接 reset
binding（成功或失败）后，调度器的下一次同步 status 查询或操作观察到旧 token 已失效，
清除 held output，只有重新通过当前调度器完成 reset 后才允许 step，即使原 held poll
不需要进入 model 也不例外。兼容的 public status 写入 running 仍被接受但不产生作用；
对于已接纳 assignment，只有调度器成功 reset 才能建立 running。binding close 终态优先。

step 在入口捕获自身已完成的 token，在调用 owner 前和发布输出前核对。同步请求参数处理
或 owner callback 改变 token 后，旧 step 不会向不同 assignment 发布，即使此时新的
调度器 reset 已完成。已有已接纳 binding 的维护中 decision 路径在 observation projection、
底层 model、action extraction/validation、owner authorization 与 output projection
各阶段间核验同一调度 assignment；若在进入后续 callback 之前改变 token，旧请求
不会进入该 callback。显式覆写 binding 公开 decision 方法的 owner 调用仍为不透明调用，
保留外层调度入口／返回检查，不宣称对覆写内部提供保证。原 callback 异常（若有）仍传播。
这不提供通用 callback 重入、并发同步、model 副作用回滚或撤回已返回给独立持有者的值。
单独使用 binding 的契约仍不要求使用前 reset，既有非 binding 调度器的行为不变。

已接纳 scheduler 构造时，在注册 assignment 前核验选定 Policy identity；descriptor
声明 decision cadence 时还须精确匹配。未声明 cadence 时仍由既有 scheduler 选择，
不将 Policy cadence 等同于 native physical step。同一已接纳 scheduler 同步递归 `step`
在第二次进入 model 前被拦下，并不引入并发执行。

进入 projector/model 前的静态输入校验失败仍允许修正请求。进入不透明 observation projector、
model、action extractor、authorizer 或 output projector 后若异常传播，私有状态被视为
unknown，而非已回滚；scheduler 使入口 assignment 及 held output 失效，传播原异常，
要求完成 reset 后再 retry 或 continuation。Callback 期间已完成的新 scheduler reset
属于独立 assignment，不受旧调用失败牵连；terminal close 仍优先。Standalone binding
与 legacy unbound scheduler 保留其明确 owner 行为。

`DecisionRuntimeReport.clock_s` 和 `observation_version` 记录本次轮询；
`decision_clock_s` 和 `decision_observation_version` 记录实际产生该动作的决策。
沿用动作时只更新轮询信息；在同一时刻强制重新决策也能更新动作来源。
缺少原观察标识时不能用当前轮询标识补写。已进入策略后的失败使原任职回到
`READY`，重新 `reset` 前不得复用旧动作。这些报告字段不提供状态恢复接口。

现有 owner 中的状态按下述边界区分：

| 状态 | Owner 与处置 |
| --- | --- |
| Roster spec 与 Policy descriptor | 静态声明。`DecisionRuntimeRoster.snapshot()` 返回不可变成员规格数据，不是运行时快照或 admission receipt。 |
| 选定 checkpoint resource 与 admission | 资源 content identity 与 owner-issued binding admission 支持已接纳构造；重新加载资源不等同于恢复 live model。 |
| Episode seed、reset index 和 report identity | 调度器来源／记账信息，不是可转移的 owner-issued runtime identity。 |
| Clock/cadence 字段、decision index 与 held output | 会影响后续行为的调度器私有状态；reset 重置这些字段。held cache 为临时状态，失效时清除而非恢复或转移。 |
| Model 私有不透明状态 | 仍由 Policy owner 负责。不论 stateful 声明如何，均不隐含有 model state codec 或 snapshot/restore/fork 契约。 |

现有已接纳调度器及包含它的 roster 显式拒绝 shallow copy、deep copy 或序列化形式的
状态转移。不能因复制调度器而在新 envelope 中复制 live reset 证据或隐式共享 model。
静态 spec 数据仍可复制／序列化，既有非 binding 调度器不变。构造另一已接纳 binding/agent
并 reset 是受支持的新生命周期，而非转移源 model、held output、调度状态、资源所有权或
有效性引用。实际跨 owner 状态转移仍需独立确认适用的 World/Policy/Asset owner 闭合，
本契约并不提供该能力。

### 当前 roster 成员身份与有效性（A1-05 / P4 限定 owner）

`DecisionRuntimeRoster.agent(id)` 保留既有字符串查询；
`capture_member(id)` 由实际 roster 发放 `DecisionRuntimeMemberRef`，
并通过同一个 `agent(reference)` owner 查询来核验。仅针对 active、running、
构造时由已接纳 `PolicyRuntimeBinding` 支持并具有明确匹配 Policy ID、
role/scope、且已完成 agent reset 的成员。核验 roster 弱身份、实际安装的
agent、真实 binding 当前完成 reset 的 token 与 agent 在自己成功 reset
时观察到的 token 一致。引用不持有 roster/model，不授予权限、不可序列化。

同一个 `agent(reference)` 在资源感知查询时可附带独立选中的
`expected_checkpoint_descriptor_pin` 和 `expected_checkpoint_artifact_pin`
两个 `ContentPin`；必须成对提供，字符串查询不得请求该检查。
实际 roster/assignment 有效性通过后，按 profile 与 digest 精确核验实际开放
binding 保留的 descriptor pin 与接纳的 checkpoint body digest。只有通过已验证
resource 构造的 binding 支持此查询；raw-artifact 或 direct-model 路径没有
descriptor 选择证明。不匹配则拒绝查询，不重新加载、不读文件、不改变成员、
不调用 owner callback。这只在当前 live member 查询时验证已消费的静态资源，
不保证外部文件当前可用、发布者可信、可变模型状态或 World 到 Policy 的状态转移。

binding 在调用真实 owner reset 前使旧 token 失效（包括直接 reset），成功且
仍开放、退出 reset 边界后才签发新 token；同一 binding 内嵌 reset 显式拒绝。agent 自己的 reset 前或退出 running 时使期望失效；
reset 正在进行、失败、直接 binding reset 而尚未重新完成 agent reset、
close/关闭失败均不能签发或继续使用旧引用。已接纳 binding 的 spec/model
替代显式不支持，需新建并接纳 agent；旧非 binding 模型的属性写入、字符串
查询契约保持。另一 roster 即便装有同一 agent 也不具备原引用的 issuer 身份。

该限定 owner 查询需遵守原同步外层串行契约，不是访问租约、对已交付输出
撤权、并发同步或普遍 authority/assignment registry。它不选定 Native
host/boot/episode/request/result 的实际 authority，也不能宣称所有公共作用域或生命周期迁移已验收。

### 显式 roster 维护：退役与全新替换

仅对维护中的具体 `DecisionRuntimeRoster`、`DecisionRuntimeAgent`、
`PolicyRuntimeBinding` 实现，roster owner 可以向 `retire_member(expected)` 或
`replace_member(expected, replacement)` 传入当前真实签发的 `DecisionRuntimeMemberRef`。
拒绝字符串、陈旧或外部 roster 引用。源必须仍活跃、没有执行中的 roster/agent/binding
调度，且没有其他已知 roster 成员关系或共享 binding 的调度器。当前 roster 中已知的
raw model alias 以及仍存在的实际 Policy binding wrapper 之间的 model alias 均拒绝，包括
其他 roster 中的不同 wrapper。私有 weak wrapper census 只用于拒绝检查，不是身份、接纳、
全局租约 registry，也不保证可信调用方未在外部互相共享 model。
现有查询、构造与旧 setter 行为不变；直接替换已接纳 agent 的 spec/model 仍不支持。

替换对象必须由调用方独立选择和接纳：具体的新调度器、未使用且开放的 binding、未曾
reset 调度器、当前未安装到已知 roster，并使用不同 binding 和 model。曾尝试 binding reset 或
decision（包括失败）不再满足此全新路径。除 Policy ID 外路由 spec 必须相同；选定 ID
必须与新 binding 实际接纳的 descriptor 匹配。observation/action contract、bounds、timing
与 AgentBinding grants 必须精确兼容。可以选择不同 Policy ID、版本或 artifact，但必须由
owner 独立构造／接纳新 binding，不能从旧 binding 继承 receipt 或 resource。原资源感知
成员查询和 resource 构造器依然负责独立选定 pin 的精确校验。

调用旧 owner close 前，roster 移除真实旧成员和成员关系，使用已有调度器／binding
终态 close 路径，使 reset epoch 和 held output 失效。即使在 close callback 中，旧成员
引用也已失效。转换期间嵌套 roster mutation 或 dispatch 拒绝。只有旧 close 成功且再次
检查新对象仍满足条件，才安装新成员。close 异常传播；新对象被修改则拒绝。此时槽位
空缺、旧 owner 终态，不隐式重试、回滚或部分安装；调用方仍可通过普通 `add` 添加全新
独立 assignment。其他成员不受此次转换影响。

新成员为 READY，必须显式完成 reset；只用自己重新初始化的 clock/cadence、初始 report
和 decision index，且没有旧 held output。旧 owner runtime ref、cache、clock、model-private
state 不转移。此为所支持的新 assignment 生命周期闭合，不是延续或状态转移，也不是
World/Native episode 退役。已经非 live 的 owner 的陈旧引用替代、任意私有状态迁移、不支持的
custom wrapper、共享／不透明 owner state 及并发／通用重入事务不在此支持路径内。

roster 的 `independent_member` 也向选定的 neutral record integration owner 提供同一个
针对空闲、具体、无已知共享 owner 的预检，必要时同时使用既有的独立资源 pin 校验。
该查询不退役或替换成员，不构成租约，也不保证没有未知的 model 共享；transfer owner
必须在发布前再次检查选定对象。普通只读 `agent` 查询保持不变。


### 选定的普通房间 live observation（W2 至 Policy）

ObservationContract 可以显式选择 `requires_owner_input=True`。既有
默认 mapping 路径保持不变。选择 live owner view 时，现有
`admit_policy` 必须同时接收明确的 view owner validator 与实际 input
projection callback；admission receipt 绑定这个确切 callback、现有
AgentBinding 及静态兼容性。Detached evidence 仅在该要求为 true 时标记，
不能恢复 callback 或实际 admission；普通 legacy view 不会意外启用该路径。

唯一具体受支持的消费者为
`python.simulation.room_temperature_observation`。该 view 只有一个必需的
`temperature_kelvin` scalar float64 Kelvin 字段，来源为 `world_truth`。
owner 选择实际公开 room entity ref 与本地 native facade，并提供既有
AgentBinding，其必须已有 `world_truth` 与零维 record output 的 grant。
本 adapter 不自行创建/追加 grant，也没有 native 执行动作端点，不把该来源
重标为 `agent_observation`。字段顺序及静态语义仍由现有 Policy
admission/projection 校验。

实际消费必须使用原生 owner-issued readout；使用同一个 native issuer
检验当前 publication，再与独立选定的 source entity identity 比较。裸标量、
调用者 mapping、detached report、其他 owner/room、过期 publication 及
重建实体均不能满足 admission。使用原始 Kelvin 数值而非推导后标量，
并在现有字段 provenance 之外从实际 owner 提供
`observation_owner_source`（公开 entity identity、binding、graph、parameter、
identity digest、publication index 与实际 interval）。不是持久 snapshot。

本 live view 同样支持现有资源型 Policy 构造。调用者须向同一 admission
明确提供独立选定的 checkpoint metadata，而不能隐式选择 Policy 中声明的
checkpoint；既有资源加载路径仍独立验证 descriptor/artifact pin、精确字节
和 admission，再加载 record owner。实际 roster member 可按两个 pin 校验。
不新增资源加载器或 admission receipt。

若独立选定普通房间的一次已完成 operation，view owner 还可 pin 其公开
`RuntimeResultRef`。Native owner 必须验证确切 readout 属于该当前完成结果，
其 Episode/Request/Result identity 纳入来源 provenance。房间或 episode 在
后续 publication 仍有效，并不满足先前的 result。未 pin result 的 view 仍保留
原仅 publication 语义（包括初始 readout）；切换 result 必须重新选择和 admission。
资源型 roster member 的替换/退休是独立的 owner 生命周期操作，不退休 Native
episode，也不转移此前 member 的 admission、记录或调度状态。

selected live input 在实际 record decision 的 projection 及后续 owner callback
前后检查 currentness，保留现有 scheduler assignment epoch 边界。不能通过
override 已接纳 live view 的 binding decide 绕开检查。已经进入的 callback
不回滚，无并发 lease、通知或额外授权；使用者必须与 native owner 的既有
操作串行。选择的 adapter/receipt 在查询生命周期内持有 facade；
readout/public identity 值单独不持有 owner。相同房间的新 publication 需要
新鲜 readout 才能消费；replacement/reset 后需要重新选择并 admission。
不增加 reference-native state transfer、model-state codec 或其他 Policy source。

## 历史 v1 兼容桥（实现已退役；资格验证历史）（#295）

本节及后续 consumer 清单记录 RFC 前的迁移状态，仅作为资格验证历史保留。2026-12-04 已批准的方向和当前源码优先：规范 Policy descriptor 不含 categories/kind；Registry 根据 Policy 身份和 owner 约束解析；AgentRuntime report 只记录 Policy 身份；AgentRole 使用不含实现类型的 `policy_ref.id`。[已获接受的 K5 集成实现](https://github.com/Void0312Aurora/Echelon-Forge/issues/558#issuecomment-7805247566) 删除此前残留的 v1 reader 和 schema/status/adapter alias；K5 审阅未发现 tracked 序列化 v1 文档或调用该 reader 的维护中 runtime caller。原九项 reader 测试已对照当前 registry/descriptor 及旧格式表面缺失进行处置。这记录实现范围获接受，不代替独立的最终 main 或 K6 保留支持／分发验证，也不代表 K7 成本验收；以下历史说明不代表现行支持。

`LegacyDecisionModelAdapter` 使用显式 `echelon_forge.legacy_decision_model.v1` 格式，字段为
`schema_version`、`model_id`、`domain`、`role_id`、`model_kind`。缺失或未知版本、多余字段
均拒绝。现有未带版本的 Python consumer 可显式构造 adapter；
`DecisionRuntimeAgentSpec.legacy_adapter` 提供该转换。registration 和查询过滤使用
`normalize_legacy_model_kind` 解释 v1 格式；`DECISION_MODEL_KINDS` 仅为其兼容词表，
开放 `PolicyDescriptor.categories` 独立作为元数据。

迁移顺序：取得 adapter，向其 `admit_policy` 传入现有 registry、descriptor、Agent binding
和 owner catalogue/version 证据；确认通过后由现有 `registry.create_for` 构造模型，再用
`PolicyRuntimeBinding` 包裹并交给 `DecisionRuntimeAgent`。`DecisionModelRegistry.create_for`
和 adapter 的 `admit_policy` 共用 `select_registration` 核对 model ID/domain/role/kind/status。
导入 legacy 格式时，还会在普通 Policy 接纳前核对 descriptor 的显式 `legacy_model_kind`。
adapter 自身不调用 factory，不新增
reset/decide/close dispatcher，也不把 `human`、`commander` 或未知 category 转成 kind 或权限。

`DecisionRuntimeAgentSpec` 通过 `legacy_adapter` 归一化兼容字段；
`DecisionRuntimeAgent.__init__` 调用其 `validate_runtime_model`：`PolicyRuntimeBinding`
使用 owner receipt 与 role/scope 校验，原始 legacy 模型使用 v1 tag 一致性校验。直接接纳的
Policy 不需要底层模型 tag，也不再经过第二套 kind runtime gate。原始 legacy caller 保留
不透明的 observation/action DTO 与生命周期；格式转换不会凭空生成 Policy receipt 或 owner
catalogue 证据。`DecisionRuntimeRoster.from_registry`、Air scenario 与 Joint consumer 均
进入这条公共路径；reset/step context 和 `DecisionRuntimeReport.model_kind` 保留原有 v1 值。

测试覆盖四种 v1 kind 的 runtime 动作一致性、迁移不匹配与未授权拒绝，以及不合格 binding 下
checkpoint seam 和 owner loader 的零调用。Air 资格测试使用现有 mission field catalogue、
维护中的 `takeoff4` bounds 与 `build_pilot_action`，对比直接 legacy 动作和迁移后的路径。

### 完整 consumer 清单与迁移调用点

清点命令：`git grep -n -e DECISION_MODEL_KINDS -e model_kind -- '*.py'`。
下表路径相对于 `python/tasking_contracts/`。

| Consumer | 职责与迁移 |
| --- | --- |
| `common/decision_registry.py` | 唯一的 `DECISION_MODEL_KINDS` 成员检查位于 v1 normalizer。registration 校验格式，`resolve` 过滤查询元数据，`create` 保留生命周期检查和报告 tag。`create_for` 改用 `LegacyDecisionModelAdapter.select_registration`，与 legacy 到 Policy 接纳共用选择逻辑。 |
| `common/decision_runtime.py` | spec 转换和直接 runtime 构造均进入 v1 adapter；已接纳 Policy 使用 owner receipt/role/scope。roster 继承 registry 迁移；reset/step context 和 report 字段只保留兼容证据。 |
| `policy.py` | `PolicyDescriptor.legacy_model_kind` 与 `select_policy` 限定显式元数据选择；`PolicyRuntimeBinding.model_kind` 保留兼容读取接口。均不授予权限，不选择实现 dispatcher。 |
| `air/registry.py` | 五条 scripted 声明：execution 为 maintained；engagement、EW、EW action、combat-EW 为 adapter。选择继承公共 registry adapter，status 不变。 |
| `air/execution/model.py`、`air/engagement/model.py`、`air/ew/model.py`、`air/combat_ew/model.py` | 仅声明 scripted tag，其中 EW 有两个实现；现有 reset/decide/close 实现不变。 |
| `naval/execution.py` | station-hold scripted tag 与受限 adapter 注册；构造继承公共 registry adapter。 |
| Ground | 当前树不存在 `python/tasking_contracts/ground/` 包、registry 或 `model_kind` consumer。 |
| `joint/coordination.py` | scripted coordination 模型 tag 和注册声明；选择继承公共 adapter。 |
| `joint/runtime.py` | 向 `create_for` 与 `DecisionRuntimeAgentSpec` 传入固定 scripted 值；二者均经公共 v1 adapter。 |
| `common/agent_contracts.py` | 历史快照曾使用 `decision_model_ref.kind`；当前实现已改为只包含稳定身份的 `policy_ref.id`。 |

| 其他 tracked consumer | 职责与迁移 |
| --- | --- |
| `python/simulation/air/runtime.py` | scripted 模型 tag；直接公共 runtime 构造进入 adapter。 |
| `python/simulation/air/scenario_runtime.py` | 固定 scripted spec 元数据；继承公共 registry/runtime 迁移。 |
| `python/rl/runtime/world_batch/adapter.py` | 当前 AgentRole 只携带 Policy 身份，不再传递实现类别；权限仍由 native role/action owner 掌握。 |
| `examples/policies/air_basic_mission_linear.py` | 可选外部 checkpoint 示例的 scripted 兼容 tag；已接纳 binding 通过 receipt 进入公共 runtime。 |

tracked 测试 consumer 为
`tests/architecture/tasking_contracts/test_decision_registry.py`、
`tests/architecture/tasking_contracts/test_policy_contract.py`、
`tests/architecture/composition/test_rfc_qualified_composition.py`、
`tests/runtime/tasking/test_decision_runtime.py`、
`tests/runtime/tasking/test_decision_runtime_cross_domain.py`、
`tests/runtime/air/test_air_scripted_combat_ew.py`、
`tests/runtime/simulation/test_air_runtime_adapter.py` 和
`tests/runtime/test_agent_contracts.py`。领域声明和 native reference 格式均未扩展为
接受 category 授权。

### 实测重复量变化与 parity 证明

相对任务起始 commit `3fe2bddd7fd958ffb317576c864ed171e33029a8`，上述三个生产模块的
实测如下。AST 分支点计入 `if`、条件表达式、`for`、`while`、`except`，以及 `and`/`or`
中首项以外的操作数；模块总量包含新增 adapter helper。

| 指标 | 修改前 | 修改后 |
| --- | ---: | ---: |
| 三个生产模块源码行数 | 1576 | 1576 |
| 三个生产模块 AST 分支点 | 251 | 245 |
| `admit_policy` 源码行数 / 分支点 | 144 / 27 | 127 / 24 |
| `DecisionModelRegistry.create_for` 分支点 | 12 | 5 |
| `DecisionRuntimeAgent.__init__` 分支点 | 6 | 2 |
| 每次 checkpoint 构造的完整 binding-input gate | 2 | 1 |
| 每次 checkpoint 构造的返回模型协议检查 | 2 | 1 |
| 静态字段语义/来源校验实现份数 | 2 | 1 |

required/optional 字段共用语义和来源校验，保留各自缺失行为与 diagnostic 路径。
observation-view 接纳移除了不可达的第二次 identity/version 检查。外部 checkpoint
schema/digest、完整 receipt 一致性、stale-owner 拒绝与实时动作授权仍分别校验。

`test_checkpoint_construction_checks_binding_once_before_loading` 记录一次 gate 后的一次
loader 调用；19 种不合格 binding case 断言两层 loader 均零调用。
`test_policy_admission_replaces_raw_model_kind_gate` 覆盖无 tag、未知 tag 和不同 tag 的实现。
显式 legacy 导入不匹配仍在 factory 前拒绝；category 不能赋予未授权动作 scope。

`test_maintained_models_preserve_policy_migration_parity_and_live_authorization` 使用真实 Air
execution 和 Naval station-hold 模型，对比 legacy 与 adapter/admission/Policy binding 路径。
时钟 0、0.1（held）、1 的动作及完整 report 相等，reset seed 与 close 生命周期保持一致。
每次决策均调用授权，时钟 2 的 mask 拒绝阻止投影。已有 Air `takeoff4` 资格验证还覆盖 owner
catalogue、真实 action-space bounds、`PilotAction` 投影和 native endpoint parity。
这些证明限于声明的 owner；生产 profile 接纳继续遵守下文既有门槛。

## 方案比较与实现检查点

方案比较以英文规范页的 Option comparison 为准。

试点复用 mission_obs_taxonomy 的 basic 任务字段和现有 Air action 维度、边界，校验来源、frame、时序、显式可选默认值、确定性选择及 legacy kind。binding 通过现有 `DecisionRuntimeAgent` 运行，模型仍拥有 reset/decide/close；维护中的 observation view 在 binding 前准入，owner authorizer 可在 projector 前拒绝实时 mask、authority 或 expiry 不满足的 action。checkpoint digest 校验及 owner-loader 协议 seam 已覆盖；第三方训练 checkpoint 的生产接纳仍待验收；维护中的 scripted profile 与 native wiring 见下文。

历史原型资格验证记录（`docs/architecture/work/issues/rfc_qualified_composition_implementation.md`，已于 PR `#355`–`#358` 归档至 Git 历史）可通过 `git log` 查阅。此历史资格验证检查点不代表生产准入。

## 外部 checkpoint 到 native consumer 的证明

[外部 JSON 示例](../../examples/policies/README.md) 只拥有系数及现有 Policy
生命周期，是 RFC 证明计划允许的未训练 linear stand-in。binding admission 和 artifact
digest 通过后才加载 JSON 数据；不反序列化 ML framework，也不自动注册模型。字段顺序
来自 mission packet owner，动作维度与投影来自 Air action owner，边界来自维护中的
`takeoff4` space。

验证读取真实 native maintained command，用现有函数构建 basic mission vector，并把
具名字段交给 `PolicyRuntimeBinding`。加载后的模型由 `DecisionRuntimeAgent` 执行；
通用契约检查与显式 qualification authorizer 先运行，再由 owner 构造 PilotAction 并提交
到实际 native facade。native mission speed 从 220 改为 110 后，模型输出及 instrument
throttle 从 0.8 改为 0.4；跨两次决策、六次 native step 验证物理位置推进，并与直接动作
参考世界状态一致。native runtime/factory 仍是执行与实体生成的唯一权威。

负向验证包括字节 digest、checkpoint schema、字段顺序、非有限系数、关闭的 mask、过期
action 与越界输出；拒绝后现有世界 snapshot 不变。此处 mask/expiry 来自 qualification
harness，不证明生产授权服务。受限 checkpoint/model/DecisionRuntime/native consumer
接缝已验证；训练 checkpoint 的质量、生产 release 准入、更广的 typed observation
迁移和完整 Air matrix 执行仍待验收。

## 维护中的 Air resource consumer

现有可选择入口 `python.rl.runtime.air_policy.create_air_execution_policy_agent`
的正常路径采用 `verify_checkpoint_resource`、既有
`PolicyRuntimeBinding.from_checkpoint_resource` 及维护中的 registry factory。
Air release 独立固定 `examples/policies/air_execution_scripted.checkpoint.v1.json`
的原始 SHA-256 `366b828a476d2cee6912d30db2baf08117968ba2679581e4e5d6679bed8ebb12`，
并保留既有 body identity 和完整 `PolicyCheckpoint` metadata。endpoint owner 仍提供原来的
`AgentBinding`、实时 action authorizer 和领域 projection；资源本身不产生权限。
候选 metadata 不选取 expected pin 或 owner。loader 消费已验证的不可变 body，
每次调用独立构造 controller 实例。

`descriptor` 参数接受异地取得的相同快照，不接受新 selection。缺失/损坏 metadata、
descriptor/body 联动重发、兼容性或 body 不匹配均在构造模型前失败。
显式 `legacy_body_only=True` 保留旧 raw-artifact 路径且无需 descriptor 文件，
但与 descriptor 同时提供时失败；该旧路径不证明 descriptor-aware member selection。
其他 registry 默认值与 Gym consumer 保持不变。重新加载是全新构造，不是 controller
私有状态转移；此变更不代表 SB3 或任意训练 checkpoint 已采用此资源契约。

[实际消费者清单](../../examples/policies/README.md#actual-consumer-inventory-and-remaining-adoption)
区分 opt-in/default、显式 legacy、尚未迁移的 Gym/scripted 与下述独立 retained SB3 owner。
CMake 只在与源码一致的
相对位置安装这两个 scripted JSON；安装资源可用性与 native 执行证据分开验证。
可选 factory 或安装文件不代表 UA1/3/6/7、AG6/7 已完成。

下文真实 native 双世界 parity 测试以相同 observation/action 和实时授权负向条件覆盖两条路径。
单独的资源采用测试覆盖双 pin、失败时 factory 零调用、metadata 缺失和独立 binding/controller。
下列历史时间测量仍是历史数据，不是新增 resource 路径的时间测量。

### 可信 SB3 ZIP 与 launch-sidecar 消费

独立 SB3 owner `python.rl.policy_checkpoint.load_sb3_policy` 现一次保留实际 ZIP
和所需 launch-decision sidecar；既有 contract/config/migration 校验、历史 class override、
framework load 与 loaded state/optimizer/replay manifest 检查共用这些字节。普通 frozen
execution 委托同一 owner，`train.py` test/resume 不再检查一次 path 后另行打开加载/复核。
本次调用的 expected config 也单独复制；每次适用算法尝试得到相同 ZIP 的新 stream，显式
named algorithm 默认仍不 fallback。

`SB3CheckpointSelection` 是调用方独立选择的一对 raw-byte pin，不增加 universal descriptor。
Launch selection 同时要求两个 member 与真实 launch config；model-only 不探测相邻 sidecar。
未 pin 可信本地加载继续兼容但不声明 release identity；原有 executable deserialization
trust boundary 不变，不代表 Policy admission、publisher/redistribution 批准或当前 action 权限。
不新增 remote acquisition，也不把 trained artifact 装入 package。

加载带发射决策的检查点时，伴随文件的八个字段及两个 v1 版本标识必须齐全。ZIP 成员重名、
JSON 键重复、额外字段、靠类型转换才匹配的所有者声明，均在框架加载前报错。来源指纹仍可
显式为 null。配置检查和有类型的状态核对使用同一次解析的伴随文件，独立的加载后校验入口
也遵守此约定。仅检查状态清单的工具可不持有实际策略；执行策略和 `init_from` 的接收方
必须给出相符的有效所有者合约。若构造默认值启用了额外贡献者，应显式声明这些参数并重新
生成匹配的文件对。写入端在发布伴随文件前核对策略公开的合约，不代为重写 ZIP。

AdaptiveKLPPO 在算法数据中记录实际传给 HMoE 策略的进度（`_hmoe_applied_progress`），
维护中的加载器在首次推理前重新应用。普通 PPO 和缺少该字段的历史 ZIP 沿用构造时的门值；
`auto` 选出的算法与通用进度计数器都不足以证明先前使用过哪套调度。历史门值的预测一致性
仍需独立证据。仅导入权重时保留新训练的门值。这项修复只覆盖该策略的进度恢复。

实际微型 PPO/AdaptiveKLPPO 训练测试覆盖 load/predict、独立权重、继续 optimizer update、
缺失/错误资源、manifest 不匹配、test/resume 与 native WorldBatch 消费；独立 installed probe
显式要求 RL extras。Framework counter/optimizer 不是完整 training/RNG/replay、native World
或 Agency continuation。`init_from` 现经同一 retained owner 只导入 policy weights，
保留新 optimizer/counters/replay，shape/dtype 冲突在 target mutation 前失败；best-EMA
保存同时生成必需 launch sidecar 并传播写失败，final re-export 使用相同 loader。
实际 caller 资格与 installed model-loader probe 分开记录。Gym scripted 参数化与
全 family adoption 仍开放；见[消费者清单](../../examples/policies/README.md#trusted-trained-sb3-resources)。

### 选定 scripted Air continuation

`python.rl.runtime.air_continuation.capture_air_policy_checkpoint` 经现有 roster
和双 release pin 解析 idle、独立的实际 member。Opaque process-local checkpoint
保留 Air phase/三个 controller、effective decision timestep、scheduler clock/cadence、
decision index、seed/reset index 和完整 detached held `PilotAction`。Custom/subclass/
已知共享 owner、未知状态、非有限 clock 或超出维护 takeoff4 projection 的 output 均失败。
通用 scheduler/binding 只保留 private lifecycle seam，不解释任意 model/action payload。

`restore_air_policy_checkpoint` 经原 Air factory 独立验证相同 descriptor/body，向 fresh
model 恢复 private state，并在完整 receiver 准备后发布新的 binding epoch。Held output
发布前经过目标当前 action validation/authorization gate，不重新 decision 或依当前
instrument 重投影。Checkpoint 不保留 callback、grant 或原 member reference。
目标独立提供当前 authorization clock/context，历史 scheduler time 不证明现在仍有效。
重入 reset/close、资源不匹配均在返回 child 前失败。Source retirement 不删除历史
不可变状态，也不复活旧 epoch。Factory 新增可选 `decision_period_s` 沿用原 scheduler
cadence，默认仍为零。普通 held poll 保留原 cache 语义；native hold validity/expiry
及 endpoint submission 仍由原 owner 检查，checkpoint 不续发 grant。

Authoring selection 现包含 Air private-state、scheduler continuation 和 native-branch
回归。Branch packet 经既有 logical-to-local handle remap 同时返回 observation 和 native
instrument。组合 future-parity fixture 使用已准入的 **built-in catalog** branch/checkpoint
profile。独立 selected-catalog 扩展现将实际 Content-issued retained immutable snapshot
交由 fresh process-local factory 准入；Air/Joint fixture 也在删除源文件后验证该 profile。
Legacy mutable database/F-16 catalog transfer、更广 raster profile、host input handoff 和
当前 organization grant 仍由独立 owner 处置；这里不是 whole-Agency continuation 或
trained/SB3 state adoption。

### 已接纳的 built-in Joint director

`ScriptedJointRuntimeConsumer(coordination_policy_authorizer=...)` 显式将既有
built-in director 接入普通 `PolicyRuntimeBinding`。Joint owner 接纳零 domain observation
field 和零维 numeric output projection，另检查精确 `ScriptedJointCoordinationIntent`：
selected producer/graph/group/mode/targets、scope、finite clock 与 context 匹配，再由
callback 校验 current endpoint rights。Descriptor/identity/typed output 不授予 command
authority；原 graph/transport/Agency gate 仍在 route 和 delivered-inbox consumption
逐次检查（包括 held output）。默认 unbound scripted profile 有意保留、行为原样。

选定 local continuation 保留 exact descriptor、immutable graph/producer state、scheduler/
held intent 及原 queue/inbox/RNG closure。Restore 重新接纳相同 built-in contract，独立
选择 current callback；held intent 在发布前使用显式 destination
`coordination_authorization_context` 的 current clock 校验，其 historical issue clock 不
重标。Private preparation 成功后才签发 fresh reset epoch，旧 member reference/source
callback 不恢复。Known shared model/binding/scheduler/roster alias、custom future state
和任意 admitted model 在 exact closure 失败；callback/preparation failure 关闭新 owner、
不返回 receiver。除 trusted callback 自身副作用外，source 原样；此默认 codec 不表示 external
resource、generic codec、concurrent isolation 或 active grant restoration。非 built-in
resource/state selection 另走下面显式 owner 路线。

### 显式 Joint resource 与 state-owner continuation

`python.tasking_contracts.joint.policy.bind_joint_coordination_resource` 复用原 verified checkpoint
resource 与 Policy binding，不建第二 loader。独立选定 Policy 须保留 Joint owner 的零 domain-field
observation 与 typed coordination-intent action contract；Policy id/version/checkpoint/opaque
metadata 可不同，implementation technique 不决定 compatibility/right。注册 factory 提供独立
pin 的 resource 和 current action callback；runtime 在暴露 roster 前核对 graph/producer/endpoint。

`JointCoordinationStateAdapter` 是显式 trusted model-owner selection，不由 common scheduler
猜测 serializer。Capture 返回 detached immutable future state；history 仅存 exact Policy 和
实际消费的 descriptor/body pins，不保留 adapter/factory/model/source callback。Restore 独立选
相同 Policy/state adapter 与 fresh registry/resource factory，匹配 exact pin，恢复 private model
并 recapture 验证。Held output 在 fresh scheduler epoch 前经 receiver current context 再授权；
state hook 与 authorization 后重查 endpoint/current-owner closure，失败关闭新 model、不返回
receiver。Hook 为 same-process trusted code，不是并发隔离、完整状态证明或外部副作用 rollback。

[Joint owner contract](../domains/joint/standards/command_link_and_reporting_baseline.zh.md#显式-joint-resource-与-model-state-receiver)
与[真实 resource/native 回归](../../tests/runtime/tasking/test_joint_resource_continuation.py)记录范围及
负例。没有显式 state owner 的模型仍失败；不引入 generic codec registry、remote acquisition、
publisher-rights decision 或 active-grant transfer。

### 选定 native / Air / Joint continuation

`python.rl.runtime.air_joint_continuation` 组合既有三个 concrete checkpoint owner，不把
Joint codec 扩展成任意 admitted member serializer。同一 native branch 的一架飞机由
release-pinned admitted Air Policy 控制，另一架由维护中 scripted Joint Air member
控制。两者各读 native observation/instrument、生成各自动作，再由 native owner 只步进
World 一次。既有 Joint director、scheduler、held output、transport RNG、pending queue、
delivered inbox、receipt、endpoint availability 与可选 organization history 保持原语义；
投递 coordination intent 不等于接受 navigation task 或任务完成。
Director 可显式采用上述 admitted built-in 或 resource/state-owner selection；restore 独立
选择 callback/current authorization context，适用时还须 resource factory/state adapter。

Process-local checkpoint 私有 clone 选定 native branch，保留不可变 Air/Joint history。
Restore 准备独立 native/controller/scheduler/transport owner，重新准入 exact Air descriptor/
body，独立选择 Joint graph 和当前目标 callback，完整准备后才返回 runtime。失败关闭
已准备 decision owner，不返回半成品 child。可选 Agency reconstruction 不含 active grant，
inbox consumption 重查当前 command right。旧 member reference 不经新 Air roster 解析。
每次向原生端提交动作（包括复用上次输出）时，端点回调只对两份动作副本表决。回调
改动候选会在提交前中止步进。保留回调参数或编辑返回的 Air 动作和僚机向量，均不会
改变下一拍复用的输出。执行失败后须关闭该组合。

本组合要求已重置或已恢复的各控制器与原生 World 使用相同回合种子，最近一次轮询
时刻一致且不晚于 World 时钟；各自决策周期可不同。步进和捕获前核对原生期望、
实际成员、调度状态、两套 Air 控制器私有状态、缓存输出、收件箱与传输消费进度；
端点表决后再次核对准备好的决策。两拍之间允许发送消息、更新链路可用性和签发
新权限，但链路时钟不得超前。单独投递取走到期或已过期的消息、重置或覆盖恢复链路
均会使当前边界失效。按值和生命周期核对，不记录每次调用；接收端重建本地游标。
模型状态适配器仅作观测，捕获期间防止重入，并在调用前后比对传输状态。发布前重新
导出接收端 Air 和 Joint 执行状态，含私有模型、传输随机数状态和排队消息。Agency
组织兼容性与接收端现行权限独立核验。

Selected caller 串行访问；这不是 concurrent lease 或任意 external callback rollback。
本组合不拥有 UI/input recording、accepted-navigation task state、trained weights/optimizer、
generic Joint admitted-Policy codec、legacy mutable/cross-process catalog transfer 或 whole-Agency state。
Strict retained catalog 沿 [native Content closure](../systems/content/unit_catalog_admission.md#publication-and-lifetime)，
不是 Policy-owned resource codec，也不在 restore 时 reopen locator。新组合
须选完整 actual owner closure。Authoring 选中的
`tests/runtime/tasking/test_air_joint_continuation.py` 在 reset/held/decided capture 点比较
future native/private controller state、held/decided output、transport/inbox，验证独立 child、
fresh grant 以及 prepublication failure/cleanup。Installed-wheel、browser、trained 与 full CI
资格仍独立于该 source/native selection。

### 已接受导航任务执行交接

独立的 `python.simulation.joint.air_tasking.AirAgencyTaskRuntime.handoff` 保留同一 native
provider/World 和未变 assignment 上已接受的完整有限导航任务群。复用既有 owner codec
准备独立 Air private controller、scheduler clock/cadence、held vector 和 accepted
command ordering/deadline；独立选择的兼容 Agency receiver 显式准入当前 continuation，
history 不恢复 grant。准备与 currentness 检查全部成功后才退役 source executor/report
epoch。不 reset native、不 branch/copy catalog、不重发命令，新 report 须有后续完成 step。

这不是 successor task acceptance、跨 World 一致 checkpoint restore 或 generic admitted-
Policy codec；native resource/queue/RNG 留在原 owner。精确失败/lifetime 边界与 source/
native 行为选择见 [task owner contract](../domains/joint/standards/command_link_and_reporting_baseline.zh.md#显式已接受任务执行交接)。

## 历史资格验证证据：有界消费者（2026-12-03）

显式生产接入入口为
`python.rl.runtime.air_policy.create_air_execution_policy_agent`：以
`model_id="air.execution.phase_scripted"` 经现有 `AIR_SCRIPTED_MODEL_REGISTRY`
选择 `maintained` 声明。完整路径为 maintained registration → owner 准入的
`gym_envs.observation_view@1.0` → execution owner 的 42 维 instruments 与 4 维
basic mission 字段接纳 → 固定 checkpoint metadata 与 SHA-256 → 现有 registry
factory → `PolicyRuntimeBinding` → `DecisionRuntimeAgent.reset/step/close` →
必须提供的 endpoint owner authorizer → Air `build_pilot_action(takeoff4)` →
`RuntimeFacade.set_pilot_actions_batch` / `step_batch`。这是显式可选择入口，现有默认
profile 与 Gym API 的选择行为保持兼容。结构性 ObservationViewSpec 仍不声称拥有完整
字段 catalogue；本 consumer 单独声明其有界 execution projection。

`examples/policies/air_execution_scripted.v1.json` 是维护中的 scripted controller
配置，不是训练权重或可执行代码。owner 代码固定整个 `PolicyCheckpoint` 身份及 SHA-256：
`8e7e8ca484f30ead39d7e6e8fc8c97675ad1fc1efa15386c30db4a52c8ebdee7`；
`.gitattributes` 保持原始 artifact 字节。缺失 metadata、变更 owner/digest 或篡改字节
均在构造模型前拒绝。调用方自行计算 digest 不能建立 provenance。可信代码发布是
provenance 根；此处不提供签名服务、任意反序列化安全或第三方可执行 Policy 接纳。
实时权限、mask 与 expiry 由可信 endpoint owner 的必需回调提供；category 与 checkpoint
均不能授予权限。

`tests/runtime/tasking/test_decision_runtime_cross_domain.py` 中的
`test_selectable_air_policy_native_parity_overhead_and_fail_closed` 使用 seed 23 的
两个 F-16 世界，执行 40 次 0.05 秒 native step；逐步精确比较全部 PilotAction 字段及全部
标量 observation/instrument state，并确认状态推进与 reset/close。负向覆盖缺失字段、
shape/unit、major version、World Truth 请求、未验证 metadata、digest 篡改、category
越权、关闭 mask、错误 authority、expiry 和越界动作。接纳拒绝时 loader 零调用；决策
拒绝时 projector 零调用且 native state 不变。

2026-12-03 在项目 virtualenv 与 `build-project-delivery-20261123` 上实测：

| 中位数指标 | ms |
| --- | ---: |
| 选择、接纳、digest、模型/binding/runtime 构造（25 次） | 0.2494 |
| Policy 决策、授权及 native action 投影 | 0.2408 |
| direct scripted 决策与相同 native action 投影 | 0.1380 |
| 单独 owner 授权回调 | 0.0013 |
| 实际双世界 native Air batch step | 0.1971 |
| 增量决策开销（中位数之差） | 0.1028 |

增量开销 / native batch step 比值为 **0.5216**（52.16%）。决策/step 排除 40 次中的
前 5 次，构造排除一次 warmup。两条决策路径均计入 action 投影及 instrument 读取，
不计 observation 读取/list 转换。native 参照是实际双世界 batch，不代表单世界延迟。
这些是本地描述性测量，不是可移植性能保证或 CI 阈值；以
`pytest -q -s ... -k selectable_air_policy` 重跑可获取 `RFC238_AIR_METRICS`。

第二领域证明 `test_naval_policy_consumer_executes_native_station_hold_with_external_authority`
把现有 `naval.station.screen_hold` N4 adapter 接入相同
`PolicyDescriptor` / `admit_policy` / `PolicyRuntimeBinding` / `DecisionRuntimeAgent`
接缝，在真实 maintained Naval scenario 上通过 `WorldBatchVecEnv` / RuntimeFacade 执行。
现有 Naval station-action owner 继续处理 geometry、command synchronization 与 transport。
四次 Policy step 的 native 标量状态与 direct zero-action 参考世界一致。
开放作者元数据 `community.station_keeper`、`human`、`commander` 无需扩展 kind；
endpoint 回调检查真实 Navy/Escort task 和外部 station authority/mask。撤回权限或请求
weapon release 均拒绝且无 native 副作用。这只证明有界 N4 consumer，不授予通用 Naval
combat 或 N5 武器权限。

### Legacy kind 移除门槛

v1 reader 只可在清单内消费者或序列化 v1 reader 仍依赖时暂时保留，且不得参与新的 Policy 选择或分派。退役必须同时满足：（1）清单内全部 caller 已具备明确的 owner-admitted Policy 路径；
（2）Air/Gym/facade 与第二领域的 action/state/lifecycle/report parity gate 通过；
（3）checkpoint provenance 与负向接纳/动作 gate 持续通过；（4）runtime owner 接受实测
开销；（5）report/config reader 有版本化迁移，且不存在仅支持 v1 的 producer/consumer。
先在保留并验证 v1 read adapter 的情况下把 legacy 字段改为 optional，再通过独立评审
移除所有封闭 kind 选择和带类型的 report 字段。保留先前 adapter/release；若 parity、延迟或 reader 回归，可恢复 v1
选择，不改变 Policy categories、owner grants 或 native action 语义。本节不改变 ADR 的
改变已批准的架构决策，也不代表 production release 已获批准。
