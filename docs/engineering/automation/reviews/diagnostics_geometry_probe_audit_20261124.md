# Diagnostics and Geometry Probe Audit (#301)

Document kind: `review`
Lifecycle: `maintained`
Canonical: `docs/engineering/automation/reviews/diagnostics_geometry_probe_audit_20261124.md`
Owner: `engineering/automation`
Last verified: `2026-12-03`

Addresses GitHub Issue `#301`: bounded, usage-led audit of `tools/diagnostics`
and `tools/geometry` (142 tracked Python files / 67,081 physical lines on
`main@6a9ce4eed`) and low-risk consolidation of genuinely duplicated utilities
without deleting or breaking historical evidence reproducers.

## 1. Top-20 Largest Script Inventory & Classification

Reference counts below reflect exact path/module/stem scans across `tests/`,
`tools/`, `.github/`, and `docs/` (excluding self-references). Note that
checkout LOC includes frozen historical evidence generators whose maintenance
cost is near zero when left untouched, whereas active maintenance burden comes
from scripts exercised by tests, `tools/diagnostics/README.md` entrypoints, or
shared helpers imported across multiple tools.

| # | LOC | Path | Refs (tests / tools / .github / docs) | Classification | Decision |
| --- | ---: | --- | --- | --- | --- |
| 1 | 4,173 | `tools/diagnostics/kill_chain_decoupling_probe.py` | 5 / 12 / 0 / 23 | `maintained shared helper` & `reproducible research probe` | **Split; retain compatibility entrypoint** (see section 3; inventory LOC remains the original census) |
| 2 | 2,068 | `tools/diagnostics/fire_timing_fault_localization/window_position_sweep.py` | 1 / 3 / 0 / 4 | `reproducible research probe` | **Retain / freeze** (scientific review reproducer) |
| 3 | 1,437 | `tools/geometry/target_geometry_proxy_standoff_grid_probe.py` | 1 / 0 / 0 / 5 | `reproducible research probe` | **Freeze in place** (retained geometry evidence) |
| 4 | 1,399 | `tools/diagnostics/kill_chain_guidance_envelope_rebuild.py` | 2 / 2 / 0 / 1 | `reproducible research probe` | **Retain & deduplicate** (`_sha256` & CSV writer -> `common.py`) |
| 5 | 1,348 | `tools/diagnostics/kill_chain_guidance_scalar_calibration.py` | 1 / 1 / 0 / 1 | `reproducible research probe` | **Retain & deduplicate** (`_sha256` & CSV writer -> `common.py`) |
| 6 | 1,340 | `tools/diagnostics/kill_chain_guidance_calibration_visualize.py` | 1 / 0 / 0 / 2 | `reproducible research probe` | **Retain & deduplicate** (`_sha256` -> `common.py`) |
| 7 | 1,297 | `tools/geometry/airframe_review/constants.py` | 0 / 20 / 0 / 0 | `maintained shared helper` | **Retain** (airframe geometry review schema/data) |
| 8 | 1,252 | `tools/diagnostics/kill_chain_capture_structure_ablation.py` | 0 / 0 / 0 / 0 | `historical/one-off` | **Freeze in place** (zero active callers; CSV writer candidate if ever reopened) |
| 9 | 1,180 | `tools/geometry/target_geometry_lethality_matrix_probe.py` | 3 / 3 / 0 / 4 | `reproducible research probe` | **Retain / freeze** (referenced by tests, tools, composition closure) |
| 10 | 1,136 | `tools/diagnostics/_air_combat_weapon_employment_process_probe_impl/lethality_chain.py` | 10 / 13 / 0 / 29 | `maintained shared helper` | **Retain** (active diagnostic probe backend) |
| 11 | 1,099 | `tools/diagnostics/event_credit_head/online_update.py` | 0 / 4 / 0 / 1 | `maintained shared helper` | **Retain** (called by maintained `event_credit_head_probe.py`) |
| 12 | 1,074 | `tools/diagnostics/kill_chain_maneuver_apn_admission.py` | 1 / 2 / 0 / 0 | `reproducible research probe` | **Freeze in place** (covered by `test_kill_chain_maneuver_apn_admission.py`) |
| 13 | 1,048 | `tools/geometry/airframe_review/report_writers.py` | 0 / 2 / 0 / 0 | `maintained shared helper` | **Retain** (used by `airframe_geometry_review.py`) |
| 14 | 1,045 | `tools/diagnostics/_air_combat_weapon_employment_process_probe_impl/summarize.py` | 8 / 15 / 2 / 20 | `maintained shared helper` | **Retain** (active probe & workflow/test reference) |
| 15 | 990 | `tools/geometry/warhead_spatial_structural_admission.py` | 3 / 5 / 0 / 6 | `reproducible research probe` | **Freeze in place** (warhead spatial angular field admission evidence) |
| 16 | 932 | `tools/diagnostics/benchmarks/spatial_query.py` | 1 / 3 / 0 / 5 | `maintained entrypoint` (via `benchmark.py` / `benchmark_registry.py`) | **Retain** (active benchmark suite) |
| 17 | 889 | `tools/geometry/airframe_review/runtime_activation.py` | 3 / 7 / 0 / 18 | `maintained shared helper` | **Retain** (airframe review CLI/manifest fixture tests) |
| 18 | 881 | `tools/geometry/airframe_review/views/views_shape_placement.py` | 0 / 1 / 0 / 0 | `maintained shared helper` | **Retain** (view helper for `review_views.py`) |
| 19 | 839 | `tools/geometry/airframe_review/review_packet.py` | 3 / 31 / 0 / 118 | `maintained shared helper` | **Retain** (core packet builder for airframe/kill-chain reviews) |
| 20 | 809 | `tools/diagnostics/fire_timing_fault_localization/chain_breakpoint.py` | 1 / 3 / 0 / 15 | `maintained shared helper` | **Retain** (called by `fire_timing_fault_localization_probe.py`) |

