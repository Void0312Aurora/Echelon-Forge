# 架构验证

本目录同时包含可执行契约测试和必要的仓库检查。静态约束使用 `static_check`；
向真实 checker 注入非法输入的负例仍是行为测试。人工审计单独报告，整个目录
不自动等于 smoke 选集。依赖扫描依据已接受的 owner 图观测源码边；扫描无
违规不能替代实际配置的目标、编译器/include 与 link 闭合证据。

目录以职责命名：`build_system`、`causal_runtime`、`composition`、`governance`
（生成资产与依赖规则）、`information_state`、`mechanisms`、`policy_execution`、
`runtime_contracts`、`runtime_facade`、`runtime_profiles`、`structural_boundaries`
和 `tasking_contracts`。`fixtures` 保存有真实消费者的输入。

遵循[语义命名规则](../../CONTRIBUTING.md#semantic-naming)：文件、测试、helper 和 fixture
名称表达不变量或行为，不附历史工作包、交付批次、实现阶段前缀。真实运行阶段、
协议版本和领域身份中的数字保留；追溯信息放在来源注释、历史文档和 Git 中。

按目录、文件或 node ID 选择检查。release CI 显式列出无 native 的静态路径，分别
生成静态与行为 JUnit。`pytest tests -m static_check` 不提供 native 隔离，因为
收集先导入模块再筛选。移动文件时同步 smoke 选集与现行链接，不新增第二注册表或
文案自证测试。
