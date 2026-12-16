# Independent row 109 diagnostic closure recheck — b6337d7

**Scope and exact candidate:** `b6337d7b89153a1572100169a8db563b11a3d7f5`
(clean original `Echelon-Forge` checkout). Prior exact reviewed candidate
`72b669e8c275bf343a7039a17cab6b096e37f9cd`; frozen baseline
`928e315066aaa17f8a4ade5ea3065eeff9301c84`. No source edit. The delta
since 72b669e touches only `python/mechanisms/ports.py` and
`tests/architecture/mechanisms/test_ports.py`; `git diff HEAD^..HEAD --check`
passes. This is the bounded row 109 diagnostic recheck, not native or full
K4 acceptance.

## Independent execution

Re-executed my existing independent `independent-row109-72b669e-probe.py`
using the candidate `.venv/bin/python -S -B`, explicitly changing the
import path per invocation to the archived baseline
`k4-reopen/review-foundation-base` and clean exact candidate `Echelon-Forge`.
Probe covers 48 synthetic generic authoring/wire-constructor cases and
records the full successful serialized artifact or exception type + message.
Results saved here as `independent-row109-final-b6337d7-baseline.json`
and `independent-row109-final-b6337d7-current.json`. Both are byte-identical
(`cmp` exit 0), and freshly rerun baseline is byte-identical to previously
recorded independent `independent-row109-72b669e-base.json`. Both SHA-256:

`6cfcbd721eeefc757fa41d035fadb99ac464e8777bbae778f18ab7772c18fd0e`

**48/48 exact comparisons match.** All seven divergent already-rejected
cases in the earlier 72b669e bounded P2 report now reproduce the original
legacy diagnostic class and text: non-JSON object and NaN in each of three
identity fields, plus lone surrogate in invalid graph digest. The added
parameterized regression tests cover all seven directly.

## Actual row 109 boundary and diagnostic precedence

* Maintainer's explicit selection (`../handoff/maintainer-row109-decision.md`)
  remains implemented: `ports.py:686–703` maps the existing graph identity
  claim to common `DeclarationKey("mechanism.graph", graph_id)` and
  `ContentPin(SCHEMA_VERSION, graph_identity_digest)`. Successful
  `from_graph` at `:793,801–810` substitutes these exact common facts into
  the hashed identity payload and then the returned DTO's actual graph
  identity fields. Its wire constructor at `:727–746` independently
  verifies the same graph-key/pin-based digest. There is no new graph
  registry, version inference, or synthetic binder, no new wire fields or
  changed identity semantics.
* The compatibility restoration at `ports.py:786–800` first retains the
  raw identity claim in a local payload. The only new exceptional branch is
  entered upon `MechanismGraphError` rejection by `_binding_graph_facts`.
  It encodes the invalid raw claim with the existing `_digest` solely to
  reproduce legacy encoding precedence: if encoding raises, that diagnostic
  is propagated; if encoding succeeds, the original owner validation
  rejection is re-raised. The digest result is discarded. The branch cannot
  reach DTO construction because either encode raises or bare `raise`
  executes. Therefore no publication, new admission, registry, or trusted
  authority arises from that fallback. Accepted graph references continue
  exclusively through the explicit mapped identity facts.
* Prior P1 stale living Cordis terminology remains corrected by the parent
  candidate; the present narrow delta does not touch those owner docstrings.

## Verdict

**Bounded P2 diagnostic difference CLOSED** on exact b6337d7, verified
48/48 against the exact previous baseline archive. No new P0/P1 in this
scoped recheck. Row 109 explicit graph-key/pin implementation and original
sampled authoring identity/diagnostic compatibility are accepted in this
source review. This result is not a proof over all Python values, native
owner execution evidence, K5/K6 credit, installed-wheel acceptance, or
whole-K4 acceptance; outstanding integrated/native/owner scope evidence
remains separately open. No remote action or source edit performed.
