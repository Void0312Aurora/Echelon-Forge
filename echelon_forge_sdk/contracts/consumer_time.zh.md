# 选定 Dynamics/时间事实和固定步控制

English: [Selected Dynamics/time facts and fixed-step control](consumer_time.md).

[SDK 声明](consumer_time.py) 提供选定时间事实、精确固定步 grant 值及类型化读取/控制协议，
不依赖 Native bindings、游戏逻辑、UI 时钟或任何调度器。
[实际嵌入式所有者适配器](../../python/simulation/consumer_time.py) 仅实现下列精确中性房间契约版本：

| Family | Contract reference | Version | 支持访问 |
| --- | --- | --- | --- |
| `dynamics_time` | `ef.runtime.ordinary_room_temperature.time_facts` | 1 | 读取实际选定配置步长、World 已过仿真时间和发布位置 |
| `dynamics_time` | `ef.runtime.ordinary_room_temperature.time_facts` | 2 | 单独选定 v1 事实及可选实际已提交 World 步位置的读取 |
| `dynamics_time` | `ef.runtime.ordinary_room_temperature.fixed_step_control` | 1 | 受信任取得控制、一次实际预准入固定步、状态、执行前取消及释放 |

所有版本均需调用者串行化嵌入式本地访问。读取者独立于控制者，读取权不授予控制取得权。
受信任装配端选择实际 room-only
[`RoomTemperatureObservationOwner`](../../python/simulation/room_temperature_observation.py)，
控制还需要独立选定的实际 Native 所有者签发 episode（既有普通房间单 World 所有者），并明确
服务 ref/version。固定结果所有者是单独历史/完成视图，不属于推进时间读取。

## 时间事实，不是合成时钟

时间读取复用[实际最新发布](consumer_publication.zh.md)及其精确来源/Native 生命周期检查，
在既有调用者串行化条件下结合该 World 的实际 Native `world_time_step` 以及
窄接口 `selected_room_elapsed_simulation_time_seconds`。
后者独立核对当前精确 World/room 和预期发布，再读取选定 backend 的实际已过仿真时间。

| 字段 | 含义 |
| --- | --- |
| `configured_step_seconds` | 实际 Native World 已配置固定步长（秒），不是请求或推断的速率 |
| `publication_cursor` | 实际房间精确来源及发布索引，不是 World step 或 event cursor |
| `last_publication_interval_seconds` | 实际所有者上次发布间隔，有别于当前配置步长；初始索引无可用间隔（`None`） |
| `simulation_time_seconds` | 当前 World 时钟 reset 后实际已过仿真时间（秒）；零是实际有效所有者证据 |
| `world_step_index` | v1 始终不可用（`None`）；v2 为可选实际已提交 World 步位置，绝不推算 |

不能将发布数量乘以配置/实测步长来推导绝对仿真时间；发布索引不是 World 时钟、调度器提交计数
或通用事件位置。现有 Native snapshot-facts 公开接口拒绝这个可扩展房间 State Transfer 范围，
AgentObservation 在无 World clock info 时有零时间回退。没有使用它们合成时间或隐式宣称时钟可用。
维护中的 Flecs CPU backend 经 `SimulationKernel::elapsed_simulation_time_seconds`
在既有 composition、active-world 和已完成 pipeline 检查之后读取实际 `world_time_total`。
Kernel 使用既有 `ecs_reset_clock` 重置及实际 pipeline 推进，不设 SDK 累加器。
不可用、非法或非健康时钟、未支持 backend 拒绝读取，不会提供伪造零。已过时间是当前 World
事实，不是绝对墙钟或历史发布 timestamp。

通用 SDK 脱离形状可表示缺失时钟，但当前维护的实际生产者提供时钟或拒绝。v1 的 World step
索引仍为 `None`；需要额外所有者事实的消费者须经 `RoomTimeFactsService` 或受信任的
`create_room_time_facts_host(owner, contract_version="2")` 明确选定 time-facts v2。

v2 在相同调用者串行化边界及独立选定的精确当前 World/room/publication 上同时读取真实
`selected_room_committed_world_step_index`。健康 Native Kernel 在真实重置时认证零，
仅在完整成功步提交后加一；房间自身的发布索引可以不同。未经准入 raw Flecs 访问或独立状态 shard
恢复等导致 lineage 不可用时返回 `None` 而非零；继续推进不会自动恢复证据，真实 reset 才能建立
新位置。过期/外部/故障所有者及不支持的 backend 拒绝，不产生推算计数。Flecs const-world
lease 并非不可变能力，所以经 raw lease 的既有兼容读取即使没有观察到效应，也可能使此计数失效。

[所有者迁移设计](../../docs/architecture/work/issues/rfc636_authoritative_world_step_design.zh.md)
仍为 HELD：已核对的进程内 Native clone 可继承精确实际 owner lineage，但 legacy
branch/snapshot sequence 及 clock codec 仍独立，reference room profile
仍拒绝 Native State Transfer，v2 不能认证通用 State Transfer、其他 provider、
调度 barrier、event position 或生产采用门禁。不由此选定的 Embedded 路径宣称通用能力或兼容性。
v2 仍仅读取；既有 v1 控制契约只核对独立选定的 v1 预期。

