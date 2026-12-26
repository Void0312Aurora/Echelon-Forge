# Testing & CI Guide (2026-12)

Document kind: `howto`
Lifecycle: `maintained`
Canonical: `docs/guides/engineering/testing_and_ci.md`
Owner: `engineering/testing`

This guide covers the maintained C++/Python test surfaces, the five CI lanes, and exact local build/verification commands on Linux and Windows.

## Source-only and Native Test Setup

Run from the repository root. Create and activate `.venv`, then install the core
Python test dependencies without triggering a CMake build:

```bash
python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt
python -m pip install ruff -c requirements/constraints-smoke.txt
```

There is no repository-wide native pytest bootstrap.
Source-only selections (for example, `tests/runners/test_suite_manifest.py`) run
with this dependency input alone, even when `CMO_BUILD_DIR` names a missing build.
Collecting the entire `tests` tree is not a source-only operation: some modules
import native adapters or require the separately declared training extras.

The installed common-contract probe requires a fresh interpreter as well as
artifact isolation. A venv can still load `sitecustomize` from its base Python
installation even with `-I` and `include-system-site-packages = false`; a second
venv created by a test inherits that same base. Check the selected interpreter
before running archive or installed-package qualification:

```bash
python -I -B -c 'import sys; print(sys.executable, sys.base_prefix); assert "sitecustomize" not in sys.modules'
```

If that precondition fails, create a separate environment from a Python
installation without the startup hook and install the same declared test
requirements there. Keep the original result, use a fresh build directory for
the new interpreter's native extension, and retain the probe's non-stdlib import
assertions. Do not mask the hook, normalize installed source bytes, or reuse an
extension built for a different Python ABI to obtain a passing result.

Before running native tests, build `ef_py` for the active interpreter and set
`CMO_BUILD_DIR` to that local build. Each native test module calls
`ensure_repo_imports()` before its first native-dependent import. Mixed modules
defer that call and the native import to the relevant test or fixture, leaving
their source-only cases independent of the build. A selected native case fails
when the build is missing or unusable; it must not silently become a skip or
fall back to an installed extension. Explicit opt-in sibling modules, benchmarks,
and optional training dependencies keep their own stated availability conditions;
use `-ra` to review skip reasons.

Scenario-contract CLI parsing and manifest validation are source-only. The
selected contract handler initializes its native runtime at execution time.

## 1. Five CI Lanes

CI execution is selected by the smoke impact decision, workflow commands and
configured CTest labels. Inspect those sources when auditing CI; no separate
per-test scheduling or dependency catalogue is maintained. Existing GitHub
check display names remain compatible:

| Lane | Workflow / Job | GitHub check display name | Runner | CTest Label | What It Gates |
| --- | --- | --- | --- | --- | --- |
| `fast` | `.github/workflows/ci-smoke.yml` / `fast` | `fast / native labels and runner metadata` | `ubuntu-latest` | `-L fast` | Fast native C++ tests; an empty CTest selection fails. |
| `qualification` | `.github/workflows/ci-smoke.yml` / `windows-native-qualification`, `windows-wheel-qualification`, `windows-qualification` | `qualification / Windows native and contracts`, `qualification / Windows production wheel`, `qualification / Windows native` (aggregate) | Two `windows-latest` workers; `ubuntu-latest` aggregate | `-L qualification` | Windows native build (MSVC, Visual Studio x64 generator), qualification CTest suite, Authority/producer/fault tests, combined binding lifecycle and registry checks, and an independent production-wheel install/direct-import, owned-branch and capability/lifecycle check. Both workers must succeed for the existing aggregate check to pass. |
| `release` | `.github/workflows/ci-smoke.yml` / `linux-native-release`, `linux-wheel-release`, `build-and-test` (aggregate) | `release / Linux native and contracts`, `release / Linux production wheel`, `release / Linux facade and wheel` (required aggregate) | Two `ubuntu-latest` workers; `ubuntu-latest` aggregate | `-L release` | Full Linux native build (`ef_core`, `ef_facade`, `ef_py`, `ef_test`), `ef_test_all`, `ci_smoke_suite.json`, `ci_contract_suite.json`, combined binding lifecycle and registry checks, and facade wheel packaging with installed capability/lifecycle probes. |
| `nightly` | `.github/workflows/coverage-baseline.yml` / `coverage-baseline` | `nightly / coverage baseline` | `ubuntu-latest` | `-L nightly` plus the aggregate/core/JSON selection below | Instrumented Python + C++ coverage baseline via `tools/runners/measure_test_coverage.py`. |
| `research` | `.github/workflows/ci-cuda-compile.yml` / `cuda-compile` | `research / CUDA compile` | `ubuntu-latest` | (`research`, compile-only) | CUDA device-surface compile & link (`-DEF_ENABLE_CUDA_EXPERIMENTS=ON`). Runtime CUDA tests run on GPU hosts. |

The additional `native-kernel` job in the smoke workflow checks the standalone
[foundation](<../../../native/kernel/README.md>) on Windows/MSVC and Linux/GCC,
with JSON both off and on, including a real outside-tree source consumer and
reason-matched include/link negatives. It supplements the five application lanes;
it is not Runtime production migration or full application qualification.
The core rows also build the explicit shared declaration/graph contract probe
and run the source-only composition tests. JSON rows build a separate read-only
`JsonCursor` path/integer-identity probe and run their declared intersections. Neither probe
falls back to an application build artifact or establishes Python deepcopy or
native mutable-path behavior.

Each matrix job retains `checkout.txt`, its separate JUnit reports and a
`kernel-build-evidence.json` configure record for the dependency-free core,
behavioral tests, outside-tree source consumer and selected conformance probe.
The record uses the existing generated kernel boundary/compile-options manifests,
CMake File API configured include/link groups, compiler identity, observed pinned
Git revisions and local generated install-rule counts. C++ compiler ID/version
are required for Kernel identity; unavailable optional auxiliary toolchain
fields (e.g. a Windows resource compiler) are recorded as `null`. Known
source/build roots are replaced by public relative labels; external paths and arbitrary flag values
are omitted. It does not publish raw compiler commands, full caches, or environment
data. Configured properties/link fragments are not execution receipts: read the
actual build steps and individual JUnit outcomes (including expected-failure
probes) separately. Missing generated evidence fails collection, including on a
previously successful row. A failed/cancelled row can retain partial evidence;
its missing configurations and failures do not qualify it. Missing-key
diagnostics identify only allowlisted generated-record schema fields, never
arbitrary keys or paths.

The standalone matrix remains the independent Linux/Windows × JSON-off/on
foundation check. Dedicated sanitizer or extra kernel coverage trends may be
considered separately for optional/nightly use, not additional routine PR gates.

Core rows require the independent builtin-only Node identity oracle (no npm
install or production-JavaScript import). Outside CI, absent Node skips only the
three oracle gates, not the literal Python cases; set
`EF_REQUIRE_NODE_IDENTITY_ORACLE=1` for a required oracle. The native integer
writer is the explicit safe-integer/UTF-16 subset, not a full floating renderer.
Authority declaration outputs, native Engine structural metadata, composition
schemas/fixtures/headers, receipt schema and package raw pins are refreshed by
`python -S -B -m tools.maintenance.runtime_composition_artifacts generate` and
verified using the same CLI with `check`. It validates the actual ten-file
producer handoff without site dependencies. Native configure never invokes the
generator. The independent test-only Node Authority oracle is
`node --test tests/composition/authority_oracle.test.mjs`; no npm production
package or install is needed.

### Ordinary PR selection and evidence

When comparing CI cost, distinguish summed elapsed job time from end-to-end
workflow time. Parallel jobs overlap, so their elapsed times can sum to much
more than a contributor waits. Report the exact run and scope, distinguish
queue time from execution time, and note runner allocation and cache effects
when comparing runs. Summed job time is not a billing estimate; a deliberately
unselected job has not been verified.

`ci-smoke.yml` selects an exact tested candidate with the stdlib
`python -B -m tools.runners.ci_impact plan` entry point. The initial reduction is
intentionally narrow: in-place regular-file edits to the audited human-facing
navigation, overview, engineering guide and composition implementation references.
The scope is defined in that selector. Its owner audit found no maintained
machine consumer of those document contents; the full source archive inventory
still observes tracked document bytes. Protected specialized material and every
normative standard retain full smoke, even edits under apparent historical
headings (for example, both Runtime Composition Baseline evidence sections also
contain current acceptance requirements). Machine-read or pinned inputs,
packaging/build/CI, code and test changes, additions, deletions, moves, type/mode
changes, mixed or unclassifiable changes also retain full smoke. No
file-extension-wide exclusion is used. Revisit this footprint if actual
document consumers change. Owner prose review is still necessary; it is not a
machine proof that a standard change is safely non-normative.

