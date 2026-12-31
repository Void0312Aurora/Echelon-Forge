# 海军任务域（Naval）

语言：[English](README.md) | 简体中文（`README.zh.md`）

海军与航母打击群（CSG）的现行状态及后续研发重点见 [多域成熟度与路线图](../status_and_roadmap.md)。

## 技术标准与参考

- [海军最小任务结构](standards/minimal_task_structure.zh.md)（[English](standards/minimal_task_structure.md)）
- [海军观测合同](standards/observation_contract.zh.md)（[English](standards/observation_contract.md)）
- [CSG 阶段与证据标准](standards/csg_stage_and_evidence.zh.md)（[English](standards/csg_stage_and_evidence.md)）
- [CSG-S3 迭代工作规划](standards/csg_s3_roadmap.zh.md)（[English](standards/csg_s3_roadmap.md)）
- [舰艇单位参考基准](reference/ship_unit_references.zh.md)（[English](reference/ship_unit_references.md)）
- [海上批处理初始化设计](design/batch_maritime_setup.md)

## 原生站位 Relation 初始化

既有舰船站位控制律消费“源舰船 → 参考实体”的有向关联，半径单位为米、方位为本地坐标度。
多个源可共用参考实体，互相引用的反馈环合法：运动 owner 读取前次完整物理发布；这些边既非
包含关系，也非构建依赖。严格初始化排除自引用。

`RuntimeFacade.read_station_relations(world_index, source_ids)` 返回含双方稳定 serial 与
World epoch 的不可变当前值索引。每次复用先查实际 command/intent；参考实体正常运动不改变
Relation，替换其身份或站位字段才改变。该合同是可观察值当前性，不是变更日志或 lease。

`naval.station_relation` 标签按**源实体回合序号的数值升序**列出成员，不依赖请求顺序、
目标集合或本地 ID 分配。边列表仍按本地源 ID 排序。因此按不同名称顺序恢复时，标签
不变，世代和写入保留权不随之迁移。所选源和存活目标均须持有回合分配范围内的序号；
重复序号必须指向同一端点。读取拒绝有歧义的选择，写入在修改两份命令投影之前先核对
拟提交的全部端点。见[原生用例](../../../src/tests/test_ship_motion_publication.cpp)与
[安装后延续测试](../../../tests/runtime/bindings/ship_motion_install_probe.py)。

可信原生初始化显式调用 `bind_station_relation_writer` 选择精确源集合，再以
`commit_station_relations` 一次提交全部行。重叠 reservation 和整条 command 旁路会报错，
互不相交的源 scope 可共存。已有排队 mission command 须先处置。所有目标、有限数值、当前
源和既有标量地址均在最终发布前验证；失败保留旧值与 reservation，成功消费 writer，并仅
使相交的派生索引失效。丢弃最后一份 writer 即释放，reset/restore/owner 销毁均退役权限。

在调用方串行化的同一次操作中，批量任务指令在派发前检查所有 World 的目标舰船。
任一目标已有站位写入权时，整批拒绝，不发布任何命令，也不消耗写入权。
这不是回滚：实际工作线程或执行阶段故障仍会隔离批次。
`run_window` 把本窗口接纳的飞行控制和任务命令一同交给后端。任一站位冲突都会在
写入飞行控制前拒绝本次注入，即使两类输入属于不同实体。被过滤或推迟的命令不参与预检。

[CSG transit controller](../../../python/scenario/runtime/csg_transit.py) 等待初始移动命令经
原生传输实际交付后每组初始化一次，保留延迟且不清空队列；
随后既有航向/航速命令跨转弯保留站位。未保留 scope 的既有整条排队命令路径继续支持；
初始化并非命令传输旁路，也不授予 Policy/Agency 读取、决策、开火或指挥权限。不新增通用
图执行器、空间地形分区或可移植 checkpoint 格式。

## 保留场景与回放工件

- `reviews/csg_order_of_battle_20260928/csg_order_of_battle_ford_20260928.md` 与 `csg_order_of_battle_fujian_20260928.md` — 由 `scenarios/naval/csg/*.json` 及 CSG 编成测试引用。
- `work/active/carrier_strike_group_engagement/artifacts/csg_s0_ford_mirror_v1.replay.json` 与 `csg_s0_ford_vs_fujian_named_v1.replay.json` — 由 `tests/smoke/ci_contract_suite.json` 校验。