Additional #21–#25 sampled scripts with direct consolidation relevance:
- `tools/diagnostics/kill_chain_guidance_exact_mechanism_ablation.py` (764 LOC, refactored below)
- `tools/diagnostics/kill_chain_guidance_mechanism_ablation.py` (634 LOC, covered by tests, refactored below)

## 2. Demonstrated Redundancies Consolidated

1. **Chunked SHA-256 artifact digest helper (`tools.diagnostics.common.file_sha256`)**:
   - Identical 6-line chunked `hashlib.sha256` readers (`_sha256(path)`) were duplicated in:
     - `tools/diagnostics/kill_chain_guidance_envelope_rebuild.py`
     - `tools/diagnostics/kill_chain_guidance_scalar_calibration.py`
     - `tools/diagnostics/kill_chain_guidance_calibration_visualize.py`
   - Consolidated onto `tools.diagnostics.common.file_sha256` (re-bound as `_sha256` where existing tests inspect `module._sha256`), preserving exact byte hashing including empty files.
2. **Sorted-union CSV writer (`tools.diagnostics.common.write_csv_rows`)**:
   - Identical `csv.DictWriter(..., fieldnames=sorted(...), lineterminator="\n")` loops (`_write_csv(path, rows)`) with per-script `_csv_value` serialization were duplicated in:
     - `tools/diagnostics/kill_chain_guidance_envelope_rebuild.py`
     - `tools/diagnostics/kill_chain_guidance_scalar_calibration.py`
     - `tools/diagnostics/kill_chain_guidance_exact_mechanism_ablation.py`
     - `tools/diagnostics/kill_chain_guidance_mechanism_ablation.py`
   - Consolidated onto `tools.diagnostics.common.write_csv_rows(path, rows, value_transform=_csv_value)`. Note: `exact_mechanism_ablation` and `mechanism_ablation` encode nested `list`/`dict` with `ensure_ascii=True`, whereas `envelope_rebuild` and `scalar_calibration` use `ensure_ascii=False` (and `allow_nan=False` in `scalar_calibration`), so parameterizing `value_transform` preserves 100% output-schema and byte parity while removing the duplicated `csv.DictWriter` boilerplate.
3. **Net LOC impact**:
   - Added 35 lines (including spacing/docstrings) of shared helpers in `tools/diagnostics/common.py` (`file_sha256`, `write_csv_rows`) plus 10 import lines across the 5 callers (`+45` insertions).
   - Removed 59 duplicated lines across the 5 kill-chain guidance scripts (net `-14` LOC across `tools/diagnostics/`, plus parity coverage in `tests/tools/test_diagnostics_common_consolidation.py`).
   - Remaining similar `_sha256` / `_write_csv` copies in frozen one-off/admission probes (`kill_chain_p10_apn_null_band_followup.py`, `kill_chain_p11_expectation_rebaseline.py`, `kill_chain_p11_terminal_track_sensitivity.py`, `kill_chain_maneuver_apn_admission.py`, `kill_chain_integrated_admission.py`, `kill_chain_capture_structure_ablation.py`) are left frozen in place until touched for functional changes, per Issue #301's low-risk scope.