The `smoke / impact decision` job records the event, base/head, actual tested
merge commit/tree, reason and selected jobs. Both the merge-base-to-PR-head and
base-to-tested-merge comparisons must positively establish prose eligibility;
missing comparison history retains full smoke, and mismatched merge identity
fails the decision. A fresh ordinary prose-only PR uses `smoke / focused
documentation`: UTF-8 decoding, bounded inline/reference repository-path link
checks, balanced code fences and Git diff whitespace checks. External URLs,
heading anchors and fenced examples are not evaluated by the link check. The
owner must still review navigation, semantic/contract accuracy and executable
instructions against real code/workflow consumers. A passing scope never
qualifies a Native build, distribution archive, wheel, coverage, or CUDA work
which was not executed.

The **`smoke / source preflight`** job is a required source-integrity
prerequisite for every non-prose smoke scope, including affected manual native
scopes. It runs the existing repository-wide Ruff gate, changed-file
clang-format gate (same exact PR base-to-tested-merge or push-before-to-commit
comparison; unavailable stable base is reported as before), Runtime generated
artifact check without site dependencies, independent Node authority oracle
and the existing source-only static pytest selection in a clean checkout with
no configured application build. System compiler/CMake/Ninja utilities remain
available for source-level probes. The canonical source archive can be produced
concurrently; the standalone Kernel matrix, Fast, Windows native and wheel,
and Linux release workers require successful preflight. These are unchanged
validation obligations on a passing preflight. A failed, cancelled or skipped
selected preflight fails aggregate validation, including when its dependent
workers cannot start; it is not a reduced successful scope. Prose-only
selection still runs only the focused documentation checks and aggregate.
The preflight uploads `source-preflight-results` with exact checkout/tree
identity and `static-checks.xml` when available.

The two Linux release workers qualify the same exact candidate concurrently
after successful preflight and canonical archive production. The native
worker builds the checkout and runs all configured native, static, behavioral
and contract gates. The wheel worker stages the verified canonical source
archive, runs the source-only/standalone consumer probes, generates the
maintained authoring manifests from the same checkout, builds a fresh wheel
from the archive, installs it in its own environment and runs all installed
consumers. Neither worker receives a build tree, compiled library or wheel
from the other. The existing required `release / Linux facade and wheel`
(`build-and-test`) check requires both workers to succeed, verifies their
checkout and completion receipts against the selected candidate, and
reassembles their complete report inventory under the original
`release-verification-results` artifact and relative paths. A failed, cancelled,
skipped or missing worker/report cannot qualify Linux release. For failed
or incomplete runs, inspect the available `linux-native-release-results`
and `linux-wheel-release-results` artifacts directly: the workers upload
partial diagnostics when possible, retaining the existing report filenames,
without a combined release artifact implying successful qualification. Any
external diagnostic downloads previously relying on the legacy artifact after
a failed run must use the two worker artifact names instead. Artifact
availability alone never establishes successful qualification. When a job is
retried within the same workflow run, it replaces only its own named evidence
artifact; the aggregate still requires both successful results and exact
candidate receipts.
The completion receipt is written only after each worker's required checks
finish.

`smoke / selected validation` requires all selected jobs and their existing
prerequisites to succeed, and records unselected jobs as not evaluated. The
four independent kernel rows retain their existing results and require a
completion record in each existing verification artifact tied to the tested
commit/tree. The row writes this record only after the generated evidence
collector and all preceding required steps succeed; the artifact upload still
retains partial evidence on failure. Missing, skipped, failed or cancelled
selected jobs do not satisfy the aggregate. A skipped check alone is not acceptance of that lane. The overall
result is smoke-only; the Coverage workflow independently uses the same
integrated-push selector below and CUDA triggers remain unchanged. No
branch-rule/required-context migration is implied by this check.

Draft conversion cancels the active PR smoke run; ready, synchronization and
PR edits (including retargeting the base) establish a fresh candidate. Title/body
edits also revalidate because a skipped same-context check must not override a
failed result. Both selection and aggregation require current read-only GitHub
PR metadata (open, not draft, exact repository, target branch, base/head SHA)
and live base/head/merge refs matching the event and tested commit. Checking
only the former base ref would miss retargeting when both branches point to
identical commits. Unavailable or inconsistent metadata or refs fail the
decision/gate; the two jobs use only ephemeral contents/pull-request read
permissions. A base advance after a result completes does not make that
historical result current. A main advance may not itself emit a
smoke-triggering event: the owner must refresh the candidate (for example,
synchronize/update the branch or convert to draft and back to ready) and
require its actual aggregate before acceptance. Retrying an old stale run is
insufficient. These read-only checks do not lock refs or change repository merge
settings.

### Integrated main selection and full regression

For ordinary updates to main/master, the decision compares the actual push
`before` commit against the exact checked-out `after` commit/tree, including all
commits in the update. It never substitutes previous PR evidence or a truncated
file list. Only a nonempty net in-place text change within the same audited
human-facing footprint selects focused documentation. A new/deleted/forced
ref, missing comparison, non-ancestor base, shallow history, mixed or other
unclassified change retains full smoke (a mismatched tested SHA fails).
The focused check uses complete history for multi-commit comparisons.

The separate Coverage workflow retains its PR skip and existing push trigger;
for a push it computes the same decision with the shared selector, and skips
its instrumented build only on positively identified prose. An unavailable
comparison retains full coverage; a decision failure is not a passing coverage
result. Nightly scheduled coverage and manual coverage remain full. Full smoke
also runs weekly (Sunday 04:37 UTC) and is available on demand with `scope=all`;
partial manual dispatch proves only that scope. Release/milestone qualification
continues to require explicit full validation of the exact revision.

Concurrent PR updates still cancel stale PR work. Non-PR smoke and coverage
runs are isolated per run so a subsequent prose push cannot cancel an earlier
full code-change, scheduled, or manual qualification. This can increase work
for successive full pushes; do not treat a later prose check as qualification
of a previous unverified candidate.

For a Windows-only qualification follow-up, dispatch `ci-smoke.yml` at the
corrected branch with `scope=windows-qualification`. This runs the common
source preflight first, then the native and production-wheel Windows jobs
independently, in parallel when runners are available, followed by the aggregate
check. Both jobs have separate 40-minute budgets; the aggregate reports success only if both jobs succeed. The wheel
keeps its clean build and installed consumer; it does not reuse native build
artifacts. The kernel matrix, fast and Linux release jobs are skipped. Use
`scope=kernel-and-configured-tests` for changes to the kernel consumer or configured
CTest validation: it runs the four kernel matrix jobs and the existing Linux
release job that owns the configured inventory and regression tests, while
skipping fast and Windows qualification. The default `scope=all` retains the full
manual workflow; ordinary PRs and main pushes follow their respective candidate
selection rules above. Re-running an old failed job tests its original commit, not
a new fix; record the selected ref and actual run head when validating a
corrected commit.

### Explicit Windows build performance experiments

Manual `scope=windows-qualification` can additionally set
`windows_build_parallelism=2|3|4`. The default remains 2 for all ordinary CI
and manual runs; this input is not a new routine scheduling or compiler policy.
Each clean manual run measures actual configure/build and wheel build phases in
`windows-configure.json`, `windows-native-build.json` and
`windows-wheel-build.json` in the existing verification artifacts. Reports
include return code, elapsed time, actual CMake configuration, commit/tree,
runner image and requested worker count, logical CPUs, peak sampled **system-wide**
physical memory use and average/peak sampled system CPU activity (not per-process
RAM or exact process CPU accounting). Use the same commit/toolchain and repeated
cold runs with 2, 3 and 4 workers; compare elapsed job/phase times, memory, CPU,
queue delay and failures before proposing a routine default change. Normal
Visual Studio native and standard isolated-wheel paths are preserved.

