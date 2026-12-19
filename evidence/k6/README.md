# K6 review evidence packet

This directory is a compact, immutable review packet for the K6 closure duties
requested in Issue #558. It publishes the actual frozen crosswalk, row/surface
records, function-witness records, historical-node reconciliation and
revision-bound qualification receipts. Raw bulky build directories and source
archives remain local-only; the copied receipts retain their original paths,
revision identities and SHA-256 values.

## Authority and identity

- Frozen scope: **132 families / 260 questions / 56 retained dispositions**.
- Supplement: **1 obligation / 0 additional questions / 2 populations**.
- Original pinned data: **31 files / 12 artifact pins / 14 checksum members**.
- Approved repository-only distribution omissions: **33**, unchanged.
- Implementation/execution receipt revision: `8c5f308878adaa74df652eb82fc3752ab565812b`, tree `c33adde7479801cc948788fd00c3276edcdd0398`.
- Published documentation snapshot: `7d21984e3bce0b1d98ddec1eb8e64222ee2edde2`, tree `95a2ce6236e775dbb11ac80313c86559855cc769`.
- Current reviewed PR stack top at packet assembly: `a5c8b7fc544594b23f95f5f8947cf2660b7521b2`, tree `7c89dc8ae10ccf58c0a6f831b1f178af1c870e42`.
- Exact-main receipts in the packet identify main `c1bc1f116a5b3ad964ab471ac21f74ac1549cb18`, tree `9431c54260701ba53c5b413c0a5d335a0c81412b`.

The machine manifest is [`manifest.json`](manifest.json). Every copied file
has a byte count and SHA-256 there. The principal records are:

| Requirement | Record |
| --- | --- |
| Frozen identity/disposition crosswalk | [`k6-frozen-crosswalk.json`](k6-frozen-crosswalk.json) |
| 345 closure-surface fields and 42-family implementation rows | [`k6-local-implementation-closure.json`](k6-local-implementation-closure.json) |
| Qualification-42 / carry-forward-90 index and open hosted failures | [`k6-qualification-index.json`](k6-qualification-index.json) |
| 76 historical node dispositions | [`node-closure-crosswalk.json`](node-closure-crosswalk.json), [`node-execution-reconciliation.json`](node-execution-reconciliation.json) |
| Exact revision/source endpoint delta | [`k6-final-frozen-crosswalk-delta.json`](k6-final-frozen-crosswalk-delta.json), [`current-head-source-endpoint-identity.json`](current-head-source-endpoint-identity.json) |
| K4 open-row and K5-or-later/mixed reconciliation | [`k4-open-classification-crosswalk.tsv`](k4-open-classification-crosswalk.tsv), [`k5-or-later-mixed-crosswalk.tsv`](k5-or-later-mixed-crosswalk.tsv), [`k5-or-later-mixed-summary.json`](k5-or-later-mixed-summary.json) |
| Complete seven-owner rerun at reviewed #597 head | [`pr597-owner-suites-receipt.json`](pr597-owner-suites-receipt.json) and [`pr597-owner-suites-a5c8b7fc-with-8c5-native.txt`](pr597-owner-suites-a5c8b7fc-with-8c5-native.txt) |
| Linux/Windows source, native, sdist→wheel→installed receipts | the `*-evidence/` JSON/XML files listed in [`manifest.json`](manifest.json) |

## Explicit status boundaries

- `qualification_surface_fields=345` means all fields have an individually
  retained disposition and evidence pointer; `whole_surface_acceptance_claims=0`.
- The function record contains all seven existing owner files and 88 declared
  function witnesses. A witness is not expanded into a claim of full
  parameterized coverage.
- The 76 historical nodes are classified as 3 selection-only reruns, 39
  replaced assertions and 34 explicit selected retirements. The old node is
  never relabelled as a current pass.
- The original `90 accepted-prior + 42 implemented-unqualified` partition is
  retained as a bounded implementation classification, not K6 acceptance.
- The K4 ledger has 95 non-prior rows. The source ledger retains the 59-row
  K5-or-later/mixed endpoint subset as a separate crosswalk: 18 rows carry K5
  in their stage, 51 carry the mixed/later marker, and 9 overlap, yielding 60
  unique rows when the stage labels are unioned. That source classification is
  not the implementation `90 accepted-prior + 42 implemented-unqualified`
  partition; the packet does not infer a new acceptance partition from either
  set of counts.
- Hosted PR594 collection and installed-byte failures remain in the packet.
  Local receipts do not overwrite them.
- A fresh attempt to run the seven complete owner files at the #597 stack top
  was first made without a selected build and stopped at collection because no
  local `ef_py` build artifact was present there. That failed attempt remains
  in the ignored evidence root. A second run selected the exact 8c5 native
  build artifact explicitly and completed the seven files at #597 head with
  **281 passed / 1 static-check deselection**; the receipt records the distinct
  stack-top and native-build identities. This is a reviewed-head local result,
  not a hosted run or final-main result.
- No review vote, approval, merge, formal K6 acceptance, K7/cost acceptance or
  RFC closure is recorded by this packet.

## Provenance reading rule

Use each receipt only at the revision and tree recorded inside it. The older
execution receipts are not relabelled as the documentation snapshot, PR stack
top or a future main. The packet is intended to let the maintainer inspect the
actual records before making the separate acceptance and integration decisions.
