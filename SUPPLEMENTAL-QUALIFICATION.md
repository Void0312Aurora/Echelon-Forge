# Additional qualification evidence (review round 1)

The maintainer requested additional evidence before deciding the two outstanding limitations; neither is waived. No new native module, lifetime redesign, merge or formal K4 closure is requested. The original [frozen local record](README.md) remains pinned to its tested implementation. This supplement compares exact prerequisite `4c671f13779b5edd8e204ddbe5d0d292d70f3038` and documentation-only revised top `3314431adfdba91d42eeedea30d5e30042575e2c` using **distinct actual native binaries**, not a reused candidate artifact for the baseline.

## Actual equivalent baseline build

Fresh Release build from exact prerequisite with GCC 14.2.0, `-O3 -DNDEBUG`, `EF_BUILD_DIAGNOSTICS_BINDINGS=ON`, `EF_PRODUCTION_FACADE_ONLY=OFF`, matched config and exact five dependency pins, applied maintained source patches. **225/225** actions, exit 0, real `ef_py` and `ef_py_diagnostics` linked. Record their hashes and config in [supplemental JSON](supplemental-qualification.json). The revised top uses its previously verified implementation native binaries; since the only source delta is two docs, no binding artifact is relabeled as freshly built at that head.

## Actual optional module and adjacent contract comparison

The same 14 exact nodes were executed as selected on both revisions; all 14 in each run were skipped for absent `ef_runtime_candidate_py`, zero credited passes. Every node identity, skip outcome and skip reason matches. Both actual configured Ninja target graphs lack this module; the original installed candidate wheel archive lacks this extension. The owner/test files are unchanged; frozen row 102 explicitly does not establish a runnable native pilot from the import alone. Do not invent a native backend or remove coverage. The matter remains pending maintainer disposition.

Adjacent complete selected five files: prerequisite **114 passed, 14 skipped**; revised current **117 passed, 14 skipped**. All 127 common test identities have identical outcomes. One superseded canonical comparison is replaced by two fixed-vector cases and a session/snapshot digest fixture; an additional duplicate-fork case passes. Exact identities, replacement and XML hashes are in the JSON; no additive pass count.

## Controlled nanobind lifetime comparison

| Actual isolated process | Prerequisite | Current |
| --- | --- | --- |
| Normal repeated `importlib.import_module` | Same module, same exported type; no warning | Same module, same exported type; no warning |
| Retain old reference, explicitly remove `ef_py` from `sys.modules`, then reimport | Different module, same exported type; 244 instances / 256 types / 5,673 functions | Different module, same exported type; 244 instances / 256 types / 5,673 functions |

All four processes exit 0, but the forced reimport warning is real and is not a pass of lifetime cleanup. The actual baseline comparison closes the earlier evidence gap for this bounded trigger: matching source and warning counts, no observed changed behavior in this reproduction. It is **not** proof of general leak-free behavior or a fix. The test owner and maintainer must decide the outstanding limitation; no new warning suppression or test change was made. Preserve the precise trigger and compare actual output, not pass counts.

## Hosted qualification

[Full ci-smoke run 49801133832](https://github.com/Void0312Aurora/Echelon-Forge/actions/runs/49801133832) was explicitly dispatched to the revised top commit. Check the exact run conclusion and subsequent record; a running or skipped job does not pass. No formal acceptance is inferred from this supplement.
