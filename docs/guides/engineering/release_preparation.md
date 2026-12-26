# Release Preparation Checklist

Language: English canonical; [Chinese companion](release_preparation.zh.md).

Document kind: `howto`
Lifecycle: `maintained`
Canonical: `docs/guides/engineering/release_preparation.md`
Owner: `engineering/release`

Use this list only when the owner decides to publish a snapshot or release under
the [Release and Dependency Policy](../../specifications/engineering/release_and_dependency_policy.md).
Ordinary PRs do not need it. A dry run creates no public tag, release or package.
Any failed or missing item stops publication.

## 1. Fix the candidate

- [ ] Choose the category (snapshot or preview), the files to publish (source
  only is fine), the supported platforms and the previous revision to compare with.
- [ ] Write the note in [CHANGELOG](../../../CHANGELOG.md): user-visible changes,
  breaking changes and how to migrate, known problems. The manual `codex-action`
  run with `mode=release-prep` can draft it; check the draft against the code.
- [ ] Commit the note, then record `git rev-parse HEAD HEAD^{tree}` from a clean
  checkout. A later edit makes a new candidate and needs new test results.
- [ ] Check that `CMakeLists.txt` and `pyproject.toml` declare the same version,
  or record why they differ.

## 2. Test that exact commit

- [ ] Run the [ci-smoke workflow](../../../.github/workflows/ci-smoke.yml)
  manually with `scope=all` and check that the run used the recorded commit and
  every required job finished, plus the coverage or CUDA lanes if their code
  changed. Results from another commit do not count.
- [ ] Record the run link, platforms and toolchains, and any skipped tests.

## 3. Collect the files

- [ ] Take the source archive and `source-archive-receipt.json` from that run's
  `verified-source-archive` artifact, or build them with the
  [staging command](testing_and_ci.md#source-distribution-inventory). GitHub's
  automatic source ZIP and a direct `python -m build` are not the verified archive.
- [ ] Publish a wheel only if it is the same file CI tested. Compare its SHA-256
  with the run's record; do not substitute a rebuild.
- [ ] List each file with its SHA-256, platform and the run that tested it.

## 4. Check licenses

- [ ] Compare the archive contents with
  [THIRD_PARTY_NOTICES](../../../THIRD_PARTY_NOTICES.md) and the
  [third-party and asset gate](../../specifications/engineering/release_and_dependency_policy.md#third-party-and-asset-gate).
- [ ] Ship [licenses/native/](../../../licenses/native/) with any binary.
- [ ] Remove or resolve every item whose source or redistribution terms are
  unclear, then repeat steps 2 and 3 if the files changed.

## 5. Decide

- [ ] Give the owner the commit, file list, test run, note and open problems.
- [ ] After the owner approves, tag that commit and publish through GitHub
  Releases with the checksums, limits and a link to the note.
