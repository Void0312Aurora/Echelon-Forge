# Release Preparation Checklist

Language: English canonical; [Chinese companion](release_preparation.zh.md).

Document kind: `howto`
Lifecycle: `maintained`
Canonical: `docs/guides/engineering/release_preparation.md`
Owner: `engineering/release`

Use this checklist for an owner-selected development snapshot or preview
release candidate under the [Release and Dependency Policy](../../specifications/engineering/release_and_dependency_policy.md).
It is a candidate preparation task, not an ordinary PR gate, scheduled
publication workflow, or obligation to publish. A dry run must not create a
public tag, release, or package publication.

Keep a candidate-specific packet outside the checkout while collecting the
results. Record the final decision and evidence in the existing issue/review
or approved release record, rather than committing transient logs or adding a
parallel status database. For each check record the actual command/run, result
(pass, fail, not evaluated, or not applicable with rationale), and applicable
evidence reference. A required check that failed, is unavailable, or has not
been evaluated holds publication; it is not a passing or waived check.

## 1. Select and identify the candidate

- [ ] Identify the release owner, intended category, comparison base and
  artifact set (source-only is allowed; do not imply binaries or an SDK).
  Declare intended platforms, dependency/usage scope, concrete compatibility
  obligations and known limitations. Distinguish experimental or same-build
  interfaces from explicitly supported external contracts; a development
  snapshot is not a stable or long-term-support release.
- [ ] Assemble the candidate note using existing PRs, issues and owning
  contract documents for the canonical [CHANGELOG](../../../CHANGELOG.md).
  A dry-run-only draft may remain in the packet without adding a software-release
  entry; record it as a draft, not an approved publication note. The note covers
  user-visible changes, compatibility
  breaks and affected consumers, migrations or unsupported transitions,
  dependency policy changes, known residuals and exclusions. The existing
  [release-prep prompt](../../../.github/codex/prompts/release-prep.md) is
  available through manual `codex-action` dispatch, `mode=release-prep`, with
  `target_ref` selecting the candidate. Verify the draft against the actual
  checked-out SHA, not the dispatch ref/SHA. Treat its output as a draft, not a
  validation result or authority to publish.
- [ ] For publication, place the reviewed note in the change log and freeze it
  and other required source changes before qualification. For a dry run pin the
  actual source independently of the draft. From a clean tracked checkout,
  record its exact SHA and tree
  (`git rev-parse HEAD HEAD^{tree}`), status, and intended comparison base.
  Re-read `CMakeLists.txt` and `pyproject.toml` at that revision; confirm their
  versions agree, or attach the release-owner-approved version exception to
  the note. Record the actual Python distribution name and version; the
  version string alone establishes neither publication nor compatibility.
  No subsequent source, note or packaging edit may inherit another revision's
  qualification evidence.

## 2. Qualify the exact candidate through existing gates

- [ ] Follow the maintained [Testing and CI Guide](testing_and_ci.md) and
  [ci-smoke workflow](../../../.github/workflows/ci-smoke.yml). Obtain complete
  applicable qualification on the exact candidate, using the existing full
  `scope=all` manual smoke dispatch at a trusted owner-controlled ref as
  needed. Verify the actual run's commit/tree, aggregate selection, all required
  completed jobs, and receipts, not just a green check name or the branch's
  current tip. The maintained full scope includes source preflight, canonical
  source archive, the Kernel matrix, Fast, Linux release/wheel and Windows
  native/wheel qualification. Retain existing Coverage, CUDA and specialized
  validation obligations wherever applicable; record their actual scope and
  outcome. A focused manual scope, a documentation-only check, a previous
  revision, or an experiment is not full qualification.
- [ ] Record the actual OS/architecture, interpreter, compiler/toolchain,
  relevant dependencies and resolved environment, configuration, run IDs,
  commands, test receipts and actual skips or failures. Document OS or
  capability claims only for the validated scope; an optional dependency
  declaration or smoke constraints file is not a full environment lock.

## 3. Bind the proposed artifacts to verification