The separately opt-in `windows_build_generator=ninja` uses x64 MSVC with Ninja
Multi-Config for the native build (maintaining Release output/configuration
layout) and Ninja for the independently built canonical sdist wheel. The native
Ninja control and cache trial both configure only Release and explicitly use
Release for CMake compiler checks; this avoids unrelated Debug/PDB-producing
try-compiles without changing the Release target inventory or tests.
`windows_compiler_cache=true` requires that explicit experimental generator
and manual scope. A no-cache Ninja run is available to distinguish generator
effects from cache effects. **A successful Ninja experiment is not evidence of
Visual Studio generator qualification**; the jobs report distinct
`experiment / Windows MSVC Ninja` check names. The same full Windows test and
installed-consumer checks still execute, but ordinary native qualification
continues to use MSVC/Visual Studio. No alternate generator is selected by
PR/main/schedule or full-default manual dispatch.

For each cache-enabled worker, the pinned SHA256-verified MSVC sccache binary
must first demonstrate cold misses, warm hits after deleting the entire fixture
build directory, and dependency rebuilding after editing the shared C/C++
header *without* deleting the warm build directory. English diagnostics are
requested, but a locale setting alone is not proof against the existing
localized `/showIncludes`/Ninja replay defect. This executable test uses the
actual selected generator and fails closed if cached dependencies do not rebuild
correctly; no relaxed dependency checks or automatic fallback mask the failure.
The pinned launcher is assigned through explicit CMake definitions (including
scikit-build-core's PEP 517 settings for the wheel), not environment variables
that leak into CMake try-compiles. The fixture includes an intentionally failing
feature probe and demands zero launcher requests during both configure phases;
native product configure must also show zero requests. Expected platform
probe failures must not distort product-cache statistics. The receipt also
checks actual configured compilers/generator/launcher and meaningful,
error-free real-product cache counters. Native and wheel compiler caches are
separate, preprocessor direct mode must be reported disabled by the cache
server, and only their compiler-cache
directories are retained via Actions cache. No build/dependency tree, archive,
wheel, or qualification result is restored. The wheel still builds from the
verified archive, installs independently, and runs unchanged receipt and
consumer tests.

For a performance analysis, run the same commit/parallelism with Ninja and
`windows_compiler_cache=false`, then cache-enabled cold and warm runs (inspect
restore logs and actual hit/miss evidence; do not assume an initial cold cache).
Repeat with a localized edit and a shared-header edit; verify no changed input
is accepted from stale cache. Compare the two workers separately. Record runner,
compiler/toolchain and dependency identity plus the current job and consumer
results. A green experiment is not approval to turn it on for normal CI or
supported Visual Studio builds.

#### Same-generator Visual Studio/MSBuild compiler-cache trial

CMake's [compiler-launcher property](https://cmake.org/cmake/help/latest/prop_tgt/LANG_COMPILER_LAUNCHER.html)
works for Makefile/Ninja generators, not Visual Studio. The earlier MSVC/Ninja
success does not establish MSBuild tracking, compiler command shape, or
incremental correctness. The sccache/MSBuild launcher limitations are discussed
in [sccache #909](https://github.com/mozilla/sccache/issues/909) and
[#1063](https://github.com/mozilla/sccache/issues/1063). For Visual Studio use
the separate [ccache MSBuild recipe](https://github.com/ccache/ccache/wiki/MS-Visual-Studio):
a SHA256-verified ccache 4.14.4 binary, copied as `cl.exe` in a private
directory outside the compiler installation/PATH, with `CLToolPath` and
`UseMultiToolTask=true` **only on the MSBuild build invocation**. No CMake
launcher, global project settings, alternate generator, file tracker disable,
PDB option change, or source/target/check omission is permitted. The
[CL task](https://learn.microsoft.com/en-us/visualstudio/msbuild/cl-task)
tracker and exact original compiler/linker remain essential. In particular,
`ef_weapon_release_boundary` requires its existing `/FI` dependency fence;
unsupported ccache option/PCH requests may pass through to the real compiler,
but their reasons must be recorded, and the fence is not removed.

With `scope=windows-qualification` and `windows_build_generator=visual-studio`,
independently set `windows_vs_native_compiler_cache=true` and/or
`windows_vs_wheel_compiler_cache=true`. Both jobs and their aggregate still
run; selected experiments report distinct check names, not ordinary
qualification. Settings cannot be combined with Ninja. Normal PR, push,
schedule, and default manual builds retain their unmodified paths.
The wheel receives two separate PEP 517 `build.tool-args` values (the
[scikit-build-core build-only setting](https://scikit-build-core.readthedocs.io/en/stable/reference/configs.html#build-tool-args)),
not CMake configure flags. Repeated pip config-settings and preservation of a
path containing spaces were checked with scikit-build-core 1.2.1, the backend
observed in the previous ordinary Windows wheel run; backend versions may
change, so actual hosted results are still required.

Every selected worker first runs isolated fixtures using the actual default
Visual Studio generator and exact x64 compiler. Fixture sources and build
trees belong to the checked-out workspace, outside the AppData/system TEMP
paths excluded by [MSBuild FileTracker](https://github.com/dotnet/msbuild/blob/main/src/Utilities/TrackedDependencies/FileTracker.cs).
The isolated compiler-cache storage remains outside the source/build trees.
Required evidence includes
zero configure-probe requests (including an intentionally negative check),
three separate C/C++ translation units and distinct tracked object files,
cold/warm clean-tree builds, no-op incremental rebuild, one localized source
edit, a transitive shared-header edit, flags edit, and real linked executable
behavior. Cold and warm response-file invocations with a path containing
spaces must replay `/showIncludes` and reproduce an object that links/runs.
The forced-include fixture must still compile and respond to its header edit,
whether cacheable or passed through. An actual MSBuild Clean must leave the
cache usable. CL read/write/command tlogs must retain individual source/object
and transitive-header dependencies. Hosted Visual Studio 18 MultiToolTask
emits `Microsoft.Build.CPPTasks.CL.read/write.*.tlog` with ordinary
`CL.command.*.tlog`; the gate checks the actual task family (not a mix
with ordinary CL trackers). Tlog layout, response-file handling,
MultiToolTask behavior and tracking on cache hits depend on the hosted
Visual Studio/toolset version; a local parser contract does not prove them.
The experiment fails closed rather than forcing success, including if a new
tracker format needs explicit review. Inspect the partial probe receipt and
build logs when this occurs. All of the fixture's raw tlogs are retained under
`vs-cache-tracking/`; when the first cached build fails its tracker proof,
the diagnostic-only uncached fixture builds with and without MultiToolTask
retain their own tlogs and results. Neither can replace the failed gate.
The real product gate reuses exactly the same MTT tracker-family selector,
excludes configure-only tracking, and retains the product tlogs under
`vs-cache-tracking/product/` before validating counts and compiler fences.

Only each profile's compiler entries under a dedicated user-temporary folder
are restored/saved. The namespace includes profile, compiler/frontend/linker
hashes, runner image, CMake/Python ABI, generator, configuration, verified
launcher, strict local-only preprocessor mode, runner implementation and
build-input hashes. Native and canonical-source Wheel never share entries;
nothing restores build trees, dependencies, sdist/wheel artifacts, launcher,
tool configuration or qualification outputs. No cache entries are saved
unless that profile's existing product compilation, link and full
qualification/installed-consumer checks all pass. The evidence receipts
`vs-cache-probe.json`, `vs-cache-restore.json`, `vs-cache-requests.log`
and the existing measured build JSON expose actual compiler identity,
tracker and flag counts (including the real Native forced include),
per-source requests, cacheable/bypassed fractions and classified aggregate
stats. Errors, unexpected direct/remote activity, unsupported multi-TU
invocations, or absent product evidence fail the experiment.

Compare each profile independently against the ordinary uncached manual
control at the **same actual** generator/toolchain, commit/tree, configuration,
runner image, backend/dependency identity and requested worker count. The
uncached wheel auto-selects its generator: check its recorded actual CMake
identity, not just the dispatch input. If it differs, do not compare without
a separately verified same-generator uncached control. Run cold, warm, and
cross-revision localized-source/shared-header trials; verify the same full
tests and installed artifacts, cache restore identities and actual hits. The
MultiToolTask property may affect effective intra-project concurrency beyond
CMake's worker request; report system-wide CPU/RAM and job/phase times,
including the probe and restore overhead, and do not assume identical
effective concurrency. Neither fixture success nor an unmeasured speedup
establishes deployment readiness. Disable either manual option to roll back
without touching the normal VS route. Routine activation would require
reviewed hosted compatibility and performance evidence, separately for each
profile; this change does not enable it.

### Linux compiler-cache qualification and controlled rollout

For an affected Linux release-only follow-up or compiler performance
experiment, use a manual `scope=linux-release`. This selects the existing
canonical source archive, source preflight, both Linux release workers and
their release aggregate plus the impact and result checks; the standalone
Kernel matrix, Fast and Windows lanes are not evaluated. It is **not** full qualification or a way to narrow an ordinary
PR/main push. Other manual scopes retain their previous native validation
obligations, and default `scope=all` still requires full qualification.

Two independent Boolean inputs, both false by default, are accepted only
with `scope=linux-release`:

- `compiler_cache`: the existing experimental Linux checkout compiler
  launcher, including the configured native test build.
- `wheel_compiler_cache`: the isolated production wheel built by pip from
  the verified canonical source archive. The wheel build tree, wheelhouse,
  and installed-consumer environment remain clean and independent of the
  checkout build. The launcher is passed to the PEP 517 backend using
  `CMAKE_ARGS` to select the fingerprinted GCC driver pair; verify the
  resulting CMake configuration and product source compilation, not just
  a successful compiler identification probe.

Each enabled build runs an isolated GCC/C/C++ CMake/Ninja probe. A clean
cold build must miss twice, a clean warm build must hit twice, a localized
source change committed to a temporary Git repository must hit the unchanged
translation unit and miss the changed one, and shared-header and compiler-flag
changes must miss both. The resulting executables must behave as expected.
Direct mode, dependency mode, inode metadata acceleration and relaxed
checks are disabled; compiler identity is checked by content and preprocessing
is rerun. On ccache 4.x before 4.12, the second preprocessing pass is
explicitly enabled and verified; starting with 4.12 that pass is mandatory,
so the removed setting is not supplied. Directory/option hashing stays strict and no remote ccache storage
or prefix command is allowed. The actual product build must also show
cacheable compilation under the selected launcher. Only compiler-cache
entries are retained: no configuration, build tree, dependency checkout, source
archive, wheel, or test result is restored.

The versioned key separates checkout, wheel, instrumented coverage and CUDA
host profiles. Its policy fingerprint binds runner image/architecture,
compiler and toolchain bytes/version, Python ABI, strict configuration,
and tracked Git build-control files (not untracked CMake outputs from
earlier builds). The exact candidate SHA is appended to a configuration
prefix, whose compatible earlier snapshots may seed a new revision. Ordinary
PRs use the normal `pull_request` cache scope: they may restore trusted
base/default-branch snapshots but their saved entries are scoped to the PR
merge ref and are not a seed for the main branch or other PRs. Main pushes and
scheduled runs can seed the main scope. Each independent Linux worker
saves only its own compiler entries after its successful build and
verification; this may occur even if the other worker fails, and does not
establish release qualification. A failed ordinary restore is logged and its
directory discarded before compiling; a manual cache experiment cannot treat a cache-service
error as a successful trial.

After independently accepting hosted evidence for each profile, maintainers
can enable `EF_LINUX_CHECKOUT_COMPILER_CACHE=true` and/or
`EF_LINUX_WHEEL_COMPILER_CACHE=true` as repository Actions variables. Both
are opt-in; missing/false variables keep existing ordinary PR/main behavior,
and manual trials still follow their explicit inputs. No scheduling, tests,
test selection, archive identity, or installed-wheel checks are reduced.

For each profile, first compare a non-cache control with a cold enabled run
and a clean warm run at the same reviewed revision. Confirm the cold run's
restore receipt (a prefix hit is not cold; use a new namespace or remove the
specific experiment snapshot before claiming a cold run). Then run at a new
revision changing a localized implementation and at a subsequent revision
changing a shared header; use the same configuration prefix and check the
restored key, actual hit/miss counts and unchanged build configuration.
First confirm the non-cache comparison used the same compiler driver pair,
toolchain, ABI and build configuration. Compare compile duration, each Linux
worker's job duration (including probe, restore/save), aggregate completion latency,
runner-minute cost, retained test outcomes, wheel identity receipts and the
installed-consumer behavior. A shorter critical path is not necessarily lower
overall resource usage; evaluate the concurrent path on hosted runs. Do not
infer qualification or speedup from fixture results or a same-revision warm hit alone. The checkout and wheel
`*-probe.json`, `*-restore.json`, `*-stats.tsv` and `*-build.json` files
are retained with Linux verification artifacts. Wheel counters include
configure-time calls, so the wheel build receipt also measures product
sources separately via ccache's statistics log.

Coverage and CUDA remain separate explicit experiments, not routinely
enabled. Dispatch `coverage-baseline.yml` with `compiler_cache=true` for the
Debug/instrumented GCC build. The probe checks `.gcno` restoration, executable
link/run, fresh `.gcda` generation and gcov results on every phase; verify the
actual coverage notes and the maintained full coverage reports/tests before
accepting rollout. Dispatch `ci-cuda-compile.yml` with
`host_compiler_cache=true` to test the pinned GCC host C/C++ toolchain only.
The NVCC path is deliberately not cached; this trial still performs all
existing CUDA device compile and native test-target link checks (no device
runtime execution on the hosted CPU runner). CUDA provisioning uses the
Ubuntu archive's same toolkit/development packages and matching GCC 12
drivers, with APT recommendations disabled (profiling/debugging/GUI and
documentation are not required for compile/link). The log compares the
default and required-only dependency plans, records the actual download
and installed package identities, and times provisioning separately.
Installation is bounded to 45 minutes within a 70-minute job; the extra
budget is for the existing compile and link gates, not a substitute for
measuring provisioning improvement. A device-cache trial requires its
own NVCC/toolkit/architecture/ABI namespace, actual device compilation
counters and cold/warm/cross-revision source/header-change validation, in
addition to the existing compile/link checks. Host-only evidence cannot
establish device-cache correctness. Separate coverage and CUDA evidence
artifacts record the profile's probes, build counters and restore identity.
The existing MSVC/Ninja localized dependency-replay limitation documented
in the root CMake configuration requires separate Windows evidence.

The explicit Linux release and Windows qualification manual scopes additionally
retain `configured-impact-evidence.json` from the configured CMake File API
and CTest inventory. It records the actual declared tracked source ownership,
build-target dependencies, and directly associated test executable targets for
that exact checkout/configuration. It does not retain command arguments or
absolute runner paths. Generated/external/untracked sources and unresolved
relationships are made distinguishable, not interpreted as unaffected.
This is an audit input, not a second dependency registry or a selector: declared
sources do not include the complete preprocessor/header dependency closure,
CMake build-order edges do not establish distribution/runtime consumer closure,
and a configuration does not qualify other platforms. Compare configuration
evidence and complementary compiler dependency/consumer evidence before
proposing any localized Native scheduling reduction. No routine PR/main
validation reduction is activated by these manual evidence scopes.

## 2. Maintained Test and Check Entry Points

- **`tests/smoke/ci_smoke_suite.json`** — Explicit file/node-ID pytest gate executed via `tools/runners/run_pytest_suite.py`. Fails fast on missing paths.
- **`tests/smoke/ci_authoring_qualification_suite.json`** — One explicit affected authoring-owner behavior selection, run by the same maintained runner on Linux release and Windows native qualification with `-m 'not static_check'`. It supplements, not replaces, smoke and the independent common Kernel/JSON probe lanes. Both native jobs upload `authoring-qualification.xml` with individual outcomes and skip reasons. Both production-wheel jobs also run the outside-checkout `authoring_owner_consumer.py`, using the source generator's two manifests strictly as data and recording installed bytes, native extension provenance, neutral owner outcomes and wheel SHA-256 in `installed-authoring-qualification.json`. The two matrix generators are one maintained authoring consumer. Neither optional renderer skips nor opt-in benchmarks are counted as executed passes.

- **`tests/smoke/ci_contract_suite.json`** — Canonical JSON scenario & replay contracts (command chain, route generator, comm/tasking, config, replay, CSG S0/replay) executed via `tools/runners/run_scenario_contract.py`.
- **`tests/architecture/<owner semantic directory>/`** — Structural/behavioral checks (include direction, Python layer boundaries, G4 truth isolation, stochastic draw guard, runtime facade/composition contracts). Select the owner directory, file, or node ID directly with pytest; there is no architecture-wide manifest or registration chain.
- **C++ `ef_test` (`ctest -R ef_test_all`)** — Simulation engine, mission, physics, sensing, damage, stable identity, and pure `native_world_state_codec` round-trip tests. The independent `ef_kernel_test` and `ef_kernel_json_test` executables own foundation/hash and optional JSON behaviors; they are not part of this aggregate.

Root pytest discovery remains `testpaths = ["tests"]`. Retained repository
constraints use the ordinary `static_check` marker; checker/parser negative tests
remain behavior tests. Release CI records source-only checks, configured-build
checks, and behavior tests in separate JUnit files. Generic coverage excludes
`static_check` so structural inspection does not masquerade as product behavior.

The smoke manifest owns behavior selection, not static-check registration. Mixed
modules stay in smoke for their checker behavior, with `-m 'not static_check'`;
static-only files do not belong in the behavior manifest.
For example, runtime-facade header boundaries run through the source-only
`tests/architecture/runtime_facade` selection. The mixed CTest-label module stays
in smoke for explicit-build failure/path resolution tests, while its configured
inventory invariant runs separately after CMake configuration.

To run source-only checks, use `pytest tests/architecture -m static_check
--ignore=tests/architecture/build_system/test_ctest_lane_labels.py`, the non-architecture
static selections in the source preflight, and a deliberately missing
`CMO_BUILD_DIR`. Mixed architecture modules defer native setup until execution.
Do not use
`pytest tests -m static_check` as an isolation guarantee: pytest imports modules
before marker filtering. Mixed modules need function markers; directories do not
confer a test category or CI status. Manual audits remain separate review work.

The Runtime conformance CTest is `runtime_composition_conformance` (target
`ef_runtime_composition_conformance_test`). The independent production-only
Authority case, `runtime_authority_contract_production` (target
`ef_runtime_authority_production_test`), is built by the Authority test target.
`runtime_authority_contract` retains explicit qualification coverage; it is not
the production authority adapter or an alternate admission path.

### External native-candidate specifications

The maintained CMake graph and production wheel do not build or supply the
historical `ef_runtime_candidate_py` extension. Experiment owns the pure
session/adapter contracts, not an implementation of that native candidate.
The existing `python.experiment.native_pilot_comparison` CLI is retained as an
explicitly unsupported external-artifact diagnostic: when the dependency is
absent it exits nonzero before importing the maintained facade or writing any
output; an existing dependency that fails to import is not treated as absence.
A discoverable third-party module is not an approved maintained artifact.
There is no supported installation command, replacement backend, or implicit
fallback to `ef_py` for this capability.

The ordinary `test_*.py` owner tests retain their applicable source-level
contracts. `tests/smoke/ci_smoke_suite.json` selects the retained pure contracts
(`test_native_pilot.py`, `test_runtime_candidate.py`) and the required
import/absence, CLI error-path and discovery checks
(`test_external_candidate_capability.py`). The independent installed-wheel
consumer is `tests/experiment/external_candidate_install_probe.py`; run it
from outside this checkout using a clean wheel-installed environment and
`<wheel-venv-python> -I -B <absolute-path-to-probe>`. It checks package origins,
true module absence and the CLI error path without loading the native facade.
No native execution assertion is implied by these source-only passes.
The independent native specifications retain their original assertions and
parameterizations in two explicit-only files. They are deliberately *not* named
`test_*.py`, so default and directory pytest discovery do not select them, and
no maintained CI suite selects them. The prior paths and new paths are:

| Prior native-dependent nodes | Explicit-only specification |
| --- | --- |
| `tests/experiment/test_native_pilot.py` (10) | `tests/experiment/native_pilot_spec.py` |
| `tests/experiment/test_runtime_candidate.py` (4) | `tests/experiment/runtime_candidate_native_spec.py` |

Each moved node keeps its function name and parameter ID; other nodes remain
in the original files. Verify collection without supplying a candidate:

```bash
cmo_python -m pytest --collect-only -q tests/experiment/native_pilot_spec.py tests/experiment/runtime_candidate_native_spec.py
```

Only if the maintainer separately approves the provenance/scope of an external
artifact, supply it explicitly on the interpreter's import path together with
an appropriate selected `ef_py` build, then select those exact files (omit
`--collect-only`). An explicitly selected missing dependency fails during
fixture setup; an import error from a discoverable artifact propagates, and
neither outcome is a native pass. An execution of those specifications belongs
to that separately reviewed artifact and does not establish maintained
production support or a new execution backend. Do not use these files as
required-lane tests or count their non-execution as native qualification.

Actual configured CTest labels are checked by
`tests/architecture/build_system/test_ctest_lane_labels.py`. Engineering audits
review the actual workflow, configured inventory, and execution evidence; report
those findings separately from behavioral tests and static checks.

The source dependency inventory covers the private `src/` tree, independent
public headers and generated field lists under `include/`, and the standalone
kernel. The public Runtime contract target remains a separate owner from
private DTOs; the source checker rejects a reverse include into private code.
Literal dynamic internal imports that do not resolve to a module or
namespace are reported separately from static imports; deliberately failing
test probes remain visible and are not treated as maintained consumers.
The scanner recognizes direct and unambiguously imported aliases of
`importlib.import_module`, including relative imports with a statically known
package. Conditional compiler search paths, computed names/packages, ambiguous
rebindings, reflective calls and relative `__import__` calls with explicit
globals remain outside this syntactic comparison. This is not a substitute
for runtime import validation. Source CMake and include scanners observe
syntactic dependencies against the accepted architecture; use actual configured
target properties, compiler-observed include dependencies, and link/install
closure as independent build evidence rather than inferring those from a clean
source scan.
Multi-module/file/target SCC detection uses an iterative graph traversal so
long source-dependency chains are not limited by Python's recursion depth.
The existing multi-node cycle and deterministic ordering semantics are unchanged.

### Source-distribution inventory

For migration or release distribution review, inventory the actual backend-built
source archive against its exact source revision:

```bash
python -m tools.architecture.source_distribution_inventory /path/to/source.tar.gz --revision <commit>
python -m pytest tests/architecture/build_system/test_source_distribution_inventory.py
```

The inventory reads archive members without extraction and compares regular-file
bytes and executable modes with Git objects, not the current working tree.
It reports missing tracked paths, additional archive files (including generated
package metadata), and changed included files separately. A missing or changed
tracked file produces a nonzero exit; even intentional omissions need a
distribution disposition rather than being inferred safe from ignore rules.
The command's success is not release or distribution qualification: review
additional files and supported data obligations, then build from a fresh
extraction, install the resulting production wheel in a clean environment and
verify the applicable installed-package contracts from outside the checkout.
The smoke suite exercises the inventory itself using small synthetic archives.
A dedicated Linux job builds one canonical source archive with the real
backend, verifies it, and publishes its unchanged bytes and Git/SHA-256 receipt
in the same workflow run. The producer requires a clean tracked Git tree and
materializes the selected revision's regular Git blobs and modes into a fresh
stage outside the checkout before invoking the backend; no ignored or untracked
worktree files, checkout filters, or Git archive export transformations enter
that input. Unreadable or unsupported objects fail the producer, and the
existing production inventory must still pass on the backend's output. Direct
backend or `python -m build` calls in a working tree are not the qualified
producer. Both full-checkout packaging lanes consume the canonical artifact
and repeat the strict inventory through the staging driver:

```bash
python -m tests.architecture.build_system.repository_only_sdist_probe /path/to/source.tar.gz --revision <commit>
python -m tests.architecture.build_system.sdist_wheel_stage --stage /outside/checkout/source-stage --receipt /outside/checkout/source-stage.json
python -m tests.architecture.build_system.sdist_wheel_stage --stage /outside/checkout/consumer-stage --receipt /outside/checkout/consumer-stage.json --source-archive /path/to/source.tar.gz --source-receipt /path/to/source-archive-receipt.json
```

This checks that tracked omissions are exactly the individually adjudicated
repository-only paths shared with the installed wheel qualification. It
rejects an unadjudicated omission, included tracked-byte or executable-mode
drift, and unexpected additions beyond backend-generated `PKG-INFO`; positive
source build controls must also remain present and the full inventory is
recorded. It does not change the generic inventory command's nonzero exit
for tracked omissions. A repository-only verification fixture retains its
checkout verification obligation even when absent from both distributions.
After the strict inventory passes, the same archive is extracted in a fresh
temporary directory. From a separate working directory, an isolated Python
interpreter (`-I -S -B`) imports every common composition module and exercises
representative value, path, identity and byte contracts. The receipt records
the actual module origins and rejects non-stdlib/non-composition imports.
A copy of the maintained standalone CMake consumer builds against the
extracted kernel with JSON, kernel tests and dependency fetching disabled;
the positive executable and existing negative include/link CTest cases run
without a source-checkout fallback. These archive checks supplement, rather
than replace, the existing checkout-based kernel and conformance jobs.
The negative-build checker captures child output with `ENCODING NONE`: nested
MSVC build output may already be UTF-8, and a second codepage conversion can
consume an ASCII header character after a localized quote. It still requires
the exact named header/symbol, expected error category, failed negative build
and successful positive build; encoding preservation changes none of these
conditions.
These standalone probes are deliberately narrower than native/domain
qualification. The staging receipt identifies the exact archive, Git tree and
fresh extraction. Both production wheel jobs build that extracted source root,
not the original checkout. The archive admits only the exact 33 adjudicated
repository-only omissions; this is not a wildcard exclusion policy.
The artifact handoff checks the producer's exact Git revision/tree and archive
SHA-256 before extraction. Windows qualifies a wheel built from this canonical
archive; it does not claim Windows-native sdist generation. The backend reads
filesystem executable modes, which a Windows checkout does not preserve. No
archive rewriting or executable-mode waiver is applied. The narrow producer
runs for every manual dispatch scope so Windows-only qualification does not
depend on the full Linux release job.

The subsequent production wheel lane uses
`python -m tests.architecture.build_system.wheel_archive_probe <wheel> --revision <commit> --source-archive <source.tar.gz>`
before installed qualification. It checks the wheel's complete regular-member
RECORD (SHA-256 digest and size, duplicate and unsafe member rejection), all
installed bytes under `python/`, `gym_envs/`, `examples/config/` and `scenarios/`
against the exact Git revision, the license, platform-matched extension/private
backend pair, generated metadata, and the same exact repository-only resource
absence set. Unexpected members fail qualification. This static receipt is not
an installed-runtime acceptance claim. After
installing the wheel without dependencies in a clean venv, the same common
contract probe runs with `-I -B` from outside the checkout, binds installed
distribution direct-URL archive provenance to the verified wheel's SHA-256,
checks the complete installed source/resource and native artifact receipt, and
records common module origins. Existing native/domain, lifecycle and authoring
consumers then run separately against the installed wheel. The authoring
consumer compares installed and wheel bytes with the verified sdist extraction,
not a working checkout whose text bytes may be converted by Git on Windows.
The exact three-way byte assertion remains required; line-ending normalization
is not a substitute for checking the actual build input.
It also checks Environment projection and adjacent private-backend bytes;
on Linux it verifies the actually loaded backend path. Neither an archive
receipt nor a common-only probe substitutes for these runtime gates.

The source authoring suite additionally compares the compiled
`ef_environment_fixture_data_probe` output with the Python literal mirror and
independently pinned Eastern originals. Build that test-only target along with
the normal source bindings. Synthetic Ground terrain bytes are registered only
on the raw source-test module with `BUILD_TESTING=ON` and
`EF_PRODUCTION_FACADE_ONLY=OFF`; that module is excluded from installation.
Diagnostics, non-testing and production builds do not register the adapter.

## 3. Local Build & Verification Commands

### Linux (including GPU build hosts such as HEI)

Install CMake, Ninja, a C++20 compiler and the test/lint dependencies above.
Pin `.venv` Python explicitly when the host has multiple Python installations:

```bash
source .venv/bin/activate
cmake -S . -B build-workshop -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -U 'Python*' \
  -DPython_EXECUTABLE="$(pwd)/.venv/bin/python" \
  -DPython_FIND_VIRTUALENV=ONLY -DEF_BUILD_DIAGNOSTICS_BINDINGS=ON
cmake --build build-workshop --target ef_core ef_py ef_py_diagnostics ef_test \
  ef_kernel_test ef_kernel_json_test \
  ef_environment_terrain_point_test ef_environment_fixture_data_probe ef_runtime_contracts_compile_test \
  ef_runtime_identity_artifacts_test ef_runtime_authority_contract_test ef_runtime_composition_conformance_test --parallel 2

# Source-only artifact graph and independent JS qualification oracle
python -S -B -m tools.maintenance.runtime_composition_artifacts check
node --test tests/composition/authority_oracle.test.mjs

# Native C++ tests
ctest --test-dir build-workshop -L fast --output-on-failure --no-tests=error
ctest --test-dir build-workshop -R '^ef_test_all$' --output-on-failure --no-tests=error

# Combined registry consumers and diagnostic binding cold/reinitialization probes
mkdir -p verification-results
CMO_BUILD_DIR="$PWD/build-workshop" python -I -B tests/runtime/bindings/registry_lifecycle_qualification.py --junit verification-results/registry-lifecycle.xml
CMO_BUILD_DIR="$PWD/build-workshop" python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics --normal-only
CMO_BUILD_DIR="$PWD/build-workshop" python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics
CMO_BUILD_DIR="$PWD/build-workshop" python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics --removal-only

# Python smoke, contracts, architecture guards, and lint
source tools/maintenance/cmo_env.sh
cmo_env_validate
cmo_python -m pytest tests/architecture/information_state -q
cmo_python tools/runners/run_pytest_suite.py --suite tests/smoke/ci_smoke_suite.json --pytest-args -m 'not static_check'
cmo_python tools/runners/run_scenario_contract.py --suite tests/smoke/ci_contract_suite.json
cmo_python -m ruff check .
```

### Windows Qualification (PowerShell)

Use an installed Visual Studio / Build Tools with Desktop development with C++,
an x64 Windows SDK, CMake, Python 3.12, Node.js 22 (for the independent Authority
oracle), and an x64 MSVC Developer PowerShell. Let CMake discover
the installed Visual Studio generator rather than requiring a particular major
version. This is the multi-config Visual Studio path, not Ninja: build and CTest
both select `Release`.
Run from the repository root in a fresh shell without inherited `PYTHONPATH`.
Use a fresh build directory when verifying the target closure, so old executable
files cannot conceal an omitted target. The build and test selections below
follow the `windows-native-qualification` job in `.github/workflows/ci-smoke.yml`;
check each command's exit status before proceeding. They reproduce the local
native checks, not the hosted job's artifact publication or the parallel wheel
qualification. For the full hosted qualification, dispatch that workflow with
`scope=windows-qualification` and require both Windows jobs and their aggregate
to pass.
The standalone `ef_kernel_test` and `ef_kernel_json_test` executables register
`kernel_core` and `kernel_json` with fast/nightly labels, not qualification.
Neither qualification CTest selection nor the producer/fault/binding/authoring
checks below consumes those executables. Their redundant build is omitted here;
the actual kernel libraries still build as dependencies of integrated targets.
The independent kernel matrix, Linux release, fast and nightly builds retain
all their existing kernel obligations and selectors.

```powershell
py -3.12 -m venv .venv
$python = (Resolve-Path .venv\Scripts\python.exe).Path
& $python -m pip install -r requirements/test.txt -c requirements/constraints-smoke.txt

cmake -S . -B build-windows-qualification -A x64 `
  -DBUILD_TESTING=ON -DEF_BUILD_DIAGNOSTICS_BINDINGS=ON "-DPython_EXECUTABLE=$python" -DPython_FIND_VIRTUALENV=ONLY `
  "-DCMAKE_POLICY_VERSION_MINIMUM=3.5" -DEF_FETCHCONTENT_REVALIDATE_PINS=OFF
cmake --build build-windows-qualification --config Release --parallel 2 `
  --target ef_composition_lifecycle_test ef_backend_provider_migration_test `
  ef_composition_evidence_test ef_runtime_composition_conformance_test `
  ef_runtime_contracts_compile_test ef_runtime_identity_artifacts_test ef_runtime_authority_contract_test `
  ef_py ef_py_diagnostics ef_test ef_native_system_fault_probe ef_environment_fixture_data_probe

# Check the actual Runtime artifact graph and independent oracle.
& $python -S -B -m tools.maintenance.runtime_composition_artifacts check
node --test tests/composition/authority_oracle.test.mjs

# Inspect the configured selection, then actually execute it.
ctest --test-dir build-windows-qualification -C Release -L qualification --show-only=json-v1
ctest --test-dir build-windows-qualification -C Release -L qualification --output-on-failure --no-tests=error

# Authority and passive identity artifact contracts carry the fast label, not qualification.
ctest --test-dir build-windows-qualification -C Release `
  -R '^(runtime_authority_contract(_production)?|runtime_identity_artifacts|runtime_identity_artifact_handoff)$' --output-on-failure --no-tests=error

# Actual stdlib producer → native conformance (not inferred from fixtures).
$env:CMO_BUILD_DIR = (Resolve-Path build-windows-qualification).Path
& $python -m pytest -q --confcutdir=tests/architecture `
  tests/architecture/composition/test_runtime_producer_vertical_slice.py

# Independent native-fault qualification, not implied by CTest success.
$env:CMO_BUILD_DIR = (Resolve-Path build-windows-qualification).Path
$env:PYTHONPATH = Join-Path $env:CMO_BUILD_DIR 'Release'
& $python -m pytest -q --confcutdir=tests/architecture `
  tests/architecture/composition/test_native_failure_qualification.py
Remove-Item Env:PYTHONPATH

# True cold import, combined registry consumers, and unsupported reinitialization.
New-Item -ItemType Directory -Force verification-results | Out-Null
& $python -I -B tests/runtime/bindings/registry_lifecycle_qualification.py --junit verification-results/registry-lifecycle.xml
& $python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics --normal-only
& $python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics
& $python -I -B tests/runtime/bindings/binding_lifecycle_probe.py --repo-build --module ef_py_diagnostics --removal-only
& $python -m pytest -q tests/experiment/test_native_pilot.py tests/experiment/test_runtime_candidate.py tests/experiment/test_external_candidate_capability.py

# Maintained authoring qualification is a separate required native selection.
& $python tools/runners/run_pytest_suite.py `
  --suite tests/smoke/ci_authoring_qualification_suite.json `
  --pytest-args -ra -m 'not static_check' --junitxml=verification-results/authoring-qualification.xml
```

`EF_FETCHCONTENT_REVALIDATE_PINS=OFF` requires CMake 3.27 or newer; CI uses it to
avoid repeated updates of unchanged pins. On older supported CMake versions omit
that option. Smoke uses `EF_KERNEL_SHALLOW_FETCH=ON` for the selected Fast
job and all four Kernel matrix builds/consumers. Manual `all` and
`kernel-and-configured-tests` scopes use the same policy by default;
`kernel_exact_fetch=false` explicitly selects the original acquisition for
control/rollback. Scopes without these jobs retain their existing path.
The option acquires only the exact JSON/doctest commits, checks the existing
CMake pin and cleanliness contract, and preserves gate selection and deadlines.
The aggregate also checks each Kernel row's actual generated acquisition mode
against the selected candidate. Other build lanes and local CMake defaults
are unchanged. See [Kernel dependency acquisition](../../../native/kernel/README.md)
for disconnected/dirty-checkout behavior.
Source/diagnostic bindings are used for these native tests; the
production facade-only wheel is a distinct build mode, not a substitute.

The parallel `windows-wheel-qualification` job builds that production wheel
separately, installs it in a fresh external venv, and runs `python -I` with
direct `import ef_py` before any repository bootstrap. It checks the adjacent private backend DLL against the
wheel bytes and exercises facade-owned snapshot/branch operations without raw
engine/GPU bindings. Both hosted wheel lanes also require the standalone
`binding_lifecycle_probe.py --installed` and `external_candidate_install_probe.py`
with `python -I -B` from outside the checkout, before installing extra test dependencies.
The lifecycle probes validate ordinary import identity and deterministic rejection of
forced reinitialization, plus actual collectability after removing the module
cache entry alone (`--removal-only`), including subprocess exit and stderr.
The combined source
selection preserves the original registry/owner consumer cases. Neither source
artifacts nor mock-only checks replace the installed checks. The wheel build frontend selects an available generator and
compiler automatically; no Visual Studio version or generator platform is forced
onto the evolving hosted image. Windows packages the DLL beside the extension;
Linux retains `lib/` with `$ORIGIN/lib` RPATH. Build-directory overrides,
caller-added DLL paths, and a source-tree import do not establish
installed-package correctness.

After this setup, optional broader local Python checks use the same build:

```powershell
.\tools\maintenance\cmo_env.ps1 validate
.\tools\maintenance\cmo_env.ps1 python -m pytest tests\architecture\information_state -q
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_pytest_suite.py --suite tests\smoke\ci_smoke_suite.json --pytest-args -m 'not static_check'
.\tools\maintenance\cmo_env.ps1 python tools\runners\run_scenario_contract.py --suite tests\smoke\ci_contract_suite.json
& $python -m pip install ruff -c requirements/constraints-smoke.txt
& $python -m ruff check .
```

With a linked worktree, select an external build directory and its interpreter
explicitly (`CMO_BUILD_DIR`, and `CMO_PYTHON` for the helper); do not import a
module compiled from a different source revision as evidence for this checkout.

## 4. Retained Coverage Evidence

The scheduled coverage job uses the same core test requirements as smoke, plus
`gcovr`; `coverage` is also required by the coverage-runner regression in the
core test input. Its Python selection excludes classified static checks and is
a bounded behavior sample, not a second smoke manifest, a full-suite qualification, or a claim that
all native/training dependencies are installed:

```bash
CMO_BUILD_DIR=build-coverage .venv/bin/python tools/runners/measure_test_coverage.py \
  --pytest-paths tests/runners tests/tools tests/support tests/runtime/core tests/content \
    tests/architecture/information_state \
    tests/architecture/runtime_contracts \
  --cpp-object-dir build-coverage --output-dir coverage-reports \
  --pytest-args -m 'not static_check'
```

This selection includes behavior of infrastructure tools, parsers and checkers
as well as runtime/content behavior; it is not all product behavior. Static-only
runtime-facade inspections are not coverage inputs. The smoke selection includes
coverage-runner regressions and explicit CTest-build path negative tests; its
marker exclusion leaves configured-inventory checks to their separate static
invocation. Coverage sampling deliberately overlaps smoke but runs in its own
instrumented job, not as a second execution in the release lane.

Build the native targets in a fresh GCC coverage directory first, using the
same interpreter that owns the reporting/test dependencies. Require atomic
GCC profile updates for both C and C++ in every Coverage mode, including the
optional compiler-cache probe and build verification. Native simulation and
Python-driven native workers may update the same instrumented counters
concurrently; explicit atomic updates avoid relying on implicit thread
compiler flags. This is instrumentation correctness, not a coverage exclusion,
and does not change the report scope, test selection or thresholds:

```bash
cmake -S . -B build-coverage -G Ninja -DCMAKE_BUILD_TYPE=Debug \
  -DBUILD_TESTING=ON -DEF_KERNEL_BUILD_TESTS=ON -DEF_KERNEL_WITH_JSON=ON \
  -DPython_EXECUTABLE="$(pwd)/.venv/bin/python" \
  -DCMAKE_C_FLAGS="--coverage -O0 -g -fprofile-update=atomic" -DCMAKE_CXX_FLAGS="--coverage -O0 -g -fprofile-update=atomic" \
  -DCMAKE_EXE_LINKER_FLAGS="--coverage" -DCMAKE_SHARED_LINKER_FLAGS="--coverage"
cmake --build build-coverage --target ef_core ef_py ef_test ef_kernel_test ef_kernel_json_test --parallel 2
ctest --test-dir build-coverage -L nightly \
  -R '^(ef_test_all|kernel_core|kernel_json)$' --output-on-failure --no-tests=error
```

The aggregate retains the simulation suites; the separately registered
`kernel_core` and `kernel_json` execute the relocated hash/foundation and optional
JSON tests. Other focused `ef_test` selections would repeat aggregate cases for
the same report. The kernel tests retain their fast label and also carry nightly.
The fast workflow builds its five selected test targets, including the two
kernel executables, not the full `ef_test` target. All CI CTest invocations fail
when their selection is empty; configured-inventory checks verify that the
nightly selection includes the independent executables.

### Manual native Coverage sharding experiment

The aggregate's serial execution was the dominant CTest cost in the observed
baseline (540.94 s out of roughly 541 s); adding CTest parallel jobs alone
cannot split that one test. The new **manual-only** `cpp_test_mode` dispatch
input in `coverage-baseline.yml` defaults to `serial`. Main pushes, scheduled
runs, and ordinary/manual serial runs continue to execute the original CTest
command above. There is no repository-variable rollout or implicit fallback.

* `sharded`: experiment with two aggregate processes (the same conservative
  CPU budget as the instrumented build). The configured nightly selection
  must be exactly the original three unwrapped CTest suites, with their
  original working directories. Discover all doctest case identities
  including disabled/skipped cases, verify the ordinary active selection, and
  partition contiguous whole source files deterministically to minimize the
  larger estimated execution time. The checked-in
  `tools/runners/ci_coverage_timing_hints.json` is a non-authoritative
  scheduling profile from a successful hosted compare (serial doctest XML
  `OverallResultsAsserts.duration`, summed in microseconds per source file).
  Scale measured per-file mean time by the current active count; new files
  use the global measured mean, and skipped-only files retain membership.
  Discovery, not the profile, determines the full selection. No tests or
  source paths are selected from the timing profile. Both kernel suites
  remain whole and execute in their original order after the aggregate. Per-shard XML proves exact active and
  skipped case identities/statuses/multiplicity and the original relative
  order of cases inside that shard. Not one test case is allowlisted away.
  The configured positive CTest timeout must agree between CMakeCache.txt
  and DartConfiguration.tcl. Both aggregate shards share a single elapsed
  deadline for the original aggregate's timeout (not a fresh budget per
  shard); each separate kernel retains the original per-test timeout.
  Discovery processes are also bounded. Expiry or configuration drift
  fails the experiment without publishing partial profiles as successful.
* `compare`: first run the literal original CTest command (default reporter
  and environment); then run the same unpartitioned executables with the XML
  reporter to observe case results, assertion counts and nested subcases;
  finally execute the sharded experiment. Require the unpartitioned XML
  control and the sharded result to each match the original CTest control's
  native-only gcovr file inventory and covered/uncovered lines, branches,
  functions and blocks; raw hit counts may differ as process startup repeats.
  Also require exact per-suite execution data ownership, case identities,
  status, assertion counts and subcase multiplicities between the XML control
  and the sharded result. A mismatch or failed/partial test/report fails the
  experiment. For complete but unequal gcovr reports, finish collecting
  all three pairwise coverage comparisons (including serial vs sharded)
  before failing the experiment; an invalid report or execution failure
  still aborts immediately. No coverage identities are exempted, and a
  successful sharded run cannot override a failed serial control. Comparison does additional work and has a manual-only 90-minute
  timeout rather than the ordinary lane's 45 minutes; it is not a speed test.

Each experimental process has a separate temporary directory and
`GCOV_PREFIX`. Discovery profiles are discarded, not counted as test coverage.
Run only on a fresh instrumented build: no pre-existing `.gcda`, ambient gcov
redirection or external composition parity output path. Every retained
profile must map to a build-owned `.gcno` and aggregate shards must have
identical object inventories. The matching GCC `gcov-tool` merges completed
profile trees sequentially, validating the exact union of object paths before
publishing merged `.gcda` beside original notes. No simultaneous writes to
one counter tree. The normal Python coverage step can then accumulate
additional native hits in that tree. Its paths, marker selection, reporting
commands, thresholds, and the separate **Naval long-running scenario and
policy regressions** stay unchanged in every mode.

The existing `coverage-baseline-reports` artifact gains a
`cpp-test-execution/` subdirectory for experiments: CTest configuration,
doctest inventories and per-process XML/logs, toolchain/checkout identity,
profile manifests, phase/discovery/merge durations, timing-hint provenance,
unknown source paths, measured-weight estimates for both the selected split
and the count-based reference split, and (in compare mode) all
three native-only gcovr reports plus explicit presence parity verdicts. The
normal root-level report filenames and contents continue to be generated by
the retained runner. For speed assessment, compare discovery plus sharded
phase wall time (including merge/publish) against the literal CTest control;
compare-mode total wall time includes two extra controls/report scans.
Manual dispatches also retain `runtime-evidence/{native,reports,naval}.json`
and separate phase measurements for the CTest, XML serial and sharded
controls. These include monotonic wall time, self/reaped-child user and
system CPU time, Linux cumulative per-process maximum RSS (not the aggregate
simultaneous RSS), CPU model/affinity, global CPU ticks/pressure and cgroup v2
local/ancestor CPU quota, throttling and memory counters when available.
Missing host counters are recorded as null; abrupt job cancellation may
leave only the start record. They are diagnostic evidence, not substitutes
for any successful completion, report or parity gate. The original commands,
process environment, timeout owner and exit status are preserved, and
ordinary push/scheduled runs do not use the measurement wrapper.
The separate manual `omit_external_flecs_counters` experiment (default false)
keeps the exact atomic GCC instrumentation for every other translation unit
and all existing test/report selections. Only the external `ef_flecs` C
amalgamation, whose files are outside the retained project gcovr selectors,
receives the two counter-disable flags. The C driver shorthand is spelled
as its equivalent `-fprofile-arcs -ftest-coverage` so the external override
actually takes effect; C++ keeps the original flags. The experiment verifies all actual
compile commands, notes for built objects, the one excluded object and its
Ninja header dependency graph; project Flecs consumers remain instrumented.
The compiler-cache experiment is not combined with this mode. Compare
all-counter and external-only-excluded runs' complete project identities
and test outcomes before considering adoption; a missing or changed project
coverage identity is a failure, not a permitted exclusion.
The follow-up `optimize_external_flecs=true` manual trial requires the
explicit external counter option. It changes only the omitted external C
amalgamation to `-O2`, keeping Debug assertions, project `-O0`, atomic counters,
and all tests/report gates unchanged. Actual compile-command audit rejects
optimization of project sources or an unrequested external flag; this is not
a change to the normal build or a waiver of strict parity.

A green `sharded` dispatch alone is **not a parity qualification** even though
it retains the existing job/check name. Before any default-path change, run
hosted `compare` on the exact candidate with cache disabled, then separate
complete `serial` and `sharded` dispatches on that same checkout and toolchain.
Compare their final root-level gcovr covered/uncovered identities, Python JUnit
identities/statuses and coverage reports, Naval regressions, peak resource
usage and total job/step wall times. Re-run to establish repeatability and a
meaningful speedup; file timing hints may drift and multiple process
initialization or resource contention may offset any gain. Refresh hints only
from a complete successful compare run: sum the active serial aggregate XML
case durations by repository-relative filename, retain active counts, and
record run ID, checkout, toolchain, instrumentation flags and report path.
Compare both predicted and observed balance before adopting a refreshed
profile; the source inventory and every parity check are independent of hints.
Local fixtures validate the algorithm and GCC merge, not full product parity or hosted speed.
Keep the ordinary serial path until the evidence warrants a reviewed rollout.

The runner executes `coverage run -m pytest` with the active interpreter and
direct paths, without routing through the smoke runner. Existing `--suite` usage
remains supported and defaults to the smoke manifest when no selection is given;
it is mutually exclusive with `--pytest-paths`. Put `--pytest-args` last.

Python emits text/XML/JSON reports; C++ emits all three formats from one gcovr
scan of the specified object directory. By default gcovr retains the existing
`src/` production scope and includes `native/kernel/`, excluding `src/tests/`,
`native/kernel/tests/` and the example `native/kernel/consumer/`. The kernel
implementation and public headers, including its migrated hash, are therefore
report inputs rather than disappearing at the source filter. Upstream dependency
trees are outside these roots. Repeated explicit `--gcovr-filter` or
`--gcovr-exclude` options replace that family's defaults. Metadata records the
effective source filters/exclusions, selection and command statuses. Python
must report executed source lines and at least one passed or
failed test outcome from the same invocation's JUnit report. Imports during
all-skipped or collection-only selections are insufficient. C++ requires `.gcno`
instrumentation, `.gcda` execution data, and executed lines after source filters.
CMake compiler-identification probes are excluded from the raw-object scan;
other gcov/tool errors remain failures rather than being suppressed wholesale.
Reports from reused C++ object directories may include cumulative `.gcda` data;
the reporting command alone does not establish fresh execution.

`--skip-unavailable-reports` is for explicit local diagnostics: missing tools or
instrumentation are recorded as unavailable, not successful coverage. It does
not turn missing execution data or zero-hit reports into success. Likewise,
`--allow-test-failures` tolerates pytest assertion failures (exit 1) only, not
collection errors, invocation errors, or zero collected tests. CI uses neither
option. Review skip reasons for optional benchmarks separately from coverage.

## 5. C++ Formatting & Code Hygiene

- Run `clang-format --dry-run -Werror` on changed `.cpp`, `.h`, and `.hpp` files,
  including public headers outside `src/`, as selected by the release workflow.
- Run `.venv` Python with `-m ruff check .` for the repository lint gate; a focused
  lint selection should be reported as focused, not as the whole gate.
- Prefer adding new scenario regressions as JSON contracts under `tests/contracts/` and running them with `tools/runners/run_scenario_contract.py`.
