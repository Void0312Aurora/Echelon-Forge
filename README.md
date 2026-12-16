# Composition migration review evidence: frozen local K4 gate

**Review-only evidence, not a production branch, not a merge request.** This record answers [#565](https://github.com/Void0312Aurora/Echelon-Forge/pull/565#issuecomment-7771028179) and [#571](https://github.com/Void0312Aurora/Echelon-Forge/pull/571#issuecomment-7771017602). The frozen scope of [#558](https://github.com/Void0312Aurora/Echelon-Forge/issues/558) still controls; review comments accepted the implementation candidate for qualification, not formal K4 closure. Existing local acceptance was explicitly local only.

## Revision and evidence identities

- Integrated main `96a252556e6db67901a4f6d8064106a18ee96bef`; the prerequisite is the original exact `4c671f13779b5edd8e204ddbe5d0d292d70f3038`, five commits and 87 files. [Prerequisite inventory](prerequisite-inventory.json) records the whole delta and new focused source validation. This record does not approve those commits.
- Tested aggregate `b6337d7b89153a1572100169a8db563b11a3d7f5`, stack implementation `f41bf4dea243ddb3f056b33461f0afd939645aaa`, identical Git tree `1b426b319829c503b32418fd54eda46619099665`. Subsequent review-status documentation changes must be distinguished from this actual tested revision. [Hosted qualification](HOSTED-CI-RESULT.md) records the original full run and the Windows-only optimization/retest separately.
- [Verification metadata](verification.json) verifies 132 unique family rows, 260 unique exact question pointers, 56 unique retained comparison pointers, supplemental, 37 evidence file hashes and 33 JUnit document hashes against the original local evidence root. It records the original full archive identity; the archive is retained by the maintainer, not committed to the product. Overlapping JUnit case records are not a global unique test count.
- [Original exact gate matrix](final-gate-matrix-b6337d7.json) preserves frozen obligations, stage boundaries, question/retained dispositions and source anchors. [Final observed local reconciliation](final-local-K4-reconciliation-b6337d7.json) overlays the actual owner/gate dispositions, exact case outcomes and source/log identities, named test successor crosswalk, omitted cases and later obligations. [Row index](final-local-K4-row-disposition-b6337d7.tsv) is a readable entry point. The [source snapshot](current-source-evidence-snapshot-b6337d7.json) is an earlier state, not an additional final pass.
- [Independent final local decision](FINAL-LOCAL-K4-VERDICT.md) and [executed gates](EXECUTED-GATES.md) give the actual scope, native, source, build and install results. Earlier failed/blocked attempts remain recorded; their outcomes were not rewritten. Execution evidence is not independently re-run by this publication.

## Reopened findings and retirement

The [prior OPEN review](prior-reopened-scope-review.md) names the exact family findings. The [Runtime remediation handoff](runtime-review-remediation.md) and final reconciliation account for row 40 (188 + 34 retained diagnostic comparison cases), rows 46/47 (direct manifest-owner admission, not upward Authority dependency), and associated rows 34/38/43. Rows 36/105/110 retired live owner wording without changing historical/wire identities. Row 109's maintainer-selected actual common DeclarationKey/ContentPin mapping (no graph registry) and 48/48 exact before/after boundary comparison are in the [independent recheck](row109-independent-recheck.md) with [before](row109-before.json) and [after](row109-after.json) bytes. The final local record separately resolves the previously missing row 61 actual route/batch test and four retained reader paths; current test identities and successors are in the reconciliation, not aggregate counts alone.

[Retirement path inventory](retirement-inventory.json) compares actual tracked paths before and after: all 22 original Cordis package paths (including test, documentation and metadata files) are absent, plus old receipt/Authority tool and lock reader paths. The maintained native/Python conformance and production owners have distinct successors. Installed production wheel member/fingerprint proof is recorded in the independent local verdict and full archive, not inferred from a source rename.

## Qualification disposition — open, no implied exception

| Condition | Present disposition |
| --- | --- |
| Complete prerequisite review | Separate exact prerequisite review required; not approved or merged. |
| Frozen local evidence record | Supplied for reviewer examination; local-only verdict, not formal acceptance. |
| Hosted Linux/Windows | Six jobs passed in the original full run; Windows cancelled at the explicit 30-minute job timeout. [CI remediation and targeted Windows re-test](HOSTED-CI-RESULT.md) completed `success` on the CI-only follow-up. |
| 14 optional pilot cases | Exact IDs and skip reasons in final reconciliation. No same baseline/current maintained native module target, frozen row 102 does not infer runnable pilot evidence, not counted as pass. No new backend authorized or exception inferred. |
| nanobind lifetime diagnostic | Reduced forced repeated import reproduced bounded diagnostic; unchanged relevant sources, [Actual baseline/current binary comparison](SUPPLEMENTAL-QUALIFICATION.md) reproduces the same diagnostic. Neither globally repaired nor waived. |
| Local dependency provision/toolchain | Fresh external optional network provisioning failed; record-verified isolated local distributions supported actual consumer checks. Local pip/scikit-build versions exceed CI bounds; not a fresh hosted dependency/toolchain replay. |
| Extracted sdist | Archive/inventory/extracted source checks passed in local scope; full build/install from sdist is a later obligation. |
| K5–K7 | All frozen later/mixed endpoints remain open; no new authority, no K5 start, issue stays open. |

Evidence hashes and review status belong to this separate branch. Do not merge it into production. Reconcile the latest hosted results and explicit maintainer decisions on the actual PR before any formal acceptance.