- [ ] Obtain the unchanged backend-built source archive and
  `source-archive-receipt.json` from the existing
  `verified-source-archive` CI artifact, or produce them for a scoped local dry
  run with the maintained
  [source-distribution staging commands](testing_and_ci.md#source-distribution-inventory).
  The maintained producer requires the exact clean tracked candidate and
  isolates its Git blobs from untracked and ignored worktree contents before
  invoking the backend (see the staging guide). A direct backend call in a
  checkout is not this producer. If materialization or inventory fails,
  preserve the failure and correct the cause before retrying; never bypass
  or loosen its checks.
  The exact inventory/adjudicated omission checks must pass; bind the archive's
  SHA-256, source commit/tree and retained receipt. A GitHub automatically
  generated source ZIP/TAR or checkout build is not the verified distribution.
- [ ] Check the handoff and actual fresh extraction of the same archive on
  each maintained production-wheel path, including the existing standalone
  consumers, wheel archive integrity, clean outside-checkout installs,
  installed common, runtime, lifecycle and authoring consumers, and the
  existing verification artifacts. Follow the current workflow and guide
  rather than substituting a new distribution script or abbreviated check.
  A passing source inventory alone does not qualify installation or runtime.
- [ ] List proposed distributable files, exact filename/type, SHA-256,
  originating validated run, candidate commit/tree, platform/ABI where
  applicable and the matching validation receipt. For binary delivery, retain
  the *same bytes* of each actually verified wheel/binary from the qualifying
  execution and check its hash against the verification receipt before
  publication. The existing wheel verification-result artifact is evidence,
  not necessarily a retained downloadable wheel. If those bytes cannot be
  retrieved from the qualifying execution, do not attach a rebuilt or
  differently sourced binary as qualified; omit binary delivery or perform
  and retain a new complete applicable qualification of the intended bytes.
  Source-only delivery does not reduce the existing full candidate gates.

For a local scope demonstration, the guide's canonical sdist staging driver
produces an archive and receipt from a clean tracked Git checkout and verifies
a separate fresh extraction with the producer's hash. Keep output in fresh
directories outside the checkout and use the maintained smoke dependency
environment. This can be useful candidate evidence but does not authorize
distribution.

## 4. Review the artifact-specific license and provenance

- [ ] Apply the [third-party and asset gate](../../specifications/engineering/release_and_dependency_policy.md#third-party-and-asset-gate)
  to the actual artifact membership, starting with the existing inventory and
  [license](../../../LICENSE) and
  [third-party notices](../../../THIRD_PARTY_NOTICES.md). Review native
  dependencies, Python dependencies and redistributed source, models, data,
  media, scenarios, retained records and generated/downloaded/converted
  material against their owning provenance and redistribution terms. Record
  applicable attribution, evidence pointers and reviewer dispositions.
- [ ] Record each incompatible, unclear or missing permission/attribution
  item as a blocker to the proposed artifact, or resolve it through an
  approved, documented exclusion at the existing package boundary. Confirm
  exact actual omissions against the maintained distribution controls.
  Requalify changed candidate bytes and inventory; no new wildcard omission,
  license waiver, or claim of clearance based only on repository license is
  allowed.

## 5. Decide, retain, and (only if authorized) publish

- [ ] Summarize the candidate's category/identity, comparison base, artifact
  list and checksums, version result, **actual** qualifying receipts,
  declared support scope, change-log entry, license/provenance decisions,
  known residuals and blockers. Record explicit owner disposition of each
  required check. A dry run ends with a packet and a decision, not a public
  release. If any required result is missing or failed, the decision is hold,
  even for a source-only snapshot.
- [ ] If the release owner separately approves publication, ensure each
  release ref resolves to the qualified commit; verify the retained artifacts
  against the packet again. Use the existing release mechanism in a trusted
  owner-controlled context; do not expose publication permissions or secrets
  to external PRs. GitHub release metadata identifies channel, exact commit
  and artifacts, qualification/provenance evidence and limitations, and links
  the change-log note at that revision. Do not rewrite historical evidence or
  infer stable/LTS/support commitments. Tag creation or merging to main is
  not automatic publication authorization.

Keep development on the normal mainline, review and CI process regardless of
whether any snapshot is ready. Update the change-note route at externally
meaningful candidate preparation, not for every PR; do not add new always-on
release jobs or weaken existing required validation.
