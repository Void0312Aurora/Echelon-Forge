# 选定 prebound prefab authoring 检视

[English](consumer_prebound_authoring.md)

这一 WP3/WP5 Consumer SDK slice 扩展[既有 inline authoring 检视](consumer_authoring_resources.zh.md)，
不改变原 contract。仅对既有编译器的**顶层 prefab import 输入集合**取得资格，
不代表通用 scenario 依赖、资源获取或 live World materialization。

| Family / ref / version | Mode | 实际 EF owner |
| --- | --- | --- |
| `WORLD_AUTHORING` / `ef.scenario.prebound_prefab_compiled_inspection` / `1` | `EMBEDDED` | [ScenarioCompiler](../scenario/compiler/service.py) 处理精确 prebound prefab 源字节 |

可移植 [contract](../../echelon_forge_sdk/contracts/consumer_authoring.py) 不依赖引擎/provider。
`PreboundPrefabScenarioSelection` 提供独立选定的 raw source pin/size 及非空、唯一
的 `PrefabSourceSelection` tuple；每项含原样 import reference 及独立 raw-byte
pin/size。这些值不是路径、资源 registry 记录、权利 grant、author identity 或
publisher proof。

## 实际编译器 owner 边界

既有 `ScenarioCompiler.compile_path`、`compile_data` 通过文件路径解析顶层
`imports[].file`，检查 prefab 并按 authored occurrence 顺序合并现有
`zones` / `entities` 字段。其 `ScenarioDependency` 记录 mtime 与 group
文件存在性，不绑定独立期望的源字节。上述 legacy 行为及 cache 保持不变。

新的 `compile_prebound_sources` ingress 仅将该**输入来源**替换为可信的
独立 pinned immutable bytes 映射，不增加第二套 merger 或 compiler。实际 owner：

1. 复用 [prebound decoding](../scenario/compiler/prebound.py)，先将每个 raw-file
   SHA-256 pin/size 与实际解码字节比较，拒绝非法 UTF-8/JSON、重复键、非有限值
   和非法 scalar text。inline inspection 也复用同一解码边界。
2. 进行既有 owner shape 检查及正数 import occurrence 上限检查。
   仅支持非空顶层 `imports` list，每项严格为 `{"file":"literal/label.json"}`。
   selected label 必须为原样 UTF-8 相对标识，无空段、dot、dot-dot、反斜线、
   冒号、NUL 或前后空白。标识不映射为路径，不规范化、不允许 alias。
   缺失或未使用的 selected reference 拒绝；group（含空字段）和 prefab 内的
   nested imports/groups 拒绝。其他 prefab 内容继续由既有编译器解释
   （仅处理已有 merge 字段），不是新的通用 schema 或 asset loader。
3. 复用现有 [prefab merger](../scenario/compiler/merge.py) 的 declaration index
   / `register_bound` reference binding。每个实际 authored occurrence 的
   owner source declaration 具有已校验的 content pin，引用必须绑定独立的精确
   pin。重复 occurrence 保持数量和顺序。不执行文件存在/读取、mtime、
   搜索、group expansion、callback loader 或 path cache。
4. 与 legacy 使用同一 owner product 编译路径，包括已有 projection ingestion、
   shape/metadata/template 编译和 semantic digest。返回
   `PreboundScenarioCompilation`，实际产物、已校验 source pin/size 及 bound references 分离；
   选定产物无文件系统观察。此 wrapped result 区别于 legacy mtime dependency
   列表，不能证明完整 source、asset、build 或 runtime 依赖闭包。

已有 semantic JSON digest 标识实际 merged semantic product，不是 source 或各
prefab 的独立 pin、graph manifest、runtime layout closure 或 live WorldRef。

## Consumer adapter

可信本地串行 assembly 通过现有 [embedded Host](consumer_host.zh.md) 为精确
`PREBOUND_PREFAB_SCENARIO_INSPECTION` selector 构造新的
`PreboundPrefabScenarioInspectionService` adapter，具体 assembly 示例见
[英文文档](consumer_prebound_authoring.md)。独立选定的参考集合须与显式供应的
不可变字节映射严格匹配，构造时复制映射。总输入字节预算约束独立期望及实际
source/prefab size；分别限制返回产物字节和 occurrence 数、prefab 数。
这些不是不可信输入隔离、编译器 CPU/memory 约束或全局 quota。

每次 read 都交由实际 owner 校验源和编译。分离
`PreboundPrefabScenarioInspection` 返回原独立 source/prefab selections、
实际 owner 绑定的 occurrence 顺序及 pin、owner name/count/warnings、
semantic digest 和不可变产物字节，不返回 native object、World authority、
operation admission 或 materialization receipt。adapter 对分离字节校验 owner
semantic digest，并检查实际 occurrence 与选择的 pin/reference 集合。
失败拒绝且无 fallback（意外 owner fault 保留可见）。关闭仅释放当前本地选择；
owner access 由调用方外部串行化，已返回字节保持不可变。

## Qualification 与保留范围

[test_prebound_prefab_consumer_authoring.py](../../tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py)
使用实际中性空地和花园 prefab 字节，与另行写入文件的真实 legacy owner
`compile_path` 产物比较，验证 cache 和 mtime dependency occurrence 行为，
再禁止路径/group 调用以验证实际 prebound 编译、独立 pinned occurrence
顺序及数量和精确消费者读取。覆盖错误 source/prefab pin/size、缺失或未使用
选择、未绑定/alias reference、非法文档、不支持的 nested dependencies、
显式输入/输出/occurrence 预算、不可变分离结果、失败 preflight 隔离、
同 family 精确 contract 路由和关闭。
[可移植 selection test](../../tests/architecture/runtime_contracts/test_consumer_prebound_authoring.py)
验证 passive value 边界。

本 slice **未关闭** W4/U3-W 或 U3-A，也不证明超出选定顶层 prefab 输入集合
的通用依赖闭包。真实独立资源 discovery、resolve/acquire、递归/group imports、
asset/overlay/build closure、准入 World/config materialization、World/entity/
environment/GIS 查询、generation/planning、Dynamics/time control、授权/权利、
publishing、storage/cache/distribution 及原有 WP3/WP5 验收要求均继续留在 #636
目标内。编译产物或 raw-byte pin 本身不会授予权限。
