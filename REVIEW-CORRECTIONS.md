# K7 review corrections and evidence supplement

## Exact source and scope

- Native PR #598: `6037c347addaf0adeb10fc20c4fcbe05aa76587d`, tree `88c2228bbc98a4414de1529d09ed0b2628ee56ec`.
- Dependent documentation PR #599: `6ee537740a3c8337a182a23bae66d3e1d35f3c15`, tree `4523cf66366eb6392fbd395dd68f7465a841acfa`.
- Both reviewed heads remain ancestors. The documentation branch includes the native correction by an ordinary merge; no history is rewritten.
- Product source is unchanged from the qualified d151 + admission patch. This supplement freshly compiles changed test translation units on Windows/MSVC and Linux/GCC over individually hashed, retained product libraries. It is not a new whole-product build or resulting-main qualification.
- Original Windows/Linux receipts, failures/skips, raw overlays and the original frozen packet remain unchanged. No approval, readiness, integration or K7/RFC acceptance is asserted.

## Review findings addressed

1. **#598 P2:** Literal expected code/detail now independently pin nested envelope shape/type/digest and late owner-binding/canonical/digest failures for default and mechanism-reference plans. Both validator and extraction result must equal those expectations. Facade and WorldBatchRuntime pin exact invalid_argument messages, including zero and one world. This is regression hardening, not a claim that review found a present product diagnostic mismatch.
2. **#599 P3:** EN/ZH status links both candidate Linux supplements and distinguishes full-host 85/88 named requirements, combined Linux 88/88, the separate seven-owner 88 functions, and the unchanged Windows compiler skip. The K4 extracted-wheel/K5-K7 wording is explicitly historical; accepted K5/K6 and current K7 gates remain separate.
3. **#558 workload hold:** Native probe v3 preserves the old two-world action/window witness separately and adds actual 32-world measurement-semantic observations. Old v2 results are not relabelled.
4. **#558 reviewability:** The accompanying standalone text snapshot retains each original field, 345 additional accepted-K6 fields, named requirements, owner functions, historical dispositions, supplementary pins and actual pass/skip/failure/recovery records, with source/build/report/command hashes. It is a lossless recursive normalization, not aggregate acceptance.

## Actual focused verification

| Host / selection | Cases passed | Assertions passed | Failures / skips |
| --- | ---: | ---: | --- |
| Windows production Authority | 7 | 166 | 0 / 0 |
| Windows retained Authority qualification | 25 | 713 | 0 / 0 |
| Windows evidence/reference/facade | 23 | 1099 | 0 / 0 |
| Linux production Authority | 7 | 166 | 0 / 0 |
| Linux retained Authority qualification | 25 | 713 | 0 / 0 |
| Linux evidence/reference/facade | 23 | 1101 | 0 / 0 |

- Architecture/include direction/DTO freshness: 55 passed. Dependency policy: zero findings, zero transitions. Runtime artifacts: 43 products exact. C++ clang-format 18.1.8 dry-run and Git whitespace checks passed; 104 local documentation link targets exist.
- Linux initially stopped before compilation because its Git could not parse the native Windows worktree gitdir. Recovery uses the Windows Git tracked-input inventory and independently verifies every source hash on Linux. Failed directory and explanation remain; no test gate, source or system installation was changed.
- The offline packet verifier initially encountered a CTest process record without a doctest node index. The final verifier selects that unique named CTest process and still labels its result process-level; it does not invent assertion-level evidence.

## Matched 32-world measurement

Same newly compiled consumer source/flags, linked separately to pre-K6, unmodified d151 and the candidate. A separate complete discarded preflight for all three generations established equal complete projected values before the five observations. Each process also executes a discarded whole-workload preflight and compares its actual measurement output. The five rounds alternate generation order, run sequentially, and use one worker, identical seeds/setup, 3 warmup steps, 20 measured steps, no explicit pilot actions and 5 reset cycles.

All 32 projected kinematic/health observations match at setup, after warmup and after stepping, and before/after every reset (entity IDs omitted only for resets). Composition identities and the separate two-world action/window witness also match. These are complete values for this defined projection, not full sensor/state equivalence. The single Linux v3 result is a functional repeatability check, not an independent paired Linux performance campaign.

