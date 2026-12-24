# Runtime value contract

[Consumer 能力清单与精确选择](consumer_capabilities.zh.md) 记录完整目标范围与明确
held 的 owner 前置条件，不是活动 Host 能力通告。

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

### 公开身份投影（P3-B 已维护的分离 v1 合同）

P3-B 支持范围是仓库内的 **分离维护产物**，而非 release wire format 或活动身份发布器。
唯一版本化规范 JSON 投影支持八种 kind：
`runtime_identity_128`、`runtime_host_identity`、`runtime_incarnation_ref`、
`runtime_world_ref`、`runtime_entity_ref`、`runtime_episode_ref`、
`runtime_request_ref`、`runtime_result_ref`。Envelope 仅包含
`schema_version`、`kind`、`value`；嵌套值是闭合 v1 DTO 形状，而非原生对象内存。
每个 uint64 均以规范无符号十进制文本表示（包括被动零值），保留完整精度。
Canonical v2 JSON 形成紧凑 ASCII 字节，不带末尾换行。

Owner 及依赖边界如下：

- 独立的 `ef_runtime_contracts` DTO owner 与既有声明 schema 拥有 same-build
  值形状；[runtime_identity_projection.py](runtime_identity_projection.py) 与仓库内部
  [原生 identity_artifacts 适配器](../../src/runtime/contracts/README.zh.md#被动身份产物适配器p3-b)
  是分离投影的 Runtime contract owner。两者实现同一冻结的 v1 映射，
  字段列表 visitor 与 schema 一致性检查防止出现第二套格式或静默扩大原格式。
- Composition 的 canonical v2 JSON、`ContentPin`、原始字节 SHA-256 与对应的
  Kernel JSON/字节原语拥有共享机制，不裁定 Runtime 身份语义。
- 有界、仅依赖标准库的本地文件读取器
  [runtime_identity_artifact_files.py](runtime_identity_artifact_files.py)
  负责读取精确文件对，将字节和值核验委托给 projection owner；不发现可信 pin，亦不发布文件。
- 既有仓库维护 CLI
  [runtime_identity_artifacts.py](../../tools/maintenance/runtime_identity_artifacts.py)
  负责创作及复用既有暂存发布器的发布和再发布，并通过共享读取器进行独立核验。
  原生 `ef_runtime_identity_artifact_check` 负责独立原生创作、读取/检查及精确字节
  交接，不负责文件对发布。原生适配器与检查器仍不安装；该维护路径不建立已安装 SDK/API 合同。

原生 facade 的实际所有者按照
[P4](../../src/runtime/facade/README.zh.md#native-public-owner-identity-p4)
发布及检查受支持身份。该活动 owner 的值／有效性路径独立于分离产物路径，不使用此适配器。
读取、哈希或投影值均不赋予运行时 owner 准入，本合同不要求这些 owner 额外导出此类产物。

#### 本地产物交接

仓库维护工具
[`runtime_identity_artifacts.py`](../../tools/maintenance/runtime_identity_artifacts.py)
提供实际文件生产与独立检查入口。生产者明确选择结构化整数 JSON 与其预期原始
SHA-256，通过既有本地暂存发布工具输出 `identity.json` 和 `identity.sha256`。
检查者独立指定 kind 和预期摘要，分别核对两个文件，不将同一产物附带的摘要
当成独立可信预期。摘要文件为严格的小写 SHA-256 十六进制文本加 LF。
源文件在解码之前一次性读取并与独立 pin 比较，源摘要与产物摘要含义不同。
源输入是精确整数 token，而非十进制字符串或浮点值，创作方需保持 uint64 精度；
源文件字节不是第二种身份编码，也不构成运行时准入。

#### 独立 Python 被动产物消费者

维护的[只读消费者示例](../../examples/consumer/read_runtime_identity_artifact.py)
使用 owner 协商和共享有界文件读取器，不依赖维护工具或引擎模块。从仓库根目录运行，
使用独立选择的预期产物摘要：

```sh
python -S -B -m examples.consumer.read_runtime_identity_artifact \
  --artifact-dir identity-artifact --kind runtime_identity_128 \
  --schema-version ef.runtime-identity-projection.v1 \
  --digest-profile raw-file-sha256.v1 --sha256 "$ARTIFACT_SHA256" > verified.json
```

所有选择参数均必须提供，不能从产物文件对推断预期值或版本。示例在文件 I/O 之前检查
格式兼容性，仅将已验证的精确原始字节输出到 stdout，拒绝不支持、变更或缺失的数据。
应以字节捕获 stdout（Windows 下请勿使用文本转码重定向）。
owner 读取器返回分离的不可变快照；文件对不建立真实性或新鲜度。
这是调用者选定的本地常规文件读取器，不是任意路径服务；不保证符号链接约束，
也不保证并发 writer 或 crash-consistent 的文件系统快照。

架构测试仅使用迁移到独立目录的源文件（`python/__init__.py`、
`python/composition/*.py`、`python/consumer_sdk/` 及 `python/runtime_contracts/` 下的 package init、
capability catalog、projection 与文件对读取器），在仓库之外的隔离解释器中运行该外部示例。
实际维护生产器提供文件对，既有发布器独立核验并消费示例输出的精确字节。
此资格验证仅针对已有 P3-B profile 的源码式离线读取器，不代表已安装 wheel、
活动 Runtime API、归档回放或新的分发合同。另有精确源码归档与生产 wheel 安装探针
验证同一客户端的真实读取及标准库依赖闭包；不代表独立 Python SDK 分发。

#### 原生被动产物消费者

`ef_runtime_identity_artifact_check` 是独立、不安装的原生维护检查器。它用独立
选定的 kind 与摘要检查两个文件，通过静态 DTO 适配器读取并复现规范字节。
公共 DTO 目标仍无依赖，现有运行时调用者没有迁移到该格式；结果仅为被动产物
资格，不代表运行时有效性。`runtime_identity_artifacts` 与
`runtime_identity_artifact_handoff` 的 CTest 定向验证覆盖全宽数值、规范字节、
八种形状摘要、双向创作与显式选定精确字节再发布。

#### 原生创作与独立发布

原生维护工具 `ef_runtime_identity_artifact_check project-source <source> <kind> <source-sha256>`
读取独立 pin 选定的 bare JSON 整数值（非产物 envelope），用 Kernel 的无符号
整数读取与已有 DTO 字段列表投影规范字节到 stdout。原生维护入口限制 4096 bytes、
16 层深度，这些是原生维护入口限制，不改变产物 profile，也不承诺任意源文件拼写／
空白的双端入口接受行为完全一致。原生和 Python 均拒绝 UTF-8 BOM；捕获 stdout 原始
字节后（Windows 不应使用转码文本重定向），既有 Python 维护工具的
`produce --projected-payload <file>` 独立核对源 pin、kind 和规范投影，然后复用
现有本地暂存发布器发布该确切字节与分离摘要；不匹配时不覆盖已有产物。
源或候选投影不能与输出文件别名。该链路不是运行时 producer 迁移、ABI 批准或
活动对象有效性认定。

#### 显式选定的不可变分离产物交接

本地维护路径支持 `ef.runtime-identity-projection.v1` 与
`raw-file-sha256.v1`：摘要测量完整精确规范产物字节，而非 native memory、结构化
源 JSON 或解码后的值。八种身份形状共用该格式。独立选择包括 kind、产物 schema
version 与 `ContentPin`（摘要 profile 和 digest）；拒绝不支持的版本／profile、错误
kind／pin、非法／重复／未知字段、非法 uint64 文本及非规范字节。
不存在 profile fallback、额外字段保留或自动转换。原有两文件组合不变，读取者不从任一
文件派生其独立预期。
两种产物读取器上限均为 4096 bytes（八种合法 v1 形状均满足）。

对分离 Python 消费者，`runtime_identity_read_contract()` 以不可变
`RuntimeIdentityReadContract` 值描述本 owner 支持的 kind 集合、schema version、
digest profile 及字节上限。
消费者可在打开任何文件前通过 `negotiate_runtime_identity_read_contract(kind=...,
schema_version=..., digest_profile=...)` 预检其明确选择，复用既有 owner 校验拒绝
未知 kind 或格式。这是该维护读取器的兼容性发现，并非通用 capability registry。
协商成功不能建立可信 pin；消费者仍须独立选定该 pin，并经既有选定产物读取器核验
实际字节。协商不赋予活动权威。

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

Python 发布器独立检验所选文件对；若提交独立读取者（原生或 Python）输出，则逐字节比较后发布该
确切字节与分离摘要。输入路径不能与输出文件别名；不兼容选择、变更／缺失的文件对、
不匹配的外部字节或非规范产物均在替换目标文件对之前拒绝。
共享的 `read_identity_artifact_files` 返回选择、不可变字节和深度冻结的分离值
（亦可显式获取可变副本）。`publish_identity_artifact_bytes` 独立验证调用者提交的
选择与字节，再调用原有暂存发布器，不重开已验源路径、不把调用者构造的 holder 视作准入。
本地维护要求串行写入，延续暂存发布器的同步 I/O 失败 rollback 语义，不承诺 crash
consistency、并发或分布式发布。

#### 兼容性与支持范围

在该维护范围内，兼容既有 v1 规范字节、摘要拼写、文件对命名、默认读取和生产行为，
以及原生检查器／`project-source` 的旧位置参数调用方式。Python `produce`、`check`、
`republish` 均支持显式 schema/profile 参数，省略时采用原有 v1/raw profile。
冻结的 v1 编码不得原地重定义；闭合映射、版本或摘要 profile 的变更须另行明确兼容性裁决及 producer/reader 资格验证。
读取者显式选择版本或使用不变的 v1 默认值，绝不从待验文件推断版本，也不将其他版本静默
解释为 v1。

这是本地维护兼容性合同，不是跨 release wire/storage 或长期分发协议、raw-memory ABI、
已安装 SDK 合同、认证／授权或 provenance 保证。Content pin、不可变已验快照及重复核验
均不证明 generation freshness、lease、活动 host 发布或运行时权威。活动 owner 实际生产
分离产物或超出本维护路径的采用需要独立的明确 owner 与兼容裁决，不是既有 P4 活动合同
附加的前置条件。

### 拟议 Consumer 领域服务边界

[Consumer 领域服务边界](consumer_services.zh.md) 将 held 的 World、Agency、Resource、
Publication、Experiment 等领域职责与实际取得资格的狭窄 owner 接口区分。
这些声明不是可调用的广义 API 或 Host 权限。
