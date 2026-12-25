# Runtime Composition 适配器

语言：英文规范页为 [README.md](README.md)，本页为中文配套。

## 所有权

本目录负责 Runtime 领域准入和 lowering，不再实现另一套通用 composition 引擎。
`ef_runtime_composition_adapter` 消费独立的 [native kernel](../../../native/kernel/README.md)
与只读 `ef_runtime_composition_contracts`，保持 engine、facade、Flecs、nanobind、Python
和 Node 之外的边界。

- `runtime_factory.h` 持有 Runtime factory 的 provider/plugin/version、scope、规范配置和
  完整原生 service 声明。`RuntimeFactory` 将领域身份降低为 kernel 声明；真正的
  `FactoryCatalog` 持有注册、不可变快照和 factory，不另设 Runtime 注册表。
- `composition_validation.cpp` 在只读 `contracts/composition/composition_validation.h`
  的 value validator 上增加 catalog identity 和原生 service-type 一致性。合同 owner 保留
  Runtime scope/service、backend/policy 准入、独立身份重算及稳定顺序声明；真实 kernel
  declaration 和 explicit binding 负责 ID 唯一性、引用匹配及 required slot，已选依赖边
  交给 kernel graph。结构计划本身不授予执行权。
- `lifecycle_adapter.h` 暴露 `RuntimeComposition` 与 `realize_runtime_composition`，把
  已准入 DTO 降低为 prepared kernel plan。真正的 `CompositionSession` 负责 provider
  instance、effect commit/rollback、scope generation、replacement 和 teardown。

只读 manifest ingestion、value validation、规范配置、requested/resolved identity、projection 和 evidence
位于 `runtime/contracts/composition`。authority 只消费该 contract target，不依赖生命周期
适配器。原混合 `ef_composition` archive 及本地 catalog/context/handle/result/lifecycle
实现退役；内部调用方直接使用 kernel 类型，不保留转发壳。
相同 ASCII/lowercase-hex value predicate 共用仅标准库依赖的 `contracts/byte_text.h`；
composition 的 plugin set 字段与 UTF-8 排序共用 `composition/value_primitives.h`。
identifier/version grammar、authority-v2 规范数字和 projection 的累积配置策略仍各有领域 owner。
Graph/topology、reference parameter 与 evidence owner 通过
`echelon_forge/kernel/hash.h` 直接散列各自定义的精确字节；原 projection hash 转发函数
已退役，不保留内部便捷别名。

## 领域策略与生命周期

Runtime 保留 application/backend/batch/world/episode 五层 scope、v1 ASCII/NFC 准入、
有符号 int64/无浮点配置、requested/resolved 规范字节、service 词汇和执行策略。解码后同名的
重复 object key 在 DTO 解析前报错；结构 reader 不解释 Runtime identifier、backend authority
或规范 profile。

替换时保持 component/system contribution、registration order、scope/reconfiguration/
evidence policy、全部 service binding 和原生 service type 稳定。backend 选择只在
application/backend scope 改变；未受影响 provider 和 contribution plugin identity 保持
不可变。同计划及替换计划的 rebuild 都先于 kernel replacement 检查当前与候选快照的
barrier allowlist、provider restart policy。两个快照内每个受影响 provider 都须允许
`rebuild_scope_generation`；候选计划不得放宽当前 provider 的 `process_restart` 要求。
未受影响祖先的 restart policy 不阻止后缀 rebuild。适配器只保存不可变领域快照及
service-type 策略证据，不持有生命周期 record。

kernel 是 generation 的唯一 owner。candidate callback 看到旧 Runtime identity；kernel
发布后、retired effect callback 执行期间看到新 identity 和 generation。适配器依据 kernel
已发布 scope generation 选择预备领域快照，不自行推进 generation。操作保留共享 owner
lifetime，串行化领域 query、rebuild 和 stop，包括重入 callback。

## 原生生产集成

`runtime/providers` 通过 `RuntimeFactory`、kernel `ProviderInstance` 和 `LifecycleEffect`
绑定真实 engine/model。静态 `ef_core`/`ef_facade` 与单独编译的共享 `ef_facade_backend`
都链接适配器；factory lookup 不进入逐 tick 热路径。Flecs 发布、owner guard 与 executable
graph admission 留在各自领域 owner。

consumer 使用 kernel `BorrowedService<T>`，不是 owning lease。保留 borrow，而不是跨
replacement/stop 保留 `try_get()` 的原始指针；结构 scope 通过 `scope_key()` 查询。
`type_info` 语义相等只保证同进程检查，不代表跨构建 plugin ABI 或 module pin。owner 在
既有准入 barrier 先使用户静止，再改变生命周期；控制操作串行化不等于活跃 service 并发使用
受到保护。私有生产 rebuild gate 继续限制 mid-step、raw-world 暴露和已变更 truth；常规
world replacement 仍销毁并重建 owner。

factory 构造阶段暂存外部状态，全部 provider 建好后才 commit。effect 的 rollback/dispose
幂等且 `noexcept`；新旧发布重叠要求 token-owned handover。kernel 保留首个 context failure，
并对已转移 effect 做补偿，即使 factory 忽略错误也失败。新增包装层不改变不可逆发布的准入条件。

## 验证边界

聚焦生命周期测试覆盖真实 kernel transaction、领域准入、完整 offer/metadata mutation、首错
保持、rollback 顺序、替换身份发布时间、stale borrow、callback 重入、移动 wrapper lifetime
及并发控制串行化；完整 engine/provider/facade/authority、fault 和安装消费者仍另行验证。

authority boundary 检查实际只读 source/link closure。测试专用 provider access 使用静态测试
路径上的 target-private definition，不再通过 source property 污染共享 backend。评审实际
compile/link 命令、新生产 wheel 和 sdist-derived 安装消费者及完整回归。聚焦 executable
通过不等同整个迁移或后续 host-language/producer/retirement 阶段验收。


### 运行时 scope 代次期望

实际 `RuntimeComposition` owner 通过 `capture_scope(scope)` 从 kernel
已发布代次发放非持有的 `ScopeExpectation`。`validate_scope` 查询当前有效性；
携带期望的 `rebuild_scope` 重载在同一 owner 操作锁内完成校验与事务，
在构造前拒绝其他 owner 或已被替换的代次。失败/回滚不使当前期望失效，
祖先重建使后代期望失效，未受影响的 scope 与 owner wrapper 移动不改变
期望有效性，stop 使全部期望失效。此期望不是持久标识或访问租约；
仅在 owner 稳定操作边界签发或验证期望；重建回调内不能签发，
且验证返回 lifecycle_operation_in_progress（非 shutdown），stop 回调
仍报告 shutdown。既有 identity/generation 查询保持其回调期语义。
原有同步重建入口保持原有 barrier/restart policy。