OS caches were not flushed. The historical metric name cold_construct_ms means the first construct in the measured workload after discarded preflight, not disk/process-cold startup. Capture stays outside timed regions, but capture allocations affect this instrumented v3 RSS scope; do not compare its memory fields directly to v2 as an uninstrumented workload.

Milliseconds, median [min, max], n=5 independent process observations per generation:

| Region | pre-K6 | d151 | Candidate | Candidate vs d151, ms / % |
| --- | --- | --- | --- | --- |
| cold_construct_ms | 8181.439 [8083.499, 8511.132] | 8483.371 [8229.028, 9154.767] | 5078.624 [4979.825, 5142.755] | -3404.748 / -40.13% |
| warm_construct_ms | 8253.230 [8219.932, 8341.710] | 8224.799 [8164.717, 8402.767] | 5197.629 [4797.493, 5747.336] | -3027.170 / -36.81% |
| setup_ms | 114.792 [99.607, 129.101] | 119.289 [113.270, 133.637] | 106.987 [87.121, 152.354] | -12.302 / -10.31% |
| step_ms_per_batch | 2.328 [1.060, 2.903] | 1.712 [1.426, 2.762] | 1.483 [1.196, 2.868] | -0.229 / -13.35% |
| reset_ms_per_batch | 8.119 [6.966, 9.231] | 7.044 [6.069, 8.093] | 6.656 [6.074, 11.404] | -0.388 / -5.50% |
| teardown_ms | 479.016 [404.048, 530.623] | 529.045 [469.570, 548.502] | 491.951 [396.132, 504.062] | -37.094 / -7.01% |

All individual samples, full semantic values and executable/archive hashes accompany the receipt. This selected same-host evidence supports only this workload. No significance, universal speedup, causal attribution across all intervening stages, passing threshold or cost acceptance follows.

## Residual adverse costs: explicit open disposition

- **Pre-K3 -> candidate, four empty worlds:** init 620.574 -> 784.234 ms, +163.660 ms / +26.37%; fork-only 97.428 -> 120.084 ms, +22.656 ms / +23.25%; all five paired deltas positive. Correct output and improvement versus d151 do not resolve these residuals.
- **Allocation events:** historical same-host C++ new-event counts remain about +49-55% for init and +58-60% for fork versus pre-K3. These are events, not live bytes or complete allocator telemetry. The paired allocation records and absolute counts remain in the cost summaries/samples.
- **Owner paths, pre-K3 -> d151:** air registration +0.814 ms / +763.56%; cooperative registration +0.898 ms / +152.76%; full resolve +2.795/+2.172 ms / +36.87/+29.69%; real-prefab compile +0.200 ms / +17.33%. Those five paired deltas are all positive. Regions may overlap and are not additive whole-command latency. Candidate Python owner repeats are not a contemporaneous paired speedup claim.
- **Build/size, pre-K6 -> candidate:** selected fresh build +5.044 s / +1.67%, one-TU recompile/relink +1.247 s / +9.33%; n=5 and paired ranges cross zero, which does not waive unfavorable observations. Selected kernel/facade/Authority library medians +268,756/+42,676/+40,066 bytes. The closure is representative static, not full product; directory metadata can affect sizes. The baseline spans K6 plus the native fix and does not isolate a cause.
- Historical Linux snapshot+fork+child-step and Windows fork-only are different intervals and remain separate. Architecture duties, owner admission and frozen requirements were not weakened for a benchmark.
- **Disposition remains requested from the maintainer/designee:** independently judge the actual absolute/relative costs, uncertainty, source scope and operational significance. Identify consequential regressions requiring implementation work, or explicitly accept the disclosed bounded tradeoffs under the original criteria. This author-side evaluation is neither that decision nor a waiver. No currently demonstrated source defect was identified by review; inventing an unrelated optimization or removing validation to obtain favorable samples would not close this decision.

## Remaining prerequisite-controlled work

Keep #558 open and K7 unchecked. After independent review and prerequisite-first approved integration, pin the exact resulting main commit/tree, produce the canonical sdist, build fresh Linux/Windows wheels from that sdist, execute isolated outside-source install/consumer checks plus affected standalone/platform/hosted lanes, retain explicit skips/reasons, and obtain actual cost/migration/K7/RFC decisions. The earlier direct candidate wheel remains direct, not retroactively sdist-derived.

This supplement completes the bounded test/document corrections and supplies reviewable evidence; it does not perform approval, merge or formal stage closure.
