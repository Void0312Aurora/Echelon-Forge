# 共享选定操作所有者边界

English: [Shared selected-operation owner boundary](consumer_operation_integration.md).

选定[固定步长控制](consumer_time.zh.md)和[持久 step 准入](consumer_durable_steps.zh.md)
使用同一个实际 Native 请求序号、准入槽位、执行边界和保留的 owner 终态身份。
不会分别创建调度器或相互竞争的准入记录机制。独立选定时间读取不需要占用槽位。

效果边界为已有 Native **整个单 World 的推进操作**。选定普通房间源用来识别及
限定 owner 结果，不将执行隔离到此房间，也不证明 World 内没有其他实体或机制。
可信装配方授予固定步长控制或持久操作时，必须有权推进整个实际选定 World，而不只是
读取房间。验收使用中性普通房间 fixture。不宣称提供通用 World 控制、房间局部
模拟执行、任意消费者输入或新的状态变更途径。

持久 owner 先持有真实预留时，独立时间控制准入拒绝且无效果。若独立时间控制
先持有预留，持久准入在真实 Native 槽位已占用时拒绝，不提交准入记录，当前
持久 writer 保守进入故障状态。已有持有者不受影响。释放其精确未执行或已完成
终态身份不恢复、重试故障 writer；槽位空闲后，可信调用者可**独立选定新日志和
owner**，使用不重用的 Native 序号准入新请求。不重开或静默替换旧日志。

所有 Native 操作仍须由调用方串行化，可信 owner 必须在选择的路由内管理其操作。
SDK 不全局截获原始 Native step。共存验证和选定持久记录不宣称通用分布式所有权、
跨 owner 幂等、进程重新附加、广义调度或中断效果自动恢复。

测试：[反向竞争](../../tests/runtime/bindings/test_consumer_operation_owner_integration.py)
及[持久准入优先的采用验证](../../tests/runtime/bindings/installed_consumer_owner_probe.py)。
