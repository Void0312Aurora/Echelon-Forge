# Issue #421 / PR #432 codec recovery

- Scope: branch `fix/issue421-codec`, isolated worktree `.worktrees/fix-issue421-codec`; no main-root build or unrelated edits; no merge.
- Recovered review comment `4813110584` and issue #421 (including its audit comment). The prior patch added 10 of the reported 19 fields and changed the shared v3/v4 decoder requirements.
- Emit `missile-runtime.v5`. Freeze the original v3/v4 field tables; admit their exact historical key sets (136 / 139 top-level keys) before supplying omitted component defaults. v3 retains inert decoy defaults; v4 retains its decoy configuration/serials.
- Preserve all 19 reported fields plus measurement age/position/prediction, full CV/CVA tracker state (including the 100-slot CVA history/ring indices), and guidance acceleration diagnostics: 29 new top-level fields in total. Float state stays bit-exact (NaN payloads, infinities, signed zero).
- Current v5 rejects missing/extra keys, malformed scalar types, integer truncation/overflow, invalid tracker vector/history shapes, and out-of-range history indices; mixed legacy/current layouts are rejected before migration.

## Validation

Build only from this worktree: `cmake --build build-local --target ef_test -j 2` (CMake source cache points to this worktree).

- `./build-local/ef_test --test-suite=native_world_state_codec --no-skip`: passed 8 cases / 377 assertions, including exact nondefault round-trip, historical v3/v4 import, malformed-current rollback checks, and five-tick native fork equivalence for both CV and CVA with fresh native sensor measurements and advancing tracker counts.
- `./build-local/ef_test --test-suite=world_batch_runtime,world_cv_alpha_beta_tracker,world_cva_alpha_beta_gamma_tracker,missile_guidance_cadence,missile_guidance_coordinates,air_ew_decoy --no-skip`: passed 66 cases / 1,535 assertions.
- `git diff --check`: passed before final validation.

## Limits / follow-up

- Historical snapshots never recorded the missing state; migration restores explicit component defaults rather than reconstructing lost history.
- Pre-existing omissions inside the embedded effects-only `WarheadProfile` (angular fragment/rod/projection tuning) remain outside the guidance/estimator/tracker fix; no effects-model change is claimed.
- Build reports existing unused legacy normalization helper warnings; no new compile errors.
- Full repository test suite / CI not run locally.

## Delivery

- Recovery commit includes this log, codec v5, and focused regressions; push targets existing PR #432 using the required HTTPS rewrite.
- English reply to review comment `4813110584` reports exact migration behavior, coverage, and the passing test counts. PR stays unmerged.