## 3. Narrow Kill-Chain Follow-Up: Physical Reports and Historical Presentation

Implements the 2026-10-15 follow-up to Issue #301. Baseline for this split is
`3fe2bddd7fd958ffb317576c864ed171e33029a8` on
`codex/issue301-killchain-probe-split`. Counts are physical lines, including
comments and blank lines, measured with `len(path.read_text(encoding="utf-8").splitlines())`.
The section 1 inventory remains the original census, rather than a new ranking.

### Responsibilities and compatibility

- `kill_chain_decoupling_reports.py`: physical guidance/proximity experiments,
  runtime observables, load/response factors, scalar coupling, and
  `generate_physical_report()`. This module does not import the audit module,
  read calibration evidence, or emit completion/admission projections.
- `kill_chain_decoupling_audit.py`: existing calibration admission, evidence
  preflight/templates/contracts/checks, delta guards, and dated completion
  presentation. It consumes report dictionaries and imports without `ef_py`.
  Both `_calibration_admission_report()` and `kill_chain_completion_audit()`
  and their existing presentation helpers live here.
- `kill_chain_decoupling_contracts.py`: shared existing schema identifiers,
  field contracts, experiment defaults, and repository paths. These definitions
  have one owner; there is no new governance subsystem or policy.
- `kill_chain_decoupling_probe.py`: supported imports and CLI. Its explicit
  re-exports preserve the original symbols, including underscore helpers used
  by other tools. `generate_report()` composes physical results with the existing
  calibration projection and preserves JSON key order. Completion remains opt-in.

### Exact physical LOC and maintenance scope

| File / scope | Before | After | Delta |
| --- | ---: | ---: | ---: |
| `tools/diagnostics/kill_chain_decoupling_probe.py` | 4,173 | 338 | -3,835 |
| `tools/diagnostics/kill_chain_decoupling_reports.py` | 0 | 1,941 | +1,941 |
| `tools/diagnostics/kill_chain_decoupling_audit.py` | 0 | 1,912 | +1,912 |
| `tools/diagnostics/kill_chain_decoupling_contracts.py` | 0 | 233 | +233 |
| Production Python total above | 4,173 | 4,424 | +251 |
| `tests/tools/test_kill_chain_decoupling_probe.py` | 1,096 | 1,250 | +154 |
| This existing audit document | 68 | 203 | +135 |

This is a maintenance split, with **251 additional production lines (6.01%)**
for explicit imports, compatibility, module documentation, and composition.
It does not remove a duplicated physical algorithm: **0 duplicated algorithm
lines deleted**. The entrypoint is 91.90% smaller; the physical report module
is 1,941 lines (53.49% less than the former combined file). Physical reports
plus shared contracts total 2,174 lines. Historical presentation can be edited
without editing the physical experiment module, and vice versa.

Measured separation against original source spans:

- **1,865 coupled lines** (original probe lines 1614-3478), including calibration
  admission, completion/status/evidence presentation and checks, moved into the
  audit module. The existing six-line JSON-object loader (4041-4046) moved there
  too: **1,871 lines transferred**, covering **33 unchanged functions**.
- **1,824 physical helper/experiment lines** (265-1612 and 3480-3955), covering
  **38 unchanged functions**, moved into the physical report module. The old
  report composer is separated into `generate_physical_report()` and the
  compatibility `generate_report()` wrapper.
- **223 existing schema/default/field-contract lines** (41-263) moved to shared
  contracts, avoiding separate copies in the physical and audit modules.
- AST comparison preserves **74 of 75 original function bodies exactly**;
  `generate_report()` is the sole rewritten original function. All **75 original
  signatures** and **138 prior module symbols** were compared to the baseline.

### Retained behavior coverage and test separation

The existing test file has explicit sections; no test file was added or renamed.
`tests/suites/` and `tests/smoke/` contain no entry naming this file. Existing
suite membership and architecture tier ownership are unchanged, and the suite
manifest tests pass.

