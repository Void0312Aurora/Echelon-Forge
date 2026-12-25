# 发布准备检查清单

语言：[English canonical](release_preparation.md)；本页为中文配套。

Document kind: `howto`
Lifecycle: `maintained`
Canonical: `docs/guides/engineering/release_preparation.md`
Owner: `engineering/release`

根据[发布与依赖政策](../../specifications/engineering/release_and_dependency_policy.zh.md)，
本清单用于 owner 主动选择的开发快照或预览 release candidate。它是候选发布准备任务，
不是普通 PR 门禁、定时发布 workflow 或必须发布的义务。Dry run 不得创建公开 tag、
release 或发布 package。

收集结果时，将针对具体候选的 packet 放在 checkout 之外。最终决策与证据记录到现有
Issue、review 或已批准的 release record，而不是提交临时日志或另建状态数据库。对每项检查
记录实际命令或 run、结果（通过、失败、未评估，或有理由的不适用）以及对应证据。
必需检查失败、不可获取或尚未评估时，必须暂缓发布，不能视为已通过或豁免。

## 1. 选择并标识候选

- [ ] 确定 release owner、拟发布类别、比较基线及 artifact set（允许仅提供源码；
  不暗示提供二进制包或 SDK）。声明目标平台、依赖和用途范围、具体兼容性义务及已知限制。
  区分实验性或同构建接口与明确支持的外部契约；开发快照不是稳定版本或长期支持版本。
- [ ] 依据现有 PR、Issue 和归属契约文档，为 canonical
  [CHANGELOG（英文）](../../../CHANGELOG.md) 汇集候选说明。仅 dry run 时，可在 packet 中保留
  草稿而不添加软件 release 条目，并明确是草稿而非经批准的发布说明。说明包括用户可见变更、
  兼容性破坏及受影响消费者、迁移或不支持的过渡方式、依赖政策变更、已知残留和排除项。
  可通过 `codex-action` 手动 dispatch 使用现有
  [release-prep prompt](../../../.github/codex/prompts/release-prep.md)，
  选择 `mode=release-prep` 并通过 `target_ref` 指定候选。按实际 checkout SHA（而非
  dispatch 的 ref/SHA）核对草稿；其结果仅为草稿，不构成验证结果或发布授权。
- [ ] 若拟发布，在 qualification 前将经审查说明记入 change log，并冻结该说明及其他
  必要源码变更。对于 dry run，将实际源码独立于草稿固定。在 tracked 内容干净的 checkout
  中记录精确 SHA 和 tree（`git rev-parse HEAD HEAD^{tree}`）、状态及预定比较基线。
  重新读取该 revision 的 `CMakeLists.txt` 和 `pyproject.toml`，确认版本一致，
  或将 release owner 批准的不一致例外记入说明。记录实际 Python distribution 名称和
  版本；版本字符串自身既不证明已发布，也不代表兼容性。后续源码、说明或打包变更不得沿用
  另一 revision 的资格证据。

## 2. 使用既有门禁验证精确候选

- [ ] 遵循维护中的[测试与 CI 指南](testing_and_ci.md)和
  [ci-smoke workflow](../../../.github/workflows/ci-smoke.yml)。在精确候选上完成适用的完整
  qualification，必要时在受 owner 控制的可信 ref 上使用已有 `scope=all` 手动 smoke
  dispatch。核对实际 run 的 commit/tree、聚合选择、所有必需 job 的完成结果和 receipt，
  不仅凭绿色 check 名称或当前分支 tip 判断。维护中的完整 scope 包括 source preflight、
  canonical source archive、Kernel 矩阵、Fast、Linux release/wheel 及 Windows native/wheel
  qualification。保留所有适用的既有 Coverage、CUDA 及专业验证义务，并记录实际范围和结果。
  局部手动 scope、仅文档检查、早期 revision 或实验不能替代完整 qualification。
- [ ] 记录实际操作系统及架构、解释器、编译器及工具链、相关依赖及解析后的环境、配置、
  run ID、命令、测试 receipt 及实际 skip/failure。操作系统或能力声明必须限定于已验证范围；
  optional dependency 声明或 smoke constraints 文件不是完整环境锁。

## 3. 使拟发布产物与验证证据绑定

