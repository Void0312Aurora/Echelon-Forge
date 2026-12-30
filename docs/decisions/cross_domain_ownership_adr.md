# ADR: semantic identity, ownership and lifecycle across domains

[简体中文](cross_domain_ownership_adr.zh.md)

Document kind: `decision`
Lifecycle: `accepted`
Canonical: `docs/decisions/cross_domain_ownership_adr.md`
Owner: `architecture`

Accepted on 2026-12-30 for [World and Dynamics](https://github.com/Void0312Aurora/Echelon-Forge/issues/545#issuecomment-8214015088), [Agency](https://github.com/Void0312Aurora/Echelon-Forge/issues/549#issuecomment-8214031692) and [resource governance](https://github.com/Void0312Aurora/Echelon-Forge/issues/564#issuecomment-8214038775). This resolves design choices, not implementation acceptance, a frozen schema or permission to publish content.

## Shared decisions

The [23 shared decisions](https://github.com/Void0312Aurora/Echelon-Forge/issues/545#issuecomment-7915722225) apply to all three domains. A new semantic identity alone does not justify a new owner, runtime object or service.

- Distinguish definition, immutable revision, mutable instance, representation and live reference. A display change cannot alter authoritative state or grant visibility. A restore must not revive old handles or grants.
- Name one final publisher per independently committed scope and window. Multiple contributors are allowed; the owner specifies combination, precedence or rejection. The fixed-step native runtime retains World execution authority. See [World state ownership](../architecture/reference/world_state_ownership.md).
- Share typed contracts and checks where semantics agree. Separate declaration, resolution, admission, realization and execution. Require well-founded finite expansion, not a universal tree or DAG for all relations.
- Give each operation explicit dependencies, lifetime and failure rules. Preserve state that affects the future, including private history and pending work. Do not infer a cascade from an association. Split ownership only for real independent administration, persistence or recovery; transfer write authority and specify reference migration, conflicts and failure behavior.

## Agency (D1–D6)

Distinguish subject, role, persistent position, physical entity, communication endpoint and information source. Assignment binds a subject to a position; it is not the identity of either. Membership, command, delegation, support, transport, information distribution, hosting and succession do not imply each other.

Command is a **typed view**, not a second organization writer. The [Joint contract](../domains/joint/standards/command_link_and_reporting_baseline.md) assigns current position, assignment and grant facts to `JointAgencyOwner`. Static edges alone do not authorize execution. Cardinality belongs to the domain: Joint admits zero or one incumbent per position and multiple positions per subject. A separate shared organization owner or shared incumbency requires a concrete consumer and explicit arbitration and recovery rules. Human and automated participants use the same [Policy observation/action contract](policy_observation_action_contract_adr.md); editor privileges are separate.

## Assets and acceptance (D7–D10)

Unify identity, exact selection, dependencies, provenance and lifecycle, not formats or loaders. Check integrity, origin, admission for the requested use and redistribution separately. Missing rights evidence cannot authorize a new use. Track affected members with the source and release owners; unrelated work can proceed. Preserve historical pins and the K6 inventory. See the [resource-family ledger](../architecture/reference/uaa_resource_family_ledger.md#source-citations-and-publication) and [release gate](../specifications/engineering/release_and_dependency_policy.md#third-party-and-asset-gate).

Do not add a universal graph, asset manager or acquisition service without an approved need. Batch local checks around significant changes. Required CI, migration evidence, independent review, exact candidate and integrated-main receipts, and explicit final acceptance remain separate obligations.
