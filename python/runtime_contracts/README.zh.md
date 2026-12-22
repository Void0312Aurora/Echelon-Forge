# Runtime value contract

[`authority.py`](authority.py) 拥有 Authority 语义准入；
五个既有 kind/domain/media/writer/required-field 声明位于
[`authority_specifications.py`](authority_specifications.py)。
[`authority_identity.py`](authority_identity.py) 保留 Authority 命名编码域，
共享字节机制交给 [`composition/identity.py`](../composition/identity.py)。
声明生成两份 checked-in Authority schema 与原生 selector/required-field 元数据。
第五个 execution-plan selector 修复原有遗漏，不增加 kind 或 trust 准入。
原生语义 join 仍独立校验。

[`run_receipt.py`](run_receipt.py) 和
[`run_receipt_specifications.py`](run_receipt_specifications.py) 拥有 Runtime receipt
语义与字段声明，code-point/finite-Python receipt-file 编码与 v2 payload hash 继续分离。
Experiment 的 [resolved input lock](../experiment/resolved_input_lock.py) 拥有 InputLock
文档与现有 binding reader 职责。

[`authority_qualification.py`](../../tests/support/authority_qualification.py) 与
[`run_receipt_qualification.py`](../../tests/support/run_receipt_qualification.py) 位于仓库测试支撑域，仅用于显式 qualification，
不安装到生产 wheel，也不作为生产准入。独立原生 Authority 生产测试不调用 qualification 适配；
测试 helper 或 producer 声称的身份均不扩大权威边界。

从仓库根目录按依赖顺序刷新或检查产物图：

```sh
python -S -B -m tools.maintenance.runtime_composition_artifacts generate
python -S -B -m tools.maintenance.runtime_composition_artifacts check
```

Schema 与原生元数据受版本控制；原生构建／运行时不调用 Python 或 Node 生成。
CLI 执行仓库 I/O，纯 owner 不导入 CLI。另见
[composition owner](../simulation/composition/) 和[维护说明](../../tools/maintenance/README.zh.md)。

### 公开身份投影（待审阅的 v1 提案）

[身份投影](runtime_identity_projection.py) 实现八种公开身份 DTO 的单一版本化
JSON 及分离摘要提案，输入为结构化整数值而非原生对象内存。
闭合字段和无符号十进制文本保留 uint64 精度；Composition 负责 canonical v2
JSON 和原始字节 SHA-256。读取者显式提供预期 kind 和独立选定摘要。

产物版本、owner 及发布范围仍需批准。本实现不代表已有运行时 producer 迁移、已有调用者迁移、
跨版本 ABI、活动引用有效性或运行时准入。

#### 本地产物交接

仓库维护工具
[`runtime_identity_artifacts.py`](../../tools/maintenance/runtime_identity_artifacts.py)
提供实际文件生产与独立检查入口。生产者明确选择结构化整数 JSON 与其预期原始
SHA-256，通过既有本地暂存发布工具输出 `identity.json` 和 `identity.sha256`。
检查者独立指定 kind 和预期摘要，分别核对两个文件，不将同一产物附带的摘要
当成独立可信预期。源文件原始字节摘要与产物摘要含义不同。

该接口仍为待批准的规范投影产物提案，不建立运行时准入、有效性或跨版本 ABI。

#### 原生被动产物消费者

`ef_runtime_identity_artifact_check` 是独立、不安装的原生维护检查器。它用独立
选定的 kind 与摘要检查两个文件，通过静态 DTO 适配器读取并复现规范字节。
公共 DTO 目标仍无依赖，现有运行时调用者没有迁移到该格式；结果仅为被动产物
资格，不代表运行时有效性。


#### 原生创作与独立发布

原生维护工具 `ef_runtime_identity_artifact_check project-source <source> <kind> <source-sha256>`
读取独立 pin 选定的 bare JSON 整数值（非产物 envelope），用 Kernel 的无符号
整数读取与已有 DTO 字段列表投影规范字节到 stdout。原生维护入口限制 4096 bytes、
16 层深度，拒绝 UTF-8 BOM，与 Python 源文件入口保持一致，不改变产物 profile。捕获 stdout 的原始字节后，既有 Python 维护工具的
`produce --projected-payload <file>` 独立核对源 pin、kind 和规范投影，然后复用
现有本地暂存发布器发布该确切字节与分离摘要；不匹配时不覆盖已有产物。
源或候选投影不能与输出文件别名。该链路不是运行时 producer 迁移、ABI 批准或
活动对象有效性认定。

#### 显式选定的不可变分离产物交接

本地维护路径支持 `ef.runtime-identity-projection.v1` 与
`raw-file-sha256.v1`：摘要测量完整精确规范产物字节，而非 native memory、结构化
源 JSON 或解码后的值。八种身份形状共用该格式。独立选择包括 kind、产物 schema
version 与 `ContentPin`（摘要 profile 和 digest）；拒绝不支持的版本／profile、错误
kind／pin 和非规范字节。原有两文件组合不变，读取者不从任一文件派生其独立预期。
两种产物读取器上限均为 4096 bytes（八种合法 v1 形状均满足）。

原生实际读取者可将已验原始字节交给既有暂存维护发布器，无需重新创作源数据或序列化值：

```sh
ef_runtime_identity_artifact_check read-pair identity-artifact runtime_identity_128 \
  ef.runtime-identity-projection.v1 raw-file-sha256.v1 "$ARTIFACT_SHA256" > verified.json

python -m tools.maintenance.runtime_identity_artifacts republish \
  --artifact-dir identity-artifact --kind runtime_identity_128 \
  --schema-version ef.runtime-identity-projection.v1 \
  --digest-profile raw-file-sha256.v1 --sha256 "$ARTIFACT_SHA256" \
  --verified-payload verified.json --out copied-artifact
```

Python 发布器独立检验所选文件对，逐字节比较原生输出，随后发布确切字节与分离摘要。
`produce` 和 `check` 同样支持 `--schema-version` 与 `--digest-profile`，省略时采用原有
v1/raw profile。`read_identity_artifact_files` 返回选择、不可变字节和深度冻结的分离值
（亦可显式获取可变副本）。`publish_identity_artifact_bytes` 独立验证调用者提交的
选择与字节，再调用原有暂存发布器，不重开已验源路径、不把调用者构造的 holder 视作准入。
本地维护仍要求串行写入；本路径不批准公开持久化／ABI 迁移、host 活动身份发布、
freshness 或运行时权威。