- [ ] 取得现有 `verified-source-archive` CI artifact 中未改动的 backend 构建源码包及
  `source-archive-receipt.json`，或采用维护中的
  [source-distribution staging 命令](testing_and_ci.md#source-distribution-inventory)
  在局部本地 dry run 中生成两者。维护中的 producer 要求精确候选的 tracked Git 状态干净，
  在调用 backend 前将 Git blob 与未跟踪及忽略的工作区内容隔离（见 staging 指南）。
  直接在 checkout 中调用 backend 并不等同于此 producer。若物化或 inventory 失败，
  保留失败证据并修正原因后再重试；不得绕过或放宽检查。精确 inventory 与已裁定省略项检查必须通过，并绑定源码包
  SHA-256、源码 commit/tree 和保留的 receipt。GitHub 自动生成的源码 ZIP/TAR 或 checkout
  构建均不等同于已验证的 distribution。
- [ ] 检查维护中每条 production-wheel 路径使用同一源码包的 handoff 和实际全新解包，
  包括既有 standalone consumer、wheel archive integrity、checkout 外 clean install、
  installed common、runtime、lifecycle 和 authoring consumer，以及既有 verification artifact。
  遵循当前 workflow 和指南，不另造分发脚本或简化检查。源码 inventory 通过不代表安装或
  运行时 qualification 通过。
- [ ] 列出拟分发文件、精确文件名和类型、SHA-256、产生它的已验证 run、候选 commit/tree、
  适用的平台和 ABI，以及对应验证 receipt。对于二进制分发，应从完成资格验证的执行中保留
  每个实际通过验证的 wheel 或二进制包的**同一字节**，并在发布前比对验证 receipt 的哈希。
  现有 wheel verification-result artifact 是证据，不一定保留可下载的 wheel 文件。如果
  无法从完成验证的执行中取得这些字节，不得将重建或不同来源的二进制包冒充已验证产物；
  可以不分发二进制，或针对拟发布字节重新完成并保留适用的完整 qualification。
  仅源码分发不削弱既有候选完整门禁。

对于本地局部演示，指南中的 canonical sdist staging driver 从 tracked Git 内容干净的 checkout
生成源码包及 receipt，然后用 producer 的哈希验证另一次全新解包。使用 checkout 外的全新目录，
以及维护中的 smoke dependency 环境。该结果可作为候选的有界证据，但不构成分发授权。

## 4. 审查具体产物的许可证及 provenance

- [ ] 对实际 artifact 成员执行[第三方与资产门禁](../../specifications/engineering/release_and_dependency_policy.zh.md#第三方与资产门禁)，
  以既有 inventory、[许可证](../../../LICENSE) 和
  [第三方声明](../../../THIRD_PARTY_NOTICES.md) 为起点。核对 native 与 Python 依赖及再分发的
  源码、模型、数据、媒体、场景、留存记录和生成、下载或转换内容的 owner provenance 与
  再分发条款。记录适用署名、证据链接和审查结论。
- [ ] 将条款不兼容、权限或署名不清晰/缺失的条目记录为拟发布 artifact 的阻碍，或在既有
  打包边界通过批准且已记录的排除方式处理。对照维护中的 distribution controls 确认实际、
  精确省略项。对变更后的候选字节及 inventory 重新进行 qualification；不得增加通配省略、
  许可证豁免，或仅凭仓库许可证就宣称全部内容通过授权审查。

## 5. 决策、保留与（仅经授权后）发布

- [ ] 汇总候选类别及身份、比较基线、artifact list 和校验和、版本结果、**实际**资格证据、
  声明的支持范围、change-log 记录、许可证和 provenance 决策、已知残留及阻碍。
  记录 owner 对每个必需检查的明确处置。Dry run 的产物是 packet 和决策，而不是公开 release。
  任何必需结果缺失或失败时必须暂缓发布，即使只发布源码。
- [ ] 若 release owner 另行批准发布，确保各 release ref 指向已通过 qualification 的
  commit，再依据 packet 核验保留产物。使用 owner 控制的可信环境下的现有发布机制；
  不得将发布权限或 secrets 暴露给外部 PR。GitHub release metadata 标识类别、
  精确 commit 和产物、qualification/provenance 证据与限制，并链接该 revision 的
  change-log 说明。不要重写历史证据，不得推断稳定版、LTS 或其他支持承诺。
  创建 tag 或合并至 main 并不自动授权发布。

无论任何快照是否就绪，均保持原有主线研发、review 与 CI 流程。面向外部的实际候选准备时
更新 change-note 入口，而不是每个 PR 都更新；不新增始终运行的 release job，不削弱既有
必需验证。
