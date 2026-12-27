# 发布准备检查清单

语言：[English canonical](release_preparation.md)；本页为中文配套。

Document kind: `howto`
Lifecycle: `maintained`
Canonical: `docs/guides/engineering/release_preparation.md`
Owner: `engineering/release`

仅当 owner 决定按[发布与依赖政策](../../specifications/engineering/release_and_dependency_policy.zh.md)
发布快照或版本时使用本清单，普通 PR 不需要。演练不创建公开的 tag、release 或软件包。
任何一项失败或缺失，都不得发布。

## 1. 确定候选

- [ ] 确定类别（快照或预览）、要发布的文件（可以只发布源码）、支持的平台，以及用于比较的上一个 revision。
- [ ] 在 [CHANGELOG（英文）](../../../CHANGELOG.md) 写好说明：用户可见变更、破坏性变更及迁移方法、已知问题。
  手动运行 `codex-action` 的 `mode=release-prep` 可以生成草稿，需对照代码核对。
- [ ] 提交说明后，在干净的检出中记录 `git rev-parse HEAD HEAD^{tree}`。此后再修改就是新的候选，需要重新测试。
- [ ] 确认 `CMakeLists.txt` 与 `pyproject.toml` 声明的版本一致，或记录不一致的原因。

## 2. 测试该提交

- [ ] 以 `scope=all` 手动运行 [ci-smoke workflow](../../../.github/workflows/ci-smoke.yml)，
  确认运行使用的正是所记录的提交，且所有必需 job 均已完成；相关代码有改动时，再加上覆盖率或 CUDA 通道。其他提交的结果不算。
- [ ] 记录运行链接、平台与工具链，以及被跳过的测试。

## 3. 收集文件

- [ ] 从该次运行的 `verified-source-archive` artifact 取得源码包和 `source-archive-receipt.json`，
  或用 [staging 命令](testing_and_ci.md#source-distribution-inventory)生成。GitHub 自动生成的源码 ZIP
  和直接执行 `python -m build` 的产物都不是经过验证的源码包。
- [ ] 只有 CI 测试过的同一个文件才能作为 wheel 发布。用 SHA-256 与运行记录核对，不得用重新构建的文件代替。
- [ ] 列出每个文件的 SHA-256、平台及对应的测试运行。

## 4. 检查许可证

- [ ] 将源码包内容与 [THIRD_PARTY_NOTICES](../../../THIRD_PARTY_NOTICES.md) 及
  [第三方与资产门禁](../../specifications/engineering/release_and_dependency_policy.zh.md#第三方与资产门禁)对照。
- [ ] 发布任何二进制文件时，附上 [licenses/native/](../../../licenses/native/)。
- [ ] 来源或再分发条款不清楚的内容，必须移除或解决；文件有变化时重做第 2、3 步。

## 5. 决定

- [ ] 向 owner 提交候选提交、文件清单、测试运行、说明和未解决的问题。
- [ ] owner 批准后，为该提交打 tag，并通过 GitHub Releases 发布，附上校验和、限制和说明链接。
