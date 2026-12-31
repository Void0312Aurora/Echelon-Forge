# Naval Mission Domain

Language: English (`README.md`) | [简体中文](README.zh.md)

See [Domain Maturity & Roadmap](../status_and_roadmap.md) for current Naval & Carrier Strike Group (CSG) status and next milestones.

## Standards & References

- [Naval Minimal Task Structure](standards/minimal_task_structure.md) ([中文](standards/minimal_task_structure.zh.md))
- [Naval Observation Contract](standards/observation_contract.md) ([中文](standards/observation_contract.zh.md))
- [CSG Stage and Evidence Standard](standards/csg_stage_and_evidence.md) ([中文](standards/csg_stage_and_evidence.zh.md))
- [CSG-S3 Iterative Roadmap](standards/csg_s3_roadmap.md) ([中文](standards/csg_s3_roadmap.zh.md))
- [Ship Unit References](reference/ship_unit_references.md) ([中文](reference/ship_unit_references.zh.md))
- [Batch Maritime Setup](design/batch_maritime_setup.md)

## Native station Relation setup

The existing surface-ship station-keeping law consumes a directed source ship →
reference entity association, with radius in metres and local-frame bearing in
degrees. Several ships may share a reference, and mutual references are legal:
the motion owner reads the previous complete physical publication. These are not
containment or build-dependency edges; self references are rejected by strict setup.

`RuntimeFacade.read_station_relations(world_index, source_ids)` returns an immutable
value-current index with source/target stable serials and the native World epoch.
The owner rereads actual command/intent storage before cache reuse. Motion of a live
reference does not change the relation; replacing its identity or changing the
station does. This is an observed value contract, not a mutation journal or lease.

The `naval.station_relation` label lists **source serials in numeric order**,
independent of request order, target membership and local id allocation. The
edge list remains ordered by local source id. Restoring names in another order
therefore preserves the label, not the epoch or a reservation. Every selected
source and live target must have a serial in the episode's allocation range.
A repeated serial must refer to the same endpoint. Reads reject ambiguous
selections; writes check the proposed population before changing either
command projection. [Native cases](../../../src/tests/test_ship_motion_publication.cpp)
and [installed continuation](../../../tests/runtime/bindings/ship_motion_install_probe.py)
exercise these distinctions.

Trusted native setup explicitly calls `bind_station_relation_writer` for an exact
source set, then `commit_station_relations` with every selected row exactly once.
Overlapping reservations and whole-command bypasses fail; disjoint source scopes
coexist. New/queued mission commands must be resolved before reserving the source.
All targets, finite units, current rows and scalar destinations are checked before
the station-only final publisher writes either command projection. Failed input
preserves the old population and reservation; success consumes it and invalidates
only intersecting derived selections. Dropping the last writer copy releases its
reservation. Reset, restore and owner destruction retire all writer authority.

In one caller-serialized operation, maintained mission-command batches check all
destinations across Worlds before dispatch. A station reservation conflict rejects
the entire request without publishing a command or consuming a writer. This is
not rollback: actual worker and execution failures still fence the batch.
`run_window` submits accepted pilot and mission inputs together. A station
conflict therefore rejects the injection before any pilot write, even for a
different target. Deferred and rejected commands do not participate in admission.

The [CSG transit controller](../../../python/scenario/runtime/csg_transit.py) uses
this setup once per surface group after the initial movement orders actually arrive
through native command transport. It neither clears a queue nor removes latency.
Its ordinary movement orders retain the admitted
station through route turns. Existing queued full-command paths remain available
outside a reservation; this setup neither bypasses transport for an order nor grants
Policy/Agency read, decision, fire or command authority. It adds no generic graph
executor, spatial terrain partition or portable checkpoint format.

## Preserved Scenario & Replay Fixtures

- `reviews/csg_order_of_battle_20260928/csg_order_of_battle_ford_20260928.md` and `csg_order_of_battle_fujian_20260928.md` — referenced by `scenarios/naval/csg/*.json` and CSG composition tests.
- `work/active/carrier_strike_group_engagement/artifacts/csg_s0_ford_mirror_v1.replay.json` and `csg_s0_ford_vs_fujian_named_v1.replay.json` — verified by `tests/smoke/ci_contract_suite.json`.