- **(a) Physical behavior: 4 collected cases.** Guidance observables and effect
  response use `generate_physical_report()` directly; the distance sweep still
  compares 0.5 m and 10.96 m load/effect/failure-probability responses. Fresh
  interpreter checks enforce that physical reports import without the audit
  module and audit reports import without the native simulation module.
- **(b) Calibration admission: 17 collected cases.** Controlled stage facts replace
  the simulation in layer admission and positive/negative delta guards. Existing
  external report, supplemental authority, template, placeholder, population,
  review, provenance and contract checks/fixtures remain intact. Six proxy cases
  cover both non-authoritative classifications across three gate statuses;
  five invalid-report cases cover missing/unreadable/non-object/wrong-schema
  input and admitted counts without authority fields. Synthetic proxy admission
  remains dry-run engineering admission; real-world authority stays false.
- **(c) Historical presentation: 3 collected cases.** Opt-in completion CLI shape,
  retained repository proxy presentation, and frozen milestone/status assertions
  consume empty or controlled report facts, independently of evolving simulation
  values. The formerly mixed guidance test shrinks from **356 to 254 lines**;
  its **103-line admission assertion block** now has a separate presentation test.
- **All 313 original assertion expressions are retained** (AST multiset check);
  the file now has **334 assertion statements**, **14 test functions**, and
  **24 collected cases**, up from 9 cases. Guidance simulations in this file
  decrease from two to one; the two proximity experiment cases are retained.

### Validation record

Use the repository interpreter and build, from the isolated worktree:

```powershell
$python = 'D:/workshop/Research/Echelon-Forge/.venv/Scripts/python.exe'
$env:CMO_BUILD_DIR = 'D:/workshop/Research/Echelon-Forge/build-project-delivery-20261123'
$env:PYTHONPATH = '.'
$env:PYTEST_ADDOPTS = '--basetemp=C:/Users/30483/AppData/Local/Temp/kill-chain-' + [guid]::NewGuid().ToString('N')
& C:/Users/30483/AppData/Local/Programs/Python/Python312/Scripts/ruff.exe check tools/diagnostics/kill_chain_decoupling_probe.py tools/diagnostics/kill_chain_decoupling_contracts.py tools/diagnostics/kill_chain_decoupling_reports.py tools/diagnostics/kill_chain_decoupling_audit.py tests/tools/test_kill_chain_decoupling_probe.py
& $python -m tools.architecture.dependency_policy
& $python -m tools.maintenance.internal_code_governance --changed-from main
& $python -m pytest -q tests/tools/test_kill_chain_decoupling_probe.py tests/tools/test_diagnostics_common_consolidation.py tests/architecture/governance/test_python_dependency_boundaries.py tests/architecture/governance/test_document_tier_census.py tests/architecture/governance/test_tools_script_governance.py tests/runners/test_pytest_suite_manifests.py
```

Results: Ruff passes on all five Python files; dependency policy reports
`findings=0`; internal code governance reports **0 errors**; pytest reports
**62 passed**, including suite manifests and document tier census.

A differential run loaded the original source from the baseline commit into an
isolated module and compared it with the new compatibility API: **138 symbols**,
**75 signatures** (normalizing the existing NaN defaults for comparison), **5
complete JSON report variants**, and **11 CLI cases** (all three physical modes,
custom seed/distances, preflight, template/check, supplemental contract/check,
completion audit, and delta guard). CLI stdout and output-file bytes match,
including key order and newline behavior. Help output and three partial delta
argument error cases also match. This probe has no Markdown writer or Markdown
CLI mode before or after the split; existing Markdown evidence and downstream
renderers are untouched.

Environment failures resolved during validation: the installed `rg` launcher
returned `ResourceUnavailable`; Python source scans were used. Pytest initially
encountered `PermissionError` / WinError 5 on an existing temporary directory,
then on a backslash path parsed through its environment options. A unique
forward-slash `--basetemp` resolves both. The venv's `python -m ruff` launcher
raised `FileNotFoundError` for its absent `ruff.exe`; the installed Ruff binary
shown above passes. No dependency installation or permission escalation was used.

Retained boundary: this refactor preserves the existing engineering admission
semantics and validates software behavior. Synthetic fixtures and engineering
proxy records do not become real-world calibration authority.
