# Issue #425 / PR #436 termination review recovery

## Scope and source identity

- Worktree: `/home/void0312/Workshop/CMO/.worktrees/fix-issue425-runtime`.
- Branch: `fix/issue425-runtime`; starting commit: `ee473178303bcec5bb2c0112c55fb8d93bca230e`.
- Target: [review comment 4813124745](https://github.com/Void0312Aurora/Echelon-Forge/pull/436#discussion_r4813124745).
- Only this PR and its requested #425 runtime recovery were processed. No other issue was inspected or processed. No merge was performed.

## Fix

1. Gate the complete runway branch with `!out.terminated`, keeping `off_runway_penalty`, `gear_stress_penalty`, and `off_runway_terminate_penalty` at zero when an earlier safety cause (including gear collapse) wins.
2. In execution-step composition, propagate the safety product's termination flag, reason, and status directly rather than inferring termination from nonzero reward values. NaN-guard and health-crash steps retain their early return even with a zero crash penalty. Other safety terminals preserve existing approach shaping but skip later waypoint/objective success.
3. Add three focused regression methods (11 subcases) exercising actual `compute_execution_step_runtime` composition:
   - gear collapse with penalties `-500` and `0`, simultaneous nonzero runway shaping and an eligible off-runway terminal, and an otherwise successful waypoint;
   - normal off-runway shaping at and beyond the grace boundary, terminal penalties `-200` and `0`;
   - zero-penalty NaN guard, health crash, and all three failfast reasons, including terminal-reason priority over truncation and success.
4. Strengthen existing first-terminal tests with nonzero runway and gear-stress values.

Changed sources: [termination runtime](/home/void0312/Workshop/CMO/.worktrees/fix-issue425-runtime/src/core/mission/runtime/termination_runtime.cpp), [execution-step runtime](/home/void0312/Workshop/CMO/.worktrees/fix-issue425-runtime/src/core/mission/runtime/execution_step_runtime.cpp), and [focused regressions](/home/void0312/Workshop/CMO/.worktrees/fix-issue425-runtime/tests/runtime/execution/test_execution_step_runtime.py).

## Artifact/bootstrap verification

- Inspected [pytest bootstrap](/home/void0312/Workshop/CMO/.worktrees/fix-issue425-runtime/tests/conftest.py) and [runtime import bootstrap](/home/void0312/Workshop/CMO/.worktrees/fix-issue425-runtime/python/runtime_bootstrap.py). Linux automatic build candidates omit `build-local`; `CMO_BUILD_DIR` explicitly pins the build and fails closed if no artifact exists.
- Inspected branch-local CMake cache: `CMAKE_HOME_DIRECTORY` equals this worktree; configured Python is `/usr/bin/python3`, version `3.14.4`, SOABI `cpython-314-x86_64-linux-gnu`. The cp313 venv was not used.
- Built `ef_py` using this worktree's `build-local`, first to obtain a pre-fix artifact and again after editing native sources. The second build rebuilt both changed translation units, relinked the core archive, and relinked the extension; a subsequent build reported `ninja: no work to do`.
- Test environment: `CMO_BUILD_DIR="$PWD/build-local" PYTHONPATH="$PWD"`, run from the target worktree.
- Printed and asserted `ef_py.__file__` resolves to `/home/void0312/Workshop/CMO/.worktrees/fix-issue425-runtime/build-local/ef_py.cpython-314-x86_64-linux-gnu.so`.
- No main-worktree artifact was imported, built, or tested.

## Results

| Check | Result |
| --- | --- |
| New regressions against original branch artifact | Reproduced 8 failing subcases: leaked runway terms, zero-penalty gear collapse overwritten by waypoint success, zero-penalty off-runway termination lost, and five zero crash/failfast reasons overwritten by success |
| `cmake --build build-local --target ef_py -j 2` | Passed; final freshness check: no work to do |
| `python3 -m pytest -q tests/runtime/execution/test_execution_step_runtime.py` | **23 passed, 222 subtests passed** |
| Native smoke calling actual execution-step composition and linking branch-local core archive | **71 checks, 0 failures**, versus **34 failures** before rebuilding the fix |
| `python3 -m pytest -q tests/runtime/execution` | **42 passed, 233 subtests passed, 2 failed**; see baseline limitations below |
| Same execution suite excluding the two baseline-confirmed failures | **42 passed, 2 deselected, 233 subtests passed** |
| `git diff --check` | Passed |

The native smoke source and executable remain ignored local build artifacts: [source](/home/void0312/Workshop/CMO/.worktrees/fix-issue425-runtime/build-local/issue425_termination_smoke.cpp), [executable](/home/void0312/Workshop/CMO/.worktrees/fix-issue425-runtime/build-local/issue425_termination_smoke). Command:

```bash
c++ -std=c++20 -Isrc build-local/issue425_termination_smoke.cpp \
  build-local/libef_core.a -o build-local/issue425_termination_smoke
build-local/issue425_termination_smoke
```

## Limitations and baseline isolation

The expanded execution suite has two existing Python post-waypoint recovery-transition failures:

- `test_c2_route_exhaustion_waits_for_terminal_recovery_geometry`: expected readiness `True`, observed `False`.
- `test_pending_landing_transition_retargets_heading_to_recovery_vector`: expected heading `117.75854060106003`, observed `298.0`.

Both are in [scenario-loader execution tests](/home/void0312/Workshop/CMO/.worktrees/fix-issue425-runtime/tests/runtime/execution/test_scenario_loader_execution_step_runtime.py). They were not changed as part of this recovery.

To establish baseline rather than assume it, created a separate ignored extension under `build-local/issue425-baseline` by compiling **only the two changed native translation units from this branch's starting HEAD** and relinking the existing branch-local extension objects with those pre-fix objects before the archive. This leaves the fixed artifact untouched and avoids the main build. Explicitly imported the separate artifact, verified original runway leakage and zero-penalty termination loss, then reran the two tests. **Both failed identically against the pre-fix implementation** (2 failed, 11 deselected). Baseline source versions came from `git show HEAD:src/core/mission/runtime/...` before committing.

The full repository suite was not run. The broad execution result is not represented as fully passing. Existing third-party nanobind/fmt compiler warnings did not prevent the cp314 build.

## Publication

- Code/test commit: [`b4f95fefcb791a232b95a7fc4ed5aa842c35f5d3`](https://github.com/Void0312Aurora/Echelon-Forge/commit/b4f95fefcb791a232b95a7fc4ed5aa842c35f5d3), `fix(runtime): preserve exclusive safety terminal outcomes`.
- Pushed successfully with `git -c url."https://github.com/".insteadOf=git@github.com: push origin fix/issue425-runtime`.
- Posted the English factual reply through `gh api repos/Void0312Aurora/Echelon-Forge/pulls/436/comments/4813124745/replies`; reply ID `4815453619`, [review reply](https://github.com/Void0312Aurora/Echelon-Forge/pull/436#discussion_r4815453619).
- Verified PR #436 remained **OPEN** and pointed to the code/test commit after the first push. This audit report is recorded in a documentation-only follow-up commit. No merge action was taken.
