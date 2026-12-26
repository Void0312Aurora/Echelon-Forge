# Source Ledger

Language: English canonical. Chinese companion: not established.

Document kind: `reference`
Lifecycle: `draft`
Canonical: `database/research/equipment/sources/ledger/README.md`
Owner: `database/equipment-data`
Last verified: `not established`
Content status: materialized source index with explicit missingness.

## Responsibility

Stores the normalized source ledger for source identity, tier, rights, scope,
retrieval, authority boundary, and residual status. The materialized index is
[`ledger.csv`](ledger.csv), with one row for each `raw/sources/**/manifest.md`.
The script that first generated it is not in this repository, so update the row
together with its manifest. It is an index, not a second copy of source content.

`not_recorded` in `rights_status` is intentional: the manifests hold a link and
extracted figures, not copies of the source, and nobody has reviewed the terms
of each site. Never infer rights, scope or retrieval success from a URL or tier.

## Columns

`source_id`, `tier`, `publisher`, `author_or_maintainer`, `title`, `url`,
`domain`, `equipment`, `configuration`, `provenance_status`, `rights_status`, `retrieval_status`,
`authority_status`, `scope_status`, `residual_status`, and `manifest_path`.

All current manifests carry explicit rights, provenance, scope, retrieval and
residual status fields. All rows default to `authority_status=non-authoritative`. Tier C
community rows remain valid research candidates when their URL, scope and
uncertainty are retained, but they are not calibration or runtime authority.

## Hierarchy

- Parent: `../`
- Children: [`ledger.csv`](ledger.csv)