## 实际控制 grant 及所有者仲裁

```python
from python.simulation.consumer_time import (
    RoomTimeFactsService,
    acquire_room_fixed_step_control,
)

# 受信任装配端独立选择实际 room_owner 和 Native episode。
reader = RoomTimeFactsService(
    room_owner,
    contract_ref="ef.runtime.ordinary_room_temperature.time_facts",
    contract_version="1",
)
try:
    before = reader.read()
    # 属于受信任所有者控制准入，不属于读取能力。
    control = acquire_room_fixed_step_control(
        room_owner, episode, expected=before,
        contract_ref="ef.runtime.ordinary_room_temperature.fixed_step_control",
        contract_version="1",
    )
    try:
        pending = control.read_status()
        result = control.execute()
        after = reader.read()
        released = control.release()
    finally:
        control.close()
finally:
    reader.close()
```

受信任控制准入在任何 reservation 之前，将精确预期时间契约、来源和时间事实与实际当前读取核对。
原生所有者
[`admit_selected_room_step`](../../src/runtime/facade/runtime_facade_command_api.cpp)
独立验证精确房间/episode 及前一发布，在 effect 之前签发实际请求，占用一个保留槽。
独立装配控制者之间的仲裁使用**同一 Native 槽**，不是额外 SDK mutex、时钟或调度器；
已有槽（含终态保留）时竞争者被拒。互不关联的实际 Native Facade 各有独立槽；
多个只读服务可以共存而不取得/占用槽。

脱离 `grant` 把已核对时间事实与实际准入来源、请求和前一发布绑定。控制方法不能由消费者提供
任意请求、来源、步数、步长或可执行 callback。grant 值不是权限，不能重建控制者。
仅已签发的直接本地 holder 可以使用其预绑定 Native reservation。受信任装配端负责整所有者
串行化及其他 Native 调用。

- `execute()` 重新检查精确时间事实，至多一次调用实际已准入 Native step。过期/失效 reservation
  返回实际终态或不存在，不执行；effect 前预期时间不匹配或读取失败，拒绝并尝试取消待执行
  reservation。Native 执行错误向外传播；效果可能不可确认，不能推测失败、成功、回滚或重试许可。
- `read_status()` 复用[既有选定 Native 状态](consumer_admitted_step.zh.md)，不执行。
  终态或不再保留的请求重复 execute/cancel 返回实际观察状态，不再次产生 effect。
- `cancel_before_execution()` 针对精确待执行 reservation，在 Native owner 产生真实
  not-executed 终态身份，不能撤销已发布结果。
- `release()` 若待执行则先取消、释放精确非 pending 的 Native 槽、撤销本地控制，
  并返回脱离的最后观察状态（不是持久收据）。无需此状态时 `close()` 幂等完成同一流程。
  外部已释放的记录绝不转向新的请求。释放失败尝试精确 Native 无 effect 清理、撤销本地访问并抛出异常，不假定 owner 清理成功。
  关闭时间读取不影响控制者；释放控制者不关闭底层实际 World。

错误契约/版本、非法/错误来源/过期预期时间事实、外部 epoch、占用槽、退役所有者、
关闭访问以及实际所有者失败均明确处理。取得 Native reservation 后若 holder 装配失败，
先尝试精确取消/释放再传播异常，不回退到非受控执行。仅读取、比较、投影、订阅、取消、
释放不会推进仿真。一次实际成功步得到实际新房间发布，结果由所有者裁定，SDK 不自行计算。

原有受信任 Native legacy step 路径不受新 SDK 全局锁拦截。若其在 reservation 待执行期间运行，
实际所有者使原请求进入未执行终态，legacy 操作不会继承其 correlation。reset/替换/外部释放
不会隐式换绑旧 grant。这是单次固定步所有者控制，不是跨 Window 持久时间租约，不宣称排斥
一切特权 Native 操作。受信任本地 Python 不是远程安全隔离。

## 仍待完成的所有者要求

原始 #636 WP2/WP3/W6/W7 门禁完整保留：权威通用 clock/step/barrier、多个 World/provider
时间及控制范围准入、持久 controller/lease/principal 权限与冲突/撤销/清退/重连、实际 Window
Coordinator、调度、pause/resume/stop/rate/cadence/输入接受及结果、多速率/自适应/数值或跨
World 调度、并发及部分/未知 effect、持久恢复、传输 wire/ABI 和远程授权。
此固定步切片不完成 W3 原始所有者发布、竞争输入/不同 cadence 验收，不提供游戏领域机制或
Native State Transfer 支持。

证据：
[`test_consumer_time_contract.py`](../../tests/architecture/runtime_contracts/test_consumer_time_contract.py)
（被动时间事实及精确 grant 链接），
[`test_consumer_selected_time.py`](../../tests/runtime/bindings/test_consumer_selected_time.py)
（实际 Native 读取及实际时钟重置/推进、精确房间/发布拒绝、竞争控制、独立读者/World、
成功发布、重复执行、取消/释放、过期/替换、
Native 失败及 effect 前故障注入）。源码测试不证明安装、跨平台、远程、并发或持久化验收。
